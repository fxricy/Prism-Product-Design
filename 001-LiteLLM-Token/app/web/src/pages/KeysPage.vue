<template>
  <div class="page">
    <UiPageHead
      title="私钥管理"
      sub="私钥按「一人一用途」发放：明文只在发放时展示一次，库内仅保留末四位与 SHA-256 摘要。停用、过期、额度耗尽或封禁中的私钥不会转发到上游。"
    >
      <template #actions>
        <button class="btn sm" type="button" :disabled="loading" @click="loadAll">刷新</button>
        <button class="btn primary sm" type="button" @click="openIssue">发放私钥</button>
      </template>
    </UiPageHead>

    <UiNotice v-if="bannedKeys.length" tone="warn" title="有私钥处于会话封禁中">
      <span v-for="(item, index) in bannedKeys" :key="item.id">
        <span v-if="index > 0">；</span>{{ item.key_alias }}（{{ item.member_name }}）剩 {{ item.ban.remaining_minutes }} 分
      </span>
      <template #actions>
        <router-link class="btn sm" to="/events?tab=bans">查看封禁会话</router-link>
      </template>
    </UiNotice>

    <div class="card">
      <div class="card-head">
        <div>
          <div class="card-title">私钥列表</div>
          <div class="card-desc">共 {{ formatInt(rows.length) }} 把 · 在用 {{ formatInt(activeCount) }} 把 · 封禁中 {{ formatInt(bannedKeys.length) }} 把</div>
        </div>
        <div class="extra">
          <div class="filter-bar">
            <div class="search">
              <input
                v-model="filters.q"
                class="input"
                type="search"
                placeholder="搜索别名 / 姓名 / 工号 / 用途"
                style="max-width: 232px"
                @input="onSearchInput"
                @keyup.enter="loadKeys"
              />
            </div>
            <select v-model="filters.dept_id" class="select" @change="loadKeys">
              <option value="">全部部门</option>
              <option v-for="dept in departments" :key="dept.id" :value="dept.id">{{ dept.name }}</option>
            </select>
            <select v-model="filters.status" class="select" @change="loadKeys">
              <option value="">全部状态</option>
              <option v-for="item in KEY_STATUS_OPTIONS" :key="item" :value="item">{{ label(KEY_STATUS_LABEL, item) }}</option>
            </select>
            <select v-model="filters.model" class="select" @change="loadKeys">
              <option value="">全部模型</option>
              <option v-for="model in models" :key="model.public_name" :value="model.public_name">{{ model.public_name }}</option>
            </select>
            <button class="btn xs" type="button" @click="resetFilters">重置</button>
          </div>
        </div>
      </div>
      <div class="card-body tight">
        <UiTable :columns="columns" :rows="rows" :loading="loading" empty="没有符合条件的私钥，调整筛选条件或发放新私钥">
          <template #cell-key_alias="{ row }">
            <div class="cell-2">
              <span class="mono">{{ row.key_alias }}</span>
              <span class="s mono">sk-****{{ row.secret_last4 }}</span>
            </div>
          </template>
          <template #cell-member_name="{ row }">
            <div class="cell-2">
              <span class="ell">{{ row.member_name }}</span>
              <span class="s ell">{{ row.dept_name }} · {{ row.employee_no }}</span>
            </div>
          </template>
          <template #cell-purpose="{ row }">
            <span class="ell" :title="row.purpose">{{ row.purpose }}</span>
          </template>
          <template #cell-allowed_models="{ row }">
            <div class="tag-list">
              <UiBadge v-for="model in (row.allowed_models || []).slice(0, 2)" :key="model" :text="model" tone="plain" />
              <span v-if="(row.allowed_models || []).length > 2" class="aux-3">+{{ row.allowed_models.length - 2 }}</span>
            </div>
          </template>
          <template #cell-quota_used="{ row }">
            <div class="stack" style="gap: 4px">
              <div class="meter-line">
                <span class="meter" :class="ratioTone(quotaRatio(row))"><i :style="{ width: `${Math.min(100, quotaRatio(row) * 100)}%` }"></i></span>
                <span class="v">{{ formatPercent(quotaRatio(row), 0) }}</span>
              </div>
              <span class="aux-3">{{ formatInt(row.quota_used) }} / {{ formatInt(row.quota_limit) }} {{ unitText(row.quota_unit) }}</span>
            </div>
          </template>
          <template #cell-expires_at="{ row }">
            <div class="cell-2">
              <span>{{ formatDate(row.expires_at) }}</span>
              <span class="s">{{ expireHint(row) }}</span>
            </div>
          </template>
          <template #cell-status="{ row }">
            <UiBadge v-if="row.ban" :text="`封禁中 · 剩 ${row.ban.remaining_minutes} 分`" tone="bad" dot />
            <UiBadge v-else :text="label(KEY_STATUS_LABEL, row.status)" :tone="statusTone(row.status)" dot />
          </template>
          <template #cell-action="{ row }">
            <div class="actions" style="justify-content: flex-end">
              <button class="link" type="button" @click="openDetail(row)">详情</button>
              <button class="link" type="button" @click="openGuide(row)">指引</button>
              <button v-if="row.status !== 'revoked'" class="link" type="button" @click="openRenew(row)">续期</button>
              <button v-if="row.status !== 'revoked'" class="link danger" type="button" @click="askRevoke(row)">回收</button>
            </div>
          </template>
        </UiTable>
      </div>
      <div class="card-foot">当前页共 {{ formatInt(rows.length) }} 把私钥，按发放时间倒序排列。</div>
    </div>

    <UiNotice title="私钥接入约定">
      一把私钥对应一个人一个用途，不共享、不跨项目复用；明文私钥只在发放抽屉中展示一次，之后仅显示末四位；回收、人员停用或到期后请求返回 401（invalid_key），额度用尽返回 429（quota_key / quota_dept），额度按自然月自动重置。
    </UiNotice>

    <!-- 发放私钥 -->
    <UiModal v-model="issueOpen" title="发放私钥" sub="一人一用途；发放成功后立即展示明文与接入指引" size="lg">
      <div class="form-grid">
        <div class="field">
          <label>人员 <span class="req">*</span></label>
          <div class="row">
            <select v-model="issueForm.member_id" class="select"><option value="">请选择在职人员</option>
              <option v-for="member in activeMembers" :key="member.id" :value="member.id">{{ member.name }}（{{ member.employee_no }}）· {{ member.dept_name }}</option>
            </select>
          </div>
          <span class="hint">
            没有目标人员？<button class="link" type="button" @click="toggleInlineMember">{{ showInlineMember ? '收起新建' : '新建人员' }}</button>
          </span>
        </div>
        <div class="field">
          <label>所属部门</label>
          <input class="input" :value="selectedMember?.dept_name || ''" placeholder="随人员所属部门，不可单独修改" disabled />
          <span class="hint">部门随人员，调整部门请到「组织与人员」。</span>
        </div>

        <div v-if="showInlineMember" class="full form-section">
          <h3>新建人员档案</h3>
          <div class="fs-desc">人员是档案不是登录账号；建档后自动选中该人员。</div>
          <div class="form-grid">
            <div class="field">
              <label>工号 <span class="req">*</span></label>
              <input v-model="inlineMember.employee_no" class="input" placeholder="例如 E1024" />
            </div>
            <div class="field">
              <label>姓名 <span class="req">*</span></label>
              <input v-model="inlineMember.name" class="input" placeholder="例如 王敏" />
            </div>
            <div class="field">
              <label>部门 <span class="req">*</span></label>
              <select v-model="inlineMember.dept_id" class="select">
                <option value="">请选择部门</option>
                <option v-for="dept in departments" :key="dept.id" :value="dept.id">{{ dept.name }}</option>
              </select>
            </div>
          </div>
          <div class="row" style="margin-top: 16px">
            <button class="btn sm primary" type="button" :disabled="creatingMember" @click="createInlineMember">建档并选中</button>
            <button class="btn sm" type="button" @click="showInlineMember = false">取消</button>
          </div>
        </div>

        <div class="field full">
          <label>用途 <span class="req">*</span></label>
          <input v-model="issueForm.purpose" class="input" placeholder="例如：周报生成助手 / 客服知识库问答 / 数据清洗脚本" />
          <span class="hint">用途用于区分同一人员的不同私钥，回收与排查时按用途定位。</span>
        </div>

        <div class="field full">
          <label>可用模型 <span class="req">*</span></label>
          <div class="row-wrap" style="gap: 8px 18px">
            <label v-for="model in models" :key="model.public_name" class="checkbox">
              <input v-model="issueForm.allowed_models" type="checkbox" :value="model.public_name" />
              <span>{{ model.public_name }}</span>
              <span v-if="model.status !== 'active'" class="aux-3">通道未启用</span>
            </label>
          </div>
          <span v-if="!models.length" class="hint">没有可选模型，请先在「模型与价目」配置模型通道。</span>
          <span v-else class="hint">只勾选该用途真实需要的模型，模型越权会返回 403。</span>
        </div>

        <div class="field">
          <label>配额单位 <span class="req">*</span></label>
          <select v-model="issueForm.quota_unit" class="select">
            <option value="token">token</option>
            <option value="request">次数（request）</option>
          </select>
        </div>
        <div class="field">
          <label>配额额度 <span class="req">*</span></label>
          <input v-model.number="issueForm.quota_limit" class="input" type="number" min="1" />
          <span class="hint">按自然月重置，超出后返回 429 quota_key。</span>
        </div>

        <div class="field">
          <label>有效期 <span class="req">*</span></label>
          <input v-model="issueForm.expires_at" class="input" type="date" />
        </div>
        <div class="field">
          <label>最大并发</label>
          <input v-model.number="issueForm.max_concurrency" class="input" type="number" min="1" />
        </div>

        <div class="field">
          <label>RPM（次/分钟）</label>
          <input v-model.number="issueForm.rpm" class="input" type="number" min="1" />
        </div>
        <div class="field">
          <label>TPM（token/分钟）</label>
          <input v-model.number="issueForm.tpm" class="input" type="number" min="1" />
        </div>
      </div>

      <template #footer>
        <span class="left">提交后明文私钥只出现一次，请立即复制并交付使用人。</span>
        <button class="btn" type="button" @click="issueOpen = false">取消</button>
        <button class="btn primary" type="button" :disabled="issuing" @click="submitIssue">生成私钥</button>
      </template>
    </UiModal>

    <!-- 接入指引 -->
    <UiDrawer v-model="guideOpen" title="接入指引" :sub="guide ? `${guide.key_alias} · 用途：${guide.purpose}` : '正在读取接入参数'">
      <div v-if="guideLoading" class="loading">加载中…</div>
      <template v-else-if="guide">
        <div class="drawer-section">
          <h3>私钥明文</h3>
          <div class="code-box">{{ guideSecret || `sk-****${guide.secret_last4}` }}</div>
          <div class="row" style="margin-top: 12px">
            <button class="btn sm" type="button" :disabled="!guideSecret" @click="copy(guideSecret)">复制明文</button>
            <span class="aux-3">{{ guideSecret ? '明文仅本次发放可见，关闭后只能看到末四位。' : '明文只在发放时展示一次，当前仅显示末四位。' }}</span>
          </div>
        </div>

        <div class="drawer-section">
          <h3>接入参数</h3>
          <table class="kv-table">
            <tbody>
              <tr>
                <td>Base URL</td>
                <td><span class="mono">{{ guide.base_url }}</span></td>
              </tr>
              <tr>
                <td>可用模型</td>
                <td>
                  <div class="tag-list">
                    <UiBadge v-for="model in guide.allowed_models" :key="model" :text="model" tone="brand" />
                  </div>
                </td>
              </tr>
              <tr>
                <td>配额</td>
                <td>{{ formatInt(guide.quota?.used) }} / {{ formatInt(guide.quota?.limit) }} {{ unitText(guide.quota?.unit) }}（按自然月重置）</td>
              </tr>
              <tr>
                <td>有效期</td>
                <td>{{ formatDate(guide.expires_at) }}</td>
              </tr>
              <tr>
                <td>限流</td>
                <td>RPM {{ formatInt(guide.limits?.rpm) }} · TPM {{ formatInt(guide.limits?.tpm) }} · 并发 {{ formatInt(guide.limits?.max_concurrency) }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="drawer-section">
          <h3>调用示例</h3>
          <div class="stack" style="gap: 14px">
            <div>
              <div class="row" style="margin-bottom: 8px">
                <span class="aux">cURL</span>
                <span class="spacer"></span>
                <button class="btn xs" type="button" @click="copy(guide.examples?.curl, 'cURL 示例')">复制</button>
              </div>
              <div class="code-box">{{ guide.examples?.curl }}</div>
            </div>
            <div>
              <div class="row" style="margin-bottom: 8px">
                <span class="aux">Python（OpenAI SDK）</span>
                <span class="spacer"></span>
                <button class="btn xs" type="button" @click="copy(guide.examples?.python, 'Python 示例')">复制</button>
              </div>
              <div class="code-box">{{ guide.examples?.python }}</div>
            </div>
          </div>
          <div class="aux-3" style="margin-top: 10px">示例中的 sk-****{{ guide.secret_last4 }} 需替换为完整明文私钥；请求建议固定携带 X-Session-Id。</div>
        </div>

        <div class="drawer-section">
          <h3>错误码</h3>
          <div class="stack" style="gap: 10px">
            <div v-for="item in guide.error_codes" :key="`${item.http}-${item.code}`" class="row" style="gap: 10px">
              <UiBadge :text="String(item.http)" :tone="item.http === 401 ? 'bad' : item.http === 429 ? 'warn' : 'plain'" />
              <span class="mono">{{ item.code }}</span>
              <span class="aux grow">{{ item.message }}</span>
            </div>
          </div>
        </div>
      </template>
      <template #footer>
        <span class="left">明文私钥只在此抽屉展示一次</span>
        <button class="btn" type="button" @click="guideOpen = false">关闭</button>
      </template>
    </UiDrawer>

    <!-- 续期 -->
    <UiModal
      v-model="renewOpen"
      title="续期与额度"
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
          <div class="fs-desc">把已用额度清零并切换到当前自然月；额度耗尽（exhausted）状态恢复为在用。</div>
          <label class="checkbox"><input v-model="renewForm.reset_quota" type="checkbox" /><span>重置已用额度</span></label>
          <div class="aux-3" style="margin-top: 6px">当前已用 {{ formatInt(renewTarget?.quota_used) }} / {{ formatInt(renewTarget?.quota_limit) }} {{ unitText(renewTarget?.quota_unit) }}</div>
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
        <span class="left">至少选择一种续期方式</span>
        <button class="btn" type="button" @click="renewOpen = false">取消</button>
        <button class="btn primary" type="button" :disabled="renewing" @click="submitRenew">提交续期</button>
      </template>
    </UiModal>

    <!-- 回收 -->
    <UiModal
      v-model="revokeOpen"
      title="回收私钥"
      :sub="revokeTarget ? `${revokeTarget.key_alias} · ${revokeTarget.member_name}（${revokeTarget.dept_name}）` : ''"
      size="md"
    >
      <div class="stack" style="gap: 16px">
        <UiNotice tone="danger" title="回收后立即失效">
          该私钥的后续调用会直接返回 401，且无法恢复；如需继续使用请重新发放。
        </UiNotice>
        <div class="field">
          <label>回收原因 <span class="req">*</span></label>
          <textarea v-model="revokeReason" class="textarea" placeholder="例如：人员转岗、项目结束、疑似泄露"></textarea>
        </div>
      </div>
      <template #footer>
        <span class="left">回收动作会写入操作记录</span>
        <button class="btn" type="button" @click="revokeOpen = false">取消</button>
        <button class="btn danger solid" type="button" :disabled="revoking" @click="submitRevoke">确认回收</button>
      </template>
    </UiModal>

    <!-- 详情 -->
    <UiModal v-model="detailOpen" title="私钥详情" :sub="detail?.key_alias || ''" size="md">
      <div v-if="detailLoading" class="loading">加载中…</div>
      <template v-else-if="detail">
        <div class="meta-grid">
          <div class="meta"><span class="m-k">私钥别名</span><span class="m-v mono">{{ detail.key_alias }}</span></div>
          <div class="meta"><span class="m-k">末四位</span><span class="m-v mono">sk-****{{ detail.secret_last4 }}</span></div>
          <div class="meta"><span class="m-k">人员</span><span class="m-v">{{ detail.member_name }}（{{ detail.employee_no }}）</span></div>
          <div class="meta"><span class="m-k">部门</span><span class="m-v">{{ detail.dept_name }}</span></div>
          <div class="meta"><span class="m-k">用途</span><span class="m-v">{{ detail.purpose }}</span></div>
          <div class="meta"><span class="m-k">状态</span><span class="m-v">{{ label(KEY_STATUS_LABEL, detail.status) }}</span></div>
          <div class="meta"><span class="m-k">配额</span><span class="m-v">{{ formatInt(detail.quota_used) }} / {{ formatInt(detail.quota_limit) }} {{ unitText(detail.quota_unit) }}</span></div>
          <div class="meta"><span class="m-k">剩余额度</span><span class="m-v">{{ formatInt(detail.quota_remaining) }} {{ unitText(detail.quota_unit) }}</span></div>
          <div class="meta"><span class="m-k">有效期</span><span class="m-v">{{ formatDate(detail.expires_at) }}（{{ expireHint(detail) }}）</span></div>
          <div class="meta"><span class="m-k">限流</span><span class="m-v">RPM {{ formatInt(detail.rpm) }} · TPM {{ formatInt(detail.tpm) }} · 并发 {{ formatInt(detail.max_concurrency) }}</span></div>
          <div class="meta"><span class="m-k">发放时间</span><span class="m-v">{{ formatDateTime(detail.created_at) }}</span></div>
          <div class="meta"><span class="m-k">回收时间</span><span class="m-v">{{ formatDateTime(detail.revoked_at) }}</span></div>
        </div>

        <div class="drawer-section" style="margin-top: 22px">
          <h3>可用模型</h3>
          <div class="tag-list">
            <UiBadge v-for="model in detail.allowed_models || []" :key="model" :text="model" tone="plain" />
          </div>
        </div>

        <div class="drawer-section">
          <h3>近 30 日用量</h3>
          <div class="meta-grid">
            <div class="meta"><span class="m-k">调用次数</span><span class="m-v">{{ formatInt(detail.usage_30d?.calls) }}</span></div>
            <div class="meta"><span class="m-k">token 总量</span><span class="m-v">{{ formatInt(detail.usage_30d?.tokens) }}</span></div>
            <div class="meta"><span class="m-k">成本</span><span class="m-v">¥ {{ formatCost(detail.usage_30d?.cost) }}</span></div>
            <div class="meta"><span class="m-k">本月周期</span><span class="m-v">{{ detail.period || '—' }}</span></div>
          </div>
        </div>
      </template>
      <template #footer>
        <span class="left">明文不可再次查看，只能重发新私钥</span>
        <button class="btn" type="button" @click="detailOpen = false">关闭</button>
        <button class="btn sm" type="button" :disabled="!detail" @click="openGuide(detail)">接入指引</button>
      </template>
    </UiModal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import UiPageHead from '../components/UiPageHead.vue'
import UiBadge from '../components/UiBadge.vue'
import UiNotice from '../components/UiNotice.vue'
import UiTable from '../components/UiTable.vue'
import UiModal from '../components/UiModal.vue'
import UiDrawer from '../components/UiDrawer.vue'
import { api, query } from '../api/client'
import { UNIT_LABEL, daysLeft, formatCost, formatDate, formatDateTime, formatInt, formatPercent, label, statusTone } from '../api/format'
import { errorText, toast } from '../composables/toast'

const KEY_STATUS_LABEL: Record<string, string> = {
  active: '在用',
  disabled: '已停用',
  revoked: '已回收',
  expired: '已过期',
  exhausted: '额度耗尽'
}
const KEY_STATUS_OPTIONS = ['active', 'disabled', 'expired', 'exhausted', 'revoked']

const loading = ref(false)
const rows = ref<any[]>([])
const members = ref<any[]>([])
const departments = ref<any[]>([])
const models = ref<any[]>([])
const filters = reactive({ q: '', dept_id: '', status: '', model: '' })

const columns = [
  { key: 'key_alias', label: '私钥', width: '11%' },
  { key: 'member_name', label: '人员 / 部门', width: '13%' },
  { key: 'purpose', label: '用途', width: '11%' },
  { key: 'allowed_models', label: '可用模型', width: '14%' },
  { key: 'quota_used', label: '配额与进度', width: '13%' },
  { key: 'expires_at', label: '有效期', width: '9%' },
  { key: 'status', label: '状态', width: '12%' },
  { key: 'action', label: '操作', align: 'action' as const }
]

const activeCount = computed(() => rows.value.filter((row) => row.status === 'active').length)
const bannedKeys = computed(() => rows.value.filter((row) => row.ban))
const activeMembers = computed(() => members.value.filter((member) => member.status === 'active'))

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

function expireHint(row: any) {
  const left = daysLeft(row?.expires_at)
  if (left === null) return '长期有效'
  if (left < 0) return `已过期 ${Math.abs(left)} 天`
  return `剩 ${left} 天`
}

let searchTimer = 0
function onSearchInput() {
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(loadKeys, 280)
}

function resetFilters() {
  filters.q = ''
  filters.dept_id = ''
  filters.status = ''
  filters.model = ''
  loadKeys()
}

async function loadKeys() {
  loading.value = true
  try {
    const data = await api.get<any>(`/keys${query({ ...filters })}`)
    rows.value = data.items || []
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    loading.value = false
  }
}

async function loadRefs() {
  try {
    const [memberData, deptData, meta] = await Promise.all([
      api.get<any>('/members'),
      api.get<any>('/departments'),
      api.get<any>('/meta/permissions')
    ])
    members.value = memberData.items || []
    departments.value = deptData.items || []
    models.value = meta.models || []
  } catch (error) {
    toast.bad(errorText(error))
  }
}

async function loadAll() {
  await Promise.all([loadKeys(), loadRefs()])
}

/* ---------------- 发放 ---------------- */
const issueOpen = ref(false)
const issuing = ref(false)
const showInlineMember = ref(false)
const creatingMember = ref(false)
const inlineMember = reactive({ employee_no: '', name: '', dept_id: '' })
const issueForm = reactive({
  member_id: '',
  purpose: '',
  allowed_models: [] as string[],
  quota_unit: 'token',
  quota_limit: 5000000,
  expires_at: defaultExpiry(),
  rpm: 60,
  tpm: 90000,
  max_concurrency: 4
})
const selectedMember = computed(() => members.value.find((member) => member.id === issueForm.member_id) || null)

function defaultExpiry() {
  return new Date(Date.now() + 365 * 86400000).toISOString().slice(0, 10)
}

function openIssue() {
  issueForm.member_id = ''
  issueForm.purpose = ''
  issueForm.allowed_models = []
  issueForm.quota_unit = 'token'
  issueForm.quota_limit = 5000000
  issueForm.expires_at = defaultExpiry()
  issueForm.rpm = 60
  issueForm.tpm = 90000
  issueForm.max_concurrency = 4
  showInlineMember.value = false
  inlineMember.employee_no = ''
  inlineMember.name = ''
  inlineMember.dept_id = ''
  issueOpen.value = true
}

function toggleInlineMember() {
  showInlineMember.value = !showInlineMember.value
}

async function createInlineMember() {
  if (!inlineMember.employee_no || !inlineMember.name || !inlineMember.dept_id) {
    toast.bad('工号、姓名与部门必填')
    return
  }
  creatingMember.value = true
  try {
    const created = await api.post<any>('/members', {
      employee_no: inlineMember.employee_no,
      name: inlineMember.name,
      dept_id: inlineMember.dept_id
    })
    await loadRefs()
    issueForm.member_id = created.id
    inlineMember.employee_no = ''
    inlineMember.name = ''
    inlineMember.dept_id = ''
    showInlineMember.value = false
    toast.ok(`人员 ${created.name} 已建档并选中`)
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    creatingMember.value = false
  }
}

async function submitIssue() {
  if (!issueForm.member_id) {
    toast.bad('请选择人员')
    return
  }
  if (!issueForm.purpose.trim()) {
    toast.bad('请填写用途')
    return
  }
  if (!issueForm.allowed_models.length) {
    toast.bad('至少选择一个可用模型')
    return
  }
  if (!issueForm.quota_limit || Number(issueForm.quota_limit) <= 0) {
    toast.bad('配额额度必须大于 0')
    return
  }
  if (!issueForm.expires_at) {
    toast.bad('请选择有效期')
    return
  }
  issuing.value = true
  try {
    const created = await api.post<any>('/keys', {
      member_id: issueForm.member_id,
      purpose: issueForm.purpose.trim(),
      allowed_models: issueForm.allowed_models,
      quota: { unit: issueForm.quota_unit, limit: Number(issueForm.quota_limit) },
      expires_at: issueForm.expires_at,
      limits: {
        rpm: Number(issueForm.rpm) || 60,
        tpm: Number(issueForm.tpm) || 90000,
        max_concurrency: Number(issueForm.max_concurrency) || 4
      }
    })
    issueOpen.value = false
    toast.ok(`私钥 ${created.key_alias} 已发放`)
    await loadKeys()
    openGuide(created, created.secret || '')
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    issuing.value = false
  }
}

/* ---------------- 接入指引 ---------------- */
const guideOpen = ref(false)
const guideLoading = ref(false)
const guide = ref<any>(null)
const guideSecret = ref('')

async function openGuide(row: any, secret = '') {
  guideOpen.value = true
  guideLoading.value = true
  guide.value = null
  guideSecret.value = secret
  try {
    const data = await api.get<any>(`/keys/${row.id}/guide`)
    guide.value = data
  } catch (error) {
    toast.bad(errorText(error))
    guideOpen.value = false
  } finally {
    guideLoading.value = false
  }
}

async function copy(text: string | null | undefined, name = '内容') {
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

/* ---------------- 续期 ---------------- */
const renewOpen = ref(false)
const renewing = ref(false)
const renewTarget = ref<any>(null)
const renewForm = reactive({ use_extend: true, extend_days: 90, reset_quota: false, use_limit: false, quota_limit: 0 })

function openRenew(row: any) {
  renewTarget.value = row
  renewForm.use_extend = true
  renewForm.extend_days = 90
  renewForm.reset_quota = false
  renewForm.use_limit = false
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
    toast.bad('至少选择一种续期方式')
    return
  }
  renewing.value = true
  try {
    await api.post<any>(`/keys/${renewTarget.value.id}/renew`, payload)
    toast.ok(`私钥 ${renewTarget.value.key_alias} 已续期`)
    renewOpen.value = false
    await loadKeys()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    renewing.value = false
  }
}

/* ---------------- 回收 ---------------- */
const revokeOpen = ref(false)
const revoking = ref(false)
const revokeTarget = ref<any>(null)
const revokeReason = ref('')

function askRevoke(row: any) {
  revokeTarget.value = row
  revokeReason.value = ''
  revokeOpen.value = true
}

async function submitRevoke() {
  if (!revokeTarget.value) return
  if (!revokeReason.value.trim()) {
    toast.bad('请填写回收原因')
    return
  }
  revoking.value = true
  try {
    await api.post<any>(`/keys/${revokeTarget.value.id}/revoke`, { reason: revokeReason.value.trim() })
    toast.ok(`私钥 ${revokeTarget.value.key_alias} 已回收，后续调用返回 401`)
    revokeOpen.value = false
    await loadKeys()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    revoking.value = false
  }
}

/* ---------------- 详情 ---------------- */
const detailOpen = ref(false)
const detailLoading = ref(false)
const detail = ref<any>(null)

async function openDetail(row: any) {
  detailOpen.value = true
  detailLoading.value = true
  detail.value = null
  try {
    const data = await api.get<any>(`/keys/${row.id}`)
    detail.value = data
  } catch (error) {
    toast.bad(errorText(error))
    detailOpen.value = false
  } finally {
    detailLoading.value = false
  }
}

onMounted(loadAll)
onUnmounted(() => window.clearTimeout(searchTimer))
</script>
