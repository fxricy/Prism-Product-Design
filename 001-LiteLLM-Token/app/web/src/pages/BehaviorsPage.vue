<template>
  <div class="page">
    <UiPageHead title="行为规则" sub="按「维度 + 指标 + 阈值 + 窗口 + 连续窗口」统计；连续满足才触发，多场景同时命中取最严动作。场景只在启用的版本中判定，导入生成草稿且场景默认停用。">
      <template #actions>
        <button class="btn sm" type="button" :disabled="loading" @click="loadAll">刷新</button>
        <button class="btn sm" type="button" @click="openImport">导入行为规则</button>
        <button class="btn primary sm" type="button" :disabled="!version" :title="version ? '' : '请先导入并启用一个行为规则版本'" @click="openCreate">
          新建场景
        </button>
      </template>
    </UiPageHead>

    <UiNotice v-if="pendingVersion" tone="warn" :title="version ? `行为规则草稿 v${pendingVersion.version_no} 未启用` : '行为规则版本尚未启用'">
      草稿 v{{ pendingVersion.version_no }}（{{ formatDateTime(pendingVersion.created_at) }} 导入，来源 {{ pendingVersion.source_filename }}，通过 {{ pendingVersion.pass_count }} / 失败 {{ pendingVersion.fail_count }}）尚未生效{{
        version ? `，当前仍按 v${version.version_no} 执行` : ''
      }}；启用后场景仍默认停用，需逐条开启。
      <template #actions>
        <button class="btn sm" type="button" :disabled="activating" @click="askActivateVersion">启用该版本</button>
      </template>
    </UiNotice>
    <UiNotice v-else-if="!loading && !version" tone="warn" title="还没有生效的行为规则版本">
      行为场景必须归属一个已启用的版本；请先「导入行为规则」生成草稿，再启用该版本。
      <template #actions>
        <button class="btn sm" type="button" @click="openImport">导入行为规则</button>
      </template>
    </UiNotice>

    <div class="grid g3">
      <UiKpi label="启用场景" :value="formatInt(kpi.enabled)" hint="按当前生效版本统计">
        <span>停用场景不参与判定</span>
      </UiKpi>
      <UiKpi label="近 7 日行为命中" :value="formatInt(kpi.hits_7d)" :tone="kpi.hits_7d ? 'alert' : ''">
        <span>事件可在 <router-link class="link" to="/events">告警中心</router-link> 处置</span>
      </UiKpi>
      <UiKpi label="带封禁动作" :value="formatInt(kpi.with_ban)" hint="阻断时可封禁会话">
        <span>封禁按会话生效，到期自动解除</span>
      </UiKpi>
    </div>

    <div class="card">
      <div class="card-head" style="flex-wrap: wrap; gap: 12px">
        <div class="row">
          <button class="chip" :class="{ on: tab === 'list' }" type="button" @click="tab = 'list'">
            场景列表 <span class="n">{{ scenarios.length }}</span>
          </button>
          <button class="chip" :class="{ on: tab === 'archived' }" type="button" @click="tab = 'archived'">
            已归档 <span class="n">0</span>
          </button>
        </div>
        <div v-if="tab === 'list'" class="extra" style="flex: 1; justify-content: flex-end">
          <div class="search" style="max-width: 220px">
            <input v-model="keyword" class="input" placeholder="场景编码 / 名称" />
          </div>
          <select v-model="enabledFilter" class="select" style="width: 108px" title="按状态筛选">
            <option value="">全部状态</option>
            <option value="on">启用</option>
            <option value="off">停用</option>
          </select>
        </div>
      </div>

      <div v-if="tab === 'archived'" class="card-body">
        <div class="aux-3">
          还没有归档的行为场景。停用场景只影响后续请求，不会删除定义；版本被替换后，旧版本中的场景随之归档，不再参与判定。
        </div>
      </div>
      <template v-else>
        <div class="card-body tight">
          <UiTable :columns="scenarioColumns" :rows="filteredScenarios" :loading="loading" empty="没有符合条件的行为场景，可清空筛选或导入一份行为规则文件">
            <template #cell-code="{ row }">
              <div class="cell-2">
                <span class="ell" :title="row.name">{{ row.name }}</span>
                <span class="s">
                  <span class="mono">{{ row.code }}</span> · {{ scopeText(row) }}
                </span>
              </div>
            </template>
            <template #cell-dimension="{ row }"><span class="aux">{{ label(DIMENSION_LABEL, row.dimension) }}</span></template>
            <template #cell-metric="{ row }"><span class="aux">{{ label(METRIC_LABEL, row.metric) }}</span></template>
            <template #cell-threshold="{ row }"><span class="aux">{{ thresholdText(row) }}</span></template>
            <template #cell-consecutive="{ row }"><span class="num">{{ row.consecutive }}</span></template>
            <template #cell-action="{ row }">
              <UiBadge :text="label(ACTION_LABEL, row.action)" :tone="actionTone(row.action)" />
            </template>
            <template #cell-severity="{ row }">
              <UiBadge :text="label(SEVERITY_LABEL, row.severity)" :tone="severityTone(row.severity)" />
            </template>
            <template #cell-hits_7d="{ row }"><span class="num">{{ formatInt(row.hits_7d) }}</span></template>
            <template #cell-enabled="{ row }">
              <UiSwitch :model-value="row.enabled" @update:model-value="(value) => toggleScenario(row, value)" />
            </template>
            <template #cell-operate="{ row }">
              <button class="link muted" type="button" @click="openEdit(row)">编辑</button>
            </template>
          </UiTable>
        </div>
        <div class="table-foot">
          <span>共 {{ filteredScenarios.length }} 条 · 多场景命中取最严动作；同级取先命中</span>
          <span style="margin-left: auto" class="aux-3">当前版本 {{ version ? `v${version.version_no}` : '—' }}</span>
        </div>
      </template>
    </div>

    <UiNotice tone="warn" title="阈值与口径">
      默认动作建议从「告警」开始，观察 7 日后再改为「阻断」；阻断场景建议同时设置连续窗口 ≥ 2。窗口统计包含已被内容规则阻断的请求，避免请求被规则挡住后不再触发高频判定。
    </UiNotice>

    <UiModal v-model="formOpen" :title="form.id ? '编辑行为场景' : '新建行为场景'" sub="按五段式配置；公式预览随配置实时更新" size="lg">
      <div class="form-section">
        <h3>① 触发对象</h3>
        <div class="fs-desc">按统计维度聚合请求，可限定部门范围</div>
        <div class="form-grid">
          <div class="field">
            <label>场景名称 <span class="req">*</span></label>
            <input v-model="form.name" class="input" placeholder="例如：单私钥短时高频" />
          </div>
          <div class="field">
            <label>统计维度 <span class="req">*</span></label>
            <select v-model="form.dimension" class="select">
              <option v-for="(text, key) in DIMENSION_LABEL" :key="key" :value="key">{{ text }}</option>
            </select>
            <div class="hint">同一维度对象在窗口内合并统计</div>
          </div>
          <div class="field full">
            <label>生效范围</label>
            <div class="radio-row">
              <label class="radio-card" :class="{ on: form.scope_type === 'all' }">
                <input v-model="form.scope_type" type="radio" value="all" />
                <span>
                  <span class="rc-t">全部部门</span>
                  <span class="rc-s">对全组织生效</span>
                </span>
              </label>
              <label class="radio-card" :class="{ on: form.scope_type === 'depts' }">
                <input v-model="form.scope_type" type="radio" value="depts" />
                <span>
                  <span class="rc-t">指定部门</span>
                  <span class="rc-s">只统计选中的部门</span>
                </span>
              </label>
            </div>
          </div>
          <div class="field full">
            <label>指定部门</label>
            <div class="row-wrap" style="gap: 12px">
              <label v-for="dept in depts" :key="dept.id" class="checkbox">
                <input v-model="form.scope_dept_ids" type="checkbox" :value="dept.id" :disabled="form.scope_type !== 'depts'" />{{ dept.name }}
              </label>
              <span v-if="!depts.length" class="aux-3">暂无部门数据</span>
            </div>
            <div class="hint">仅在「指定部门」时生效；跨部门统计建议按私钥维度</div>
          </div>
        </div>
      </div>

      <div class="form-section">
        <h3>② 判定指标</h3>
        <div class="fs-desc">按窗口聚合后的指标值判定是否超阈值</div>
        <div class="form-grid">
          <div class="field">
            <label>指标 <span class="req">*</span></label>
            <select v-model="form.metric" class="select">
              <option v-for="(text, key) in METRIC_LABEL" :key="key" :value="key">{{ text }}</option>
            </select>
            <div class="hint">{{ metricHint }}</div>
          </div>
        </div>
      </div>

      <div class="form-section">
        <h3>③ 阈值与窗口</h3>
        <div class="fs-desc">窗口用于分桶统计，连续窗口用于抑制偶发抖动</div>
        <div class="form-grid">
          <div class="field">
            <label>阈值 <span class="req">*</span></label>
            <div class="row">
              <input v-model.number="form.threshold" class="input" type="number" min="0" step="1" />
              <span class="aux" style="width: 36px">{{ unitText }}</span>
            </div>
            <div class="hint">{{ thresholdHint }}</div>
          </div>
          <div class="field">
            <label>统计窗口</label>
            <select v-model="form.window" class="select">
              <option v-for="(text, key) in WINDOW_LABEL" :key="key" :value="key">{{ text }}</option>
            </select>
          </div>
          <div class="field">
            <label>连续窗口</label>
            <select v-model.number="form.consecutive" class="select">
              <option v-for="count in 5" :key="count" :value="count">{{ count }} 个窗口</option>
            </select>
            <div class="hint">连续 N 个窗口都超阈值才触发，建议 ≥ 2 降低误报</div>
          </div>
          <div class="field">
            <label>基线天数</label>
            <input v-model.number="form.baseline_days" class="input" type="number" min="1" max="30" />
            <div class="hint">用于「调用量相对基线」指标的历史对比天数</div>
          </div>
        </div>
      </div>

      <div class="form-section">
        <h3>④ 动作与级别</h3>
        <div class="fs-desc">动作决定后续请求是否被拦截，级别用于告警中心排序</div>
        <div class="form-grid">
          <div class="field full">
            <label>动作 <span class="req">*</span></label>
            <div class="radio-row">
              <label class="radio-card" :class="{ on: form.action === 'block' }">
                <input v-model="form.action" type="radio" value="block" />
                <span>
                  <span class="rc-t">阻断</span>
                  <span class="rc-s">返回 403 behavior_blocked 并生成事件</span>
                </span>
              </label>
              <label class="radio-card" :class="{ on: form.action === 'alert' }">
                <input v-model="form.action" type="radio" value="alert" />
                <span>
                  <span class="rc-t">告警</span>
                  <span class="rc-s">仅生成事件，不阻断请求</span>
                </span>
              </label>
            </div>
          </div>
          <div class="field">
            <label>级别</label>
            <select v-model="form.severity" class="select">
              <option value="high">高</option>
              <option value="medium">中</option>
              <option value="low">低</option>
            </select>
          </div>
          <div class="field">
            <label>封禁会话（分钟）</label>
            <select v-model.number="form.ban_minutes" class="select" :disabled="form.action !== 'block'">
              <option :value="0">不封禁</option>
              <option :value="5">5 分钟</option>
              <option :value="30">30 分钟</option>
              <option :value="60">60 分钟</option>
            </select>
            <div class="hint">仅动作为阻断时可用，按会话生效，到期自动解除</div>
          </div>
        </div>
      </div>

      <div class="form-section">
        <h3>⑤ 说明</h3>
        <div class="fs-desc">写清业务意图，便于后续误报复盘</div>
        <div class="form-grid">
          <div class="field full">
            <label>说明</label>
            <textarea v-model="form.description" class="textarea" placeholder="例如：短时反复调用多为脚本或压测，需人工确认业务用途"></textarea>
          </div>
          <div class="field full">
            <label>公式预览</label>
            <div class="code-box">{{ formulaPreview }}</div>
          </div>
        </div>
      </div>

      <template #footer>
        <span class="left">阈值回放为记录项（P2），当前版本不提供</span>
        <button class="btn sm" type="button" disabled title="阈值回放为记录项（P2），本期不参与验收">试算 · P2</button>
        <button class="btn" type="button" @click="formOpen = false">取消</button>
        <button class="btn primary" type="button" :disabled="saving" @click="saveScenario">{{ form.id ? '保存修改' : '保存场景' }}</button>
      </template>
    </UiModal>

    <UiModal v-model="importOpen" title="导入行为规则" sub="Markdown 解析后生成草稿版本，场景默认停用" size="lg">
      <template v-if="!importResult">
        <div class="row" style="margin-bottom: 18px">
          <button class="chip" :class="{ on: importTab === 'paste' }" type="button" @click="importTab = 'paste'">粘贴内容</button>
          <button class="chip" :class="{ on: importTab === 'upload' }" type="button" @click="importTab = 'upload'">上传文件</button>
        </div>
        <div v-if="importTab === 'paste'" class="stack" style="gap: 18px">
          <div class="field">
            <label>文件名</label>
            <input v-model="importForm.filename" class="input" placeholder="behavior.md" />
          </div>
          <div class="field">
            <label>Markdown 内容 <span class="req">*</span></label>
            <textarea v-model="importForm.content" class="textarea" placeholder="# 行为规则集&#10;&#10;## B-001 单私钥短时高频&#10;- 维度: 私钥&#10;- 指标: 请求次数"></textarea>
          </div>
        </div>
        <div v-else class="field">
          <label>选择 .md 文件 <span class="req">*</span></label>
          <input class="input" type="file" accept=".md,.markdown,text/markdown" @change="onImportFile" />
          <div class="hint">{{ importForm.filename || '支持 .md / .markdown，单文件不超过 1 MB' }}</div>
        </div>
        <div class="field" style="margin-top: 20px">
          <label>强制导入</label>
          <label class="checkbox"><input v-model="importForm.force" type="checkbox" />相同文件仍生成新版本</label>
          <div class="hint">未勾选时，与历史版本内容完全一致的文件会被拒绝导入</div>
        </div>
      </template>

      <template v-else>
        <div class="row-wrap" style="margin-bottom: 16px">
          <UiBadge :text="`通过 ${importResult.pass_count} 条`" tone="ok" />
          <UiBadge :text="`失败 ${importResult.fail_count} 条`" tone="warn" />
          <UiBadge :text="`草稿 v${importResult.version_no}`" tone="plain" />
          <span class="aux-3">来源文件 {{ importResult.source_filename }}</span>
        </div>
        <div class="field">
          <label>校验报告</label>
          <div class="card-body tight" style="border: 1px solid var(--line-3); border-radius: 8px; max-height: 300px; overflow: auto">
            <UiTable :columns="failureColumns" :rows="importResult.failures || []" empty="没有解析失败项">
              <template #cell-line="{ row }"><span class="num">第 {{ row.line }} 行</span></template>
              <template #cell-rule_id="{ row }"><span class="mono">{{ row.rule_id || '—' }}</span></template>
              <template #cell-reason="{ row }"><span class="aux">{{ reasonText(row.reason) }}</span></template>
              <template #cell-detail="{ row }"><span class="aux">{{ row.detail || '—' }}</span></template>
            </UiTable>
          </div>
        </div>
        <div class="field" style="margin-top: 18px">
          <label>未识别字段</label>
          <div v-if="(importResult.ignored_fields || []).length" class="code-box">
            <div v-for="(item, index) in importResult.ignored_fields" :key="index">第 {{ item.line }} 行 · {{ item.field }}</div>
          </div>
          <div v-else class="aux-3">没有未识别字段。</div>
        </div>
        <UiNotice tone="warn" title="已生成草稿，未生效" style="margin-top: 20px">
          草稿 v{{ importResult.version_no }} 中的场景默认停用：需先在页面顶部启用该版本，再到列表逐条开启场景，才会参与判定。
        </UiNotice>
      </template>

      <template #footer>
        <span class="left">{{ importResult ? '导入不会自动启用场景' : '解析失败的行不会写入版本' }}</span>
        <template v-if="importResult">
          <button class="btn" type="button" @click="importOpen = false">完成</button>
          <button class="btn primary" type="button" @click="importOpen = false; askActivateVersion()">去启用版本</button>
        </template>
        <template v-else>
          <button class="btn" type="button" @click="importOpen = false">取消</button>
          <button class="btn primary" type="button" :disabled="importing" @click="submitImport">解析并生成草稿</button>
        </template>
      </template>
    </UiModal>

    <UiModal v-model="confirmOpen" :title="confirmState.title" :sub="confirmState.sub">
      <div class="stack" style="gap: 10px">
        <div v-for="(line, index) in confirmState.lines" :key="index" class="aux">{{ line }}</div>
      </div>
      <template #footer>
        <span class="left">{{ confirmState.hint }}</span>
        <button class="btn" type="button" @click="confirmOpen = false">取消</button>
        <button class="btn primary" type="button" :disabled="confirming" @click="runConfirm">启用版本</button>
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
import UiSwitch from '../components/UiSwitch.vue'
import { api } from '../api/client'
import {
  ACTION_LABEL,
  DIMENSION_LABEL,
  METRIC_LABEL,
  SEVERITY_LABEL,
  WINDOW_LABEL,
  actionTone,
  formatDateTime,
  formatInt,
  formatNumber,
  label,
  severityTone
} from '../api/format'
import { errorText, toast } from '../composables/toast'

