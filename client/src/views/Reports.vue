<template>
  <div class="reports">
    <div class="page-header">
      <h2>{{ t('reports.title') }}</h2>
      <p>{{ t('reports.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('reports.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <!-- Summary Stats -->
      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t('reports.summary.totalRevenue') }}</div>
          <div class="stat-value">{{ formatMoney(totalRevenue) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('reports.summary.avgMonthlyRevenue') }}</div>
          <div class="stat-value">{{ formatMoney(avgMonthlyRevenue) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('reports.summary.totalOrders') }}</div>
          <div class="stat-value">{{ totalOrders }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('reports.summary.bestQuarter') }}</div>
          <div class="stat-value">{{ bestQuarter || '-' }}</div>
        </div>
      </div>

      <!-- Quarterly Performance -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('reports.quarterly.title') }}</h3>
        </div>
        <div v-if="quarterlyData.length === 0" class="empty">{{ t('common.noData') }}</div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('reports.quarterly.quarter') }}</th>
                <th>{{ t('reports.quarterly.totalOrders') }}</th>
                <th>{{ t('reports.quarterly.totalRevenue') }}</th>
                <th>{{ t('reports.quarterly.avgOrderValue') }}</th>
                <th>{{ t('reports.quarterly.fulfillmentRate') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="q in quarterlyData" :key="q.quarter">
                <td><strong>{{ q.quarter }}</strong></td>
                <td>{{ q.total_orders }}</td>
                <td>{{ formatMoney(q.total_revenue) }}</td>
                <td>{{ formatMoney(q.avg_order_value, 2) }}</td>
                <td>
                  <span :class="['badge', getFulfillmentClass(q.fulfillment_rate)]">
                    {{ q.fulfillment_rate }}%
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Monthly Trends Chart -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('reports.trend.title') }}</h3>
        </div>
        <div v-if="monthlyRows.length === 0" class="empty">{{ t('common.noData') }}</div>
        <div v-else class="chart-container">
          <div class="bar-chart">
            <div v-for="row in monthlyRows" :key="row.month" class="bar-wrapper">
              <div class="bar-container">
                <div
                  class="bar"
                  :style="{ height: row.barHeight + 'px' }"
                  :title="formatMoney(row.revenue)"
                ></div>
              </div>
              <div class="bar-label">{{ row.label }}</div>
            </div>
          </div>
        </div>
      </div>

      <!-- Month-over-Month Comparison -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('reports.mom.title') }}</h3>
        </div>
        <div v-if="monthlyRows.length === 0" class="empty">{{ t('common.noData') }}</div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('reports.mom.month') }}</th>
                <th>{{ t('reports.mom.orders') }}</th>
                <th>{{ t('reports.mom.revenue') }}</th>
                <th>{{ t('reports.mom.change') }}</th>
                <th>{{ t('reports.mom.growthRate') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in monthlyRows" :key="row.month">
                <td><strong>{{ row.label }}</strong></td>
                <td>{{ row.order_count }}</td>
                <td>{{ formatMoney(row.revenue) }}</td>
                <td>
                  <span v-if="row.change !== null" :class="row.changeClass">{{ row.changeText }}</span>
                  <span v-else>-</span>
                </td>
                <td>
                  <span v-if="row.change !== null" :class="row.changeClass">{{ row.growthText }}</span>
                  <span v-else>-</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import { api } from '../api'
import { useFilters } from '../composables/useFilters'
import { useI18n } from '../composables/useI18n'
import { formatCurrencyWithDecimals } from '../utils/currency'

const MAX_BAR_HEIGHT = 200

const { t, currentCurrency, currentLocale } = useI18n()
const { selectedPeriod, selectedLocation, selectedCategory, selectedStatus, getCurrentFilters } = useFilters()

const loading = ref(true)
const error = ref(null)
const quarterlyData = ref([])
const monthlyData = ref([])

// Guards against out-of-order responses when filters change quickly
let requestId = 0

const loadData = async () => {
  const currentRequest = ++requestId
  try {
    loading.value = true
    error.value = null
    const filters = getCurrentFilters()
    const [quarterly, monthly] = await Promise.all([
      api.getQuarterlyReports(filters),
      api.getMonthlyTrends(filters)
    ])
    if (currentRequest !== requestId) return
    quarterlyData.value = quarterly
    monthlyData.value = monthly
  } catch (err) {
    if (currentRequest !== requestId) return
    error.value = t('reports.loadError') + ': ' + err.message
    console.error('Failed to load reports:', err)
  } finally {
    if (currentRequest === requestId) loading.value = false
  }
}

// Backend values are USD; convert for JPY display
const formatMoney = (amount, decimals = 0) =>
  formatCurrencyWithDecimals(Number(amount) || 0, currentCurrency.value, decimals)

// Convert YYYY-MM to a localized "short month + year" label
const formatMonth = (monthStr) => {
  const [year, month] = String(monthStr).split('-').map(Number)
  const date = new Date(year, month - 1, 1)
  if (isNaN(date.getTime())) return monthStr
  const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'
  return date.toLocaleDateString(locale, { year: 'numeric', month: 'short' })
}

const getFulfillmentClass = (rate) => {
  if (rate >= 90) return 'success'
  if (rate >= 75) return 'warning'
  return 'danger'
}

const totalRevenue = computed(() =>
  monthlyData.value.reduce((sum, m) => sum + m.revenue, 0)
)

const avgMonthlyRevenue = computed(() =>
  monthlyData.value.length > 0 ? totalRevenue.value / monthlyData.value.length : 0
)

const totalOrders = computed(() =>
  monthlyData.value.reduce((sum, m) => sum + m.order_count, 0)
)

const bestQuarter = computed(() => {
  const best = quarterlyData.value.reduce(
    (top, q) => (q.total_revenue > (top?.total_revenue ?? 0) ? q : top),
    null
  )
  return best ? best.quarter : ''
})

const maxRevenue = computed(() =>
  monthlyData.value.reduce((max, m) => Math.max(max, m.revenue), 0)
)

// Per-month rows with bar height and month-over-month change precomputed.
// change is null for the first month (no previous month to compare with).
const monthlyRows = computed(() =>
  monthlyData.value.map((m, i) => {
    const prev = i > 0 ? monthlyData.value[i - 1] : null
    const change = prev ? m.revenue - prev.revenue : null
    let changeText = ''
    let growthText = ''
    if (change !== null) {
      const sign = change > 0 ? '+' : change < 0 ? '-' : ''
      changeText = sign + formatMoney(Math.abs(change), 2)
      if (prev.revenue === 0) {
        growthText = t('reports.notAvailable')
      } else {
        const rate = (change / prev.revenue) * 100
        growthText = (rate > 0 ? '+' : '') + rate.toFixed(1) + '%'
      }
    }
    return {
      ...m,
      label: formatMonth(m.month),
      barHeight: maxRevenue.value === 0 ? 0 : (m.revenue / maxRevenue.value) * MAX_BAR_HEIGHT,
      change,
      changeText,
      growthText,
      changeClass: change > 0 ? 'positive-change' : change < 0 ? 'negative-change' : ''
    }
  })
)

// Reload on any global filter change
watch([selectedPeriod, selectedLocation, selectedCategory, selectedStatus], () => {
  loadData()
})

onMounted(loadData)
</script>

<style scoped>
.empty {
  padding: 2rem;
  text-align: center;
  color: #64748b;
}

.chart-container {
  padding: 2rem 1rem;
  min-height: 300px;
}

.bar-chart {
  display: flex;
  align-items: flex-end;
  justify-content: space-around;
  height: 250px;
  gap: 0.5rem;
}

.bar-wrapper {
  display: flex;
  flex-direction: column;
  align-items: center;
  flex: 1;
  max-width: 80px;
}

.bar-container {
  height: 200px;
  display: flex;
  align-items: flex-end;
  width: 100%;
}

.bar {
  width: 100%;
  background: linear-gradient(to top, #3b82f6, #60a5fa);
  border-radius: 4px 4px 0 0;
  transition: all 0.3s;
  cursor: pointer;
}

.bar:hover {
  background: linear-gradient(to top, #2563eb, #3b82f6);
}

.bar-label {
  font-size: 0.75rem;
  color: #64748b;
  text-align: center;
  transform: rotate(-45deg);
  white-space: nowrap;
  margin-top: 1.5rem;
}

.positive-change {
  color: #16a34a;
  font-weight: 600;
}

.negative-change {
  color: #dc2626;
  font-weight: 600;
}
</style>
