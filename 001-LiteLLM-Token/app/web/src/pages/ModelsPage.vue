<template>
  <div class="page">
    <UiPageHead
      title="模型与价目"
      sub="对外模型名即调用名；上游 Key 加密存储，界面仅回显末四位。左侧选择模型，右侧「凭据」维护 Key 与连通性，「价目」维护版本化单价，改价只新增版本，不追溯历史明细。"
    >
      <template #actions>
        <button class="btn sm" type="button" :disabled="loading" @click="refreshAll">刷新</button>
        <button class="btn primary sm" type="button" @click="openCreate">新增模型</button>
      </template>
    </UiPageHead>

    <div class="grid g13">
      <div class="card">
        <div class="card-head">
          <div class="grow">
            <div class="card-title">模型通道</div>
            <div class="card-desc">{{ activeCount }} / {{ channels.length }} 启用</div>
          </div>
        </div>
        <div class="card-body" style="padding: 16px 12px 8px">
          <input v-model="keyword" class="input" style="height: 32px; margin-bottom: 8px" placeholder="搜索对外名称 / 厂商" />
          <div v-if="loading" class="loading">加载中…</div>
          <div v-else-if="!filtered.length" class="aux-3" style="padding: 20px 8px">没有匹配的模型通道</div>
          <template v-else>
            <div v-for="item in filtered" :key="item.id" :style="rowStyle(item)" @click="pick(item)">
              <span :style="dotStyle(item)"></span>
              <div class="grow">
                <div class="row" style="gap: 6px">
                  <span class="mono ell" style="font-size: 12.5px">{{ item.public_name }}</span>
                  <UiBadge v-if="item.model_tier === 'high'" text="高阶" tone="warn" />
                </div>
                <div class="aux-3" style="font-size: 12px">{{ item.vendor }} · {{ maskKey(item.credential_last4) }}</div>
                <div class="aux-3" style="font-size: 12px">最近测试：{{ testText(item) }}</div>
              </div>
              <UiBadge v-if="item.status !== 'active'" text="停用" tone="plain" />
            </div>
          </template>
        </div>
        <div class="card-foot" style="display: block; line-height: 1.7">
          停用后该模型的调用返回可读错误，历史明细与账单不受影响。
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div class="row" style="gap: 8px">
            <button class="chip" :class="{ on: tab === 'cred' }" type="button" @click="tab = 'cred'">凭据</button>
            <button class="chip" :class="{ on: tab === 'price' }" type="button" @click="tab = 'price'">价目</button>
          </div>
          <div class="extra">
            <span v-if="tab === 'cred' && selected" class="aux-3 mono">{{ selected.public_name }}</span>
            <span v-else-if="tab === 'price'" class="aux-3">单价单位 元 / 百万 token · 币种 CNY</span>
          </div>
        </div>

        <template v-if="tab === 'cred'">
          <div v-if="!selected" class="tbl-empty">从左侧选择一个模型通道，查看凭据、连通性与操作</div>
          <div v-else class="card-body stack" style="gap: 22px">
            <div class="row" style="align-items: flex-start">
              <div class="grow">
                <div class="row" style="gap: 8px">
                  <span style="font-size: 15.5px; font-weight: 600">{{ selected.public_name }}</span>
                  <UiBadge :text="selected.status === 'active' ? '启用' : '停用'" :tone="selected.status === 'active' ? 'ok' : 'plain'" dot />
                  <UiBadge :text="selected.model_tier === 'high' ? '高阶' : '标准'" :tone="selected.model_tier === 'high' ? 'warn' : 'plain'" />
                </div>
                <div class="aux-3" style="margin-top: 4px">{{ selected.vendor }} · Key {{ maskKey(selected.credential_last4) }}</div>
              </div>
              <div class="actions">
                <button class="btn sm" type="button" @click="openEdit(selected)">编辑模型</button>
                <button class="btn sm" type="button" :disabled="testing === selected.id" @click="runTest(selected)">
                  {{ testing === selected.id ? '测试中…' : '连通性测试' }}
                </button>
                <button class="btn text muted sm" type="button" @click="tab = 'price'">查看该模型单价</button>
              </div>
            </div>

            <UiNotice v-if="selected.last_test_ok === false" tone="warn" title="该通道最近一次测试失败">
              {{ selected.last_test_message || '请检查网络出口、API Base 路径与上游 Key 后重试。' }}
            </UiNotice>

            <div class="meta-grid">
              <div class="meta">
                <span class="m-k">对外模型名</span>
                <span class="m-v mono">{{ selected.public_name }}</span>
              </div>
              <div class="meta">
                <span class="m-k">厂商</span>
                <span class="m-v">{{ selected.vendor }}</span>
              </div>
              <div class="meta">
                <span class="m-k">上游模型标识</span>
                <span class="m-v mono">{{ selected.upstream_model }}</span>
              </div>
              <div class="meta">
                <span class="m-k">API Base</span>
                <span class="m-v mono">{{ selected.api_base || '上游默认' }}</span>
              </div>
              <div class="meta">
                <span class="m-k">超时 / 重试</span>
                <span class="m-v">{{ selected.timeout_s }}s / {{ selected.retries }} 次</span>
              </div>
              <div class="meta">
                <span class="m-k">模型层级</span>
                <span class="m-v">{{ selected.model_tier === 'high' ? '高阶' : '标准' }}</span>
              </div>
              <div class="meta">
                <span class="m-k">最近测试</span>
                <span class="m-v">{{ testText(selected) }}</span>
              </div>
              <div class="meta">
                <span class="m-k">备注</span>
                <span class="m-v">{{ selected.remark || '—' }}</span>
              </div>
            </div>

            <div style="border-top: 1px solid var(--line-3); padding-top: 20px">
              <div style="font-size: 14px; font-weight: 600">凭据操作</div>
              <div class="aux-3">换 Key 会先校验新 Key，失败则保持旧 Key 不变；轮换不中断在途调用。</div>
              <div class="row-wrap" style="margin-top: 14px">
                <button class="btn sm" type="button" @click="openCredential">更新凭据</button>
                <button class="btn sm" type="button" @click="openRotate">轮换 Key（增强）</button>
                <button v-if="selected.status === 'active'" class="btn danger sm" type="button" @click="askDisable">停用模型</button>
                <button v-else class="btn sm" type="button" @click="askEnable">启用模型</button>
              </div>
            </div>

            <div style="border-top: 1px solid var(--line-3); padding-top: 20px">
              <div class="row" style="margin-bottom: 12px">
                <div class="grow">
                  <div style="font-size: 14px; font-weight: 600">凭据版本</div>
                  <div class="aux-3">密文加密存储，界面仅回显末四位；同一时间只有 1 个有效版本</div>
                </div>
              </div>
              <UiTable :columns="credentialColumns" :rows="credentials" :loading="credentialLoading" empty="尚未配置上游凭据">
                <template #cell-version="{ row }">
                  <span class="mono">v{{ row.version }}</span>
                </template>
                <template #cell-secret_last4="{ row }">
                  <span class="mono">{{ maskKey(row.secret_last4) }}</span>
                </template>
                <template #cell-status="{ row }">
                  <UiBadge :text="row.status === 'active' ? '有效' : '已停用'" :tone="row.status === 'active' ? 'ok' : 'plain'" dot />
                </template>
                <template #cell-created_by="{ row }">{{ row.created_by || '—' }}</template>
                <template #cell-created_at="{ row }">
                  <span class="aux">{{ formatDateTime(row.created_at) }}</span>
                </template>
                <template #cell-rotated_at="{ row }">
                  <span class="aux">{{ formatDateTime(row.rotated_at) }}</span>
                </template>
              </UiTable>
            </div>
          </div>
          <div class="card-foot">
            <span>界面为主：修改即时生效并写入操作记录</span>
            <span style="margin-left: auto">Key 加密存储，仅末四位可见</span>
          </div>
        </template>

        <template v-else>
          <div class="card-body stack" style="gap: 24px">
            <div class="grid g3" style="gap: 16px">
              <div class="card">
                <div class="card-body" style="padding: 18px 20px">
                  <div class="aux-3">当前计费版本</div>
                  <template v-if="activeVersion">
                    <div class="row" style="margin-top: 6px; gap: 8px">
                      <span style="font-size: 19px; font-weight: 500">v{{ activeVersion.version_no }}</span>
                      <UiBadge :text="`${formatDate(activeVersion.effective_from)} 生效`" tone="ok" />
                    </div>
                    <div class="aux-3" style="margin-top: 4px">{{ activeVersion.items?.length || 0 }} 个模型 · 币种 {{ activeVersion.currency }}</div>
                  </template>
                  <div v-else class="aux-3" style="margin-top: 6px">尚未发布价目版本</div>
                </div>
              </div>
              <div class="card">
                <div class="card-body" style="padding: 18px 20px">
                  <div class="aux-3">待生效版本</div>
                  <template v-if="draftVersion">
                    <div class="row" style="margin-top: 6px; gap: 8px">
                      <span style="font-size: 19px; font-weight: 500">v{{ draftVersion.version_no }}</span>
                      <UiBadge text="未发布" tone="warn" dot />
                    </div>
                    <div class="aux-3" style="margin-top: 4px">{{ formatDate(draftVersion.effective_from) }} 生效</div>
                  </template>
                  <div v-else class="aux-3" style="margin-top: 6px">暂无待生效版本</div>
                </div>
              </div>
              <div class="card">
                <div class="card-body" style="padding: 18px 20px">
                  <div class="aux-3">历史版本</div>
                  <div class="row" style="margin-top: 6px; gap: 8px">
                    <span style="font-size: 19px; font-weight: 500">{{ archivedCount }}</span>
                    <UiBadge text="只读" tone="plain" />
                  </div>
                  <div class="aux-3" style="margin-top: 4px">历史单价保留，不随新版本变更</div>
                </div>
              </div>
            </div>

            <div>
              <div class="row" style="margin-bottom: 12px">
                <div class="grow">
                  <div style="font-size: 14px; font-weight: 600">当前生效单价</div>
                  <div class="aux-3">复算口径 Σ(token × 单价) ÷ 1,000,000，金额保留 4 位小数</div>
                </div>
                <span v-if="priceTable.version" class="aux-3">v{{ priceTable.version.version_no }} · {{ formatDate(priceTable.version.effective_from) }} 生效</span>
              </div>
              <UiTable :columns="priceColumns" :rows="priceRows" :row-key="priceRowKey" :loading="priceLoading" empty="尚未发布价目版本，可点「调价并发布」录入">
                <template #cell-model="{ row }">
                  <span class="mono ell">{{ row.model }}</span>
                </template>
                <template #cell-input_per_1m="{ row }">¥ {{ formatCost(row.input_per_1m) }}</template>
                <template #cell-output_per_1m="{ row }">¥ {{ formatCost(row.output_per_1m) }}</template>
                <template #cell-cache_per_1m="{ row }">
                  <span v-if="Number(row.cache_per_1m) > 0">¥ {{ formatCost(row.cache_per_1m) }}</span>
                  <span v-else class="dim">—</span>
                </template>
                <template #cell-effective_from="{ row }">
                  <span class="aux">{{ formatDate(row.effective_from) }}</span>
                </template>
                <template #cell-version_no="{ row }">
                  <UiBadge :text="row.version_no" tone="plain" />
                </template>
              </UiTable>
            </div>

            <div class="row-wrap">
              <button class="btn primary" type="button" @click="openPrice">调价并发布</button>
              <button class="btn" type="button" :disabled="!draftVersion" @click="askPublishDraft">发布待生效版本</button>
              <button class="btn" type="button" disabled title="本期不提供，手工录入即可">CSV 导入（P2）</button>
            </div>
          </div>
          <div class="card-foot">
            <span>调价只新增版本，不追溯历史明细；发布后新调用按新价计费</span>
            <span style="margin-left: auto">所有变更写入操作记录</span>
          </div>
        </template>
      </div>
    </div>

    <UiModal v-model="modelModal" :title="modelForm.id ? '编辑模型' : '新增模型'" :sub="modelForm.id ? '保存后新请求立即使用新配置，已产生的调用与账单不受影响' : '填写对外名称、上游标识与请求参数，保存后请更新凭据并做连通性测试'">
      <div class="form-grid">
        <div class="field">
          <label>对外模型名 <span class="req">*</span></label>
          <input v-model="modelForm.public_name" class="input mono" :disabled="!!modelForm.id" placeholder="例如 gpt-4o-mini" />
          <span class="hint">调用时使用的模型名，全局唯一；创建后不可修改</span>
        </div>
        <div class="field">
          <label>厂商 <span class="req">*</span></label>
          <input v-model="modelForm.vendor" class="input" placeholder="例如 OpenAI / Anthropic / 阿里云百炼" />
        </div>
        <div class="field full">
          <label>上游模型标识 <span class="req">*</span></label>
          <input v-model="modelForm.upstream_model" class="input mono" placeholder="例如 gpt-4o-mini-2024-07-18" />
        </div>
        <div class="field full">
          <label>API Base</label>
          <input v-model="modelForm.api_base" class="input mono" placeholder="https://api.openai.com/v1" />
          <span class="hint">需包含协议与版本路径；留空表示使用上游默认入口</span>
        </div>
        <div class="field">
          <label>超时（秒）</label>
          <input v-model.number="modelForm.timeout_s" class="input num" type="number" min="1" />
        </div>
        <div class="field">
          <label>失败重试（次）</label>
          <input v-model.number="modelForm.retries" class="input num" type="number" min="0" />
        </div>
        <div class="field">
          <label>模型层级</label>
          <select v-model="modelForm.model_tier" class="select">
            <option value="standard">标准</option>
            <option value="high">高阶</option>
          </select>
          <span class="hint">高阶用于额度与行为规则的模型切换判断</span>
        </div>
        <div class="field">
          <label>备注</label>
          <input v-model="modelForm.remark" class="input" placeholder="选填" />
        </div>
      </div>
      <template #footer>
        <span class="left">{{ modelForm.id ? '修改即时生效' : '保存后可立即做连通性测试' }}</span>
        <button class="btn" type="button" @click="modelModal = false">取消</button>
        <button class="btn primary" type="button" :disabled="modelSaving" @click="saveModel">保存</button>
      </template>
    </UiModal>

    <UiModal v-model="credentialModal" title="更新凭据" :sub="selected ? `${selected.public_name} · 当前 ${maskKey(selected.credential_last4)}` : ''">
      <div class="field">
        <label>新的上游 Key <span class="req">*</span></label>
        <input v-model="credentialSecret" class="input mono" type="password" autocomplete="off" placeholder="至少 8 位" />
        <span class="hint">加密存储，界面仅回显末四位；更新后立即生效</span>
      </div>
      <UiNotice style="margin-top: 16px" tone="brand" title="建议使用「轮换 Key」">
        轮换会先校验新 Key，校验失败时旧 Key 保留可用；直接更新不做校验。
      </UiNotice>
      <template #footer>
        <span class="left">操作人：{{ session.username || '管理员' }}</span>
        <button class="btn" type="button" @click="credentialModal = false">取消</button>
        <button class="btn primary" type="button" :disabled="saving" @click="saveCredential">保存</button>
      </template>
    </UiModal>

    <UiModal v-model="rotateModal" title="轮换 API Key" :sub="selected ? `${selected.public_name} · 当前 ${maskKey(selected.credential_last4)}` : ''">
      <div class="field">
        <label>新 API Key <span class="req">*</span></label>
        <input v-model="rotateSecret" class="input mono" type="password" autocomplete="off" placeholder="至少 8 位" />
        <span class="hint">先校验再切换；校验失败时保持旧 Key 不变，并给出明确提示</span>
      </div>
      <UiNotice style="margin-top: 16px" tone="warn" title="轮换期间服务不中断">
        在途请求继续使用旧 Key，新请求在校验通过后使用新 Key；失败时旧 Key 保留。
      </UiNotice>
      <template #footer>
        <span class="left">操作人：{{ session.username || '管理员' }}</span>
        <button class="btn" type="button" @click="rotateModal = false">取消</button>
        <button class="btn primary" type="button" :disabled="saving" @click="submitRotate">校验并切换</button>
      </template>
    </UiModal>

    <UiModal v-model="confirmModal" :title="confirmMeta.title" :sub="confirmMeta.sub">
      <div class="stack" style="gap: 14px">
        <UiNotice v-if="confirmKind === 'disable'" tone="danger" title="停用后调用返回可读错误">
          已有私钥使用该模型的调用将返回可读错误（模型不可用），历史明细与账单不受影响。如只是更换 Key，请使用「轮换 Key」。
        </UiNotice>
        <UiNotice v-else-if="confirmKind === 'enable'" tone="brand" title="启用后立即对后续调用生效">
          启用后该模型的调用恢复正常；请确认上游 Key 与 API Base 可用，建议先做一次连通性测试。
        </UiNotice>
        <template v-else>
          <UiNotice tone="warn" title="只新增版本，不追溯历史明细">
            发布后新调用按新价计费，已产生的调用明细与账单不变；原版本转为历史版本并保留。
          </UiNotice>
          <div class="aux" v-if="pendingVersion">
            版本 v{{ pendingVersion.version_no }} · {{ pendingVersion.items?.length || 0 }} 个模型 · {{ formatDate(pendingVersion.effective_from) }} 生效 · 币种 {{ pendingVersion.currency }}
          </div>
        </template>
      </div>
      <template #footer>
        <span class="left">变更写入操作记录</span>
        <button class="btn" type="button" @click="confirmModal = false">取消</button>
        <button class="btn" :class="confirmKind === 'disable' ? 'danger solid' : 'primary'" type="button" :disabled="confirmBusy" @click="runConfirm">
          {{ confirmMeta.ok }}
        </button>
      </template>
    </UiModal>

    <UiModal v-model="priceModal" title="调价并发布新版本" sub="只新增版本，不覆盖历史单价；留空的模型不会写入本版本" size="lg">
      <div class="stack" style="gap: 18px">
        <div class="grid g2" style="gap: 16px">
          <div class="field">
            <label>币种</label>
            <input class="input" value="CNY" disabled />
          </div>
          <div class="field">
            <label>生效日期 <span class="req">*</span></label>
            <input v-model="priceForm.effective_from" class="input" type="date" />
          </div>
          <div class="field full">
            <label>变更说明</label>
            <input v-model="priceForm.remark" class="input" placeholder="例如：按上游新报价调整" />
          </div>
        </div>
        <div>
          <div class="aux-3" style="margin-bottom: 8px">单价单位 元 / 百万 token，已按当前生效价预填</div>
          <UiTable :columns="priceEditColumns" :rows="priceForm.rows" :row-key="priceRowKey" empty="暂无可调价的模型">
            <template #cell-model="{ row }">
              <span class="mono ell">{{ row.model }}</span>
            </template>
            <template #cell-input="{ row }">
              <input v-model="row.input" class="input num" style="height: 32px" inputmode="decimal" placeholder="0.00" />
            </template>
            <template #cell-output="{ row }">
              <input v-model="row.output" class="input num" style="height: 32px" inputmode="decimal" placeholder="0.00" />
            </template>
            <template #cell-cache="{ row }">
              <input v-model="row.cache" class="input num" style="height: 32px" inputmode="decimal" placeholder="0.00" />
            </template>
          </UiTable>
        </div>
      </div>
      <template #footer>
        <span class="left">提交后生成草稿版本，需再次确认发布</span>
        <button class="btn" type="button" @click="priceModal = false">取消</button>
        <button class="btn primary" type="button" :disabled="priceSaving" @click="submitPrice">保存并发布</button>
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
import { formatCost, formatDate, formatDateTime } from '../api/format'
import { session } from '../composables/session'
import { errorText, toast } from '../composables/toast'

