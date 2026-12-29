<template>
  <div class="page">
    <UiPageHead title="黑白名单" sub="对象为 IP / 账号 / 部门。黑名单命中直接阻断并生成事件，白名单跳过内容检测但仍记账、仍做行为统计；同一对象黑白同存时黑名单优先。">
      <template #actions>
        <button class="btn sm" type="button" :disabled="loading" @click="loadAll">刷新</button>
        <button class="btn primary sm" type="button" @click="openAdd">新增名单</button>
      </template>
    </UiPageHead>

    <UiNotice v-if="conflicts.length" tone="warn" :title="`检测到 ${conflicts.length} 个对象同时存在于黑白名单`">
      {{ conflictText }}：同一对象黑白同存时按「黑名单优先」处理，白名单条目保留但不生效。移除冲突条目后提示自动消失。
      <template #actions>
        <button class="btn sm" type="button" @click="side = 'allow'">查看白名单</button>
      </template>
    </UiNotice>

    <div class="card">
      <div class="card-head" style="flex-wrap: wrap; gap: 12px">
        <div class="row">
          <button class="chip" :class="{ on: side === 'block' }" type="button" @click="side = 'block'">
            黑名单 <span class="n">{{ blockItems.length }}</span>
          </button>
          <button class="chip" :class="{ on: side === 'allow' }" type="button" @click="side = 'allow'">
            白名单 <span class="n">{{ allowItems.length }}</span>
          </button>
        </div>
        <div class="extra" style="flex: 1; justify-content: flex-end">
          <span class="card-desc">{{ side === 'block' ? '命中即阻断并生成事件' : '跳过内容规则，仍记账与行为统计' }}</span>
        </div>
      </div>
      <div class="card-body tight">
        <UiTable :columns="listColumns" :rows="items" :loading="loading" :empty="emptyText">
          <template #cell-entry_no="{ row }"><span class="mono">{{ row.entry_no }}</span></template>
          <template #cell-object_type="{ row }">{{ label(OBJECT_LABEL, row.object_type) }}</template>
          <template #cell-object_value="{ row }"><span class="ell mono" :title="row.object_value">{{ row.object_value }}</span></template>
          <template #cell-reason="{ row }"><span class="ell" :title="row.reason">{{ row.reason }}</span></template>
          <template #cell-source="{ row }">
            <div class="cell-2">
              <span>{{ row.source === 'event' ? '事件' : '手动' }}</span>
              <span class="s mono">{{ row.source === 'event' ? row.source_event_no || '来源事件已删除' : row.created_by || '—' }}</span>
            </div>
          </template>
          <template #cell-expires_at="{ row }"><span class="aux">{{ row.expires_at ? formatDate(row.expires_at) : '长期' }}</span></template>
          <template #cell-created_at="{ row }"><span class="aux">{{ formatDateTime(row.created_at) }}</span></template>
          <template #cell-status="{ row }">
            <div class="row-wrap">
              <UiBadge v-if="row.conflict" text="冲突 · 黑优先" tone="warn" />
              <UiBadge v-else :text="label(STATUS_LABEL, row.status)" :tone="statusTone(row.status)" dot />
            </div>
          </template>
          <template #cell-operate="{ row }">
            <div class="actions" style="justify-content: flex-end">
              <button class="link muted" type="button" @click="openEdit(row)">编辑</button>
              <button class="link danger" type="button" :disabled="row.status === 'revoked'" @click="askRemove(row)">移除</button>
            </div>
          </template>
        </UiTable>
      </div>
      <div class="table-foot">
        <span>共 {{ items.length }} 条 · 优先级：黑名单 &gt; 白名单 &gt; 内容规则 / 行为规则</span>
        <span style="margin-left: auto" class="aux-3">已回收条目保留记录，可重新置为生效中</span>
      </div>
    </div>

    <UiNotice tone="brand" title="名单与私钥的关系">
      黑名单命中直接阻断请求并生成事件（403 blocklisted），不进入内容检测；白名单跳过内容检测但仍记账、仍参与行为统计。名单按请求来源判定，与私钥是否有效无关；账号指调用主体（私钥所属人员），不含管理员登录账号。
    </UiNotice>

    <UiModal v-model="addOpen" :title="`新增${addForm.side === 'block' ? '黑' : '白'}名单`" sub="保存后立即对后续请求生效" size="md">
      <div class="form-grid">
        <div class="field">
          <label>名单类型</label>
          <select v-model="addForm.side" class="select">
            <option value="block">黑名单</option>
            <option value="allow">白名单</option>
          </select>
        </div>
        <div class="field">
          <label>对象类型 <span class="req">*</span></label>
          <select v-model="addForm.object_type" class="select">
            <option value="ip">IP</option>
            <option value="account">账号</option>
            <option value="dept">部门</option>
          </select>
        </div>
        <div class="field full">
          <label>对象值 <span class="req">*</span></label>
          <input v-model="addForm.object_value" class="input" :placeholder="valuePlaceholder" />
          <div class="hint">{{ valueHint }}</div>
        </div>
        <div class="field full">
          <label>原因 <span class="req">*</span></label>
          <textarea v-model="addForm.reason" class="textarea" placeholder="写清加入名单的依据，便于后续复核"></textarea>
        </div>
        <div class="field">
          <label>有效期</label>
          <input v-model="addForm.expires_at" class="input" type="date" />
          <div class="hint">留空表示长期有效；到期后自动失效</div>
        </div>
      </div>
      <template #footer>
        <span class="left">{{ addForm.side === 'block' ? '黑名单命中会导致请求被直接拒绝' : '白名单会跳过内容检测，请确认对象可信' }}</span>
        <button class="btn" type="button" @click="addOpen = false">取消</button>
        <button class="btn primary" type="button" :disabled="saving" @click="submitAdd">保存</button>
      </template>
    </UiModal>

    <UiModal v-model="editOpen" title="编辑名单条目" :sub="editForm.entry_no ? `${editForm.entry_no} · ${label(OBJECT_LABEL, editForm.object_type)} ${editForm.object_value}` : ''">
      <div class="form-grid">
        <div class="field full">
          <label>原因 <span class="req">*</span></label>
          <textarea v-model="editForm.reason" class="textarea"></textarea>
        </div>
        <div class="field">
          <label>有效期</label>
          <input v-model="editForm.expires_at" class="input" type="date" />
          <div class="hint">留空表示长期有效</div>
        </div>
        <div class="field">
          <label>状态</label>
          <select v-model="editForm.status" class="select">
            <option value="active">生效中</option>
            <option value="revoked">已回收</option>
          </select>
          <div class="hint">置为已回收后该条目立即不再生效</div>
        </div>
      </div>
      <template #footer>
        <span class="left">修改后立即对后续请求生效</span>
        <button class="btn" type="button" @click="editOpen = false">取消</button>
        <button class="btn primary" type="button" :disabled="saving" @click="submitEdit">保存</button>
      </template>
    </UiModal>

    <UiModal v-model="confirmOpen" :title="confirmState.title" sub="移除后条目转为已回收，历史记录保留">
      <div class="stack" style="gap: 10px">
        <div v-for="(line, index) in confirmState.lines" :key="index" class="aux">{{ line }}</div>
      </div>
      <template #footer>
        <span class="left">移除立即生效，不可撤销生效状态</span>
        <button class="btn" type="button" @click="confirmOpen = false">取消</button>
        <button class="btn danger solid" type="button" :disabled="removing" @click="runRemove">移除</button>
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
import { api } from '../api/client'
import { STATUS_LABEL, formatDate, formatDateTime, label, statusTone } from '../api/format'
import { errorText, toast } from '../composables/toast'

