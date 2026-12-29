<template>
  <div class="page">
    <UiPageHead title="运营总览" :sub="`统计口径：${definition}`">
      <template #actions>
        <button class="btn sm" type="button" :disabled="loading" @click="loadAll">刷新</button>
        <router-link class="btn primary sm" to="/keys">发放私钥</router-link>
      </template>
    </UiPageHead>

    <UiNotice v-if="draft" tone="warn" title="有未启用的规则草稿">
      草稿 v{{ draft.version_no }}（{{ formatDateTime(draft.created_at) }} 导入）尚未生效，当前仍按已启用版本执行。
      <template #actions>
        <router-link class="btn sm" to="/rules">去处理</router-link>
      </template>
    </UiNotice>

    <div class="grid g4">
      <UiKpi label="今日受管调用量" :value="formatInt(summary.today?.managed_calls)" hint="进入治理管线">
        <span>本月 <b>{{ formatInt(summary.month?.managed_calls) }}</b> 次</span>
      </UiKpi>
      <UiKpi label="今日受管成本" :value="`¥ ${formatCost(summary.today?.managed_cost)}`" hint="CNY">
        <span>本月 <b>¥ {{ formatCost(summary.month?.managed_cost) }}</b></span>
      </UiKpi>
      <UiKpi label="今日命中事件" :value="formatInt(summary.today?.hits)" :tone="summary.today?.hits ? 'alert' : ''">
        <span>阻断 <b>{{ formatInt(summary.today?.blocked) }}</b> 次</span>
      </UiKpi>
      <UiKpi label="待处置事件" :value="formatInt(summary.today?.pending_events)" :tone="summary.today?.pending_events ? 'alert' : 'accent'">
        <router-link class="link" to="/events?status=pending">进入告警中心 →</router-link>
      </UiKpi>
    </div>

    <div class="grid g21">
      <div class="card">
        <div class="card-head">
          <div>
            <div class="card-title">近 7 日调用与命中</div>
            <div class="card-desc">受管调用量为左轴；命中事件数为右轴</div>
          </div>
          <div class="extra">
            <div class="legend">
              <span><i style="background: #1F4D3F"></i>调用量</span>
              <span><i style="background: #B08968"></i>命中事件</span>
            </div>
          </div>
        </div>
        <div class="card-body">
          <div ref="chartEl" style="width: 100%; height: 268px"></div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div class="card-title">防护状态</div>
          <div class="extra"><router-link class="link muted" to="/rules">规则</router-link></div>
        </div>
        <div class="card-body stack" style="gap: 18px">
          <div class="row">
            <div class="grow">
              <div class="aux-3">内容规则</div>
              <div style="font-size: 14px; margin-top: 2px">
                <template v-if="protection.rule_version?.version_no">
                  v{{ protection.rule_version.version_no }} <UiBadge text="已启用" tone="ok" dot />
                </template>
                <UiBadge v-else text="未启用" tone="warn" dot />
              </div>
            </div>
            <div class="aux-3">{{ protection.rule_version?.pass_count || 0 }} 条规则</div>
          </div>
          <div class="row">
            <div class="grow">
              <div class="aux-3">行为场景</div>
              <div style="font-size: 14px; margin-top: 2px">{{ protection.enabled_scenarios || 0 }} 个已启用</div>
            </div>
            <router-link class="link muted" to="/behaviors">查看</router-link>
          </div>
          <div class="row">
            <div class="grow">
              <div class="aux-3">黑白名单</div>
              <div style="font-size: 14px; margin-top: 2px">
                黑 {{ protection.list_counts?.block || 0 }} · 白 {{ protection.list_counts?.allow || 0 }}
              </div>
            </div>
            <router-link class="link muted" to="/lists">管理</router-link>
          </div>
          <div class="row">
            <div class="grow">
              <div class="aux-3">封禁中会话</div>
              <div style="font-size: 14px; margin-top: 2px">{{ protection.active_bans || 0 }} 个</div>
            </div>
            <router-link class="link muted" to="/events?tab=bans">封禁列表</router-link>
          </div>
        </div>
        <div class="card-foot">生效时间：{{ formatDateTime(protection.rule_version?.activated_at) }}</div>
      </div>
    </div>

    <div class="grid g2">
      <div class="card">
        <div class="card-head">
          <div class="card-title">待处置事件</div>
          <div class="extra"><router-link class="link muted" to="/events?status=pending">全部 →</router-link></div>
        </div>
        <div class="card-body tight">
          <UiTable :columns="eventColumns" :rows="pendingEvents" :loading="loading" empty="没有待处置事件">
            <template #cell-event_no="{ row }">
              <div class="cell-2">
                <span>{{ row.event_no }}</span>
                <span class="s">{{ formatDateTime(row.ts) }}</span>
              </div>
            </template>
            <template #cell-action="{ row }">
              <UiBadge :text="label(ACTION_LABEL, row.action)" :tone="actionTone(row.action)" dot />
            </template>
            <template #cell-subject_label="{ row }">
              <div class="cell-2">
                <span class="ell">{{ row.subject_label }}</span>
                <span class="s">{{ row.rule_code || row.scenario_code || label(SOURCE_LABEL, row.source) }}</span>
              </div>
            </template>
            <template #cell-severity="{ row }">
              <UiBadge :text="label(SEVERITY_LABEL, row.severity)" :tone="severityTone(row.severity)" />
            </template>
          </UiTable>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div class="card-title">到期与额度预警</div>
          <div class="extra"><router-link class="link muted" to="/quotas">额度</router-link></div>
        </div>
        <div class="card-body stack" style="gap: 14px">
          <div v-if="!alerts.expiring?.length && !alerts.near_quota?.length" class="aux-3">暂无预警项</div>
          <div v-for="item in alerts.expiring" :key="`k-${item.key_alias}`" class="row">
            <div class="grow">
              <div style="font-size: 13.5px">{{ item.key_alias }}</div>
              <div class="aux-3">将于 {{ formatDate(item.expires_at) }} 到期</div>
            </div>
            <UiBadge :text="`${item.days_left} 天后到期`" tone="warn" />
          </div>
          <div v-for="item in alerts.near_quota" :key="`q-${item.key_alias}`" class="row">
            <div class="grow">
              <div style="font-size: 13.5px">{{ item.key_alias }}</div>
              <div class="meter-line" style="margin-top: 6px">
                <span class="meter" :class="{ warn: item.usage_ratio < 0.95, bad: item.usage_ratio >= 0.95 }">
                  <i :style="{ width: `${Math.min(100, item.usage_ratio * 100)}%` }"></i>
                </span>
                <span class="v">{{ formatPercent(item.usage_ratio, 0) }}</span>
              </div>
            </div>
            <UiBadge :text="item.quota_unit === 'token' ? 'token' : '次数'" tone="plain" />
          </div>
        </div>
        <div class="card-foot">额度按自然月重置，重置时间 {{ formatDate(resetHint) }}</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref } from 'vue'