const loading = ref(false)
const saving = ref(false)
const testing = ref('')
const keyword = ref('')
const tab = ref('cred')
const channels = ref<any[]>([])
const selectedId = ref('')
const credentials = ref<any[]>([])
const credentialLoading = ref(false)
const versions = ref<any[]>([])
const priceTable = ref<any>({ version: null, items: [] })
const priceLoading = ref(false)

const selected = computed(() => channels.value.find((item) => item.id === selectedId.value) || null)
const activeCount = computed(() => channels.value.filter((item) => item.status === 'active').length)
const filtered = computed(() => {
  const text = keyword.value.trim().toLowerCase()
  if (!text) return channels.value
  return channels.value.filter((item) => `${item.public_name} ${item.vendor} ${item.upstream_model || ''}`.toLowerCase().includes(text))
})
const activeVersion = computed(() => versions.value.find((item) => item.status === 'active') || null)
const draftVersion = computed(() => versions.value.find((item) => item.status === 'draft') || null)
const archivedCount = computed(() => versions.value.filter((item) => item.status === 'archived').length)

const credentialColumns = [
  { key: 'version', label: '版本', width: '80px' },
  { key: 'secret_last4', label: 'Key 末四位', width: '120px' },
  { key: 'status', label: '状态', width: '90px' },
  { key: 'created_by', label: '创建人', width: '120px' },
  { key: 'created_at', label: '创建时间', width: '150px' },
  { key: 'rotated_at', label: '最近轮换', width: '150px' }
]

