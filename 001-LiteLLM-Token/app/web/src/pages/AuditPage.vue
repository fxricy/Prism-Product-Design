<template>
  <div class="page">
    <UiPageHead
      title="操作记录"
      sub="私钥发放 / 回收 / 续期、规则导入与启用、名单变更、事件处置、封禁与配置变更全部留痕，记录只追加不修改。"
    >
      <template #actions>
        <button class="btn sm" type="button" @click="downloadCsv('audit-logs')">导出 CSV</button>
        <button class="btn sm" type="button" :disabled="loading" @click="loadLogs">刷新</button>
      </template>
    </UiPageHead>

    <div class="card">
      <div class="card-head" style="flex-wrap: wrap; gap: 12px">
        <div class="card-title">操作流水</div>
        <span class="card-desc">{{ formatInt(total) }} 条</span>
        <div class="extra" style="flex: 1; justify-content: flex-end; flex-wrap: wrap; gap: 8px">
          <input v-model="filters.q" class="input" style="width: 220px" placeholder="摘要 / 对象 / 操作人" @keyup.enter="applyFilters" />
          <select v-model="filters.action_type" class="select" style="width: 178px" title="按操作类型筛选" @change="applyFilters">
            <option value="">全部类型</option>
            <optgroup v-for="group in actionGroups" :key="group.label" :label="group.label">
              <option v-for="item in group.items" :key="item" :value="item">{{ label(ACTION_TYPE_LABEL, item) }}</option>
            </optgroup>
          </select>
          <input v-model="filters.start" class="input" style="width: 178px" type="datetime-local" title="开始时间" @change="applyFilters" />
          <span class="aux-3">至</span>
          <input v-model="filters.end" class="input" style="width: 178px" type="datetime-local" title="结束时间" @change="applyFilters" />
          <button class="btn sm" type="button" @click="applyFilters">查询</button>
        </div>
      </div>
      <div class="card-body tight">
        <UiTable :columns="columns" :rows="items" :loading="loading" :empty="emptyText">
          <template #cell-ts="{ row }">
            <span class="mono num">{{ formatDateTime(row.ts) }}</span>
          </template>
          <template #cell-actor="{ row }">
            <span class="ell">{{ row.actor || '—' }}</span>
          </template>
          <template #cell-action_type="{ row }">
            <span class="aux ell" :title="row.action_type">{{ label(ACTION_TYPE_LABEL, row.action_type) }}</span>
          </template>
          <template #cell-object="{ row }">
            <div class="cell-2">
              <span class="aux ell">{{ row.object_type || '—' }}</span>
              <span class="s mono ell" :title="row.object_id || ''">{{ shortId(row.object_id, 12) }}</span>
            </div>
          </template>
          <template #cell-summary="{ row }">
            <span class="ell" :title="row.summary || ''">{{ row.summary || '—' }}</span>
          </template>
          <template #cell-result="{ row }">
            <UiBadge :text="resultText(row.result)" :tone="resultTone(row.result)" dot />
          </template>
          <template #cell-ops="{ row }">
            <button class="link" type="button" @click="openLog(row)">详情</button>
          </template>
        </UiTable>
      </div>
      <UiPager :page="page" :page-size="pageSize" :total="total" @change="onPage" />
      <div class="card-foot">只保留时间范围 / 操作类型 / 对象三个筛选维度</div>
    </div>

    <UiNotice tone="brand" title="留痕范围">
      只记录会改变系统行为或处置结果的动作，查看类操作不记录。每条记录含操作人、时间、对象与前后值；保留期由配置文件设定，界面不提供修改入口。
    </UiNotice>

    <UiDrawer v-model="drawerOpen" wide :title="drawerTitle" :sub="drawerSub">
      <div v-if="detailLoading" class="loading">加载中…</div>
      <template v-else-if="log">
        <div class="drawer-section">
          <h3>概要</h3>
          <table class="kv-table">
            <tbody>
              <tr>
                <td>记录编号</td>
                <td class="mono">{{ log.id }}</td>
              </tr>
              <tr>
                <td>时间</td>
                <td class="num">{{ formatDateTime(log.ts) }}</td>
              </tr>
              <tr>
                <td>操作人</td>
                <td>{{ log.actor || '—' }}</td>
              </tr>
              <tr>
                <td>操作类型</td>
                <td>
                  {{ label(ACTION_TYPE_LABEL, log.action_type) }}
                  <span class="aux-3 mono">（{{ log.action_type }}）</span>
                </td>
              </tr>
              <tr>
                <td>对象类型</td>
                <td>{{ log.object_type || '—' }}</td>
              </tr>
              <tr>
                <td>对象 ID</td>
                <td class="mono">{{ log.object_id || '—' }}</td>
              </tr>
              <tr>
                <td>结果</td>
                <td><UiBadge :text="resultText(log.result)" :tone="resultTone(log.result)" dot /></td>
              </tr>
              <tr>
                <td>来源 IP</td>
                <td class="mono">{{ log.ip || '—' }}</td>
              </tr>
              <tr>
                <td>摘要</td>
                <td>{{ log.summary || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="drawer-section">
          <h3>变更前后</h3>
          <div class="compare">
            <div>
              <h4 class="aux" style="margin-bottom: 8px">变更前</h4>
              <div class="code-box">{{ jsonText(log.before) }}</div>
            </div>
            <div>
              <h4 class="aux" style="margin-bottom: 8px">变更后</h4>
              <div class="code-box">{{ jsonText(log.after) }}</div>
            </div>
          </div>
        </div>
      </template>

      <template #footer>
        <span class="left aux-3">操作记录仅追加、不可修改；保留期由配置文件设定（默认 365 天）</span>
        <button class="btn sm" type="button" @click="drawerOpen = false">关闭</button>
      </template>
    </UiDrawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import UiPageHead from '../components/UiPageHead.vue'
import UiBadge from '../components/UiBadge.vue'
import UiNotice from '../components/UiNotice.vue'
import UiTable from '../components/UiTable.vue'
import UiPager from '../components/UiPager.vue'
import UiDrawer from '../components/UiDrawer.vue'
import { api, query } from '../api/client'
import { downloadCsv, formatDateTime, formatInt, label, shortId } from '../api/format'
import { errorText, toast } from '../composables/toast'

const pageSize = 20
const loading = ref(false)
const items = ref<any[]>([])
const total = ref(0)
const page = ref(1)

const filters = reactive({ action_type: '', q: '', start: '', end: '' })

const ACTION_TYPE_LABEL: Record<string, string> = {
  'admin.login': '管理员登录',
  'admin.password': '修改管理员密码',
  'key.issue': '私钥发放',
  'key.renew': '私钥续期',
  'key.revoke': '私钥回收',
  'dept.create': '新增部门',
  'dept.update': '编辑部门',
  'dept.budget.update': '调整部门总额',
  'dept.delete': '删除部门',
  'member.create': '新增人员',
  'member.update': '编辑人员',
  'member.disable': '停用人员',
  'member.enable': '恢复人员档案',
  'rules.import': '导入规则文件',
  'rules.activate': '启用规则版本',
  'rules.rollback': '回滚规则版本',
  'rules.abandon': '放弃规则草稿',
  'rules.toggle': '启用或停用单条规则',
  'behaviors.import': '导入行为规则',
  'behaviors.toggle': '启用或停用行为场景',
  'behaviors.update': '编辑行为场景',
  'event.confirm': '确认事件',
  'event.false_positive': '标记误报',
  'event.batch': '批量处置事件',
  'list.create': '新增名单条目',
  'list.update': '编辑名单条目',
  'list.delete': '移除名单条目',
  'session.ban': '封禁会话',
  'session.unban': '解封会话',
  'settings.save': '保存系统设置',
  'config.file_apply': '应用配置文件',
  'channel.create': '新增模型通道',
  'channel.update': '编辑模型通道',
  'channel.disable': '停用模型通道',
  'credential.rotate': '轮换上游凭据',
  'price.publish': '发布价目版本'
}

const actionGroups = [
  { label: '管理员', items: ['admin.login', 'admin.password'] },
  { label: '私钥', items: ['key.issue', 'key.renew', 'key.revoke'] },
  {
    label: '组织',
    items: ['dept.create', 'dept.update', 'dept.budget.update', 'dept.delete', 'member.create', 'member.update', 'member.disable', 'member.enable']
  },
  { label: '内容规则', items: ['rules.import', 'rules.activate', 'rules.rollback', 'rules.abandon', 'rules.toggle'] },
  { label: '行为规则', items: ['behaviors.import', 'behaviors.toggle', 'behaviors.update'] },
  { label: '事件与封禁', items: ['event.confirm', 'event.false_positive', 'event.batch', 'session.ban', 'session.unban'] },
  { label: '黑白名单', items: ['list.create', 'list.update', 'list.delete'] },
  { label: '模型与价目', items: ['channel.create', 'channel.update', 'channel.disable', 'credential.rotate', 'price.publish'] },
  { label: '系统配置', items: ['settings.save', 'config.file_apply'] }
]

const columns = [
  { key: 'ts', label: '时间', width: '150px' },
  { key: 'actor', label: '操作人', width: '110px' },
  { key: 'action_type', label: '类型', width: '152px' },
  { key: 'object', label: '对象', width: '180px' },
  { key: 'summary', label: '摘要', width: '34%' },
  { key: 'result', label: '结果', width: '92px' },
  { key: 'ops', label: '操作', width: '72px', align: 'action' as const }
]

const hasFilter = computed(() => !!(filters.q || filters.action_type || filters.start || filters.end))
const emptyText = computed(() => (hasFilter.value ? '没有符合条件的操作记录，调整时间或类型筛选后再试' : '还没有操作记录'))

function resultText(result: string | null | undefined) {
  if (result === 'success') return '成功'
  if (result === 'partial') return '部分成功'
  if (result === 'failed') return '失败'
  return result || '—'
}

function resultTone(result: string | null | undefined) {
  if (result === 'success') return 'ok'
  if (result === 'partial') return 'warn'
  if (result === 'failed') return 'bad'
  return 'plain'
}

function jsonText(value: any) {
  if (value === null || value === undefined) return '无'
  if (typeof value === 'string') return value
  return JSON.stringify(value, null, 2)
}

async function loadLogs() {
  loading.value = true
  try {
    const data = await api.get<any>(
      `/audit-logs${query({
        page: page.value,
        page_size: pageSize,
        action_type: filters.action_type,
        q: filters.q.trim(),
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

function applyFilters() {
  page.value = 1
  loadLogs()
}

function onPage(next: number) {
  page.value = next
  loadLogs()
}

// ---------------------------------------------------------------- 详情抽屉
const drawerOpen = ref(false)
const detailLoading = ref(false)
const log = ref<any>(null)

const drawerTitle = computed(() => (log.value ? `操作详情 · ${log.value.id}` : '操作详情'))
const drawerSub = computed(() => (log.value ? `${formatDateTime(log.value.ts)} · ${log.value.actor || '—'}` : ''))

async function openLog(row: any) {
  drawerOpen.value = true
  log.value = null
  detailLoading.value = true
  try {
    log.value = await api.get<any>(`/audit-logs/${row.id}`)
  } catch (error) {
    toast.bad(errorText(error))
    drawerOpen.value = false
  } finally {
    detailLoading.value = false
  }
}

onMounted(() => {
  loadLogs()
})
</script>
