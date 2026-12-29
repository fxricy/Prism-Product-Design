<template>
  <div class="page">
    <UiPageHead
      title="系统与通知"
      sub="通知、会话与安全、检测策略、环境四组配置。保存后立即生效并写入操作记录；端口与时区等部署参数由配置文件管理，需重启生效。"
    >
      <template #actions>
        <button class="btn sm" type="button" :disabled="loading" @click="loadSettings">刷新</button>
      </template>
    </UiPageHead>

    <UiNotice v-if="hasUiSource" tone="brand" title="界面配置优先于 config.yaml">
      当前存在界面修改过的配置项；应急情况下可用「从配置文件应用」覆盖回文件值，该操作会写入操作记录。
    </UiNotice>

    <div class="grid g2">
      <div class="card">
        <div class="card-head">
          <div>
            <div class="card-title">通知</div>
            <div class="card-desc">本站仅站内通知</div>
          </div>
          <div class="extra">
            <UiBadge v-if="groups['notify.inapp_enabled']" :text="sourceBadge('notify.inapp_enabled').text" :tone="sourceBadge('notify.inapp_enabled').tone" />
          </div>
        </div>
        <div class="card-body" style="padding: 8px 24px 4px">
          <div class="row" style="align-items: flex-start; gap: 20px; padding: 14px 0; border-bottom: 1px solid var(--line-3)">
            <div class="grow">
              <div style="font-size: 13.5px">站内推送</div>
              <div class="aux-3">命中事件后在告警中心提示；关闭后仍记录事件与待处置数。</div>
            </div>
            <div style="flex: 0 0 auto; display: flex; justify-content: flex-end; padding-top: 2px">
              <UiSwitch v-model="form.notifyInapp" :label="form.notifyInapp ? '已开启' : '已关闭'" />
            </div>
          </div>

          <div class="row" style="align-items: flex-start; gap: 20px; padding: 14px 0; border-bottom: 1px solid var(--line-3)">
            <div class="grow">
              <div style="font-size: 13.5px">推送级别阈值</div>
              <div class="aux-3">高危事件始终推送；中低级别可按需选择，避免噪声。</div>
            </div>
            <div style="flex: 0 0 auto; min-width: 190px; display: flex; justify-content: flex-end">
              <select v-model="form.notifyMinSeverity" class="select" style="width: 180px">
                <option value="high">仅高危</option>
                <option value="medium">高危 + 中危</option>
                <option value="low">全部级别</option>
              </select>
            </div>
          </div>

          <div class="row" style="align-items: flex-start; gap: 20px; padding: 14px 0; border-bottom: 1px solid var(--line-3)">
            <div class="grow">
              <div style="font-size: 13.5px">汇总方式</div>
              <div class="aux-3">实时推送每条事件，或按整点 / 每日汇总；汇总不改变事件记录。</div>
            </div>
            <div style="flex: 0 0 auto; min-width: 190px; display: flex; justify-content: flex-end">
              <select v-model="form.notifyDigest" class="select" style="width: 180px">
                <option value="realtime">实时推送</option>
                <option value="hourly">每小时汇总</option>
                <option value="daily">每日汇总</option>
              </select>
            </div>
          </div>

          <div style="padding: 14px 0; border-bottom: 1px solid var(--line-3)">
            <div style="font-size: 13.5px">接收人</div>
            <div class="aux-3">仅管理员账号，每行一个邮箱；变更写入操作记录。</div>
            <textarea v-model="recipientsText" class="textarea mono" style="margin-top: 8px; min-height: 76px" placeholder="admin@corp.local&#10;admin-backup@corp.local" />
          </div>

          <div class="row" style="align-items: flex-start; gap: 20px; padding: 14px 0">
            <div class="grow">
              <div style="font-size: 13.5px">通知渠道</div>
              <div class="aux-3">站内已启用；邮件与 Webhook 为 P2 记录项，本期不提供配置。</div>
            </div>
            <div style="flex: 0 0 auto; display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end">
              <UiBadge text="站内 · 已启用" tone="ok" dot />
              <UiBadge text="邮件 · P2" tone="plain" />
              <UiBadge text="Webhook · P2" tone="plain" />
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div>
            <div class="card-title">会话与安全</div>
            <div class="card-desc">管理员会话与额度默认值</div>
          </div>
          <div class="extra">
            <UiBadge v-if="groups['session.idle_timeout_minutes']" :text="sourceBadge('session.idle_timeout_minutes').text" :tone="sourceBadge('session.idle_timeout_minutes').tone" />
          </div>
        </div>
        <div class="card-body" style="padding: 8px 24px 4px">
          <div class="row" style="align-items: flex-start; gap: 20px; padding: 14px 0; border-bottom: 1px solid var(--line-3)">
            <div class="grow">
              <div style="font-size: 13.5px">管理员会话超时</div>
              <div class="aux-3">无操作超过该时长自动登出，下次访问需重新登录。</div>
            </div>
            <div style="flex: 0 0 auto; min-width: 190px; display: flex; align-items: center; gap: 8px; justify-content: flex-end">
              <input v-model.number="form.sessionTimeout" class="input num" type="number" min="1" style="width: 110px" />
              <span class="aux-3">分钟</span>
            </div>
          </div>

          <div class="row" style="align-items: flex-start; gap: 20px; padding: 14px 0; border-bottom: 1px solid var(--line-3)">
            <div class="grow">
              <div style="font-size: 13.5px">默认额度单位</div>
              <div class="aux-3">发放私钥时的默认单位，可按私钥单独修改；切换不影响已发放私钥。</div>
            </div>
            <div style="flex: 0 0 auto; min-width: 190px; display: flex; justify-content: flex-end">
              <select v-model="form.quotaUnit" class="select" style="width: 180px">
                <option value="token">token / 月</option>
                <option value="request">次数 / 月</option>
              </select>
            </div>
          </div>

          <div class="row" style="align-items: flex-start; gap: 20px; padding: 14px 0; border-bottom: 1px solid var(--line-3)">
            <div class="grow">
              <div style="font-size: 13.5px">额度周期</div>
              <div class="aux-3">按自然月重置；额度两级：私钥配额 + 部门总额。周期由配置文件设定。</div>
            </div>
            <div style="flex: 0 0 auto; display: flex; justify-content: flex-end">
              <UiBadge text="自然月 · 只读" tone="plain" />
            </div>
          </div>

          <div class="row" style="align-items: flex-start; gap: 20px; padding: 14px 0">
            <div class="grow">
              <div style="font-size: 13.5px">数据保留期</div>
              <div class="aux-3">由配置文件设定，界面不提供修改入口：调用 {{ readonlyEnv.retention_calls_days ?? '—' }} 天 · 事件 {{ readonlyEnv.retention_events_days ?? '—' }} 天 · 审计 {{ readonlyEnv.retention_audit_days ?? '—' }} 天。</div>
            </div>
            <div style="flex: 0 0 auto; display: flex; justify-content: flex-end">
              <span class="aux-3">配置文件</span>
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div>
            <div class="card-title">检测策略</div>
            <div class="card-desc">检测异常时的兜底</div>
          </div>
          <div class="extra">
            <UiBadge v-if="groups['dlp.fail_mode']" :text="sourceBadge('dlp.fail_mode').text" :tone="sourceBadge('dlp.fail_mode').tone" />
          </div>
        </div>
        <div class="card-body" style="padding: 22px 24px 20px">
          <div style="font-size: 13.5px">检测异常时</div>
          <div class="aux-3">规则引擎超时或异常时的处理方式：fail-open 放行并记录 dlp_error，业务不中断；fail-closed 阻断全部请求，安全优先但可能中断业务。</div>
          <div class="row" style="gap: 10px; margin-top: 14px; align-items: stretch">
            <label class="radio-card" :class="{ on: form.dlpFailMode === 'open' }" style="flex: 1">
              <input v-model="form.dlpFailMode" type="radio" value="open" />
              <span>
                <span class="rc-t">fail-open（放行）</span>
                <span class="rc-s">放行并记录 dlp_error 事件，业务不中断</span>
              </span>
            </label>
            <label class="radio-card" :class="{ on: form.dlpFailMode === 'closed' }" style="flex: 1">
              <input v-model="form.dlpFailMode" type="radio" value="closed" />
              <span>
                <span class="rc-t">fail-closed（阻断）</span>
                <span class="rc-s">阻断请求并提示可读错误，安全优先</span>
              </span>
            </label>
          </div>
          <div class="row" style="align-items: flex-start; gap: 20px; padding: 18px 0 0; margin-top: 18px; border-top: 1px solid var(--line-3)">
            <div class="grow">
              <div style="font-size: 13.5px">检测超时上限</div>
              <div class="aux-3">单请求检测超过该时长按上面的兜底策略处理；单条正则超时 {{ readonlyEnv.dlp_regex_timeout_ms ?? 100 }} ms。由配置文件设定。</div>
            </div>
            <div style="flex: 0 0 auto; display: flex; justify-content: flex-end">
              <span class="mono">{{ groups['dlp.timeout_ms']?.value ?? readonlyEnv.dlp_timeout_ms ?? 2000 }} ms</span>
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div>
            <div class="card-title">环境</div>
            <div class="card-desc">部署环境与运维动作</div>
          </div>
          <div class="extra">
            <UiBadge v-if="groups['env.label']" :text="sourceBadge('env.label').text" :tone="sourceBadge('env.label').tone" />
          </div>
        </div>
        <div class="card-body" style="padding: 8px 24px 4px">
          <div class="row" style="align-items: flex-start; gap: 20px; padding: 14px 0; border-bottom: 1px solid var(--line-3)">
            <div class="grow">
              <div style="font-size: 13.5px">部署环境</div>
              <div class="aux-3">影响顶栏角标与导出文件名前缀，避免把演示数据误当生产；仅更新界面标识，实际环境由部署参数决定。</div>
            </div>
            <div style="flex: 0 0 auto; min-width: 190px; display: flex; justify-content: flex-end">
              <select v-model="form.envLabel" class="select" style="width: 180px">
                <option value="demo">demo（演示）</option>
                <option value="prod">prod（生产）</option>
              </select>
            </div>
          </div>

          <div class="row" style="align-items: flex-start; gap: 20px; padding: 14px 0; border-bottom: 1px solid var(--line-3)">
            <div class="grow">
              <div style="font-size: 13.5px">调用入口</div>
              <div class="aux-3">所有私钥通过该 Base URL 调用，模型名使用对外名称。由配置文件设定。</div>
            </div>
            <div style="flex: 0 0 auto; max-width: 320px; text-align: right">
              <span class="mono" style="white-space: pre-wrap; word-break: break-all">{{ readonlyEnv.gateway_base_url || groups['gateway.base_url']?.value || '—' }}</span>
            </div>
          </div>

          <div style="padding: 14px 0; border-bottom: 1px solid var(--line-3)">
            <div style="font-size: 13.5px">部署参数</div>
            <div class="aux-3" style="margin-bottom: 6px">端口、时区等由配置文件管理，修改后需重启。</div>
            <table class="kv-table">
              <tbody>
                <tr>
                  <td>控制台端口</td>
                  <td><span class="mono">{{ readonlyEnv.console_port ?? '—' }}</span></td>
                </tr>
                <tr>
                  <td>数据面端口</td>
                  <td><span class="mono">{{ readonlyEnv.gateway_port ?? '—' }}</span></td>
                </tr>
                <tr>
                  <td>时区</td>
                  <td><span class="mono">{{ readonlyEnv.timezone ?? '—' }}</span></td>
                </tr>
                <tr>
                  <td>保留期</td>
                  <td>调用 {{ readonlyEnv.retention_calls_days ?? '—' }} 天 · 事件 {{ readonlyEnv.retention_events_days ?? '—' }} 天 · 审计 {{ readonlyEnv.retention_audit_days ?? '—' }} 天</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="row" style="align-items: flex-start; gap: 20px; padding: 14px 0">
            <div class="grow">
              <div style="font-size: 13.5px">运维动作</div>
              <div class="aux-3">运行自检拉取最近一次检查结果；应急可用配置文件覆盖界面配置。</div>
            </div>
            <div class="row-wrap" style="flex: 0 0 auto; justify-content: flex-end">
              <button class="btn sm" type="button" :disabled="selfcheckLoading" @click="runSelfcheck">
                {{ selfcheckLoading ? '自检中…' : '运行自检' }}
              </button>
              <button class="btn danger sm" type="button" @click="applyModal = true">从配置文件应用</button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <div class="card-title">系统自检</div>
          <div class="card-desc">最近一次自检结果，逐项列出数据库、缓存、上游、规则、价目与环境</div>
        </div>
        <div class="extra">
          <span v-if="selfcheck" class="aux-3">{{ formatDateTime(selfcheck.ran_at) }}</span>
          <UiBadge v-if="selfcheck" :text="selfcheck.summary" :tone="selfcheckTone(selfcheck.summary)" dot />
          <button class="btn sm" type="button" :disabled="selfcheckLoading" @click="runSelfcheck">重新运行</button>
        </div>
      </div>
      <div class="card-body tight">
        <UiTable :columns="checkColumns" :rows="selfcheck?.checks || []" :loading="selfcheckLoading" :row-key="checkRowKey" empty="尚未运行自检，点击「运行自检」拉取最近一次结果">
          <template #cell-group="{ row }">{{ row.group }}</template>
          <template #cell-item="{ row }">{{ row.item }}</template>
          <template #cell-result="{ row }">
            <UiBadge :text="row.result" :tone="selfcheckTone(row.result)" dot />
          </template>
          <template #cell-detail="{ row }">
            <span class="aux">{{ row.detail || '—' }}</span>
          </template>
        </UiTable>
      </div>
      <div class="card-foot">自检不产生写操作；发现 FAIL 时请先处理后保存配置</div>
    </div>

    <div v-if="changes.length" class="notice" style="position: sticky; bottom: 0; z-index: 20; background: #FAFBFA; border-color: var(--brand-line)">
      <div class="n-body">
        <div class="n-title">{{ changes.length }} 项设置待保存</div>
        <div class="aux-3">保存后立即生效并写入操作记录；未保存前界面值不生效。</div>
      </div>
      <div class="n-actions">
        <button class="btn sm" type="button" @click="discardChanges">放弃修改</button>
        <button class="btn primary sm" type="button" @click="saveModal = true">保存设置</button>
      </div>
    </div>

    <UiModal v-model="saveModal" title="保存设置 · 影响确认" :sub="`共 ${changes.length} 项变更，保存后立即生效`" size="md">
      <div class="stack" style="gap: 16px">
        <UiTable :columns="changeColumns" :rows="changes" :row-key="changeRowKey">
          <template #cell-label="{ row }">{{ row.label }}</template>
          <template #cell-before="{ row }">
            <span class="aux">{{ row.beforeText }}</span>
          </template>
          <template #cell-after="{ row }">
            <span style="font-weight: 500">{{ row.afterText }}</span>
          </template>
        </UiTable>
        <UiNotice v-if="envChanging" tone="warn" title="仅更新界面角标">
          部署环境由配置文件与部署参数决定；此处修改只更新顶栏角标与导出文件名前缀，不改变实际运行环境。
        </UiNotice>
        <div class="aux-3">确认后写入配置并记录操作记录（含改前与改后值）。</div>
      </div>
      <template #footer>
        <span class="left">操作人：{{ session.username || '管理员' }}</span>
        <button class="btn" type="button" @click="saveModal = false">取消</button>
        <button class="btn primary" type="button" :disabled="saving" @click="saveSettings">确认保存</button>
      </template>
    </UiModal>

    <UiModal v-model="applyModal" title="从配置文件应用" sub="应急通道：用 config.yaml / .env 的值覆盖界面配置">
      <UiNotice tone="danger" title="覆盖后界面修改会被替换">
        该操作会以配置文件中的值为准，覆盖全部可写配置项，并写入操作记录。请确认配置文件的取值正确，覆盖后可在本页重新调整。
      </UiNotice>
      <div class="aux-3" style="margin-top: 12px">只影响通知、会话超时、默认额度单位、检测策略与部署环境标识；端口与时区等部署参数不在此范围。</div>
      <template #footer>
        <span class="left">操作人：{{ session.username || '管理员' }}</span>
        <button class="btn" type="button" @click="applyModal = false">取消</button>
        <button class="btn danger solid" type="button" :disabled="applying" @click="applyFromFile">确认覆盖</button>
      </template>
    </UiModal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import UiPageHead from '../components/UiPageHead.vue'
