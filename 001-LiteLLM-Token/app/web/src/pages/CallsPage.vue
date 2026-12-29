<template>
  <div class="page">
    <UiPageHead
      title="调用明细"
      sub="逐笔可复算：token 取上游 usage，缺失时标估算；金额按价目表版本计算。事件与明细通过请求 ID 双向回链。"
    >
      <template #actions>
        <button class="btn sm" type="button" @click="downloadCsv('calls')">导出 CSV</button>
        <button class="btn sm" type="button" :disabled="loading" @click="loadCalls">刷新</button>
      </template>
    </UiPageHead>

    <UiNotice v-if="reqFilter" tone="brand" title="来自事件回链">
      正在查看请求 <span class="mono">{{ reqFilter }}</span> 的调用明细。金额可在明细抽屉中按价目表逐项复算。
      <template #actions>
        <button class="btn sm" type="button" @click="clearFilters">清除筛选</button>
      </template>
    </UiNotice>
    <UiNotice v-else-if="sessionFilter" tone="brand" title="已按会话筛选">
      会话 <span class="mono">{{ sessionFilter }}</span> 的全部调用，按时间倒序。
      <template #actions>
        <button class="btn sm" type="button" @click="clearFilters">清除筛选</button>
      </template>
    </UiNotice>

    <div class="card">
      <div class="card-head" style="flex-wrap: wrap; gap: 12px">
        <div class="card-title">明细</div>
        <span class="card-desc">{{ formatInt(total) }} 条</span>
        <div class="extra" style="flex: 1; justify-content: flex-end; flex-wrap: wrap; gap: 8px">
          <input
            v-model="filters.request_id"
            class="input"
            style="width: 190px"
            placeholder="请求 ID"
            @keyup.enter="applyFilters"
          />
          <select v-model="filters.status" class="select" style="width: 148px" title="按状态筛选" @change="applyFilters">
            <option v-for="item in statusOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
          </select>
          <select v-model="filters.model" class="select" style="width: 150px" title="按模型筛选" @change="applyFilters">
            <option value="">全部模型</option>
            <option v-for="item in meta.models" :key="item.public_name" :value="item.public_name">{{ item.public_name }}</option>
          </select>
          <select v-model="filters.dept_id" class="select" style="width: 140px" title="按部门筛选" @change="applyFilters">
            <option value="">全部部门</option>
            <option v-for="item in meta.departments" :key="item.id" :value="item.id">{{ item.name }}</option>
          </select>
          <input v-model="filters.start" class="input" style="width: 178px" type="datetime-local" title="开始时间" @change="applyFilters" />
          <span class="aux-3">至</span>
          <input v-model="filters.end" class="input" style="width: 178px" type="datetime-local" title="结束时间" @change="applyFilters" />
          <button class="btn sm" type="button" @click="applyFilters">查询</button>
        </div>
      </div>
      <div class="card-body tight">
        <UiTable :columns="columns" :rows="items" :loading="loading" empty="没有符合条件的调用">
          <template #cell-ts="{ row }">
            <div class="cell-2">
              <span class="num">{{ formatDateTime(row.ts).slice(0, 10) }}</span>
              <span class="s num">{{ formatDateTime(row.ts).slice(11) }}</span>
            </div>
          </template>
          <template #cell-request_id="{ row }">
            <button class="link mono ell" type="button" :title="row.request_id" @click="openCall(row)">{{ row.request_id }}</button>
          </template>
          <template #cell-member="{ row }">
            <div class="cell-2">
              <span class="ell">{{ row.member_name || '—' }}</span>
              <span class="s ell">{{ row.dept_name || '—' }}</span>
            </div>
          </template>
          <template #cell-key_alias="{ row }">
            <span class="mono ell" :title="row.key_alias || ''">{{ row.key_alias || '—' }}</span>
          </template>
          <template #cell-model="{ row }">
            <span class="ell" :title="row.model || ''">{{ row.model || '—' }}</span>
          </template>
          <template #cell-total_tokens="{ row }">
            <div class="cell-2">
              <span class="num">
                {{ formatInt(row.total_tokens) }}
                <UiBadge v-if="row.estimated" text="估算" tone="warn" />
              </span>
              <span class="s num">↑{{ formatInt(row.prompt_tokens) }} ↓{{ formatInt(row.completion_tokens) }}</span>
            </div>
          </template>
          <template #cell-cost="{ row }">
            <span class="num">{{ formatCost(row.cost) }}</span>
          </template>
          <template #cell-latency_ms="{ row }">
            <span class="aux num">{{ formatInt(row.latency_ms) }} ms</span>
          </template>
          <template #cell-status="{ row }">
            <UiBadge :text="label(STATUS_LABEL, row.status)" :tone="callTone(row.status)" dot />
          </template>
          <template #cell-dlp="{ row }">
            <span class="mono aux ell" :title="dlpText(row)">{{ dlpText(row) }}</span>
          </template>
        </UiTable>
      </div>
      <UiPager :page="page" :page-size="pageSize" :total="total" @change="onPage" />
      <div class="card-foot">
        <span>点击请求 ID 查看逐笔复算、用量与 DLP 结果</span>
        <span>金额精度 4 位小数 · 失败请求不计成本</span>
      </div>
    </div>

    <UiDrawer v-model="drawerOpen" wide title="调用详情" :sub="drawerSub">
      <div v-if="detailLoading" class="loading">加载中…</div>
      <template v-else-if="call">
        <UiNotice v-if="call.estimated" tone="warn" title="用量为估算值">
          上游未返回 usage，已按请求与响应长度估算 token，成本随估算计入，列表中同样标记「估算」。
        </UiNotice>

        <div class="drawer-section">
          <h3>概要</h3>
          <div class="meta-grid">
            <div class="meta">
              <span class="m-k">请求 ID</span>
              <span class="m-v mono">{{ call.request_id }}</span>
            </div>
            <div class="meta">
              <span class="m-k">时间</span>
              <span class="m-v num">{{ formatDateTime(call.ts) }}</span>
            </div>
            <div class="meta">
              <span class="m-k">状态</span>
              <span class="m-v">
                <UiBadge :text="label(STATUS_LABEL, call.status)" :tone="callTone(call.status)" dot />
              </span>
            </div>
            <div class="meta">
              <span class="m-k">HTTP 状态</span>
              <span class="m-v num">{{ call.http_status ?? '—' }}</span>
            </div>
            <div class="meta">
              <span class="m-k">模型</span>
              <span class="m-v">{{ call.model || '—' }}</span>
            </div>
            <div class="meta">
              <span class="m-k">上游模型</span>
              <span class="m-v">{{ call.upstream_model || '—' }}</span>
            </div>
            <div class="meta">
              <span class="m-k">私钥</span>
              <span class="m-v mono" :title="call.key_id || ''">{{ call.key_alias || '—' }}</span>
            </div>
            <div class="meta">
              <span class="m-k">人员 / 部门</span>
              <span class="m-v">{{ call.member_name || '—' }} · {{ call.dept_name || '—' }}</span>
            </div>
            <div class="meta">
              <span class="m-k">会话 ID</span>
              <span class="m-v mono">{{ call.session_id || '—' }}</span>
            </div>
            <div class="meta">
              <span class="m-k">来源 IP</span>
              <span class="m-v mono">{{ call.ip || '—' }}</span>
            </div>
            <div class="meta">
              <span class="m-k">流式</span>
              <span class="m-v">{{ call.stream ? '流式' : '非流式' }}</span>
            </div>
            <div class="meta">
              <span class="m-k">价目表版本</span>
              <span class="m-v">v{{ call.price_version_no ?? '—' }}</span>
            </div>
          </div>
        </div>

        <div class="drawer-section">
          <h3>耗时明细</h3>
          <table class="kv-table">
            <tbody>
              <tr>
                <td>端到端</td>
                <td class="num">{{ formatInt(call.latency_ms) }} ms</td>
              </tr>
              <tr>
                <td>上游</td>
                <td class="num">{{ formatInt(call.upstream_latency_ms) }} ms</td>
              </tr>
              <tr v-for="item in latencyRows" :key="item.k">
                <td>{{ item.k }}</td>
                <td class="num">{{ item.v }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="drawer-section">
          <h3>用量</h3>
          <table class="kv-table">
            <tbody>
              <tr>
                <td>输入 token</td>
                <td class="num">{{ formatInt(call.prompt_tokens) }}</td>
              </tr>
              <tr>
                <td>输出 token</td>
                <td class="num">{{ formatInt(call.completion_tokens) }}</td>
              </tr>
              <tr>
                <td>缓存 token</td>
                <td class="num">{{ formatInt(call.cached_tokens) }}</td>
              </tr>
              <tr>
                <td>合计 token</td>
                <td class="num">
                  {{ formatInt(call.total_tokens) }}
                  <UiBadge v-if="call.estimated" text="估算" tone="warn" />
                </td>
              </tr>
              <tr>
                <td>计量方式</td>
                <td>{{ call.estimated ? '估算（上游未返回 usage）' : 'usage 实计' }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="drawer-section">
          <h3>金额复算</h3>
          <div class="code-box">{{ recomputeText }}</div>
          <div class="aux-3" style="margin-top: 8px">
            公式：<span class="mono">{{ call.recompute?.formula || 'cost = token × 单价 ÷ 1,000,000' }}</span>；单价单位元 / 百万
            token，价目表版本 v{{ call.recompute?.price_version_no ?? call.price_version_no ?? '—' }}。
          </div>
        </div>

        <div class="drawer-section">
          <h3>DLP 结果</h3>
          <table class="kv-table">
            <tbody>
              <tr>
                <td>检测结果</td>
                <td class="mono">{{ dlpText(call) }}</td>
              </tr>
              <tr>
                <td>处置动作</td>
                <td>{{ dlpActionText(call.dlp_action) }}</td>
              </tr>
              <tr>
                <td>命中规则</td>
                <td>
                  <div v-if="call.dlp_rules && call.dlp_rules.length" class="tag-list">
                    <UiBadge v-for="rule in call.dlp_rules" :key="rule" :text="rule" tone="warn" />
                  </div>
                  <span v-else class="aux-3">本次调用未命中内容规则</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="drawer-section">
          <h3>关联事件</h3>
          <div v-if="call.event_no" class="row" style="justify-content: space-between">
            <div class="grow">
              <div class="mono">{{ call.event_no }}</div>
              <div class="aux-3">本次调用命中防护策略并生成事件，可回到告警中心处置。</div>
            </div>
            <router-link class="btn sm" :to="`/events?req=${encodeURIComponent(call.request_id)}`">查看事件</router-link>
          </div>
          <div v-else class="aux-3">本次调用未产生事件。</div>
        </div>
      </template>

      <template #footer>
        <span class="left aux-3">请求与事件通过请求 ID 双向回链</span>
        <button class="btn sm" type="button" @click="drawerOpen = false">关闭</button>
      </template>
    </UiDrawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import UiPageHead from '../components/UiPageHead.vue'
import UiBadge from '../components/UiBadge.vue'
import UiNotice from '../components/UiNotice.vue'
import UiTable from '../components/UiTable.vue'
import UiPager from '../components/UiPager.vue'
import UiDrawer from '../components/UiDrawer.vue'
import { api, query } from '../api/client'
import { STATUS_LABEL, downloadCsv, formatCost, formatDateTime, formatInt, label } from '../api/format'
import { errorText, toast } from '../composables/toast'

const route = useRoute()
const router = useRouter()

const pageSize = 20
const loading = ref(false)
const items = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const reqFilter = ref('')
const sessionFilter = ref('')
const meta = ref<any>({ models: [], departments: [] })

const filters = reactive({ status: '', model: '', dept_id: '', request_id: '', start: '', end: '' })

const statusOptions = [
  { value: '', label: '全部状态' },
  { value: 'ok', label: '正常' },
  { value: 'quota_key', label: '私钥额度' },
  { value: 'quota_dept', label: '部门额度' },
  { value: 'dlp_blocked', label: '内容阻断' },
  { value: 'behavior_blocked', label: '行为阻断' },
  { value: 'blocklisted', label: '黑名单' },
  { value: 'session_banned', label: '会话封禁' },
  { value: 'rate_limited', label: '限流' },
  { value: 'upstream_error', label: '上游异常' }
]

const columns = [
  { key: 'ts', label: '时间', width: '92px' },
  { key: 'request_id', label: '请求 ID', width: '142px' },
  { key: 'member', label: '人员 / 部门', width: '108px' },
  { key: 'key_alias', label: '私钥', width: '130px' },
  { key: 'model', label: '模型', width: '96px' },
  { key: 'total_tokens', label: 'token', width: '94px', align: 'right' as const },
  { key: 'cost', label: '成本', width: '76px', align: 'right' as const },
  { key: 'latency_ms', label: '耗时', width: '70px', align: 'right' as const },
  { key: 'status', label: '状态', width: '110px' },
  { key: 'dlp', label: 'DLP 结果', width: '168px' }
]

const LATENCY_LABEL: Record<string, string> = {
  auth: '鉴权',
  lists: '名单校验',
  session: '会话校验',
  dlp_in: '内容检测（入向）',
  behavior_load: '行为配置加载',
  behavior: '行为判定',
  quota: '额度校验',
  ratelimit: '限流校验',
  dlp_out: '内容检测（出向）'
}

function callTone(status: string | null | undefined) {
  if (status === 'ok') return 'ok'
  if (!status) return 'plain'
  if (['quota_key', 'quota_dept', 'rate_limited', 'model_not_allowed'].includes(status)) return 'warn'
  return 'bad'
}

function dlpText(row: any) {
  const action = row.dlp_action || 'pass'
  if (action === 'skipped') return 'skipped'
  if (row.dlp_direction === 'out') return `in=pass;out=${action}`
  const inbound = action
  const outbound = row.stream ? 'skipped_stream' : 'pass'
  return `in=${inbound};out=${outbound}`
}

function dlpActionText(action: string | null | undefined) {
  if (action === 'block') return '阻断'
  if (action === 'alert') return '告警'
  if (action === 'pass') return '放行'
  if (action === 'skipped') return '跳过检测'
  if (action === 'error') return '检测异常'
  return action || '—'
}

async function loadCalls() {
  loading.value = true
  try {
    const data = await api.get<any>(
      `/calls${query({
        page: page.value,
        page_size: pageSize,
        status: filters.status,
        model: filters.model,
        dept_id: filters.dept_id,
        request_id: filters.request_id.trim(),
        session_id: sessionFilter.value,
        start: filters.start,
        end: filters.end
      })}`
    )
    items.value = data.items || []
    total.value = data.total || 0
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    loading.value = false
  }
}

async function loadMeta() {
  try {
    const data = await api.get<any>('/meta/permissions')
    meta.value = { models: data.models || [], departments: data.departments || [] }
  } catch (error) {
    toast.bad(errorText(error))
  }
}

function applyFilters() {
  page.value = 1
  loadCalls()
}

function onPage(next: number) {
  page.value = next
  loadCalls()
}

function clearFilters() {
  reqFilter.value = ''
  sessionFilter.value = ''
  filters.request_id = ''
  page.value = 1
  if (Object.keys(route.query).length) router.replace({ path: '/calls', query: {} })
  loadCalls()
}

// ---------------------------------------------------------------- 明细抽屉
const drawerOpen = ref(false)
const detailLoading = ref(false)
const call = ref<any>(null)

const drawerSub = computed(() => (call.value ? `${call.value.request_id} · ${formatDateTime(call.value.ts)}` : ''))

const latencyRows = computed(() => {
  const breakdown = call.value?.latency_breakdown || {}
  return Object.keys(breakdown).map((key) => ({ k: LATENCY_LABEL[key] || key, v: `${formatInt(breakdown[key])} ms` }))
})

const recomputeText = computed(() => {
  const row = call.value
  if (!row) return ''
  const prices = row.recompute?.unit_prices || row.unit_prices || {}
  const inputPrice = Number(prices.input_per_1m || 0)
  const outputPrice = Number(prices.output_per_1m || 0)
  const cachePrice = Number(prices.cache_per_1m || 0)
  const inCost = ((row.prompt_tokens || 0) / 1e6) * inputPrice
  const outCost = ((row.completion_tokens || 0) / 1e6) * outputPrice
  const cacheCost = ((row.cached_tokens || 0) / 1e6) * cachePrice
  const sum = inCost + outCost + cacheCost
  const ledger = Number(row.cost || 0)
  const same = sum.toFixed(4) === ledger.toFixed(4)
  return [
    `输入 ${formatInt(row.prompt_tokens)} token × ¥${inputPrice.toFixed(2)} / 百万 = ${inCost.toFixed(4)}`,
    `输出 ${formatInt(row.completion_tokens)} token × ¥${outputPrice.toFixed(2)} / 百万 = ${outCost.toFixed(4)}`,
    `缓存 ${formatInt(row.cached_tokens)} token × ¥${cachePrice.toFixed(2)} / 百万 = ${cacheCost.toFixed(4)}`,
    '',
    `复算金额 = ${sum.toFixed(4)}`,
    `台账金额 = ${ledger.toFixed(4)}`,
    `核对结果 = ${same ? '一致' : '不一致，请核对单价版本与用量口径'}`
  ].join('\n')
})

async function openCall(row: any) {
  drawerOpen.value = true
  call.value = null
  detailLoading.value = true
  try {
    call.value = await api.get<any>(`/calls/${encodeURIComponent(row.request_id)}`)
  } catch (error) {
    toast.bad(errorText(error))
    drawerOpen.value = false
  } finally {
    detailLoading.value = false
  }
}

onMounted(() => {
  const reqParam = String(route.query.req || '')
  if (reqParam) {
    reqFilter.value = reqParam
    filters.request_id = reqParam
  }
  const sessionParam = String(route.query.session_id || '')
  if (sessionParam) sessionFilter.value = sessionParam
  loadMeta()
  loadCalls()
})
</script>
