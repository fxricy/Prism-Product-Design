<template>
  <div class="page">
    <UiPageHead
      title="额度与限额"
      sub="两级额度：先判私钥配额，再判部门总额，任一不足即拒绝并返回 429。额度按自然月重置，人员不设额度，其用量为名下私钥之和。"
    >
      <template #actions>
        <button class="btn sm" type="button" :disabled="loading" @click="loadAll">刷新</button>
      </template>
    </UiPageHead>

    <div class="grid g3">
      <UiKpi label="部门总额使用" :value="`${formatInt(tokenUsed)} / ${formatInt(tokenBudget)}`" hint="token">
        <span>覆盖 <b>{{ formatInt(departments.length) }}</b> 个部门 · 周期 <b>{{ data.period || '—' }}</b></span>
        <span v-if="otherUnitDepts.length">· 另有 <b>{{ formatInt(otherUnitDepts.length) }}</b> 个按次数计量</span>
      </UiKpi>
      <UiKpi
        label="私钥配额耗尽数"
        :value="formatInt(summary.exhausted_keys)"
        :tone="summary.exhausted_keys ? 'alert' : ''"
        hint="已用 ≥ 上限"
      >
        <span>本周期 <b>{{ data.period || '—' }}</b>，可续期或提额</span>
      </UiKpi>
      <UiKpi label="本月受管成本" :value="`¥ ${formatCost(summary.month_cost)}`" hint="CNY">
        <span>口径：本月调用明细成本合计</span>
      </UiKpi>
    </div>

    <div class="grid g21">
      <div class="card">
        <div class="card-head">
          <div>
            <div class="card-title">部门总额</div>
            <div class="card-desc">进度为部门已用额度占月度总额，按自然月重置</div>
          </div>
          <div class="extra"><span class="aux-3">重置 {{ formatDateTime(data.reset_at) }}</span></div>
        </div>
        <div class="card-body">
          <div v-if="!departments.length" class="aux-3">还没有部门，请先到「组织与人员」新增部门。</div>
          <div v-for="dept in departments" :key="dept.id" class="bar-row">
            <div class="lb" :title="dept.name">{{ dept.name }}（{{ dept.code }}）</div>
            <div class="bar"><i :style="{ width: `${Math.min(100, (dept.usage_ratio || 0) * 100)}%` }"></i></div>
            <div class="vv" style="display: flex; align-items: center; justify-content: flex-end; gap: 10px">
              <span>{{ formatInt(dept.budget_used) }} / {{ formatInt(dept.monthly_budget) }} {{ unitText(dept.budget_unit) }}</span>
              <button class="link" type="button" @click="openBudget(dept)">调整</button>
            </div>
          </div>
        </div>
        <div class="card-foot">调整部门总额只影响后续请求，已发生的调用成本不追溯。</div>
      </div>

      <div class="card">
        <div class="card-head">
          <div>
            <div class="card-title">拒绝码演示</div>
            <div class="card-desc">对任一私钥生成 429 响应体</div>
          </div>
        </div>
        <div class="card-body stack" style="gap: 16px">
          <div class="field">
            <label>选择私钥</label>
            <select v-model="simKeyId" class="select">
              <option value="">请选择私钥</option>
              <option v-for="key in keyRows" :key="key.id" :value="key.id">{{ key.key_alias }} · {{ key.member_name }}</option>
            </select>
          </div>
          <div class="row">
            <button class="btn sm primary" type="button" :disabled="simLoading || !simKeyId" @click="simulate">
              {{ simLoading ? '生成中…' : '生成响应体' }}
            </button>
          </div>
          <div class="aux-3">
            演示按当前私钥与部门数据即时生成响应体，不产生真实调用，也不改变额度。判定顺序固定：先私钥配额（quota_key），后部门总额（quota_dept）。
          </div>
        </div>
        <div class="card-foot">同一 request_id 可在「调用明细」按请求号回溯。</div>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <div class="card-title">私钥配额</div>
          <div class="card-desc">在用、停用、过期与额度耗尽的私钥；已回收的不再展示</div>
        </div>
        <div class="extra">
          <select v-model="deptFilter" class="select" style="width: 156px" @change="loadAll">
            <option value="">全部部门</option>
            <option v-for="dept in departments" :key="dept.id" :value="dept.id">{{ dept.name }}</option>
          </select>
        </div>
      </div>
      <div class="card-body tight">
        <UiTable
          :columns="keyColumns"
          :rows="keyRows"
          :loading="loading"
          empty="没有符合条件的私钥，可到「私钥管理」发放"
        >
          <template #cell-member_name="{ row }">
            <div class="cell-2">
              <span class="ell">{{ row.member_name }}</span>
              <span class="s ell">{{ row.dept_name }} · {{ row.employee_no }}</span>
            </div>
          </template>
          <template #cell-key_alias="{ row }">
            <div class="cell-2">
              <span class="mono">{{ row.key_alias }}</span>
              <span class="s ell">{{ row.purpose }}</span>
            </div>
          </template>
          <template #cell-quota_limit="{ row }">
            {{ formatInt(row.quota_limit) }} <span class="aux-3">{{ unitText(row.quota_unit) }}</span>
          </template>
          <template #cell-quota_used="{ row }">{{ formatInt(row.quota_used) }}</template>
          <template #cell-quota_remaining="{ row }">{{ formatInt(row.quota_remaining) }}</template>
          <template #cell-usage_ratio="{ row }">
            <div class="meter-line">
              <span class="meter" :class="ratioTone(quotaRatio(row))"><i :style="{ width: `${Math.min(100, quotaRatio(row) * 100)}%` }"></i></span>
              <span class="v">{{ formatPercent(quotaRatio(row), 0) }}</span>
            </div>
          </template>
          <template #cell-status="{ row }">
            <UiBadge :text="label(KEY_STATUS_LABEL, row.status)" :tone="statusTone(row.status)" dot />
          </template>
          <template #cell-action="{ row }">
            <div class="actions" style="justify-content: flex-end">
              <button class="link" type="button" @click="openRenew(row, 'extend')">续期</button>
              <button class="link" type="button" @click="openRenew(row, 'limit')">提额</button>
            </div>
          </template>
        </UiTable>
      </div>
      <div class="card-foot">
        按自然月重置：当前周期 {{ data.period || '—' }}，下次重置 {{ formatDateTime(data.reset_at) }}。
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <div class="card-title">超额记录</div>
          <div class="card-desc">最近 50 条被额度拒绝的请求，累计次数按私钥与限额类型统计</div>
        </div>
      </div>
      <div class="card-body tight">
        <UiTable :columns="denialColumns" :rows="denials" :loading="loading" empty="本周期还没有额度拒绝记录">
          <template #cell-ts="{ row }">{{ formatDateTime(row.ts) }}</template>
          <template #cell-key_alias="{ row }"><span class="mono">{{ row.key_alias }}</span></template>
          <template #cell-limit_type="{ row }">
            <UiBadge :text="label(STATUS_LABEL, row.limit_type)" :tone="row.limit_type === 'quota_key' ? 'warn' : 'bad'" />
          </template>
          <template #cell-total_count="{ row }">{{ formatInt(row.total_count) }}</template>
          <template #cell-request_id="{ row }">
            <div class="cell-2">
              <span class="mono ell">{{ row.request_id }}</span>
              <span class="s ell">{{ row.model || '—' }}</span>
            </div>
          </template>
          <template #cell-note="{ row }"><span class="ell" :title="row.note">{{ row.note }}</span></template>
        </UiTable>
      </div>
    </div>

    <UiNotice title="额度口径">
      两级额度按自然月重置，当前周期 {{ data.period || '—' }}，下次重置 {{ formatDateTime(data.reset_at) }}；私钥配额不足返回 429 quota_key，部门总额不足返回 429 quota_dept，两者都在治理前置拦截，不会转发到上游。
    </UiNotice>

    <!-- 调整部门总额 -->
    <UiModal v-model="budgetOpen" title="调整部门总额" :sub="budgetTarget ? `${budgetTarget.name}（${budgetTarget.code}）` : ''" size="md">
      <div class="stack" style="gap: 18px">
        <UiNotice tone="warn" title="调整立即作用于后续请求">
          已发生的调用成本不追溯；本月剩余额度按新总额重算，超出部分无法再调用。
        </UiNotice>
        <div class="form-grid">
          <div class="field">
            <label>计量单位 <span class="req">*</span></label>
            <select v-model="budgetForm.budget_unit" class="select">
              <option value="token">token</option>
              <option value="request">次数（request）</option>
            </select>
          </div>
          <div class="field">
            <label>月度总额 <span class="req">*</span></label>
            <input v-model.number="budgetForm.monthly_budget" class="input" type="number" min="0" />
          </div>
        </div>
        <div class="aux-3">当前已用 {{ formatInt(budgetTarget?.budget_used) }} {{ unitText(budgetTarget?.budget_unit) }}，周期 {{ budgetTarget?.period || data.period || '—' }}。</div>
      </div>
      <template #footer>
        <span class="left">调整会写入操作记录</span>
        <button class="btn" type="button" @click="budgetOpen = false">取消</button>
        <button class="btn primary" type="button" :disabled="savingBudget" @click="submitBudget">保存</button>
      </template>
    </UiModal>

    <!-- 429 响应体 -->
    <UiModal v-model="simOpen" title="429 响应体演示" :sub="simResult ? `私钥 ${simResult.key_alias}` : ''" size="lg">
      <div v-if="simResult" class="stack" style="gap: 18px">
        <div v-for="(sample, index) in simResult.samples" :key="index" class="stack" style="gap: 8px">
          <div class="row">
            <span class="aux">{{ sample.title }}</span>
            <UiBadge :text="`HTTP ${sample.http_status}`" :tone="index === 2 ? 'plain' : index === 0 ? 'warn' : 'bad'" />
            <span class="spacer"></span>
            <button class="btn xs" type="button" @click="copy(JSON.stringify(sample.body, null, 2), `${sample.title}响应体`)">复制</button>
          </div>
          <div class="code-box">{{ JSON.stringify(sample.body, null, 2) }}</div>
        </div>
        <UiNotice tone="brand" title="两种配额 code 的区别">
          quota_key 表示该私钥本月配额已用尽，需要续期或提额；quota_dept 表示所属部门总额已用尽，需要管理员调整部门总额。同一 request_id
          串起整条链路，可到「调用明细」按请求号回溯；限流超限（rate_limited）属于频率限制，需退避重试。
        </UiNotice>
      </div>
      <template #footer>
        <span class="left">演示数据不写入调用明细</span>
        <button class="btn" type="button" @click="simOpen = false">关闭</button>
      </template>
    </UiModal>

    <!-- 续期 / 提额 -->
    <UiModal
      v-model="renewOpen"
      title="续期与提额"
      :sub="renewTarget ? `${renewTarget.key_alias} · ${renewTarget.member_name}（${renewTarget.dept_name}）` : ''"
      size="md"
    >
      <div class="stack" style="gap: 4px">
        <div class="form-section">
          <h3>延长有效期</h3>
          <div class="fs-desc">从当前到期日顺延；已过期的私钥按今天起算。</div>
          <div class="row" style="gap: 10px">
            <label class="checkbox"><input v-model="renewForm.use_extend" type="checkbox" /><span>延长</span></label>
            <input v-model.number="renewForm.extend_days" class="input" type="number" min="1" style="width: 110px" :disabled="!renewForm.use_extend" />
            <span class="aux">天</span>
            <span class="aux-3">当前到期 {{ formatDate(renewTarget?.expires_at) }}</span>
          </div>
        </div>
        <div class="form-section">
          <h3>重置本月已用额度</h3>
          <div class="fs-desc">清零已用额度并切换到当前自然月；额度耗尽状态恢复为在用。</div>
          <label class="checkbox"><input v-model="renewForm.reset_quota" type="checkbox" /><span>重置已用额度</span></label>
          <div class="aux-3" style="margin-top: 6px">
            当前已用 {{ formatInt(renewTarget?.quota_used) }} / {{ formatInt(renewTarget?.quota_limit) }} {{ unitText(renewTarget?.quota_unit) }}
          </div>
        </div>
        <div class="form-section">
          <h3>调整配额上限</h3>
          <div class="fs-desc">仅调整本月上限，不追溯已发生的调用。</div>
          <div class="row" style="gap: 10px">
            <label class="checkbox"><input v-model="renewForm.use_limit" type="checkbox" /><span>调整上限为</span></label>
            <input v-model.number="renewForm.quota_limit" class="input" type="number" min="1" style="width: 180px" :disabled="!renewForm.use_limit" />
            <span class="aux">{{ unitText(renewTarget?.quota_unit) }}</span>
          </div>
        </div>
      </div>
      <template #footer>
        <span class="left">至少选择一种方式</span>
        <button class="btn" type="button" @click="renewOpen = false">取消</button>
        <button class="btn primary" type="button" :disabled="renewing" @click="submitRenew">提交</button>
      </template>
    </UiModal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import UiPageHead from '../components/UiPageHead.vue'