const priceColumns = [
  { key: 'model', label: '模型', width: '30%' },
  { key: 'input_per_1m', label: '输入 / 1M', width: '110px', align: 'right' as const },
  { key: 'output_per_1m', label: '输出 / 1M', width: '110px', align: 'right' as const },
  { key: 'cache_per_1m', label: '缓存 / 1M', width: '110px', align: 'right' as const },
  { key: 'effective_from', label: '生效日期', width: '110px' },
  { key: 'version_no', label: '版本', width: '80px', align: 'right' as const }
]

const priceEditColumns = [
  { key: 'model', label: '模型', width: '40%' },
  { key: 'input', label: '输入 / 1M', width: '20%' },
  { key: 'output', label: '输出 / 1M', width: '20%' },
  { key: 'cache', label: '缓存 / 1M', width: '20%' }
]

const priceRows = computed(() => {
  const version = priceTable.value?.version
  return (priceTable.value?.items || []).map((item: any) => ({
    ...item,
    effective_from: version?.effective_from,
    version_no: version ? `v${version.version_no}` : '—'
  }))
})
const priceRowKey = (row: any) => String(row.model)

const modelModal = ref(false)
const modelSaving = ref(false)
const modelForm = reactive<any>({
  id: '',
  public_name: '',
  vendor: '',
  upstream_model: '',
  api_base: '',
  timeout_s: 60,
  retries: 1,
  model_tier: 'standard',
  remark: ''
})

