<template>
  <div class="page">
    <UiPageHead
      title="组织与人员"
      sub="人员是档案不是登录账号，部门随人员；停用人员时可选择联动回收其名下私钥，停用后不再出现在发放候选列表。"
    >
      <template #actions>
        <button class="btn sm" type="button" :disabled="loading" @click="loadAll">刷新</button>
      </template>
    </UiPageHead>

    <div class="grid g13">
      <div class="card">
        <div class="card-head">
          <div>
            <div class="card-title">部门</div>
            <div class="card-desc">共 {{ formatInt(departments.length) }} 个部门</div>
          </div>
          <div class="extra">
            <button class="btn xs" type="button" @click="openCreateDept">新增部门</button>
          </div>
        </div>
        <div class="card-body">
          <div v-if="!departments.length" class="aux-3">还没有部门，先新增部门再建人员台账。</div>
          <div v-else class="stack" style="gap: 14px">
            <div v-for="dept in departments" :key="dept.id" class="row" style="align-items: flex-start">
              <div class="grow">
                <div style="font-size: 13.5px">{{ dept.code }} · {{ dept.name }}</div>
                <div class="aux-3">{{ formatInt(dept.member_count) }} 人 · {{ formatInt(dept.key_count) }} 把私钥</div>
              </div>
              <button class="link muted" type="button" @click="openRenameDept(dept)">重命名</button>
              <button class="link danger" type="button" @click="askDeleteDept(dept)">删除</button>
            </div>
          </div>
        </div>
        <div class="card-foot">部门总额与计量单位在「额度与限额」调整。</div>
      </div>

      <div class="card">
        <div class="card-head">
          <div>
            <div class="card-title">人员</div>
            <div class="card-desc">共 {{ formatInt(members.length) }} 人 · 在职 {{ formatInt(activeCount) }} 人</div>
          </div>
          <div class="extra">
            <button class="btn sm primary" type="button" @click="openCreateMember">新增人员</button>
          </div>
        </div>
        <div class="filter-bar" style="padding: 18px 24px 0">
          <div class="search">
            <input
              v-model="filters.q"
              class="input"
              type="search"
              placeholder="搜索姓名 / 工号 / 账号"
              style="max-width: 240px"
              @input="onSearchInput"
              @keyup.enter="loadMembers"
            />
          </div>
          <select v-model="filters.dept_id" class="select" @change="loadMembers">
            <option value="">全部部门</option>
            <option v-for="dept in departments" :key="dept.id" :value="dept.id">{{ dept.name }}</option>
          </select>
          <button class="link muted" type="button" @click="resetFilters">重置</button>
        </div>
        <div class="card-body tight">
          <UiTable :columns="memberColumns" :rows="members" :loading="loading" empty="没有符合条件的人员，调整筛选或新增人员">
            <template #cell-employee_no="{ row }">
              <div class="cell-2">
                <span class="mono">{{ row.employee_no }}</span>
                <span class="s ell">{{ row.account_id }}</span>
              </div>
            </template>
            <template #cell-status="{ row }">
              <div class="tag-list">
                <UiBadge :text="label(MEMBER_STATUS_LABEL, row.status)" :tone="statusTone(row.status)" dot />
                <UiBadge v-if="row.risk_flag" text="私钥保留" tone="warn" />
              </div>
            </template>
            <template #cell-key_count="{ row }">{{ formatInt(row.key_count) }}</template>
            <template #cell-usage="{ row }">{{ formatInt(row.usage) }}</template>
            <template #cell-action="{ row }">
              <div class="actions" style="justify-content: flex-end">
                <button class="link" type="button" @click="openDetail(row)">详情</button>
                <button v-if="row.status === 'active'" class="link" type="button" @click="goIssue">发放私钥</button>
                <button v-if="row.status === 'active'" class="link danger" type="button" @click="askDisable(row)">停用</button>
                <button v-else class="link" type="button" @click="enableMember(row)">恢复</button>
              </div>
            </template>
          </UiTable>
        </div>
        <div class="card-foot">本月用量为该人员名下私钥已用额度之和；停用人员的历史调用与额度记录保留。</div>
      </div>
    </div>

    <UiNotice title="组织规则">
      人员是档案不是登录账号，只用来归属私钥与调用；部门随人员，人员调岗后其私钥的部门归属同步变化；停用人员默认联动回收全部私钥（后续调用返回 401），选择仅停用档案时私钥保留并标记风险。
    </UiNotice>

    <!-- 新增部门 -->
    <UiModal v-model="createDeptOpen" title="新增部门" sub="部门编码创建后不可修改，用于私钥与额度归属" size="md">
      <div class="form-grid">
        <div class="field">
          <label>部门编码 <span class="req">*</span></label>
          <input v-model="deptForm.code" class="input" placeholder="例如 D03" />
        </div>
        <div class="field">
          <label>部门名称 <span class="req">*</span></label>
          <input v-model="deptForm.name" class="input" placeholder="例如 交付部" />
        </div>
        <div class="field">
          <label>上级部门</label>
          <select v-model="deptForm.parent_id" class="select">
            <option value="">无（一级部门）</option>
            <option v-for="dept in departments" :key="dept.id" :value="dept.id">{{ dept.name }}（{{ dept.code }}）</option>
          </select>
        </div>
        <div class="field">
          <label>计量单位</label>
          <select v-model="deptForm.budget_unit" class="select">
            <option value="token">token</option>
            <option value="request">次数（request）</option>
          </select>
        </div>
        <div class="field">
          <label>月度总额</label>
          <input v-model.number="deptForm.monthly_budget" class="input" type="number" min="0" />
          <span class="hint">按自然月重置，可后续在「额度与限额」调整。</span>
        </div>
      </div>
      <template #footer>
        <span class="left">部门下仍有人员或私钥时不能删除</span>
        <button class="btn" type="button" @click="createDeptOpen = false">取消</button>
        <button class="btn primary" type="button" :disabled="saving" @click="submitDept">创建</button>
      </template>
    </UiModal>

    <!-- 重命名部门 -->
    <UiModal v-model="renameDeptOpen" title="重命名部门" :sub="renameTarget ? `${renameTarget.code}` : ''">
      <div class="field">
        <label>部门名称 <span class="req">*</span></label>
        <input v-model="renameForm.name" class="input" placeholder="部门名称" />
      </div>
      <template #footer>
        <span class="left">编码保持不变</span>
        <button class="btn" type="button" @click="renameDeptOpen = false">取消</button>
        <button class="btn primary" type="button" :disabled="saving" @click="submitRenameDept">保存</button>
      </template>
    </UiModal>

    <!-- 删除部门 -->
    <UiModal v-model="deleteDeptOpen" title="删除部门" :sub="deleteTarget ? `${deleteTarget.name}（${deleteTarget.code}）` : ''">
      <div class="stack" style="gap: 16px">
        <UiNotice tone="danger" title="删除后不可恢复">
          部门下仍有人员或私钥时无法删除，请先把人员调整到其他部门并回收其私钥。
        </UiNotice>
        <div class="aux-3">
          当前该部门有 {{ formatInt(deleteTarget?.member_count) }} 名人员、{{ formatInt(deleteTarget?.key_count) }} 把私钥。
        </div>
      </div>
      <template #footer>
        <span class="left">删除动作会写入操作记录</span>
        <button class="btn" type="button" @click="deleteDeptOpen = false">取消</button>
        <button class="btn danger solid" type="button" :disabled="saving" @click="submitDeleteDept">确认删除</button>
      </template>
    </UiModal>

    <!-- 新增人员 -->
    <UiModal v-model="createMemberOpen" title="新增人员" sub="人员是档案不是登录账号，用于归属私钥与调用" size="md">
      <div class="form-grid">
        <div class="field">
          <label>工号 <span class="req">*</span></label>
          <input v-model="memberForm.employee_no" class="input" placeholder="例如 E1024" />
        </div>
        <div class="field">
          <label>姓名 <span class="req">*</span></label>
          <input v-model="memberForm.name" class="input" placeholder="例如 王敏" />
        </div>
        <div class="field">
          <label>部门 <span class="req">*</span></label>
          <select v-model="memberForm.dept_id" class="select">
            <option value="">请选择部门</option>
            <option v-for="dept in departments" :key="dept.id" :value="dept.id">{{ dept.name }}</option>
          </select>
        </div>
        <div class="field">
          <label>调用主体账号</label>
          <input v-model="memberForm.account_id" class="input" placeholder="留空按工号自动生成" />
          <span class="hint">用于调用明细里的主体标识，需全站唯一。</span>
        </div>
      </div>
      <template #footer>
        <span class="left">工号全站唯一</span>
        <button class="btn" type="button" @click="createMemberOpen = false">取消</button>
        <button class="btn primary" type="button" :disabled="saving" @click="submitMember">创建</button>
      </template>
    </UiModal>

    <!-- 停用人员 -->
    <UiModal v-model="disableOpen" title="停用人员" :sub="disableTarget ? `${disableTarget.name}（${disableTarget.employee_no}）· ${disableTarget.dept_name}` : ''" size="md">
      <div class="stack" style="gap: 16px">
        <UiNotice tone="warn" title="停用后该人员不再出现在发放候选列表">
          历史调用、额度与操作记录都会保留；恢复档案可撤销停用。
        </UiNotice>
        <div class="radio-row">
          <label class="radio-card" :class="{ on: disableMode === 'revoke_keys' }" style="flex: 1">
            <input v-model="disableMode" type="radio" value="revoke_keys" />
            <span>
              <span class="rc-t">回收其全部私钥（默认）</span>
              <span class="rc-s">名下 {{ formatInt(disableTarget?.key_count) }} 把私钥立即失效，后续调用返回 401。</span>
            </span>
          </label>
          <label class="radio-card" :class="{ on: disableMode === 'profile_only' }" style="flex: 1">
            <input v-model="disableMode" type="radio" value="profile_only" />
            <span>
              <span class="rc-t">仅停用档案</span>
              <span class="rc-s">私钥保留可用，并在人员列表标记风险，需人工跟进回收。</span>
            </span>
          </label>
        </div>
      </div>
      <template #footer>
        <span class="left">停用动作会写入操作记录</span>
        <button class="btn" type="button" @click="disableOpen = false">取消</button>
        <button class="btn danger solid" type="button" :disabled="saving" @click="submitDisable">确认停用</button>
      </template>
    </UiModal>

    <!-- 人员详情 -->
    <UiModal v-model="detailOpen" title="人员详情" :sub="detail ? `${detail.name}（${detail.employee_no}）` : ''" size="md">
      <div v-if="detail" class="stack" style="gap: 20px">
        <div class="meta-grid">
          <div class="meta"><span class="m-k">姓名</span><span class="m-v">{{ detail.name }}</span></div>
          <div class="meta"><span class="m-k">工号</span><span class="m-v mono">{{ detail.employee_no }}</span></div>
          <div class="meta"><span class="m-k">调用主体账号</span><span class="m-v">{{ detail.account_id }}</span></div>
          <div class="meta"><span class="m-k">部门</span><span class="m-v">{{ detail.dept_name }}{{ detail.dept_code ? `（${detail.dept_code}）` : '' }}</span></div>
          <div class="meta"><span class="m-k">状态</span><span class="m-v">{{ label(MEMBER_STATUS_LABEL, detail.status) }}</span></div>
          <div class="meta"><span class="m-k">私钥数</span><span class="m-v">{{ formatInt(detail.key_count) }}</span></div>
          <div class="meta"><span class="m-k">本月用量</span><span class="m-v">{{ formatInt(detail.usage) }}</span></div>
          <div class="meta"><span class="m-k">风险标记</span><span class="m-v">{{ detail.risk_flag ? '私钥保留（停用未回收）' : '无' }}</span></div>
          <div class="meta"><span class="m-k">离职时间</span><span class="m-v">{{ formatDateTime(detail.departed_at) }}</span></div>
          <div class="meta"><span class="m-k">备注</span><span class="m-v">{{ detail.remark || '—' }}</span></div>
        </div>
        <div class="aux-3">本月用量为该人员名下私钥已用额度之和；私钥明细请到「私钥管理」按人员筛选。</div>
      </div>
      <template #footer>
        <button class="btn" type="button" @click="detailOpen = false">关闭</button>
        <button class="btn primary" type="button" @click="goIssue">去发放私钥</button>
      </template>
    </UiModal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import UiPageHead from '../components/UiPageHead.vue'