import UiBadge from '../components/UiBadge.vue'
import UiNotice from '../components/UiNotice.vue'
import UiTable from '../components/UiTable.vue'
import UiModal from '../components/UiModal.vue'
import UiSwitch from '../components/UiSwitch.vue'
import { api } from '../api/client'
import { formatDateTime } from '../api/format'
import { session } from '../composables/session'
import { errorText, toast } from '../composables/toast'

const loading = ref(false)
const saving = ref(false)
const applying = ref(false)
const groups = ref<Record<string, any>>({})
const readonlyEnv = ref<any>({})
const recipientsText = ref('')
const selfcheck = ref<any>(null)
const selfcheckLoading = ref(false)
const saveModal = ref(false)
const applyModal = ref(false)

const form = reactive<Record<string, any>>({
  notifyInapp: true,
  notifyMinSeverity: 'high',
  notifyDigest: 'realtime',
  sessionTimeout: 30,
  quotaUnit: 'token',
  dlpFailMode: 'open',
  envLabel: 'demo'
})

const baseline = reactive<Record<string, any>>({})

const META: { field: string; key: string; label: string }[] = [
  { field: 'notifyInapp', key: 'notify.inapp_enabled', label: '站内推送' },
  { field: 'notifyMinSeverity', key: 'notify.min_severity', label: '推送级别阈值' },
  { field: 'notifyDigest', key: 'notify.digest', label: '汇总方式' },
  { field: 'recipients', key: 'notify.recipients', label: '接收人' },
  { field: 'sessionTimeout', key: 'session.idle_timeout_minutes', label: '会话超时（分钟）' },
  { field: 'quotaUnit', key: 'quota.default_unit', label: '默认额度单位' },
  { field: 'dlpFailMode', key: 'dlp.fail_mode', label: '检测异常策略' },
  { field: 'envLabel', key: 'env.label', label: '部署环境' }
]