const credentialModal = ref(false)
const credentialSecret = ref('')
const rotateModal = ref(false)
const rotateSecret = ref('')

const confirmModal = ref(false)
const confirmBusy = ref(false)
const confirmKind = ref('disable')
const pendingVersion = ref<any>(null)

const priceModal = ref(false)
const priceSaving = ref(false)
const priceForm = reactive<any>({ effective_from: '', remark: '', rows: [] })

const confirmMeta = computed(() => {
  if (confirmKind.value === 'disable') return { title: '停用模型', sub: selected.value?.public_name || '', ok: '确认停用' }
  if (confirmKind.value === 'enable') return { title: '启用模型', sub: selected.value?.public_name || '', ok: '确认启用' }
  if (confirmKind.value === 'publish') return { title: '发布待生效版本', sub: pendingVersion.value ? `v${pendingVersion.value.version_no}` : '', ok: '确认发布' }
  return { title: '已创建草稿版本', sub: pendingVersion.value ? `v${pendingVersion.value.version_no}` : '', ok: '立即发布' }
})

function maskKey(last4: string | null | undefined) {
  return last4 ? `••••${last4}` : '未设置'
}

function testText(row: any) {
  if (!row.last_test_at) return '未测试'
  return `${row.last_test_ok ? '成功' : '失败'} · ${formatDateTime(row.last_test_at)}`
}

