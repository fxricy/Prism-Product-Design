<template>
  <div class="page">
    <UiPageHead
      title="告警中心"
      sub="规则、行为与名单事件统一在此处置：确认、误报、加黑名单、封禁会话。封禁按会话生效，到期自动解除。"
    >
      <template #actions>
        <button class="btn sm" type="button" @click="downloadCsv('events')">导出 CSV</button>
        <button class="btn sm" type="button" :disabled="loading || bansLoading" @click="refreshAll">刷新</button>
      </template>
    </UiPageHead>

    <UiNotice v-if="reqFilter" tone="brand" title="来自调用明细回链">
      正在查看请求 <span class="mono">{{ reqFilter }}</span> 关联的事件。仅匹配最近 100 条事件，如未找到请到调用明细核对请求 ID。
      <template #actions>
        <button class="btn sm" type="button" @click="clearReq">清除筛选</button>
      </template>
    </UiNotice>

    <div class="card">
      <div class="card-head" style="flex-wrap: wrap; gap: 12px">
        <div class="row-wrap" style="gap: 8px">
          <button class="chip" :class="{ on: tab === 'events' }" type="button" @click="switchTab('events')">事件</button>
          <button class="chip" :class="{ on: tab === 'bans' }" type="button" @click="switchTab('bans')">
            封禁中的会话<span class="n">{{ banCount }}</span>
          </button>
        </div>
      </div>

      <template v-if="tab === 'events'">
        <div class="card-head" style="flex-wrap: wrap; gap: 12px; padding-top: 18px">
          <div class="card-title">事件列表</div>
          <span class="card-desc">{{ formatInt(total) }} 条</span>
          <div class="extra" style="flex: 1; justify-content: flex-end; flex-wrap: wrap; gap: 8px">
            <div class="row-wrap" style="gap: 6px">
              <button
                v-for="item in quickDefs"
                :key="item.key"
                class="chip"
                :class="{ on: item.on() }"
                type="button"
                @click="toggleQuick(item.key)"
              >
                {{ item.label }}
              </button>
            </div>
            <select v-model="filters.source" class="select" style="width: 122px" title="按事件类型筛选" @change="applyFilters">
              <option value="">全部类型</option>
              <option v-for="(text, key) in SOURCE_LABEL" :key="key" :value="key">{{ text }}</option>
            </select>
            <select v-model="filters.severity" class="select" style="width: 110px" title="按级别筛选" @change="applyFilters">
              <option value="">全部级别</option>
              <option v-for="(text, key) in SEVERITY_LABEL" :key="key" :value="key">{{ text }}</option>
            </select>
            <select v-model="filters.status" class="select" style="width: 118px" title="按处置状态筛选" @change="applyFilters">
              <option value="">全部状态</option>
              <option value="pending">待处置</option>
              <option value="confirmed">已确认</option>
              <option value="false_positive">误报</option>
            </select>
            <input
              v-model="filters.q"
              class="input"
              style="width: 200px"
              placeholder="对象 / 规则 / 事件编号"
              @keyup.enter="applyFilters"
            />
            <button class="btn sm" type="button" @click="applyFilters">查询</button>
          </div>
        </div>

        <div v-if="selected.length" style="padding: 0 24px 16px">
          <UiNotice tone="brand">
            已选 <b>{{ selected.length }}</b> 条事件
            <template #actions>
              <button class="btn sm" type="button" @click="askBatch('confirm')">批量确认</button>
              <button class="btn sm" type="button" @click="askBatch('false_positive')">批量误报</button>
              <button class="btn sm text muted" type="button" @click="selected = []">取消选择</button>
            </template>
          </UiNotice>
        </div>

        <div class="card-body tight">
          <UiTable
            v-model:selected="selected"
            :columns="eventColumns"
            :rows="items"
            :loading="loading"
            :empty="emptyText"
            selectable
          >
            <template #cell-ts="{ row }">
              <span class="mono num">{{ formatDateTime(row.ts) }}</span>
            </template>
            <template #cell-event_no="{ row }">
              <span class="mono">{{ row.event_no }}</span>
            </template>
            <template #cell-source="{ row }">
              <UiBadge :text="label(SOURCE_LABEL, row.source)" :tone="sourceTone(row.source)" />
            </template>
            <template #cell-subject_label="{ row }">
              <div class="cell-2">
                <span class="ell" :title="row.subject_label">{{ row.subject_label || '—' }}</span>
                <span class="s ell" :title="ruleText(row)">{{ ruleText(row) }}</span>
              </div>
            </template>
            <template #cell-action="{ row }">
              <UiBadge :text="label(ACTION_LABEL, row.action)" :tone="actionTone(row.action)" dot />
            </template>
            <template #cell-severity="{ row }">
              <UiBadge :text="label(SEVERITY_LABEL, row.severity)" :tone="severityTone(row.severity)" />
            </template>
            <template #cell-status="{ row }">
              <UiBadge :text="label(STATUS_LABEL, row.status)" :tone="statusTone(row.status)" dot />
            </template>
            <template #cell-ops="{ row }">
              <button class="link" type="button" @click="openEvent(row)">{{ row.status === 'pending' ? '处置' : '详情' }}</button>
            </template>
          </UiTable>
        </div>

        <UiPager v-if="!reqFilter" :page="page" :page-size="pageSize" :total="total" @change="onPage" />
        <div v-else class="card-foot">已按请求 ID 精确筛选，共 {{ formatInt(total) }} 条</div>
      </template>

      <template v-else>
        <div class="card-head" style="flex-wrap: wrap; gap: 12px; padding-top: 18px">
          <div class="card-title">封禁中的会话</div>
          <span class="card-desc">
            {{ banCount }} 个 · 封禁期请求返回 403 <span class="mono">session_banned</span>
          </span>
        </div>
        <div class="card-body tight">
          <UiTable :columns="banColumns" :rows="activeBans" :loading="bansLoading" empty="当前没有封禁中的会话">
            <template #cell-session_id="{ row }">
              <span class="mono ell" :title="row.session_id">{{ row.session_id }}</span>
            </template>
            <template #cell-object="{ row }">
              <div class="cell-2">
                <span class="ell">{{ row.key_alias || '—' }}</span>
                <span class="s ell" :title="row.reason || ''">{{ row.reason || '未填写封禁原因' }}</span>
              </div>
            </template>
            <template #cell-source_event_no="{ row }">
              <button v-if="row.source_event_no" class="link mono" type="button" @click="gotoEvent(row.source_event_no)">
                {{ row.source_event_no }}
              </button>
              <span v-else class="dim">—</span>
            </template>
            <template #cell-started_at="{ row }">
              <span class="aux num">{{ formatDateTime(row.started_at) }}</span>
            </template>
            <template #cell-remaining_minutes="{ row }">
              <UiBadge :text="`${formatInt(row.remaining_minutes)} 分钟`" tone="bad" />
            </template>
            <template #cell-created_by="{ row }">
              <span class="aux">{{ row.created_by || '—' }}</span>
            </template>
            <template #cell-ops="{ row }">
              <button class="link" type="button" @click="askRelease(row)">解封</button>
            </template>
          </UiTable>
        </div>
        <div class="card-foot">
          <span>封禁到期自动解除；提前解封与封禁动作均写入操作记录</span>
          <span>仅作用于该会话，同一私钥的其他会话不受影响</span>
        </div>
      </template>
    </div>

    <UiDrawer v-model="drawerOpen" wide :title="drawerTitle" :sub="drawerSub">
      <div v-if="detailLoading" class="loading">加载中…</div>
      <template v-else-if="evt">
        <div class="drawer-section">
          <h3>概要</h3>
          <div class="meta-grid">
            <div class="meta">
              <span class="m-k">事件编号</span>
              <span class="m-v mono">{{ evt.event_no }}</span>
            </div>
            <div class="meta">
              <span class="m-k">时间</span>
              <span class="m-v num">{{ formatDateTime(evt.ts) }}</span>
            </div>
            <div class="meta">
              <span class="m-k">类型</span>
              <span class="m-v">{{ label(SOURCE_LABEL, evt.source) }}</span>
            </div>
            <div class="meta">
              <span class="m-k">对象</span>
              <span class="m-v" :title="evt.subject_label">{{ evt.subject_label || '—' }}（{{ subjectText(evt.subject_type) }}）</span>
            </div>
            <div class="meta">
              <span class="m-k">方向</span>
              <span class="m-v">{{ label(DIRECTION_LABEL, evt.direction) }}</span>
            </div>
            <div class="meta">
              <span class="m-k">模型</span>
              <span class="m-v">{{ evt.model || '—' }}</span>
            </div>
            <div class="meta">
              <span class="m-k">来源 IP</span>
              <span class="m-v mono">{{ evt.ip || '—' }}</span>
            </div>
            <div class="meta">
              <span class="m-k">请求 ID</span>
              <span class="m-v mono">{{ evt.request_id || '—' }}</span>
            </div>
            <div class="meta">
              <span class="m-k">会话 ID</span>
              <span class="m-v mono">{{ evt.session_id || '—' }}</span>
            </div>
            <div class="meta">
              <span class="m-k">状态</span>
              <span class="m-v">
                <UiBadge :text="label(STATUS_LABEL, evt.status)" :tone="statusTone(evt.status)" dot />
              </span>
            </div>
            <div class="meta">
              <span class="m-k">规则 / 场景</span>
              <span class="m-v" :title="evt.rule_name || evt.scenario_name || ''">
                {{ evt.rule_name || evt.scenario_name || evt.rule_code || evt.scenario_code || '—' }}
              </span>
            </div>
            <div class="meta">
              <span class="m-k">动作 / 级别</span>
              <span class="m-v">
                <UiBadge :text="label(ACTION_LABEL, evt.action)" :tone="actionTone(evt.action)" />
                <UiBadge :text="label(SEVERITY_LABEL, evt.severity)" :tone="severityTone(evt.severity)" />
              </span>
            </div>
          </div>
        </div>

        <div v-if="evt.request_id" class="drawer-section">
          <h3>关联调用</h3>
          <div class="row" style="justify-content: space-between">
            <div class="grow">
              <div class="mono ell">{{ evt.request_id }}</div>
              <div class="aux-3">
                <template v-if="evt.call">
                  {{ label(STATUS_LABEL, evt.call.status) }} · {{ evt.call.model || '—' }} · ¥
                  {{ formatCost(evt.call.cost) }} · {{ formatInt(evt.call.tokens) }} token ·
                  {{ formatDateTime(evt.call.ts) }}
                </template>
                <template v-else>调用明细尚未入库</template>
              </div>
            </div>
            <router-link class="btn sm" :to="`/calls?req=${encodeURIComponent(evt.request_id)}`">调用明细回链</router-link>
          </div>
        </div>

        <div v-if="behaviorDetail.length" class="drawer-section">
          <h3>命中详情</h3>
          <table class="kv-table">
            <tbody>
              <tr v-for="item in behaviorDetail" :key="item.k">
                <td>{{ item.k }}</td>
                <td class="num">{{ item.v }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="evt.snippet_masked" class="drawer-section">
          <div class="row" style="justify-content: space-between; margin-bottom: 10px">
            <h3 style="margin: 0">命中片段</h3>
            <button class="link" type="button" @click="snippetOpen = !snippetOpen">
              {{ snippetOpen ? '收起' : '展开全部' }}
            </button>
          </div>
          <div class="code-box" :style="{ maxHeight: snippetOpen ? '360px' : '76px' }">{{ evt.snippet_masked }}</div>
          <div class="aux-3" style="margin-top: 6px">默认打码并折叠；系统只保留命中片段，不采集提示词原文。</div>
        </div>

        <div v-if="evt.session_id" class="drawer-section">
          <h3>会话状态</h3>
          <UiNotice v-if="evt.ban" tone="danger" :title="`会话封禁中 · 剩余 ${formatInt(evt.ban.remaining_minutes)} 分钟`">
            封禁期间该会话请求返回 403 <span class="mono">session_banned</span>，其他会话不受影响；到期自动解除。封禁人
            {{ evt.ban.created_by || '—' }}，到期时间 {{ formatDateTime(evt.ban.expires_at) }}。
            <template #actions>
              <button class="btn sm" type="button" :disabled="busy" @click="askRelease(evt.ban)">提前解封</button>
            </template>
          </UiNotice>
          <div v-else class="row" style="justify-content: space-between">
            <span class="aux">当前会话未封禁，可按 5 / 30 / 60 分钟封禁止损。</span>
            <button class="btn sm danger" type="button" @click="togglePanel('ban')">封禁会话</button>
          </div>
        </div>

        <div v-if="panel === 'blocklist'" class="drawer-section">
          <h3>加入黑名单</h3>
          <div class="form-grid">
            <div class="field">
              <label>对象类型</label>
              <select v-model="blForm.object_type" class="select">
                <option value="ip">IP</option>
                <option value="account">账号</option>
                <option value="dept">部门</option>
              </select>
            </div>
            <div class="field">
              <label>对象值 <span class="req">*</span></label>
              <input v-model="blForm.object_value" class="input" placeholder="IP / 账号 / 部门编码" />
            </div>
            <div class="field full">
              <label>原因</label>
              <input v-model="blForm.reason" class="input" placeholder="写入名单条目的原因" />
            </div>
          </div>
          <div style="margin-top: 16px">
            <UiNotice tone="warn" title="影响范围">
              加入黑名单后，该对象的后续请求直接阻断并生成事件；名单按请求来源判定，与私钥是否有效无关。提交同时会把本事件处置为「已确认」。
            </UiNotice>
          </div>
          <div class="row" style="margin-top: 12px; justify-content: flex-end">
            <button class="btn sm" type="button" @click="panel = ''">取消</button>
            <button class="btn sm primary" type="button" :disabled="busy || evt.status !== 'pending'" @click="submitBlocklist">
              确认并加入黑名单
            </button>
          </div>
          <div v-if="evt.status !== 'pending'" class="aux-3" style="margin-top: 8px">
            该事件已处置，事件处置接口只接受待处置事件；如需新增名单条目，请到黑白名单页操作。
          </div>
        </div>

        <div v-if="panel === 'ban' && evt.session_id" class="drawer-section">
          <h3>封禁会话</h3>
          <div class="meta-grid">
            <div class="field">
              <label>封禁时长</label>
              <select v-model.number="banForm.minutes" class="select">
                <option :value="5">5 分钟 · 短时止损</option>
                <option :value="30">30 分钟 · 默认，覆盖一次任务周期</option>
                <option :value="60">60 分钟 · 严重场景</option>
              </select>
            </div>
            <div class="field">
              <label>原因</label>
              <input v-model="banForm.reason" class="input" placeholder="写入操作记录的封禁原因" />
            </div>
          </div>
          <div style="margin-top: 16px">
            <UiNotice tone="warn" title="影响范围">
              仅该会话（<span class="mono">{{ evt.session_id }}</span>）后续请求返回 403
              <span class="mono">session_banned</span>；同一私钥的其他会话不受影响。到期自动解封，可提前解封。
            </UiNotice>
          </div>
          <div class="aux-3" style="margin-top: 10px">封禁的是会话，不是账号；请勿把共享出口 IP 作为封禁对象以免误伤。</div>
          <div class="row" style="margin-top: 12px; justify-content: flex-end">
            <button class="btn sm" type="button" @click="panel = ''">取消</button>
            <button class="btn sm danger solid" type="button" :disabled="busy" @click="submitBan">确认封禁</button>
          </div>
        </div>

        <div class="drawer-section">
          <h3>处置时间线</h3>
          <div class="timeline">
            <div class="tl-item now">
              <div class="tl-t">{{ formatDateTime(evt.ts) }}</div>
              <div>
                命中「{{ evt.rule_name || evt.scenario_name || evt.rule_code || evt.scenario_code || '—' }}」，动作
                {{ label(ACTION_LABEL, evt.action) }}
              </div>
            </div>
            <div v-for="(item, index) in evt.timeline || []" :key="index" class="tl-item done">
              <div class="tl-t">{{ formatDateTime(item.ts) }} · {{ item.actor }}</div>
              <div>
                {{ label(ACTION_LABEL, item.action) }}
                <span class="aux-3">
                  · 状态 {{ label(STATUS_LABEL, item.before_status) }} → {{ label(STATUS_LABEL, item.after_status) }}
                </span>
              </div>
              <div v-if="item.note" class="aux-3">{{ item.note }}</div>
            </div>
            <div v-if="evt.status === 'pending'" class="tl-item">
              <div class="tl-t">—</div>
              <div class="aux">等待处置</div>
            </div>
          </div>
        </div>
      </template>

      <template #footer>
        <template v-if="evt">
          <input v-model="note" class="input" style="height: 30px; width: 200px; margin-right: auto" placeholder="处置备注（可选）" />
          <button class="btn sm" type="button" :disabled="busy || evt.status !== 'pending'" @click="askDispose('confirm')">确认</button>
          <button class="btn sm" type="button" :disabled="busy || evt.status !== 'pending'" @click="askDispose('false_positive')">
            误报
          </button>
          <button class="btn sm" type="button" @click="togglePanel('blocklist')">加黑名单</button>
          <button v-if="evt.session_id && !evt.ban" class="btn sm danger" type="button" @click="togglePanel('ban')">封禁会话</button>
        </template>
        <button v-else class="btn sm" type="button" @click="drawerOpen = false">关闭</button>
      </template>
    </UiDrawer>

    <UiModal v-model="confirmState.open" :title="confirmState.title" :sub="confirmState.sub">
      <div class="aux">{{ confirmState.note }}</div>
      <template #footer>
        <button class="btn" type="button" @click="confirmState.open = false">取消</button>
        <button class="btn primary" type="button" @click="runConfirm">{{ confirmState.okText }}</button>
      </template>
    </UiModal>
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
import UiModal from '../components/UiModal.vue'
import { api, query } from '../api/client'
import {
  ACTION_LABEL,
  DIRECTION_LABEL,
  SEVERITY_LABEL,
  SOURCE_LABEL,
  STATUS_LABEL,
  actionTone,
  downloadCsv,
  formatCost,
  formatDateTime,
  formatInt,
  label,
  severityTone,
  statusTone
} from '../api/format'
import { errorText, toast } from '../composables/toast'

const route = useRoute()
const router = useRouter()

const pageSize = 20
const tab = ref<'events' | 'bans'>('events')
const loading = ref(false)
const items = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const selected = ref<string[]>([])
const bans = ref<any[]>([])
const bansLoading = ref(false)
const banCount = ref(0)
const reqFilter = ref('')

const filters = reactive({
  q: '',
  source: '',
  severity: '',
  status: '',
  today: false,
  only_block: false
})

const eventColumns = [
  { key: 'ts', label: '时间', width: '148px' },
  { key: 'event_no', label: '事件编号', width: '168px' },
  { key: 'source', label: '类型', width: '104px' },
  { key: 'subject_label', label: '对象', width: '24%' },
  { key: 'action', label: '动作', width: '76px' },
  { key: 'severity', label: '级别', width: '64px' },
  { key: 'status', label: '状态', width: '96px' },
  { key: 'ops', label: '操作', width: '80px', align: 'action' as const }
]

const banColumns = [
  { key: 'session_id', label: '会话 ID', width: '20%' },
  { key: 'object', label: '对象 / 私钥', width: '22%' },
  { key: 'source_event_no', label: '来源事件', width: '160px' },
  { key: 'started_at', label: '封禁时间', width: '150px' },
  { key: 'remaining_minutes', label: '剩余', width: '96px' },
  { key: 'created_by', label: '操作人', width: '100px' },
  { key: 'ops', label: '操作', width: '72px', align: 'action' as const }
]

const quickDefs = [
  { key: 'pending' as const, label: '待处置', on: () => filters.status === 'pending' },
  { key: 'today' as const, label: '今日', on: () => filters.today },
  { key: 'block' as const, label: '仅阻断', on: () => filters.only_block },
  { key: 'high' as const, label: '高危', on: () => filters.severity === 'high' }
]

const SUBJECT_LABEL: Record<string, string> = {
  ip: 'IP',
  account: '账号',
  member: '人员',
  dept: '部门',
  key: '私钥',
  session: '会话',
  model: '模型',
  system: '系统'
}

const hasFilter = computed(
  () =>
    !!(filters.q || filters.source || filters.severity || filters.status || filters.today || filters.only_block) || !!reqFilter.value
)
const emptyText = computed(() => (hasFilter.value ? '当前筛选下没有事件，移除筛选条件后再试' : '最近 7 天没有命中事件'))
const activeBans = computed(() => bans.value.filter((item) => item.status === 'active'))

function sourceTone(source: string) {
  if (source === 'list') return 'bad'
  if (source === 'behavior') return 'brand'
  return 'plain'
}

// 列表副行展示「规则名（编码）」或「场景名（编码）」（DEF-007）
function ruleText(row: any) {
  const name = row.rule_name || row.scenario_name
  const code = row.rule_code || row.scenario_code
  if (name && code) return `${name}（${code}）`
  return name || code || label(SOURCE_LABEL, row.source)
}

function subjectText(type: string | null | undefined) {
  if (!type) return '—'
  return SUBJECT_LABEL[type] || type
}

function syncQuery() {
  const next: Record<string, string> = {}
  if (tab.value === 'bans') next.tab = 'bans'
  if (filters.status) next.status = filters.status
  if (reqFilter.value) next.req = reqFilter.value
  const current = route.query as Record<string, any>
  const same =
    Object.keys(next).length === Object.keys(current).length && Object.keys(next).every((key) => String(current[key] ?? '') === next[key])
  if (!same) router.replace({ path: '/events', query: next })
}

async function loadEvents() {
  loading.value = true
  try {
    const params: Record<string, any> = {
      page: reqFilter.value ? 1 : page.value,
      page_size: reqFilter.value ? 100 : pageSize,
      status: filters.status,
      source: filters.source,
      severity: filters.severity,
      q: reqFilter.value ? '' : filters.q.trim(),
      today: filters.today ? 'true' : '',
      only_block: filters.only_block ? 'true' : ''
    }
    const data = await api.get<any>(`/events${query(params)}`)
    if (reqFilter.value) {
      const matched = (data.items || []).filter((item: any) => item.request_id === reqFilter.value)
      items.value = matched
      total.value = matched.length
      page.value = 1
    } else {
      items.value = data.items || []
      total.value = data.total || 0
    }
    selected.value = []
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    loading.value = false
  }
}

async function loadBans() {
  bansLoading.value = true
  try {
    const data = await api.get<any>('/sessions/bans')
    bans.value = data.items || []
    banCount.value = data.active || 0
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    bansLoading.value = false
  }
}

async function refreshAll() {
  await Promise.all([loadEvents(), loadBans()])
}

function applyFilters() {
  page.value = 1
  syncQuery()
  loadEvents()
}

function onPage(next: number) {
  page.value = next
  loadEvents()
}

function toggleQuick(key: 'pending' | 'today' | 'block' | 'high') {
  if (key === 'pending') filters.status = filters.status === 'pending' ? '' : 'pending'
  if (key === 'today') filters.today = !filters.today
  if (key === 'block') filters.only_block = !filters.only_block
  if (key === 'high') filters.severity = filters.severity === 'high' ? '' : 'high'
  applyFilters()
}

function switchTab(next: 'events' | 'bans') {
  tab.value = next
  selected.value = []
  syncQuery()
  if (next === 'bans') loadBans()
  else loadEvents()
}

function clearReq() {
  reqFilter.value = ''
  page.value = 1
  syncQuery()
  loadEvents()
}

function gotoEvent(eventNo: string) {
  tab.value = 'events'
  filters.q = eventNo
  page.value = 1
  syncQuery()
  loadEvents()
}

// ---------------------------------------------------------------- 事件抽屉
const drawerOpen = ref(false)
const detailLoading = ref(false)
const evt = ref<any>(null)
const snippetOpen = ref(false)
const note = ref('')
const panel = ref<'' | 'blocklist' | 'ban'>('')
const busy = ref(false)
const blForm = reactive({ object_type: 'account', object_value: '', reason: '' })
const banForm = reactive({ minutes: 30, reason: '' })

const confirmState = reactive({
  open: false,
  title: '',
  sub: '',
  note: '',
  okText: '确认',
  run: null as null | (() => Promise<void> | void)
})

const drawerTitle = computed(() => (evt.value ? `${label(SOURCE_LABEL, evt.value.source)}事件 · ${evt.value.event_no}` : '事件详情'))
const drawerSub = computed(() =>
  evt.value
    ? `${formatDateTime(evt.value.ts)} · 动作 ${label(ACTION_LABEL, evt.value.action)} · 级别 ${label(SEVERITY_LABEL, evt.value.severity)}`
    : ''
)
const behaviorDetail = computed(() => {
  const detail = evt.value?.detail || {}
  const rows: { k: string; v: string }[] = []
  if (detail.value !== undefined && detail.value !== null) rows.push({ k: '触发值', v: String(detail.value) })
  if (detail.threshold !== undefined && detail.threshold !== null) rows.push({ k: '阈值', v: String(detail.threshold) })
  if (detail.window) rows.push({ k: '统计窗口', v: String(detail.window) })
  if (detail.dimension_value) rows.push({ k: '命中对象', v: String(detail.dimension_value) })
  return rows
})

function defaultObjectType(type: string | null | undefined) {
  if (type === 'ip') return 'ip'
  if (type === 'dept') return 'dept'
  return 'account'
}

async function loadDetail(eventId: string) {
  detailLoading.value = true
  try {
    evt.value = await api.get<any>(`/events/${eventId}`)
  } catch (error) {
    toast.bad(errorText(error))
    drawerOpen.value = false
  } finally {
    detailLoading.value = false
  }
}

async function openEvent(row: any) {
  drawerOpen.value = true
  snippetOpen.value = false
  note.value = ''
  panel.value = ''
  evt.value = null
  await loadDetail(row.id)
  if (!evt.value) return
  blForm.object_type = defaultObjectType(evt.value.subject_type)
  blForm.object_value = evt.value.subject_label || ''
  blForm.reason = `由事件 ${evt.value.event_no} 处置加入`
  banForm.minutes = 30
  banForm.reason = `由事件 ${evt.value.event_no} 处置封禁`
}

function togglePanel(next: '' | 'blocklist' | 'ban') {
  panel.value = panel.value === next ? '' : next
}

async function runDispose(action: 'confirm' | 'false_positive') {
  if (!evt.value) return
  busy.value = true
  try {
    await api.post(`/events/${evt.value.id}/dispose`, { action, note: note.value.trim() || undefined })
    toast.ok(action === 'confirm' ? '已确认，事件状态更新为已确认' : '已标记误报，可用于后续阈值调优')
    await Promise.all([loadEvents(), loadBans(), loadDetail(evt.value.id)])
    note.value = ''
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    busy.value = false
  }
}

function askDispose(action: 'confirm' | 'false_positive') {
  if (!evt.value) return
  confirmState.title = action === 'confirm' ? '确认事件' : '标记误报'
  confirmState.sub = `${evt.value.event_no} · ${evt.value.subject_label || ''}`
  confirmState.note =
    action === 'confirm'
      ? '确认后事件状态变为「已确认」，处置人、时间与备注写入事件时间线与操作记录。'
      : '标记误报后事件状态变为「误报」，可用于后续阈值调优；已发生的阻断不会被撤销。'
  confirmState.okText = action === 'confirm' ? '确认处置' : '确认误报'
  confirmState.run = () => runDispose(action)
  confirmState.open = true
}

async function submitBlocklist() {
  if (!evt.value) return
  if (!blForm.object_value.trim()) {
    toast.bad('请填写黑名单对象值')
    return
  }
  busy.value = true
  try {
    await api.post(`/events/${evt.value.id}/dispose`, {
      action: 'confirm',
      note: note.value.trim() || '确认并加入黑名单',
      also: {
        add_blocklist: {
          side: 'block',
          object_type: blForm.object_type,
          object_value: blForm.object_value.trim(),
          reason: blForm.reason.trim() || `由事件 ${evt.value.event_no} 处置加入`
        }
      }
    })
    toast.ok('已加入黑名单，事件状态更新为已确认')
    panel.value = ''
    await Promise.all([loadEvents(), loadBans(), loadDetail(evt.value.id)])
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    busy.value = false
  }
}

async function submitBan() {
  if (!evt.value?.session_id) return
  busy.value = true
  try {
    await api.post(`/sessions/${evt.value.session_id}/ban`, {
      minutes: banForm.minutes,
      reason: banForm.reason.trim() || `由事件 ${evt.value.event_no} 处置封禁`
    })
    toast.ok(`会话已封禁 ${banForm.minutes} 分钟，该会话请求将返回 403 session_banned`)
    panel.value = ''
    await Promise.all([loadEvents(), loadBans(), loadDetail(evt.value.id)])
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    busy.value = false
  }
}

async function runRelease(banId: string) {
  busy.value = true
  try {
    await api.post(`/sessions/bans/${banId}/release`)
    toast.ok('会话已解封，后续请求恢复正常')
    const evtId = evt.value?.id
    await Promise.all([loadBans(), loadEvents(), evtId ? loadDetail(evtId) : Promise.resolve()])
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    busy.value = false
  }
}

function askRelease(row: any) {
  confirmState.title = '解除会话封禁'
  confirmState.sub = row.session_id
  confirmState.note = `解封后该会话后续请求恢复正常；封禁到期本会自动解除，提前解封同样写入操作记录。${
    row.source_event_no ? `来源事件 ${row.source_event_no}。` : ''
  }`
  confirmState.okText = '确认解封'
  confirmState.run = () => runRelease(row.id)
  confirmState.open = true
}

function askBatch(action: 'confirm' | 'false_positive') {
  if (!selected.value.length) return
  confirmState.title = action === 'confirm' ? '批量确认事件' : '批量标记误报'
  confirmState.sub = `已选 ${selected.value.length} 条`
  confirmState.note =
    action === 'confirm'
      ? '确认后所选事件状态变为「已确认」，逐条写入事件时间线与操作记录，不影响已封禁会话与名单。'
      : '误报会参与后续阈值调优统计，逐条写入操作记录；已非待处置状态的事件会被跳过。'
  confirmState.okText = '确认执行'
  confirmState.run = () => runBatch(action)
  confirmState.open = true
}

async function runBatch(action: 'confirm' | 'false_positive') {
  busy.value = true
  try {
    const data = await api.post<any>('/events/batch-dispose', { ids: selected.value, action })
    toast.ok(`已批量处理 ${data.disposed ?? 0} 条事件`)
    selected.value = []
    await refreshAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    busy.value = false
  }
}

async function runConfirm() {
  const task = confirmState.run
  confirmState.open = false
  if (task) await task()
}

onMounted(() => {
  const tabParam = String(route.query.tab || '')
  if (tabParam === 'bans') tab.value = 'bans'
  const statusParam = String(route.query.status || '')
  if (statusParam) filters.status = statusParam
  const reqParam = String(route.query.req || '')
  if (reqParam) reqFilter.value = reqParam
  const qParam = String(route.query.q || '')
  if (qParam) filters.q = qParam
  loadEvents()
  loadBans()
})
</script>