const DIGEST_LABEL: Record<string, string> = { realtime: '实时推送', hourly: '每小时汇总', daily: '每日汇总' }
const SEVERITY_TEXT: Record<string, string> = { high: '仅高危', medium: '高危 + 中危', low: '全部级别' }

const changeColumns = [
  { key: 'label', label: '配置项', width: '34%' },
  { key: 'before', label: '改前', width: '33%' },
  { key: 'after', label: '改后' }
]

const checkColumns = [
  { key: 'group', label: '分组', width: '110px' },
  { key: 'item', label: '检查项', width: '180px' },
  { key: 'result', label: '结果', width: '100px' },
  { key: 'detail', label: '说明' }
]

const changeRowKey = (row: any) => String(row.key)
const checkRowKey = (row: any) => `${row.group}·${row.item}`

const hasUiSource = computed(() => Object.values(groups.value).some((item: any) => item?.source === 'ui'))

function parseRecipients() {
  return recipientsText.value
    .split(/[\n,;，；]+/)
    .map((item) => item.trim())
    .filter((item) => item !== '')
    .filter((item, index, list) => list.indexOf(item) === index)
}

function valueText(key: string, value: any) {
  if (key === 'notify.inapp_enabled') return value ? '开启' : '关闭'
  if (key === 'notify.min_severity') return SEVERITY_TEXT[value] || String(value ?? '—')
  if (key === 'notify.digest') return DIGEST_LABEL[value] || String(value ?? '—')
  if (key === 'notify.recipients') return (value || []).length ? value.join('、') : '未设置'
  if (key === 'quota.default_unit') return value === 'request' ? '次数 / 月' : 'token / 月'
  if (key === 'dlp.fail_mode') return value === 'closed' ? 'fail-closed（阻断）' : 'fail-open（放行）'
  if (key === 'env.label') return value === 'prod' ? 'prod（生产）' : 'demo（演示）'
  return String(value ?? '—')
}