const METRIC_UNIT: Record<string, string> = {
  request_count: 'count',
  window_cost: 'cny',
  failure_rate: 'percent',
  off_hours_ratio: 'percent',
  model_switch_count: 'times',
  volume_vs_baseline: 'times'
}
const REASON_LABEL: Record<string, string> = {
  missing_field: '缺少必填字段',
  invalid_enum: '取值不在允许范围',
  duplicate_id: '版本内 ID 重复',
  regex_compile_error: '正则编译失败',
  regex_too_long: '正则表达式超长',
  wordlist_not_found: '引用的词表不存在',
  empty_section: '标题下没有字段',
  name_too_long: '名称超过 40 字',
  scope_dept_missing: '指定部门范围但未给出部门',
  threshold_out_of_range: '阈值超出取值范围',
  ban_without_block: '告警动作填写封禁会话已被忽略'
}

const loading = ref(false)
const scenarios = ref<any[]>([])
const version = ref<any>(null)
const versions = ref<any[]>([])
const kpi = ref<any>({ enabled: 0, hits_7d: 0, with_ban: 0 })
const depts = ref<any[]>([])
const tab = ref<'list' | 'archived'>('list')
const keyword = ref('')
const enabledFilter = ref('')

const scenarioColumns = [
  { key: 'code', label: '场景', width: '240px' },
  { key: 'dimension', label: '维度', width: '68px' },
  { key: 'metric', label: '指标', width: '132px' },
  { key: 'threshold', label: '阈值 / 窗口', width: '168px' },
  { key: 'consecutive', label: '连续窗口', width: '84px', align: 'right' as const },
  { key: 'action', label: '动作', width: '80px' },
  { key: 'severity', label: '级别', width: '64px' },
  { key: 'hits_7d', label: '7 日命中', width: '88px', align: 'right' as const },
  { key: 'enabled', label: '状态', width: '72px' },
  { key: 'operate', label: '操作', width: '68px', align: 'action' as const }
]
const failureColumns = [
  { key: 'line', label: '行号', width: '92px' },
  { key: 'rule_id', label: '场景 ID', width: '92px' },
  { key: 'reason', label: '原因', width: '170px' },
  { key: 'detail', label: '明细' }
]