const OBJECT_LABEL: Record<string, string> = { ip: 'IP', account: '账号', dept: '部门' }

const loading = ref(false)
const side = ref<'block' | 'allow'>('block')
const blockItems = ref<any[]>([])
const allowItems = ref<any[]>([])

const listColumns = [
  { key: 'entry_no', label: '编号', width: '84px' },
  { key: 'object_type', label: '对象类型', width: '92px' },
  { key: 'object_value', label: '值', width: '200px' },
  { key: 'reason', label: '原因' },
  { key: 'source', label: '来源', width: '160px' },
  { key: 'expires_at', label: '有效期', width: '110px' },
  { key: 'created_at', label: '创建时间', width: '140px' },
  { key: 'status', label: '状态', width: '120px' },
  { key: 'operate', label: '操作', width: '116px', align: 'action' as const }
]

const items = computed(() => (side.value === 'block' ? blockItems.value : allowItems.value))
const conflicts = computed(() => [...blockItems.value, ...allowItems.value].filter((row) => row.conflict))
const conflictText = computed(() =>
  conflicts.value.map((row) => `${OBJECT_LABEL[row.object_type] || row.object_type} · ${row.object_value}`).join('、')
)
const emptyText = computed(() =>
  side.value === 'block'
    ? '还没有黑名单条目。黑名单用于直接阻断可疑 IP、账号或部门，可在事件详情中一键加入'
    : '还没有白名单条目。白名单用于放行确定安全的 IP、账号或部门，跳过内容规则但仍记账'
)