import UiKpi from '../components/UiKpi.vue'
import UiBadge from '../components/UiBadge.vue'
import UiNotice from '../components/UiNotice.vue'
import UiTable from '../components/UiTable.vue'
import UiModal from '../components/UiModal.vue'
import { api, query } from '../api/client'
import { STATUS_LABEL, UNIT_LABEL, formatCost, formatDate, formatDateTime, formatInt, formatPercent, label, statusTone } from '../api/format'
import { errorText, toast } from '../composables/toast'

const KEY_STATUS_LABEL: Record<string, string> = {
  active: '在用',
  disabled: '已停用',
  revoked: '已回收',
  expired: '已过期',
  exhausted: '额度耗尽'
}

const loading = ref(false)
const data = ref<any>({ period: '', reset_at: '', departments: [], keys: [], summary: {} })
const denials = ref<any[]>([])
const deptFilter = ref('')

const departments = computed<any[]>(() => data.value.departments || [])
const keyRows = computed<any[]>(() => data.value.keys || [])
const summary = computed<any>(() => data.value.summary || {})
const tokenBudget = computed(() => departments.value.filter((dept) => dept.budget_unit === 'token').reduce((sum, dept) => sum + Number(dept.monthly_budget || 0), 0))
const tokenUsed = computed(() => departments.value.filter((dept) => dept.budget_unit === 'token').reduce((sum, dept) => sum + Number(dept.budget_used || 0), 0))
const otherUnitDepts = computed(() => departments.value.filter((dept) => dept.budget_unit !== 'token'))