const pendingVersion = computed(() => versions.value.find((item) => item.status === 'draft') || null)
const filteredScenarios = computed(() => {
  const text = keyword.value.trim().toLowerCase()
  return scenarios.value.filter((row) => {
    if (text && !`${row.code} ${row.name}`.toLowerCase().includes(text)) return false
    if (enabledFilter.value === 'on' && !row.enabled) return false
    if (enabledFilter.value === 'off' && row.enabled) return false
    return true
  })
})

function reasonText(reason: string | null | undefined) {
  if (!reason) return '—'
  return REASON_LABEL[reason] || reason
}

function scopeText(row: any) {
  if (row.scope_type === 'depts') return `指定 ${(row.scope_dept_ids || []).length} 个部门`
  return '全部部门'
}

function thresholdValue(row: any) {
  if (row.unit === 'cny') return `¥ ${Number(row.threshold).toFixed(2)}`
  if (row.unit === 'percent') return `${formatNumber(row.threshold)}%`
  if (row.unit === 'times') return `${formatNumber(row.threshold)} 倍`
  if (row.unit === 'token') return `${formatNumber(row.threshold)} token`
  return `${formatNumber(row.threshold)} 次`
}

function thresholdText(row: any) {
  return `${thresholdValue(row)} / ${label(WINDOW_LABEL, row.window)}`
}