import UiBadge from '../components/UiBadge.vue'
import UiNotice from '../components/UiNotice.vue'
import UiTable from '../components/UiTable.vue'
import UiModal from '../components/UiModal.vue'
import { api, query } from '../api/client'
import { formatDateTime, formatInt, label, statusTone } from '../api/format'
import { errorText, toast } from '../composables/toast'

const router = useRouter()

const MEMBER_STATUS_LABEL: Record<string, string> = { active: '在职', inactive: '已停用' }

const loading = ref(false)
const saving = ref(false)
const departments = ref<any[]>([])
const members = ref<any[]>([])
const filters = reactive({ dept_id: '', q: '' })

const activeCount = computed(() => members.value.filter((member) => member.status === 'active').length)

const memberColumns = [
  { key: 'name', label: '姓名', width: '15%' },
  { key: 'employee_no', label: '工号 / 账号', width: '18%' },
  { key: 'dept_name', label: '部门', width: '12%' },
  { key: 'status', label: '状态', width: '13%' },
  { key: 'key_count', label: '私钥数', width: '8%', align: 'right' as const },
  { key: 'usage', label: '本月用量', width: '10%', align: 'right' as const },
  { key: 'action', label: '操作', align: 'action' as const }
]

let searchTimer = 0
function onSearchInput() {
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(loadMembers, 280)
}