const keyColumns = [
  { key: 'member_name', label: '人员 / 部门', width: '17%' },
  { key: 'key_alias', label: '私钥', width: '15%' },
  { key: 'quota_limit', label: '配额', width: '12%', align: 'right' as const },
  { key: 'quota_used', label: '已用', width: '10%', align: 'right' as const },
  { key: 'quota_remaining', label: '剩余', width: '10%', align: 'right' as const },
  { key: 'usage_ratio', label: '使用率', width: '16%' },
  { key: 'status', label: '状态', width: '9%' },
  { key: 'action', label: '操作', align: 'action' as const }
]

const denialColumns = [
  { key: 'ts', label: '时间', width: '15%' },
  { key: 'key_alias', label: '私钥', width: '14%' },
  { key: 'limit_type', label: '限额类型', width: '10%' },
  { key: 'total_count', label: '累计次数', width: '9%', align: 'right' as const },
  { key: 'request_id', label: '最近请求', width: '20%' },
  { key: 'note', label: '说明', width: '32%' }
]

function unitText(unit: string | null | undefined) {
  return UNIT_LABEL[unit || 'token'] || 'token'
}

function quotaRatio(row: any) {
  const limit = Number(row?.quota_limit || 0)
  if (!limit) return 0
  return Math.min(1, Number(row?.quota_used || 0) / limit)
}