async function loadAll() {
  loading.value = true
  try {
    const [scenarioData, versionData, deptData] = await Promise.all([
      api.get<any>('/behaviors/scenarios'),
      api.get<any>('/behaviors/versions'),
      api.get<any>('/departments')
    ])
    scenarios.value = scenarioData.items || []
    version.value = scenarioData.version || null
    kpi.value = scenarioData.kpi || { enabled: 0, hits_7d: 0, with_ban: 0 }
    versions.value = versionData.items || []
    depts.value = (deptData.items || []).filter((item: any) => item.status === 'active')
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    loading.value = false
  }
}

async function toggleScenario(row: any, enabled: boolean) {
  try {
    const data = await api.post<any>(`/behaviors/scenarios/${row.id}/toggle`, { enabled })
    row.enabled = data.enabled
    kpi.value = { ...kpi.value, enabled: scenarios.value.filter((item) => item.enabled).length }
    toast.ok(`${data.code} 已${data.enabled ? '启用' : '停用'}，对后续请求生效`)
  } catch (error) {
    toast.bad(errorText(error))
  }
}

const formOpen = ref(false)
const saving = ref(false)
const form = reactive({
  id: '',
  name: '',
  dimension: 'key',
  scope_type: 'all',
  scope_dept_ids: [] as string[],
  metric: 'request_count',
  threshold: 60,
  window: '10m',
  consecutive: 2,
  action: 'block',
  severity: 'high',
  ban_minutes: 30,
  enabled: true,
  priority: 100,
  description: '',
  baseline_days: 7
})

