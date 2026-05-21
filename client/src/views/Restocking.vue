<template>
  <div class="restocking">
    <div class="page-header">
      <h2>Restocking</h2>
      <p>Set a budget and place a restocking order against the demand forecast.</p>
    </div>

    <div class="card budget-card">
      <div class="card-header">
        <h3 class="card-title">Available Budget</h3>
      </div>
      <div class="budget-controls">
        <input
          type="range"
          :min="MIN_BUDGET"
          :max="MAX_BUDGET"
          :step="BUDGET_STEP"
          v-model.number="budget"
          class="budget-slider"
        />
        <div class="budget-readout">
          <div class="budget-value">${{ budget.toLocaleString() }}</div>
          <div class="budget-range">${{ MIN_BUDGET.toLocaleString() }} – ${{ MAX_BUDGET.toLocaleString() }}</div>
        </div>
      </div>
      <div class="budget-summary">
        <div class="summary-tile">
          <div class="summary-label">Recommended Spend</div>
          <div class="summary-value">${{ formatCurrency(recommendations.spent) }}</div>
        </div>
        <div class="summary-tile">
          <div class="summary-label">Remaining</div>
          <div class="summary-value">${{ formatCurrency(recommendations.remaining) }}</div>
        </div>
        <div class="summary-tile">
          <div class="summary-label">Items</div>
          <div class="summary-value">{{ recommendations.items.length }}</div>
        </div>
      </div>
    </div>

    <div v-if="successMessage" class="success-banner">
      {{ successMessage }}
    </div>

    <div class="card">
      <div class="card-header">
        <h3 class="card-title">Recommended Restocking</h3>
        <button
          class="place-order-btn"
          :disabled="recommendations.items.length === 0 || submitting"
          @click="placeOrder"
        >
          {{ submitting ? 'Placing…' : 'Place Order' }}
        </button>
      </div>

      <div v-if="loading" class="loading">Loading recommendations…</div>
      <div v-else-if="error" class="error">{{ error }}</div>
      <div v-else-if="recommendations.items.length === 0" class="empty-state">
        No restocking needed at this budget, or the budget is too small to purchase any high-priority item.
      </div>
      <div v-else class="table-container">
        <table>
          <thead>
            <tr>
              <th>SKU</th>
              <th>Item</th>
              <th>Category</th>
              <th>Trend</th>
              <th class="num">On Hand</th>
              <th class="num">Forecast</th>
              <th class="num">Recommend</th>
              <th class="num">Unit Cost</th>
              <th class="num">Line Total</th>
              <th class="num">Lead Time</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in recommendations.items" :key="item.sku">
              <td><strong>{{ item.sku }}</strong></td>
              <td>{{ item.name }}</td>
              <td>{{ item.category }}</td>
              <td>
                <span :class="['badge', trendClass(item.trend)]">
                  {{ trendArrow(item.trend) }} {{ item.trend }}
                </span>
              </td>
              <td class="num">{{ item.quantity_on_hand.toLocaleString() }}</td>
              <td class="num">{{ item.forecasted_demand.toLocaleString() }}</td>
              <td class="num"><strong>{{ item.recommended_quantity.toLocaleString() }}</strong></td>
              <td class="num">${{ formatCurrency(item.unit_cost) }}</td>
              <td class="num">${{ formatCurrency(item.line_total) }}</td>
              <td class="num">{{ item.lead_time_days }} days</td>
            </tr>
          </tbody>
          <tfoot>
            <tr>
              <td colspan="8" class="num"><strong>Total</strong></td>
              <td class="num"><strong>${{ formatCurrency(recommendations.spent) }}</strong></td>
              <td></td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, reactive, onMounted, watch } from 'vue'
import { api } from '../api'

// Budget slider bounds chosen to span realistic single-restock spend across
// all categories without making the slider too granular to operate.
const MIN_BUDGET = 0
const MAX_BUDGET = 250000
const BUDGET_STEP = 5000
const DEFAULT_BUDGET = 50000

