from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime, timedelta
from mock_data import inventory_items, orders, demand_forecasts, backlog_items, spending_summary, monthly_spending, category_spending, recent_transactions, purchase_orders

app = FastAPI(title="Factory Inventory Management System")

# Quarter mapping for date filtering
QUARTER_MAP = {
    'Q1-2025': ['2025-01', '2025-02', '2025-03'],
    'Q2-2025': ['2025-04', '2025-05', '2025-06'],
    'Q3-2025': ['2025-07', '2025-08', '2025-09'],
    'Q4-2025': ['2025-10', '2025-11', '2025-12']
}

# Supplier lead times per category, in days. Values reflect typical sourcing
# delays for each component class (actuators ship slowest; sensors fastest).
LEAD_TIME_BY_CATEGORY = {
    "Circuit Boards": 14,
    "Sensors": 10,
    "Actuators": 21,
    "Controllers": 18,
    "Power Supplies": 14,
}
DEFAULT_LEAD_TIME_DAYS = 14

# Trend multipliers used to bias the restocking recommendation toward items
# whose demand is growing. Decreasing-trend items are deprioritized but not
# excluded, so they can still be picked up if budget remains.
TREND_PRIORITY_MULTIPLIER = {
    "increasing": 1.3,
    "stable": 1.0,
    "decreasing": 0.6,
}

# In-memory store for submitted restocking orders. Resets on server restart,
# matching the rest of the demo's in-memory model.
restocking_orders: List[dict] = []

def filter_by_month(items: list, month: Optional[str]) -> list:
    """Filter items by month/quarter based on order_date field"""
    if not month or month == 'all':
        return items

    if month.startswith('Q'):
        # Handle quarters
        if month in QUARTER_MAP:
            months = QUARTER_MAP[month]
            return [item for item in items if any(m in item.get('order_date', '') for m in months)]
    else:
        # Direct month match
        return [item for item in items if month in item.get('order_date', '')]

    return items

def apply_filters(items: list, warehouse: Optional[str] = None, category: Optional[str] = None,
                 status: Optional[str] = None) -> list:
    """Apply common filters to a list of items"""
    filtered = items

    if warehouse and warehouse != 'all':
        filtered = [item for item in filtered if item.get('warehouse') == warehouse]

    if category and category != 'all':
        filtered = [item for item in filtered if item.get('category', '').lower() == category.lower()]

    if status and status != 'all':
        filtered = [item for item in filtered if item.get('status', '').lower() == status.lower()]

    return filtered

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Data models
class InventoryItem(BaseModel):
    id: str
    sku: str
    name: str
    category: str
    warehouse: str
    quantity_on_hand: int
    reorder_point: int
    unit_cost: float
    location: str
    last_updated: str

class Order(BaseModel):
    id: str
    order_number: str
    customer: str
    items: List[dict]
    status: str
    order_date: str
    expected_delivery: str
    total_value: float
    actual_delivery: Optional[str] = None
    warehouse: Optional[str] = None
    category: Optional[str] = None

class DemandForecast(BaseModel):
    id: str
    item_sku: str
    item_name: str
    current_demand: int
    forecasted_demand: int
    trend: str
    period: str

class BacklogItem(BaseModel):
    id: str
    order_id: str
    item_sku: str
    item_name: str
    quantity_needed: int
    quantity_available: int
    days_delayed: int
    priority: str
    has_purchase_order: Optional[bool] = False

class PurchaseOrder(BaseModel):
    id: str
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    status: str
    created_date: str
    notes: Optional[str] = None

class CreatePurchaseOrderRequest(BaseModel):
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    notes: Optional[str] = None

class RestockingRecommendation(BaseModel):
    sku: str
    name: str
    category: str
    warehouse: str
    current_demand: int
    forecasted_demand: int
    quantity_on_hand: int
    trend: str
    unit_cost: float
    recommended_quantity: int
    line_total: float
    lead_time_days: int