const unitText = computed(() => {
  const unit = METRIC_UNIT[form.metric]
  if (unit === 'cny') return '元'
  if (unit === 'percent') return '%'
  if (unit === 'times') return '倍'
  return '次'
})

const metricHint = computed(() => {
  if (form.metric === 'window_cost') return '按窗口内累计成本统计，单位元，保留两位小数'
  if (form.metric === 'failure_rate') return '按窗口内失败请求占比统计，阈值填写 0~100 的百分数'
  if (form.metric === 'off_hours_ratio') return '按非工作时段请求占比统计，阈值填写 0~100 的百分数'
  if (form.metric === 'model_switch_count') return '统计窗口内高阶模型切换次数，适合识别模型探测'
  if (form.metric === 'volume_vs_baseline') return '窗口调用量与历史基线比较，阈值按倍数填写'
  return '统计窗口内的请求次数，最常用于识别脚本与压测'
})

const thresholdHint = computed(() => {
  if (form.metric === 'failure_rate' || form.metric === 'off_hours_ratio') return '取值 0~100，例如 40 表示 40%'
  if (form.metric === 'window_cost') return '例如 30 表示 30 元'
  if (form.metric === 'volume_vs_baseline') return '例如 3 表示达到基线的 3 倍'
  return '必须大于 0'
})