function rowStyle(item: any) {
  const on = item.id === selectedId.value
  return {
    display: 'flex',
    alignItems: 'flex-start',
    gap: '8px',
    padding: '10px 12px',
    borderRadius: '8px',
    cursor: 'pointer',
    background: on ? 'var(--brand-soft)' : 'transparent',
    border: `1px solid ${on ? 'var(--brand-line)' : 'transparent'}`
  }
}

function dotStyle(item: any) {
  return {
    width: '6px',
    height: '6px',
    borderRadius: '50%',
    marginTop: '7px',
    flex: '0 0 6px',
    background: item.status === 'active' ? 'var(--ok)' : '#C9C5BD'
  }
}

async function loadChannels() {
  loading.value = true
  try {
    const data = await api.get<any>('/channels')
    channels.value = data.items || []
    if (!channels.value.some((item) => item.id === selectedId.value)) {
      selectedId.value = channels.value[0]?.id || ''
    }
    await loadCredentials()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    loading.value = false
  }
}

async function loadCredentials() {
  if (!selectedId.value) {
    credentials.value = []
    return
  }
  credentialLoading.value = true
  try {
    const data = await api.get<any>(`/channels/${selectedId.value}/credentials`)
    credentials.value = data.items || []
  } catch (error) {
    credentials.value = []
    toast.bad(errorText(error))
  } finally {
    credentialLoading.value = false
  }
}