const changes = computed(() => {
  const list: any[] = []
  META.forEach((item) => {
    const current = item.field === 'recipients' ? parseRecipients() : form[item.field]
    const original = baseline[item.field]
    if (JSON.stringify(current) !== JSON.stringify(original)) {
      list.push({
        key: item.key,
        label: item.label,
        before: original,
        after: current,
        beforeText: valueText(item.key, original),
        afterText: valueText(item.key, current)
      })
    }
  })
  return list
})

const envChanging = computed(() => changes.value.some((item) => item.key === 'env.label'))

function sourceBadge(key: string) {
  const source = groups.value[key]?.source
  if (source === 'ui') return { text: '界面配置', tone: 'brand' }
  if (source === 'file') return { text: '配置文件', tone: 'plain' }
  return { text: '默认值', tone: 'plain' }
}

function selfcheckTone(result: string | null | undefined) {
  if (result === 'PASS') return 'ok'
  if (result === 'WARN') return 'warn'
  if (result === 'FAIL') return 'bad'
  return 'plain'
}

function applyGroups(data: Record<string, any>) {
  META.forEach((item) => {
    const value = data[item.key]?.value
    if (item.field === 'recipients') {
      const list = Array.isArray(value) ? [...value] : []
      baseline[item.field] = list
      recipientsText.value = list.join('\n')
      return
    }
    const next = typeof value === 'undefined' || value === null ? form[item.field] : value
    form[item.field] = next
    baseline[item.field] = next
  })
}