import * as echarts from 'echarts'
import UiPageHead from '../components/UiPageHead.vue'
import UiKpi from '../components/UiKpi.vue'
import UiBadge from '../components/UiBadge.vue'
import UiNotice from '../components/UiNotice.vue'
import UiTable from '../components/UiTable.vue'
import { api } from '../api/client'
import { ACTION_LABEL, SEVERITY_LABEL, SOURCE_LABEL, actionTone, severityTone, formatCost, formatDate, formatDateTime, formatInt, formatPercent, label } from '../api/format'
import { errorText, toast } from '../composables/toast'

const loading = ref(false)
const summary = ref<any>({ today: {}, month: {} })
const protection = ref<any>({})
const alerts = ref<any>({ expiring: [], near_quota: [] })
const pendingEvents = ref<any[]>([])
const definition = ref('受管调用量=通过私钥鉴权并进入治理管线的请求数')
const resetHint = ref('')
const chartEl = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null

const eventColumns = [
  { key: 'event_no', label: '事件', width: '30%' },
  { key: 'action', label: '动作', width: '80px' },
  { key: 'subject_label', label: '对象', width: '34%' },
  { key: 'severity', label: '级别', width: '64px', align: 'right' as const }
]

const draft = ref<any>(null)

async function loadAll() {
  loading.value = true
  try {
    const [summaryData, trendData, protectionData, alertData, eventsData] = await Promise.all([
      api.get<any>('/overview/summary'),
      api.get<any>('/overview/trend?days=7'),
      api.get<any>('/overview/protection'),
      api.get<any>('/overview/alerts'),
      api.get<any>('/events?status=pending&page_size=5')
    ])
    summary.value = summaryData
    protection.value = protectionData
    alerts.value = alertData
    pendingEvents.value = eventsData.items
    draft.value = protectionData.draft
    if (summaryData.definition) definition.value = summaryData.definition
    resetHint.value = new Date(new Date().getFullYear(), new Date().getMonth() + 1, 1).toISOString()
    await nextTick()
    renderChart(trendData.points || [])
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    loading.value = false
  }
}

function renderChart(points: any[]) {
  if (!chartEl.value) return
  if (!chart) chart = echarts.init(chartEl.value)
  chart.setOption({
    grid: { left: 8, right: 8, top: 16, bottom: 8, containLabel: true },
    tooltip: { trigger: 'axis', axisPointer: { type: 'line' }, backgroundColor: '#23262A', borderWidth: 0, textStyle: { color: '#F4F2ED', fontSize: 12 } },
    xAxis: {
      type: 'category',
      data: points.map((item) => item.label),
      axisLine: { lineStyle: { color: '#E8E5DF' } },
      axisTick: { show: false },
      axisLabel: { color: '#8B918C', fontSize: 11.5 }
    },
    yAxis: [
      { type: 'value', splitLine: { lineStyle: { color: '#F1EEE8' } }, axisLabel: { color: '#8B918C', fontSize: 11.5 } },
      { type: 'value', splitLine: { show: false }, axisLabel: { color: '#8B918C', fontSize: 11.5 } }
    ],
    series: [
      {
        name: '调用量',
        type: 'line',
        smooth: true,
        symbol: 'circle',
        symbolSize: 5,
        data: points.map((item) => item.calls),
        lineStyle: { color: '#1F4D3F', width: 1.6 },
        itemStyle: { color: '#1F4D3F' },
        areaStyle: { color: 'rgba(31,77,63,.05)' }
      },
      {
        name: '命中事件',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        symbol: 'circle',
        symbolSize: 4,
        data: points.map((item) => item.hits),
        lineStyle: { color: '#B08968', width: 1.4 },
        itemStyle: { color: '#B08968' }
      }
    ]
  })
}

function resize() {
  chart?.resize()
}

onMounted(() => {
  loadAll()
  window.addEventListener('resize', resize)
})
onUnmounted(() => {
  window.removeEventListener('resize', resize)
  chart?.dispose()
  chart = null
})
</script>