const formulaPreview = computed(() => {
  const scope =
    form.scope_type === 'depts' && form.scope_dept_ids.length
      ? form.scope_dept_ids
          .map((id) => depts.value.find((item) => item.id === id)?.name || '未知部门')
          .join('、')
      : '全部部门'
  const ban = form.action === 'block' && form.ban_minutes ? ` + 封禁会话 ${form.ban_minutes} 分钟` : ''
  return `【${label(DIMENSION_LABEL, form.dimension)} · ${scope}】${label(WINDOW_LABEL, form.window)}窗口 ${label(METRIC_LABEL, form.metric)} ≥ ${formatNumber(form.threshold)}${unitText.value}，连续 ${form.consecutive} 个窗口 → ${label(ACTION_LABEL, form.action)}${ban}`
})

function openCreate() {
  if (!version.value) {
    toast.bad('请先导入并启用一个行为规则版本')
    return
  }
  form.id = ''
  form.name = ''
  form.dimension = 'key'
  form.scope_type = 'all'
  form.scope_dept_ids = []
  form.metric = 'request_count'
  form.threshold = 60
  form.window = '10m'
  form.consecutive = 2
  form.action = 'block'
  form.severity = 'high'
  form.ban_minutes = 30
  form.enabled = true
  form.priority = 100
  form.description = ''
  form.baseline_days = 7
  formOpen.value = true
}