export default {
  name: 'Restocking',
  setup() {
    const budget = ref(DEFAULT_BUDGET)
    const loading = ref(false)
    const error = ref(null)
    const recommendations = reactive({ budget: DEFAULT_BUDGET, spent: 0, remaining: DEFAULT_BUDGET, items: [] })
    const submitting = ref(false)
    const successMessage = ref('')

    let debounceTimer = null

    const loadRecommendations = async () => {
      try {
        loading.value = true
        error.value = null
        const data = await api.getRestockingRecommendations(budget.value)
        recommendations.budget = data.budget
        recommendations.spent = data.spent
        recommendations.remaining = data.remaining
        recommendations.items = data.items
      } catch (err) {
        error.value = 'Failed to load recommendations: ' + err.message
      } finally {
        loading.value = false
      }
    }

    // Debounce slider input so we don't fire a request on every pixel.
    watch(budget, () => {
      if (debounceTimer) clearTimeout(debounceTimer)
      debounceTimer = setTimeout(loadRecommendations, 200)
    })

    const placeOrder = async () => {
      if (recommendations.items.length === 0) return
      submitting.value = true
      successMessage.value = ''
      try {
        const payload = {
          budget: budget.value,
          items: recommendations.items.map(item => ({
            sku: item.sku,
            quantity: item.recommended_quantity
          }))
        }
        const created = await api.createRestockingOrder(payload)
        successMessage.value = `Order ${created.order_number} placed — $${formatCurrency(created.total_cost)}, arrives ${created.expected_delivery}.`
        // Refresh recommendations so quantities stay accurate after submit.
        await loadRecommendations()
      } catch (err) {
        error.value = 'Failed to place order: ' + (err.response?.data?.detail || err.message)
      } finally {
        submitting.value = false
      }
    }

    const formatCurrency = (value) => {
      return value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    }

    const trendClass = (trend) => {
      if (trend === 'increasing') return 'success'
      if (trend === 'decreasing') return 'danger'
      return 'info'
    }

    const trendArrow = (trend) => {
      if (trend === 'increasing') return '↑'
      if (trend === 'decreasing') return '↓'
      return '→'
    }

    onMounted(loadRecommendations)

    return {
      MIN_BUDGET,
      MAX_BUDGET,
      BUDGET_STEP,
      budget,
      loading,
      error,
      recommendations,
      submitting,
      successMessage,
      placeOrder,
      formatCurrency,
      trendClass,
      trendArrow
    }
  }
}
</script>

<style scoped>
.budget-card {
  margin-bottom: 1.5rem;
}

.budget-controls {
  display: flex;
  align-items: center;
  gap: 1.5rem;
  padding: 0.5rem 0 1rem;
}

.budget-slider {
  flex: 1;
}

.budget-readout {
  min-width: 200px;
  text-align: right;
}

.budget-value {
  font-size: 1.75rem;
  font-weight: 600;
  color: var(--text-primary);
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
}

.budget-range {
  font-size: 0.75rem;
  color: var(--text-muted);
}

.budget-summary {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0.75rem;
}

.summary-tile {
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 0.75rem 1rem;
}

.summary-label {
  font-size: 0.688rem;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.06em;
}

.summary-value {
  font-size: 1.125rem;
  font-weight: 600;
  color: var(--text-primary);
  margin-top: 0.25rem;
  font-variant-numeric: tabular-nums;
}

.place-order-btn {
  background: var(--accent);
  color: white;
  border: none;
  border-radius: 6px;
  padding: 0.5rem 1.25rem;
  font-weight: 600;
  cursor: pointer;
  font-size: 0.813rem;
  transition: background 0.15s ease;
}

.place-order-btn:hover:not(:disabled) {
  background: var(--accent-hover);
}

.place-order-btn:disabled {
  background: var(--surface-3);
  color: var(--text-muted);
  cursor: not-allowed;
}

.success-banner {
  background: var(--success-soft);
  color: var(--success);
  border: 1px solid rgba(63, 200, 136, 0.3);
  border-radius: 8px;
  padding: 0.75rem 1rem;
  margin-bottom: 1rem;
  font-size: 0.875rem;
  font-weight: 500;
}

.empty-state {
  padding: 2rem;
  text-align: center;
  color: var(--text-secondary);
  font-size: 0.875rem;
}

.num {
  text-align: right;
}

th.num {
  text-align: right;
}

tfoot td {
  border-top: 1px solid var(--border-strong);
  background: var(--surface-2);
  color: var(--text-primary);
}
</style>
