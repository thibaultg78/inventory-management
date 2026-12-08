<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="initialLoading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="loadError" class="error">{{ loadError }}</div>
    <div v-else>
      <div class="card budget-card">
        <div class="budget-header">
          <label for="budget-slider" class="budget-label">{{ t('restocking.budget') }}</label>
          <span class="budget-value">{{ formatMoney(budget) }}</span>
        </div>
        <input
          id="budget-slider"
          v-model.number="budget"
          class="budget-slider"
          type="range"
          min="0"
          :max="maxBudget"
          :step="step"
          :aria-label="t('restocking.budgetSlider')"
        />
        <div class="budget-scale">
          <span>{{ formatMoney(0) }}</span>
          <span>{{ formatMoney(maxBudget) }}</span>
        </div>
      </div>

      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.budget') }}</div>
          <div class="stat-value">{{ formatMoney(budget) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.totalCost') }}</div>
          <div class="stat-value">{{ formatMoney(totalCost) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.remaining') }}</div>
          <div class="stat-value">{{ formatMoney(remainingBudget) }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.itemsCount') }}</div>
          <div class="stat-value">{{ items.length }}</div>
        </div>
      </div>

      <div v-if="orderError" class="error">{{ orderError }}</div>
      <div v-if="placedOrder" class="success-message" role="status">
        <span>
          {{ t('restocking.orderSuccess', {
            orderNumber: placedOrder.order_number,
            date: formatDate(placedOrder.expected_delivery)
          }) }}
        </span>
        <router-link to="/orders" class="success-link">{{ t('restocking.viewOrders') }}</router-link>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendations') }} ({{ items.length }})</h3>
          <button
            type="button"
            class="place-order-btn"
            :disabled="items.length === 0 || submitting"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.placing') : t('restocking.placeOrder') }}
          </button>
        </div>

        <div v-if="refreshError" class="error">{{ refreshError }}</div>
        <div v-else-if="items.length === 0" class="empty-state">{{ t('restocking.empty') }}</div>
        <div v-else class="table-container" :class="{ refreshing: refreshing }">
          <table>
            <thead>
              <tr>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.name') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
                <th class="num">{{ t('restocking.table.quantity') }}</th>
                <th class="num">{{ t('restocking.table.unitCost') }}</th>
                <th class="num">{{ t('restocking.table.lineTotal') }}</th>
                <th class="num">{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in items" :key="item.item_sku">
                <td><strong>{{ item.item_sku }}</strong></td>
                <td>{{ translateProductName(item.item_name) }}</td>
                <td>
                  <span :class="['badge', item.trend]">{{ trendLabel(item.trend) }}</span>
                </td>
                <td class="num">{{ item.quantity.toLocaleString() }}</td>
                <td class="num">{{ formatMoney(item.unit_cost, 2) }}</td>
                <td class="num"><strong>{{ formatMoney(item.line_total, 2) }}</strong></td>
                <td class="num">{{ t('restocking.days', { count: item.lead_time_days }) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrencyWithDecimals } from '../utils/currency'

const { t, currentCurrency, currentLocale, translateProductName } = useI18n()

const step = 50
const DEBOUNCE_MS = 250

const initialLoading = ref(true)
const loadError = ref(null)
const refreshError = ref(null)
const refreshing = ref(false)

const maxBudget = ref(0)
const budget = ref(0)
const items = ref([])
const totalCost = ref(0)
const remainingBudget = ref(0)

const submitting = ref(false)
const orderError = ref(null)
const placedOrder = ref(null)

let debounceTimer = null
let requestId = 0

// Backend values are USD; the util converts for JPY display
const formatMoney = (amount, decimals = 0) =>
  formatCurrencyWithDecimals(Number(amount) || 0, currentCurrency.value, decimals)

const trendLabel = (trend) => {
  return ['increasing', 'stable', 'decreasing'].includes(trend) ? t(`trends.${trend}`) : trend
}

const formatDate = (dateString) => {
  const date = new Date(dateString)
  if (isNaN(date.getTime())) return dateString
  return date.toLocaleDateString(currentLocale.value === 'ja' ? 'ja-JP' : 'en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric'
  })
}

const applyRecommendations = (data) => {
  items.value = data.items || []
  totalCost.value = data.total_cost
  remainingBudget.value = data.remaining_budget
}

// Latest request wins; stale responses are ignored
const fetchRecommendations = async () => {
  const id = ++requestId
  refreshing.value = true
  refreshError.value = null
  try {
    const data = await api.getRestockRecommendations(budget.value)
    if (id !== requestId) return null
    applyRecommendations(data)
    return data
  } catch (err) {
    if (id !== requestId) return null
    refreshError.value = t('restocking.loadError')
    console.error('Restock recommendations error:', err)
    return null
  } finally {
    if (id === requestId) refreshing.value = false
  }
}

const loadInitial = async () => {
  try {
    initialLoading.value = true
    loadError.value = null
    // Budget 0 request is cheap and returns max_recommended_cost
    const base = await api.getRestockRecommendations(0)
    maxBudget.value = Math.max(0, Math.ceil(base.max_recommended_cost / step) * step)
    budget.value = Math.round(maxBudget.value / 2 / step) * step
    await fetchRecommendations()
  } catch (err) {
    loadError.value = t('restocking.loadError')
    console.error('Restocking load error:', err)
  } finally {
    initialLoading.value = false
  }
}

watch(budget, () => {
  if (initialLoading.value) return
  placedOrder.value = null
  clearTimeout(debounceTimer)
  debounceTimer = setTimeout(() => {
    debounceTimer = null
    fetchRecommendations()
  }, DEBOUNCE_MS)
})

const placeOrder = async () => {
  if (items.value.length === 0 || submitting.value) return
  submitting.value = true
  orderError.value = null
  placedOrder.value = null
  try {
    // If a slider refresh is still pending, run it now so the order matches the current budget
    if (debounceTimer) {
      clearTimeout(debounceTimer)
      debounceTimer = null
      const fresh = await fetchRecommendations()
      if (!fresh) return
      if (items.value.length === 0) return
    }
    const payload = items.value.map(i => ({ item_sku: i.item_sku, quantity: i.quantity }))
    placedOrder.value = await api.createRestockOrder(payload)
  } catch (err) {
    const detail = err.response?.data?.detail
    orderError.value = typeof detail === 'string'
      ? `${t('restocking.orderError')} (${detail})`
      : t('restocking.orderError')
    console.error('Place restock order error:', err)
  } finally {
    submitting.value = false
  }
}

onMounted(loadInitial)
onBeforeUnmount(() => clearTimeout(debounceTimer))
</script>

<style scoped>
.budget-card {
  padding: 1.25rem;
  margin-bottom: 1.5rem;
}

.budget-header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 0.75rem;
}

.budget-label {
  color: #64748b;
  font-size: 0.875rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.budget-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
}

.budget-slider {
  width: 100%;
  accent-color: #0f172a;
}

.budget-scale {
  display: flex;
  justify-content: space-between;
  margin-top: 0.25rem;
  font-size: 0.813rem;
  color: #64748b;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.place-order-btn {
  background: #0f172a;
  color: white;
  border: none;
  border-radius: 8px;
  padding: 0.5rem 1.25rem;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.2s ease;
}

.place-order-btn:hover:not(:disabled) {
  background: #1e293b;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.num {
  text-align: right;
}

.refreshing {
  opacity: 0.6;
  transition: opacity 0.2s ease;
}

.empty-state {
  padding: 2rem;
  text-align: center;
  color: #64748b;
  font-size: 0.938rem;
}

.success-message {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 1rem;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  color: #166534;
  padding: 1rem;
  border-radius: 8px;
  margin: 0 0 1.5rem;
  font-size: 0.938rem;
}

.success-link {
  color: #166534;
  font-weight: 600;
  text-decoration: underline;
  white-space: nowrap;
}
</style>