function resetFilters() {
  filters.q = ''
  filters.dept_id = ''
  loadMembers()
}

async function loadDepartments() {
  try {
    const data = await api.get<any>('/departments')
    departments.value = data.items || []
  } catch (error) {
    toast.bad(errorText(error))
  }
}

async function loadMembers() {
  loading.value = true
  try {
    const data = await api.get<any>(`/members${query({ dept_id: filters.dept_id, q: filters.q })}`)
    members.value = data.items || []
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    loading.value = false
  }
}

async function loadAll() {
  await Promise.all([loadDepartments(), loadMembers()])
}

/* ---------------- 部门 ---------------- */
const createDeptOpen = ref(false)
const deptForm = reactive({ code: '', name: '', parent_id: '', monthly_budget: 0, budget_unit: 'token' })

function openCreateDept() {
  deptForm.code = ''
  deptForm.name = ''
  deptForm.parent_id = ''
  deptForm.monthly_budget = 0
  deptForm.budget_unit = 'token'
  createDeptOpen.value = true
}

async function submitDept() {
  if (!deptForm.code.trim() || !deptForm.name.trim()) {
    toast.bad('部门编码与名称必填')
    return
  }
  saving.value = true
  try {
    const created = await api.post<any>('/departments', {
      code: deptForm.code.trim(),
      name: deptForm.name.trim(),
      parent_id: deptForm.parent_id || undefined,
      monthly_budget: Number(deptForm.monthly_budget) || 0,
      budget_unit: deptForm.budget_unit
    })
    toast.ok(`部门 ${created.name} 已创建`)
    createDeptOpen.value = false
    await loadDepartments()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    saving.value = false
  }
}