async function loadPrices() {
  priceLoading.value = true
  try {
    const data = await api.get<any>('/prices/versions')
    versions.value = data.items || []
    const active = versions.value.find((item) => item.status === 'active')
    const table = await api.get<any>(active ? `/prices/items?version_id=${active.id}` : '/prices/items')
    priceTable.value = table || { version: null, items: [] }
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    priceLoading.value = false
  }
}

async function refreshAll() {
  await Promise.all([loadChannels(), loadPrices()])
}

async function pick(item: any) {
  selectedId.value = item.id
  tab.value = 'cred'
  await loadCredentials()
}

function openCreate() {
  Object.assign(modelForm, {
    id: '',
    public_name: '',
    vendor: '',
    upstream_model: '',
    api_base: '',
    timeout_s: 60,
    retries: 1,
    model_tier: 'standard',
    remark: ''
  })
  modelModal.value = true
}

function openEdit(row: any) {
  Object.assign(modelForm, {
    id: row.id,
    public_name: row.public_name,
    vendor: row.vendor || '',
    upstream_model: row.upstream_model || '',
    api_base: row.api_base || '',
    timeout_s: row.timeout_s,
    retries: row.retries,
    model_tier: row.model_tier || 'standard',
    remark: row.remark || ''
  })
  modelModal.value = true
}