class RestockingRecommendationsResponse(BaseModel):
    budget: float
    spent: float
    remaining: float
    items: List[RestockingRecommendation]

class RestockingOrderItem(BaseModel):
    sku: str
    name: str
    category: str
    quantity: int
    unit_cost: float
    line_total: float
    lead_time_days: int
    expected_delivery: str

class RestockingOrder(BaseModel):
    id: str
    order_number: str
    items: List[RestockingOrderItem]
    status: str
    submitted_date: str
    total_cost: float
    max_lead_time_days: int
    expected_delivery: str

class CreateRestockingOrderItem(BaseModel):
    sku: str
    quantity: int

class CreateRestockingOrderRequest(BaseModel):
    items: List[CreateRestockingOrderItem]
    budget: Optional[float] = None

# API endpoints
@app.get("/")
def root():
    return {"message": "Factory Inventory Management System API", "version": "1.0.0"}

@app.get("/api/inventory", response_model=List[InventoryItem])
def get_inventory(
    warehouse: Optional[str] = None,
    category: Optional[str] = None
):
    """Get all inventory items with optional filtering"""
    return apply_filters(inventory_items, warehouse, category)

@app.get("/api/inventory/{item_id}", response_model=InventoryItem)
def get_inventory_item(item_id: str):
    """Get a specific inventory item"""
    item = next((item for item in inventory_items if item["id"] == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item

@app.get("/api/orders", response_model=List[Order])
def get_orders(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get all orders with optional filtering"""
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)
    return filtered_orders

@app.get("/api/orders/{order_id}", response_model=Order)
def get_order(order_id: str):
    """Get a specific order"""
    order = next((order for order in orders if order["id"] == order_id), None)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order

@app.get("/api/demand", response_model=List[DemandForecast])
def get_demand_forecasts():
    """Get demand forecasts"""
    return demand_forecasts

@app.get("/api/backlog", response_model=List[BacklogItem])
def get_backlog():
    """Get backlog items with purchase order status"""
    # Add has_purchase_order flag to each backlog item
    result = []
    for item in backlog_items:
        item_dict = dict(item)
        # Check if this backlog item has a purchase order
        has_po = any(po["backlog_item_id"] == item["id"] for po in purchase_orders)
        item_dict["has_purchase_order"] = has_po
        result.append(item_dict)
    return result

@app.get("/api/dashboard/summary")
def get_dashboard_summary(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get summary statistics for dashboard with optional filtering"""
    # Filter inventory
    filtered_inventory = apply_filters(inventory_items, warehouse, category)

    # Filter orders
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)

    total_inventory_value = sum(item["quantity_on_hand"] * item["unit_cost"] for item in filtered_inventory)
    low_stock_items = len([item for item in filtered_inventory if item["quantity_on_hand"] <= item["reorder_point"]])
    pending_orders = len([order for order in filtered_orders if order["status"] in ["Processing", "Backordered"]])
    total_backlog_items = len(backlog_items)

    return {
        "total_inventory_value": round(total_inventory_value, 2),
        "low_stock_items": low_stock_items,
        "pending_orders": pending_orders,
        "total_backlog_items": total_backlog_items,
        "total_orders_value": sum(order["total_value"] for order in filtered_orders)
    }

@app.get("/api/spending/summary")
def get_spending_summary():
    """Get spending summary statistics"""
    return spending_summary

@app.get("/api/spending/monthly")
def get_monthly_spending():
    """Get monthly spending breakdown"""
    return monthly_spending

@app.get("/api/spending/categories")
def get_category_spending():
    """Get spending by category"""
    return category_spending

@app.get("/api/spending/transactions")
def get_recent_transactions():
    """Get recent transactions"""
    return recent_transactions

@app.get("/api/reports/quarterly")
def get_quarterly_reports():
    """Get quarterly performance reports"""
    # Calculate quarterly statistics from orders
    quarters = {}

    for order in orders:
        order_date = order.get('order_date', '')
        # Determine quarter
        if '2025-01' in order_date or '2025-02' in order_date or '2025-03' in order_date:
            quarter = 'Q1-2025'
        elif '2025-04' in order_date or '2025-05' in order_date or '2025-06' in order_date:
            quarter = 'Q2-2025'
        elif '2025-07' in order_date or '2025-08' in order_date or '2025-09' in order_date:
            quarter = 'Q3-2025'
        elif '2025-10' in order_date or '2025-11' in order_date or '2025-12' in order_date:
            quarter = 'Q4-2025'
        else:
            continue

        if quarter not in quarters:
            quarters[quarter] = {
                'quarter': quarter,
                'total_orders': 0,
                'total_revenue': 0,
                'delivered_orders': 0,
                'avg_order_value': 0
            }

        quarters[quarter]['total_orders'] += 1
        quarters[quarter]['total_revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            quarters[quarter]['delivered_orders'] += 1

    # Calculate averages and fulfillment rate
    result = []
    for q, data in quarters.items():
        if data['total_orders'] > 0:
            data['avg_order_value'] = round(data['total_revenue'] / data['total_orders'], 2)
            data['fulfillment_rate'] = round((data['delivered_orders'] / data['total_orders']) * 100, 1)
        result.append(data)

    # Sort by quarter
    result.sort(key=lambda x: x['quarter'])
    return result

@app.get("/api/reports/monthly-trends")
def get_monthly_trends():
    """Get month-over-month trends"""
    months = {}

    for order in orders:
        order_date = order.get('order_date', '')
        if not order_date:
            continue

        # Extract month (format: YYYY-MM-DD)
        month = order_date[:7]  # Gets YYYY-MM

        if month not in months:
            months[month] = {
                'month': month,
                'order_count': 0,
                'revenue': 0,
                'delivered_count': 0
            }

        months[month]['order_count'] += 1
        months[month]['revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            months[month]['delivered_count'] += 1

    # Convert to list and sort
    result = list(months.values())
    result.sort(key=lambda x: x['month'])
    return result

def _build_restocking_candidates():
    """Join demand forecasts with inventory by SKU.

    Demand forecasts don't carry unit_cost or quantity_on_hand, so we look those
    up from the inventory list. Forecast items without a matching inventory
    record are skipped — we can't price them, so they can't be recommended.
    """
    inventory_by_sku = {item["sku"]: item for item in inventory_items}
    candidates = []
    for forecast in demand_forecasts:
        inv = inventory_by_sku.get(forecast["item_sku"])
        if not inv:
            continue
        gap = max(0, forecast["forecasted_demand"] - inv["quantity_on_hand"])
        if gap <= 0:
            continue
        multiplier = TREND_PRIORITY_MULTIPLIER.get(forecast.get("trend", "stable"), 1.0)
        priority = gap * multiplier
        candidates.append({
            "sku": inv["sku"],
            "name": inv["name"],
            "category": inv["category"],
            "warehouse": inv["warehouse"],
            "current_demand": forecast["current_demand"],
            "forecasted_demand": forecast["forecasted_demand"],
            "quantity_on_hand": inv["quantity_on_hand"],
            "trend": forecast.get("trend", "stable"),
            "unit_cost": inv["unit_cost"],
            "gap": gap,
            "priority": priority,
        })
    # Sort highest priority first so the greedy fill picks the most-needed
    # items before budget runs out.
    candidates.sort(key=lambda c: c["priority"], reverse=True)
    return candidates


def _recommend_for_budget(budget: float):
    """Greedy fill: walk candidates in priority order, buying as many units of
    each as fit in the remaining budget without exceeding the demand gap."""
    remaining = float(budget)
    picks = []
    for c in _build_restocking_candidates():
        if remaining < c["unit_cost"]:
            continue
        max_affordable = int(remaining // c["unit_cost"])
        qty = min(c["gap"], max_affordable)
        if qty <= 0:
            continue
        line_total = round(qty * c["unit_cost"], 2)
        lead_time = LEAD_TIME_BY_CATEGORY.get(c["category"], DEFAULT_LEAD_TIME_DAYS)
        picks.append({
            "sku": c["sku"],
            "name": c["name"],
            "category": c["category"],
            "warehouse": c["warehouse"],
            "current_demand": c["current_demand"],
            "forecasted_demand": c["forecasted_demand"],
            "quantity_on_hand": c["quantity_on_hand"],
            "trend": c["trend"],
            "unit_cost": c["unit_cost"],
            "recommended_quantity": qty,
            "line_total": line_total,
            "lead_time_days": lead_time,
        })
        remaining -= line_total
    spent = round(sum(p["line_total"] for p in picks), 2)
    return picks, spent, round(float(budget) - spent, 2)


@app.get("/api/restocking/recommendations", response_model=RestockingRecommendationsResponse)
def get_restocking_recommendations(budget: float = 50000):
    """Recommend a restocking cart that fits within `budget`."""
    if budget < 0:
        raise HTTPException(status_code=400, detail="Budget must be non-negative")
    picks, spent, remaining = _recommend_for_budget(budget)
    return {
        "budget": round(float(budget), 2),
        "spent": spent,
        "remaining": remaining,
        "items": picks,
    }


@app.get("/api/restocking-orders", response_model=List[RestockingOrder])
def get_restocking_orders():
    """Return all submitted restocking orders (most recent first)."""
    return list(reversed(restocking_orders))


@app.post("/api/restocking-orders", response_model=RestockingOrder, status_code=201)
def create_restocking_order(request: CreateRestockingOrderRequest):
    """Submit a restocking order. Each line item gets its expected_delivery
    computed from today + the per-category lead time; the order's overall
    expected_delivery is the latest of those (slowest line drives the order)."""
    if not request.items:
        raise HTTPException(status_code=400, detail="Order must contain at least one item")

    inventory_by_sku = {item["sku"]: item for item in inventory_items}
    today = datetime.now()
    order_items = []
    max_lead = 0

    for line in request.items:
        inv = inventory_by_sku.get(line.sku)
        if not inv:
            raise HTTPException(status_code=400, detail=f"Unknown SKU: {line.sku}")
        if line.quantity <= 0:
            raise HTTPException(status_code=400, detail=f"Quantity must be positive for SKU {line.sku}")
        lead_time = LEAD_TIME_BY_CATEGORY.get(inv["category"], DEFAULT_LEAD_TIME_DAYS)
        expected = (today + timedelta(days=lead_time)).strftime("%Y-%m-%d")
        line_total = round(line.quantity * inv["unit_cost"], 2)
        order_items.append({
            "sku": inv["sku"],
            "name": inv["name"],
            "category": inv["category"],
            "quantity": line.quantity,
            "unit_cost": inv["unit_cost"],
            "line_total": line_total,
            "lead_time_days": lead_time,
            "expected_delivery": expected,
        })
        max_lead = max(max_lead, lead_time)

    total_cost = round(sum(item["line_total"] for item in order_items), 2)
    # Order number uses a 1-based sequence over the current in-memory list.
    # Acceptable for a demo where the list resets on restart.
    seq = len(restocking_orders) + 1
    order_number = f"RO-{today.year}-{seq:04d}"
    overall_expected = (today + timedelta(days=max_lead)).strftime("%Y-%m-%d")

    new_order = {
        "id": str(seq),
        "order_number": order_number,
        "items": order_items,
        "status": "Submitted",
        "submitted_date": today.strftime("%Y-%m-%dT%H:%M:%S"),
        "total_cost": total_cost,
        "max_lead_time_days": max_lead,
        "expected_delivery": overall_expected,
    }
    restocking_orders.append(new_order)
    return new_order


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