const renameDeptOpen = ref(false)
const renameTarget = ref<any>(null)
const renameForm = reactive({ name: '' })

function openRenameDept(dept: any) {
  renameTarget.value = dept
  renameForm.name = dept.name
  renameDeptOpen.value = true
}

async function submitRenameDept() {
  if (!renameTarget.value) return
  if (!renameForm.name.trim()) {
    toast.bad('部门名称必填')
    return
  }
  saving.value = true
  try {
    await api.patch<any>(`/departments/${renameTarget.value.id}`, { name: renameForm.name.trim() })
    toast.ok('部门名称已更新')
    renameDeptOpen.value = false
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    saving.value = false
  }
}

const deleteDeptOpen = ref(false)
const deleteTarget = ref<any>(null)

function askDeleteDept(dept: any) {
  deleteTarget.value = dept
  deleteDeptOpen.value = true
}

async function submitDeleteDept() {
  if (!deleteTarget.value) return
  saving.value = true
  try {
    await api.del<any>(`/departments/${deleteTarget.value.id}`)
    toast.ok(`部门 ${deleteTarget.value.name} 已删除`)
    deleteDeptOpen.value = false
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    saving.value = false
  }
}

/* ---------------- 人员 ---------------- */
const createMemberOpen = ref(false)
const memberForm = reactive({ employee_no: '', name: '', dept_id: '', account_id: '' })

function openCreateMember() {
  memberForm.employee_no = ''
  memberForm.name = ''
  memberForm.dept_id = filters.dept_id || ''
  memberForm.account_id = ''
  createMemberOpen.value = true
}

async function submitMember() {
  if (!memberForm.employee_no.trim() || !memberForm.name.trim() || !memberForm.dept_id) {
    toast.bad('工号、姓名与部门必填')
    return
  }
  saving.value = true
  try {
    const created = await api.post<any>('/members', {
      employee_no: memberForm.employee_no.trim(),
      name: memberForm.name.trim(),
      dept_id: memberForm.dept_id,
      account_id: memberForm.account_id.trim() || undefined
    })
    toast.ok(`人员 ${created.name} 已建档`)
    createMemberOpen.value = false
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    saving.value = false
  }
}

const disableOpen = ref(false)
const disableTarget = ref<any>(null)
const disableMode = ref<'revoke_keys' | 'profile_only'>('revoke_keys')

function askDisable(member: any) {
  disableTarget.value = member
  disableMode.value = 'revoke_keys'
  disableOpen.value = true
}

async function submitDisable() {
  if (!disableTarget.value) return
  saving.value = true
  try {
    const result = await api.post<any>(`/members/${disableTarget.value.id}/disable`, { mode: disableMode.value })
    toast.ok(
      result.mode === 'revoke_keys'
        ? `已停用 ${disableTarget.value.name}，回收 ${formatInt(result.revoked_keys)} 把私钥`
        : `已停用 ${disableTarget.value.name}，私钥保留并标记风险`
    )
    disableOpen.value = false
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    saving.value = false
  }
}

async function enableMember(member: any) {
  try {
    await api.post<any>(`/members/${member.id}/enable`)
    toast.ok(`人员 ${member.name} 已恢复`)
    await loadAll()
  } catch (error) {
    toast.bad(errorText(error))
  }
}

const detailOpen = ref(false)
const detail = ref<any>(null)

function openDetail(member: any) {
  detail.value = member
  detailOpen.value = true
}

function goIssue() {
  router.push('/keys')
}

onMounted(loadAll)
onUnmounted(() => window.clearTimeout(searchTimer))
</script>