function ratioTone(ratio: number) {
  if (ratio >= 0.95) return 'bad'
  if (ratio >= 0.8) return 'warn'
  return ''
}

async function loadAll() {
  loading.value = true
  try {
    const [quotaData, denialData] = await Promise.all([
      api.get<any>(`/quotas${query({ dept_id: deptFilter.value })}`),
      api.get<any>('/quota-denials?limit=50')
    ])
    data.value = quotaData || {}
    denials.value = denialData.items || []
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    loading.value = false
  }
}

/* ---------------- 调整部门总额 ---------------- */
const budgetOpen = ref(false)
const savingBudget = ref(false)
const budgetTarget = ref<any>(null)
const budgetForm = reactive({ monthly_budget: 0, budget_unit: 'token' })

function openBudget(dept: any) {
  budgetTarget.value = dept
  budgetForm.monthly_budget = Number(dept.monthly_budget || 0)
  budgetForm.budget_unit = dept.budget_unit || 'token'
  budgetOpen.value = true
}

async function submitBudget() {
  if (!budgetTarget.value) return
  if (budgetForm.monthly_budget === null || budgetForm.monthly_budget === undefined || Number(budgetForm.monthly_budget) < 0) {
    toast.bad('月度总额必须是不小于 0 的数字')
    return
  }
  savingBudget.value = true
  try {
    await api.patch<any>(`/departments/${budgetTarget.value.id}/budget`, {
      monthly_budget: Number(budgetForm.monthly_budget),
      budget_unit: budgetForm.budget_unit
    })
    toast.ok(`${budgetTarget.value.name} 的月度总额已更新`)
    budgetOpen.value = false
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    savingBudget.value = false
  }
}