function openEdit(row: any) {
  form.id = row.id
  form.name = row.name
  form.dimension = row.dimension
  form.scope_type = row.scope_type || 'all'
  form.scope_dept_ids = [...(row.scope_dept_ids || [])]
  form.metric = row.metric
  form.threshold = Number(row.threshold)
  form.window = row.window
  form.consecutive = row.consecutive
  form.action = row.action
  form.severity = row.severity
  form.ban_minutes = row.ban_minutes || 0
  form.enabled = row.enabled
  form.priority = row.priority || 100
  form.description = row.description || ''
  form.baseline_days = row.baseline_days || 7
  formOpen.value = true
}

async function saveScenario() {
  if (!form.name.trim()) {
    toast.bad('请填写场景名称')
    return
  }
  const threshold = Number(form.threshold)
  if (!threshold || threshold <= 0) {
    toast.bad('阈值必须大于 0')
    return
  }
  if ((form.metric === 'failure_rate' || form.metric === 'off_hours_ratio') && threshold > 100) {
    toast.bad('占比类指标阈值不得超过 100')
    return
  }
  if (form.scope_type === 'depts' && !form.scope_dept_ids.length) {
    toast.bad('选择「指定部门」时至少勾选一个部门')
    return
  }
  saving.value = true
  try {
    const body = {
      name: form.name.trim(),
      dimension: form.dimension,
      scope_type: form.scope_type,
      scope_dept_ids: form.scope_type === 'depts' ? form.scope_dept_ids : [],
      metric: form.metric,
      threshold,
      unit: METRIC_UNIT[form.metric] || 'count',
      window: form.window,
      consecutive: Number(form.consecutive),
      action: form.action,
      severity: form.severity,
      ban_minutes: form.action === 'block' ? form.ban_minutes || null : null,
      enabled: form.enabled,
      priority: form.priority,
      description: form.description,
      baseline_days: Number(form.baseline_days) || 7
    }
    const data = form.id
      ? await api.patch<any>(`/behaviors/scenarios/${form.id}`, body)
      : await api.post<any>('/behaviors/scenarios', body)
    toast.ok(`场景 ${data.code} 已${form.id ? '保存' : '创建'}`)
    formOpen.value = false
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    saving.value = false
  }
}

const importOpen = ref(false)
const importTab = ref<'paste' | 'upload'>('paste')
const importForm = reactive({ content: '', filename: 'behavior.md', force: false })
const importResult = ref<any>(null)
const importing = ref(false)

function openImport() {
  importTab.value = 'paste'
  importForm.content = ''
  importForm.filename = 'behavior.md'
  importForm.force = false
  importResult.value = null
  importOpen.value = true
}

async function onImportFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files && input.files[0]
  if (!file) return
  importForm.filename = file.name
  importForm.content = await file.text()
  if (!importForm.content.trim()) toast.bad('文件内容为空')
}

async function submitImport() {
  if (!importForm.content.trim()) {
    toast.bad('请粘贴或上传行为规则内容')
    return
  }
  importing.value = true
  try {
    importResult.value = await api.post<any>('/behaviors/import', {
      content: importForm.content,
      filename: importForm.filename || 'behavior.md',
      force: importForm.force
    })
    toast.ok(`已生成草稿 v${importResult.value.version_no}，未生效`)
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    importing.value = false
  }
}

const confirmOpen = ref(false)
const confirming = ref(false)
const activating = ref(false)
const confirmState = reactive({ title: '', sub: '', lines: [] as string[], hint: '' })

function askActivateVersion() {
  const target = pendingVersion.value
  if (!target) return
  confirmState.title = `启用行为规则版本 v${target.version_no}？`
  confirmState.sub = '启用后版本内的场景才参与判定'
  confirmState.lines = [
    '该版本中的场景默认停用，需要逐条开启后才会触发。',
    version.value ? `当前生效版本 v${version.value.version_no} 将归档为历史版本。` : '启用后成为首个生效版本。',
    '启用只影响后续请求，已产生的调用与事件不变。',
    '本次操作写入操作记录。'
  ]
  confirmState.hint = '版本启用不会自动开启任何场景'
  confirmOpen.value = true
}

async function runConfirm() {
  const target = pendingVersion.value
  if (!target) return
  confirming.value = true
  activating.value = true
  try {
    const data = await api.post<any>(`/behaviors/versions/${target.id}/activate`)
    toast.ok(`行为规则版本 v${data.version_no} 已生效`)
    confirmOpen.value = false
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    confirming.value = false
    activating.value = false
  }
}

onMounted(() => loadAll())
</script>