async function loadSettings() {
  loading.value = true
  try {
    const data = await api.get<any>('/settings')
    groups.value = data.groups || {}
    readonlyEnv.value = data.readonly_env || {}
    applyGroups(groups.value)
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    loading.value = false
  }
}

async function fetchSelfcheck(quiet: boolean) {
  selfcheckLoading.value = true
  try {
    selfcheck.value = await api.get<any>('/system/selfcheck/last')
    if (!quiet) toast.ok(`自检完成：${selfcheck.value.summary}`)
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    selfcheckLoading.value = false
  }
}

function runSelfcheck() {
  fetchSelfcheck(false)
}

function discardChanges() {
  META.forEach((item) => {
    if (item.field === 'recipients') {
      recipientsText.value = (baseline[item.field] || []).join('\n')
      return
    }
    form[item.field] = baseline[item.field]
  })
  toast.info('已放弃未保存的修改')
}

async function saveSettings() {
  if (!changes.value.length) return
  const timeout = Number(form.sessionTimeout)
  if (!Number.isFinite(timeout) || timeout < 1) {
    toast.bad('会话超时需为大于 0 的整数（分钟）')
    return
  }
  saving.value = true
  try {
    const values: Record<string, any> = {}
    changes.value.forEach((item) => {
      values[item.key] = item.after
    })
    const data = await api.put<any>('/settings', { values })
    const count = (data?.changed || []).length
    if (values['env.label']) session.envLabel = values['env.label'] === 'prod' ? 'prod' : 'demo'
    toast.ok(count ? `已保存 ${count} 项设置` : '设置无变化')
    saveModal.value = false
    await loadSettings()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    saving.value = false
  }
}

async function applyFromFile() {
  applying.value = true
  try {
    const data = await api.post<any>('/system/config/apply-from-file')
    toast.ok(`已从配置文件应用 ${(data?.changed || []).length} 项配置`)
    applyModal.value = false
    await loadSettings()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    applying.value = false
  }
}

onMounted(() => {
  loadSettings()
  fetchSelfcheck(true)
})
</script>