/* ---------------- 拒绝码演示 ---------------- */
const simKeyId = ref('')
const simLoading = ref(false)
const simOpen = ref(false)
const simResult = ref<any>(null)

async function simulate() {
  if (!simKeyId.value) {
    toast.bad('请先选择私钥')
    return
  }
  simLoading.value = true
  try {
    const result = await api.post<any>('/quotas/simulate-error', { key_id: simKeyId.value })
    simResult.value = result
    simOpen.value = true
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    simLoading.value = false
  }
}

async function copy(text: string, name = '内容') {
  if (!text) {
    toast.bad('没有可复制的内容')
    return
  }
  try {
    await navigator.clipboard.writeText(text)
    toast.ok(`${name}已复制`)
  } catch {
    toast.bad('复制失败，请手动选中文本复制')
  }
}

/* ---------------- 续期 / 提额 ---------------- */
const renewOpen = ref(false)
const renewing = ref(false)
const renewTarget = ref<any>(null)
const renewForm = reactive({ use_extend: true, extend_days: 90, reset_quota: false, use_limit: false, quota_limit: 0 })

function openRenew(row: any, mode: 'extend' | 'limit') {
  renewTarget.value = row
  renewForm.use_extend = mode === 'extend'
  renewForm.extend_days = 90
  renewForm.reset_quota = false
  renewForm.use_limit = mode === 'limit'
  renewForm.quota_limit = Number(row.quota_limit || 0)
  renewOpen.value = true
}

async function submitRenew() {
  if (!renewTarget.value) return
  const payload: Record<string, any> = {}
  if (renewForm.use_extend) {
    if (!renewForm.extend_days || Number(renewForm.extend_days) <= 0) {
      toast.bad('延长天数必须大于 0')
      return
    }
    payload.extend_days = Number(renewForm.extend_days)
  }
  if (renewForm.reset_quota) payload.reset_quota = true
  if (renewForm.use_limit) {
    if (!renewForm.quota_limit || Number(renewForm.quota_limit) <= 0) {
      toast.bad('配额上限必须大于 0')
      return
    }
    payload.quota_limit = Number(renewForm.quota_limit)
  }
  if (!Object.keys(payload).length) {
    toast.bad('至少选择一种方式')
    return
  }
  renewing.value = true
  try {
    await api.post<any>(`/keys/${renewTarget.value.id}/renew`, payload)
    toast.ok(`私钥 ${renewTarget.value.key_alias} 已更新`)
    renewOpen.value = false
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    renewing.value = false
  }
}

onMounted(loadAll)
</script>