async function saveModel() {
  if (!modelForm.public_name.trim()) {
    toast.bad('请填写对外模型名')
    return
  }
  if (!modelForm.upstream_model.trim()) {
    toast.bad('请填写上游模型标识')
    return
  }
  modelSaving.value = true
  try {
    if (modelForm.id) {
      await api.patch<any>(`/channels/${modelForm.id}`, {
        upstream_model: modelForm.upstream_model.trim(),
        api_base: modelForm.api_base.trim(),
        timeout_s: Number(modelForm.timeout_s) || 60,
        retries: Number(modelForm.retries) || 0,
        model_tier: modelForm.model_tier,
        remark: modelForm.remark
      })
      toast.ok('模型配置已保存，新请求立即生效')
    } else {
      const created = await api.post<any>('/channels', {
        public_name: modelForm.public_name.trim(),
        vendor: modelForm.vendor.trim() || 'openai',
        upstream_model: modelForm.upstream_model.trim(),
        api_base: modelForm.api_base.trim() || null,
        timeout_s: Number(modelForm.timeout_s) || 60,
        retries: Number(modelForm.retries) || 0,
        model_tier: modelForm.model_tier,
        status: 'active',
        remark: modelForm.remark
      })
      selectedId.value = created?.id || ''
      toast.ok('模型已接入，建议先更新凭据并做连通性测试')
    }
    modelModal.value = false
    await loadChannels()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    modelSaving.value = false
  }
}

function openCredential() {
  credentialSecret.value = ''
  credentialModal.value = true
}

function openRotate() {
  rotateSecret.value = ''
  rotateModal.value = true
}

async function saveCredential() {
  if (!selected.value) return
  if (credentialSecret.value.trim().length < 8) {
    toast.bad('上游 Key 至少 8 位')
    return
  }
  saving.value = true
  try {
    await api.put(`/channels/${selected.value.id}/credentials`, { secret: credentialSecret.value.trim() })
    toast.ok('凭据已更新，界面仅回显末四位')
    credentialModal.value = false
    credentialSecret.value = ''
    await Promise.all([loadChannels(), loadCredentials()])
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    saving.value = false
  }
}

async function submitRotate() {
  if (!selected.value) return
  if (rotateSecret.value.trim().length < 8) {
    toast.bad('新 Key 至少 8 位')
    return
  }
  saving.value = true
  try {
    await api.post(`/channels/${selected.value.id}/credentials/rotate`, { secret: rotateSecret.value.trim() })
    toast.ok('轮换成功，新 Key 已生效，在途调用不受影响')
    rotateModal.value = false
    rotateSecret.value = ''
    await Promise.all([loadChannels(), loadCredentials()])
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    saving.value = false
  }
}