async function loadAll() {
  loading.value = true
  try {
    const [blockData, allowData] = await Promise.all([api.get<any>('/lists?side=block'), api.get<any>('/lists?side=allow')])
    blockItems.value = blockData.items || []
    allowItems.value = allowData.items || []
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    loading.value = false
  }
}

const addOpen = ref(false)
const saving = ref(false)
const addForm = reactive({ side: 'block' as 'block' | 'allow', object_type: 'ip', object_value: '', reason: '', expires_at: '' })

const valuePlaceholder = computed(() => {
  if (addForm.object_type === 'ip') return '例如 203.0.113.42 或 10.20.0.0/16'
  if (addForm.object_type === 'account') return '例如 sunhao@corp'
  return '例如 财务部（与部门名称一致）'
})

const valueHint = computed(() => {
  if (addForm.object_type === 'ip') return '支持单个 IP 与 CIDR 网段；按请求来源 IP 判定'
  if (addForm.object_type === 'account') return '填调用账号（私钥所属人员），不含管理员登录账号'
  return '填部门名称；该部门下所有请求按此名单处理'
})

function openAdd() {
  addForm.side = side.value
  addForm.object_type = 'ip'
  addForm.object_value = ''
  addForm.reason = ''
  addForm.expires_at = ''
  addOpen.value = true
}

function endOfDay(value: string) {
  return `${value}T23:59:59+08:00`
}

async function submitAdd() {
  if (!addForm.object_value.trim()) {
    toast.bad('请填写对象值')
    return
  }
  if (!addForm.reason.trim()) {
    toast.bad('请填写加入名单的原因')
    return
  }
  saving.value = true
  try {
    const data = await api.post<any>('/lists', {
      side: addForm.side,
      object_type: addForm.object_type,
      object_value: addForm.object_value.trim(),
      reason: addForm.reason.trim(),
      expires_at: addForm.expires_at ? endOfDay(addForm.expires_at) : null
    })
    toast.ok(`已新增${addForm.side === 'block' ? '黑' : '白'}名单 ${data.entry_no}，立即生效`)
    addOpen.value = false
    side.value = addForm.side
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    saving.value = false
  }
}

const editOpen = ref(false)
const editForm = reactive({ id: '', entry_no: '', object_type: 'ip', object_value: '', reason: '', expires_at: '', status: 'active' })

function openEdit(row: any) {
  editForm.id = row.id
  editForm.entry_no = row.entry_no
  editForm.object_type = row.object_type
  editForm.object_value = row.object_value
  editForm.reason = row.reason
  editForm.expires_at = row.expires_at ? String(row.expires_at).slice(0, 10) : ''
  editForm.status = row.status
  editOpen.value = true
}

async function submitEdit() {
  if (!editForm.reason.trim()) {
    toast.bad('请填写原因')
    return
  }
  saving.value = true
  try {
    await api.patch<any>(`/lists/${editForm.id}`, {
      reason: editForm.reason.trim(),
      expires_at: editForm.expires_at ? endOfDay(editForm.expires_at) : null,
      status: editForm.status
    })
    toast.ok(`名单 ${editForm.entry_no} 已保存`)
    editOpen.value = false
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    saving.value = false
  }
}

const confirmOpen = ref(false)
const removing = ref(false)
const confirmState = reactive({ title: '', lines: [] as string[] })
const removeTarget = ref<any>(null)

function askRemove(row: any) {
  removeTarget.value = row
  confirmState.title = `移除 ${row.entry_no}？`
  confirmState.lines = [
    `${OBJECT_LABEL[row.object_type] || row.object_type} ${row.object_value} 将不再按此名单处理。`,
    '条目状态转为已回收，历史记录与操作记录保留。',
    '若该对象同时存在于另一侧名单，移除后冲突提示自动消失。'
  ]
  confirmOpen.value = true
}

async function runRemove() {
  if (!removeTarget.value) return
  removing.value = true
  try {
    await api.del<any>(`/lists/${removeTarget.value.id}`)
    toast.ok(`名单 ${removeTarget.value.entry_no} 已移除`)
    confirmOpen.value = false
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    removing.value = false
  }
}

onMounted(() => loadAll())
</script>