async function runTest(row: any) {
  testing.value = row.id
  try {
    const data = await api.post<any>(`/channels/${row.id}/test`)
    const target = channels.value.find((item) => item.id === row.id)
    if (target) {
      target.last_test_at = data.tested_at
      target.last_test_ok = data.ok
      target.last_test_message = data.message
    }
    if (data.ok) toast.ok(`连通性正常：${data.message || '上游可达'}`)
    else toast.bad(`连通性失败：${data.message || '上游不可达'}`)
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    testing.value = ''
  }
}

function askDisable() {
  confirmKind.value = 'disable'
  pendingVersion.value = null
  confirmModal.value = true
}

function askEnable() {
  confirmKind.value = 'enable'
  pendingVersion.value = null
  confirmModal.value = true
}

function askPublishDraft() {
  if (!draftVersion.value) return
  confirmKind.value = 'publish'
  pendingVersion.value = draftVersion.value
  confirmModal.value = true
}

async function runConfirm() {
  confirmBusy.value = true
  try {
    if (confirmKind.value === 'publish' || confirmKind.value === 'publishNew') {
      const version = pendingVersion.value
      if (!version?.id) throw new Error('缺少价目版本标识')
      await api.post(`/prices/versions/${version.id}/publish`)
      toast.ok(`价目版本 v${version.version_no} 已发布，新调用按新价计费`)
      confirmModal.value = false
      await loadPrices()
    } else if (confirmKind.value === 'disable') {
      if (!selected.value) return
      await api.post(`/channels/${selected.value.id}/disable`)
      toast.ok('模型已停用，调用将返回可读错误，历史明细不受影响')
      confirmModal.value = false
      await Promise.all([loadChannels(), loadCredentials()])
    } else if (confirmKind.value === 'enable') {
      if (!selected.value) return
      await api.patch(`/channels/${selected.value.id}`, { status: 'active' })
      toast.ok('模型已启用')
      confirmModal.value = false
      await loadChannels()
    }
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    confirmBusy.value = false
  }
}

function todayISO() {
  const date = new Date()
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function openPrice() {
  const active = activeVersion.value
  const activeItems: any[] = active?.items || []
  const models: string[] = []
  channels.value.forEach((item) => {
    if (item.public_name && !models.includes(item.public_name)) models.push(item.public_name)
  })
  activeItems.forEach((item) => {
    if (item.model && !models.includes(item.model)) models.push(item.model)
  })
  priceForm.effective_from = todayISO()
  priceForm.remark = ''
  priceForm.rows = models.map((model) => {
    const found = activeItems.find((item) => item.model === model)
    return {
      model,
      input: found ? String(found.input_per_1m) : '',
      output: found ? String(found.output_per_1m) : '',
      cache: found ? String(found.cache_per_1m) : ''
    }
  })
  priceModal.value = true
}

async function submitPrice() {
  const items = priceForm.rows
    .filter((row: any) => String(row.input).trim() !== '' || String(row.output).trim() !== '' || String(row.cache).trim() !== '')
    .map((row: any) => ({
      model: row.model,
      input_per_1m: Number(row.input || 0),
      output_per_1m: Number(row.output || 0),
      cache_per_1m: Number(row.cache || 0)
    }))
  if (!items.length) {
    toast.bad('请至少填写一个模型的单价')
    return
  }
  if (items.some((item) => Number.isNaN(item.input_per_1m) || Number.isNaN(item.output_per_1m) || Number.isNaN(item.cache_per_1m))) {
    toast.bad('单价需为数字')
    return
  }
  if (!priceForm.effective_from) {
    toast.bad('请选择生效日期')
    return
  }
  priceSaving.value = true
  try {
    const created = await api.post<any>('/prices/versions', {
      items,
      currency: 'CNY',
      effective_from: priceForm.effective_from,
      remark: priceForm.remark
    })
    priceModal.value = false
    await loadPrices()
    pendingVersion.value = created
    confirmKind.value = 'publishNew'
    confirmModal.value = true
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    priceSaving.value = false
  }
}

onMounted(() => {
  refreshAll()
})
</script>
