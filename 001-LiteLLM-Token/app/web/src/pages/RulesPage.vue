<template>
  <div class="page">
    <UiPageHead title="内容规则" sub="规则由 Markdown 文件定义，系统解析、校验、版本化与启停。规则只做自动判断（阻断或告警），人工处置在告警中心完成；导入后先进入草稿，显式启用后才作用于后续请求。">
      <template #actions>
        <button class="btn sm" type="button" :disabled="loading" @click="loadAll">刷新</button>
      </template>
    </UiPageHead>

    <div class="grid g2">
      <div class="card">
        <div class="card-head">
          <div>
            <div class="card-title">生效版本{{ activeVersion ? ` v${activeVersion.version_no}` : '' }}</div>
            <div class="card-desc">当前按此版本对入向与出向请求做内容判断</div>
          </div>
          <div class="extra">
            <UiBadge v-if="activeVersion" text="生效中" tone="ok" dot />
            <UiBadge v-else text="未启用" tone="warn" dot />
          </div>
        </div>
        <div class="card-body">
          <table v-if="activeVersion" class="kv-table">
            <tbody>
              <tr>
                <td>版本号</td>
                <td><span class="mono">v{{ activeVersion.version_no }}</span></td>
              </tr>
              <tr>
                <td>来源文件</td>
                <td><span class="mono">{{ activeVersion.source_filename }}</span></td>
              </tr>
              <tr>
                <td>解析结果</td>
                <td>通过 {{ activeVersion.pass_count }} 条 · 失败 {{ activeVersion.fail_count }} 条</td>
              </tr>
              <tr>
                <td>启用时间</td>
                <td>{{ formatDateTime(activeVersion.activated_at) }}</td>
              </tr>
              <tr>
                <td>作用范围</td>
                <td>入向 + 出向 · 当前作用于 <b>{{ activeKeyCount }}</b> 把在用私钥</td>
              </tr>
            </tbody>
          </table>
          <div v-else class="aux-3">还没有生效的规则版本。导入 .md 文件生成草稿后，启用草稿才对后续请求生效。</div>
        </div>
        <div class="card-foot">
          <button class="btn sm" type="button" @click="openVersions">版本历史</button>
          <button class="btn sm" type="button" :disabled="!canRollback" title="在版本历史中选择要回滚到的历史版本" @click="openVersions">
            回滚
          </button>
          <span class="aux-3">回滚只影响后续请求</span>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div>
            <div class="card-title">草稿{{ draftVersion ? ` v${draftVersion.version_no}` : '' }}</div>
            <div class="card-desc">{{ draftVersion ? `导入于 ${formatDateTime(draftVersion.created_at)}` : '导入 .md 文件后生成草稿，需显式启用才生效' }}</div>
          </div>
          <div class="extra">
            <UiBadge v-if="draftVersion" text="草稿 · 未生效" tone="warn" dot />
            <UiBadge v-else text="没有待启用草稿" tone="plain" />
          </div>
        </div>
        <div class="card-body">
          <table v-if="draftVersion" class="kv-table">
            <tbody>
              <tr>
                <td>来源文件</td>
                <td><span class="mono">{{ draftVersion.source_filename }}</span></td>
              </tr>
              <tr>
                <td>解析结果</td>
                <td>通过 {{ draftVersion.pass_count }} 条 · 失败 {{ draftVersion.fail_count }} 条 · 未识别字段 {{ ignoredCount }} 个</td>
              </tr>
              <tr>
                <td>相比生效版</td>
                <td>新增 {{ draftDiff ? draftDiff.added : '—' }} · 修改 {{ draftDiff ? draftDiff.changed : '—' }} · 停用 {{ draftDiff ? draftDiff.removed : '—' }}</td>
              </tr>
              <tr>
                <td>影响私钥</td>
                <td>启用后立即作用于后续请求，影响 <b>{{ activeKeyCount }}</b> 把在用私钥</td>
              </tr>
            </tbody>
          </table>
          <div v-else class="aux-3">没有待启用草稿。导入一份 Markdown 规则文件会生成草稿版本，校验通过后再由你决定是否启用。</div>
        </div>
        <div class="card-foot">
          <template v-if="draftVersion">
            <button class="btn primary sm" type="button" @click="askActivateDraft">启用草稿</button>
            <button class="btn sm" type="button" @click="openDraftReport">校验报告</button>
            <button class="btn sm text muted" type="button" @click="askAbandonDraft">放弃草稿</button>
            <span class="aux-3">启用前列表仍是生效版本的规则</span>
          </template>
          <button v-else class="btn sm" type="button" @click="openImport">导入规则文件</button>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-head" style="flex-wrap: wrap; gap: 12px">
        <div class="card-title">规则列表</div>
        <div class="card-desc">生效版本 {{ activeVersion ? `v${activeVersion.version_no}` : '—' }} · {{ rules.length }} 条{{ draftVersion ? ` · 草稿 v${draftVersion.version_no} 的改动尚未生效` : '' }}</div>
        <div class="extra" style="flex: 1; justify-content: flex-end; flex-wrap: wrap">
          <div class="search" style="max-width: 220px">
            <input v-model="filter.q" class="input" placeholder="规则 ID / 名称" @input="onSearch" />
          </div>
          <select v-model="filter.category" class="select" style="width: 136px" title="按类别筛选" @change="loadRules">
            <option value="">全部类别</option>
            <option v-for="item in categories" :key="item" :value="item">{{ item }}</option>
          </select>
          <select v-model="filter.direction" class="select" style="width: 104px" title="按方向筛选" @change="loadRules">
            <option value="">全部方向</option>
            <option value="in">入向</option>
            <option value="out">出向</option>
            <option value="both">双向</option>
          </select>
          <select v-model="filter.action" class="select" style="width: 104px" title="按动作筛选" @change="loadRules">
            <option value="">全部动作</option>
            <option value="block">阻断</option>
            <option value="alert">告警</option>
          </select>
          <select v-model="filter.enabled" class="select" style="width: 104px" title="按状态筛选" @change="loadRules">
            <option value="">全部状态</option>
            <option value="true">启用</option>
            <option value="false">停用</option>
          </select>
          <button class="btn sm" type="button" @click="openRun">试跑</button>
          <button class="btn primary sm" type="button" @click="openImport">导入规则文件</button>
        </div>
      </div>
      <div class="card-body tight">
        <UiTable :columns="ruleColumns" :rows="rules" :loading="loading" empty="没有符合条件的规则，可调整筛选条件或导入新的规则文件">
          <template #cell-code="{ row }"><span class="mono">{{ row.code }}</span></template>
          <template #cell-name="{ row }"><span class="ell" :title="row.name">{{ row.name }}</span></template>
          <template #cell-category="{ row }"><span class="aux">{{ row.category }}</span></template>
          <template #cell-direction="{ row }"><span class="aux">{{ label(DIRECTION_LABEL, row.direction) }}</span></template>
          <template #cell-action="{ row }">
            <UiBadge :text="label(ACTION_LABEL, row.action)" :tone="actionTone(row.action)" />
          </template>
          <template #cell-severity="{ row }">
            <UiBadge :text="label(SEVERITY_LABEL, row.severity)" :tone="severityTone(row.severity)" />
          </template>
          <template #cell-match_type="{ row }"><span class="aux">{{ label(MATCH_LABEL, row.match_type) }}</span></template>
          <template #cell-hits_7d="{ row }"><span class="num">{{ formatInt(row.hits_7d) }}</span></template>
          <template #cell-enabled="{ row }">
            <UiSwitch :model-value="row.enabled" @update:model-value="(value) => toggleRule(row, value)" />
          </template>
          <template #cell-operate="{ row }">
            <button class="link muted" type="button" @click="openDetail(row)">详情</button>
          </template>
        </UiTable>
      </div>
      <div class="table-foot">
        <span>共 {{ rules.length }} 条 · 7 日命中合计 {{ formatInt(hitsTotal) }}</span>
        <span style="margin-left: auto" class="aux-3">单条启停只影响后续请求，不追溯历史事件</span>
      </div>
    </div>

    <UiNotice tone="brand" title="两层概念要分清">
      <b>规则动作（自动）</b>：命中后由系统执行阻断或告警，改规则只影响后续请求，阻断返回 403 dlp_blocked，告警仅记录事件；<b>事件处置（人工）</b>：管理员在告警中心确认、标记误报、加入黑名单或封禁会话。
      <template #actions>
        <router-link class="btn sm" to="/events">去告警中心</router-link>
      </template>
    </UiNotice>

    <UiDrawer v-model="detailOpen" :title="detail ? detail.name : '规则详情'" :sub="detail ? `${detail.code} · ${label(DIRECTION_LABEL, detail.direction)} · ${label(ACTION_LABEL, detail.action)}` : ''">
      <div v-if="detail" class="stack" style="gap: 22px">
        <div class="drawer-section">
          <h3>结构化字段</h3>
          <table class="kv-table">
            <tbody>
              <tr><td>规则 ID</td><td><span class="mono">{{ detail.code }}</span></td></tr>
              <tr><td>名称</td><td>{{ detail.name }}</td></tr>
              <tr><td>类别</td><td>{{ detail.category }}</td></tr>
              <tr><td>方向</td><td>{{ label(DIRECTION_LABEL, detail.direction) }}</td></tr>
              <tr><td>动作</td><td>{{ label(ACTION_LABEL, detail.action) }}</td></tr>
              <tr><td>级别</td><td>{{ label(SEVERITY_LABEL, detail.severity) }}</td></tr>
              <tr><td>匹配方式</td><td>{{ label(MATCH_LABEL, detail.match_type) }}</td></tr>
              <tr><td>表达式</td><td><span class="mono">{{ detail.pattern || '—' }}</span></td></tr>
              <tr><td>词表编码</td><td><span class="mono">{{ detail.wordlist_code || '—' }}</span></td></tr>
              <tr><td>7 日命中</td><td>{{ formatInt(detail.hits_7d) }}</td></tr>
              <tr><td>状态</td><td>{{ detail.enabled ? '启用' : '停用' }}</td></tr>
              <tr><td>说明</td><td>{{ detail.description || '—' }}</td></tr>
            </tbody>
          </table>
        </div>
        <div class="drawer-section">
          <h3>原文片段</h3>
          <div class="code-box">{{ detail.raw_snippet || '导入文件未保留原文片段' }}</div>
          <div class="aux-3" style="margin-top: 8px">来自导入文件第 {{ detail.line_no || '—' }} 行</div>
        </div>
      </div>
      <template #footer>
        <span class="left">状态变更只影响后续请求</span>
        <button class="btn" type="button" @click="detailOpen = false">关闭</button>
        <button v-if="detail" class="btn primary" type="button" @click="toggleRule(detail, !detail.enabled)">
          {{ detail.enabled ? '停用此规则' : '启用此规则' }}
        </button>
      </template>
    </UiDrawer>

    <UiModal v-model="importOpen" title="导入规则文件" sub="Markdown 解析校验后生成草稿，需显式启用才生效" size="lg">
      <template v-if="!importResult">
        <div class="row" style="margin-bottom: 18px">
          <button class="chip" :class="{ on: importTab === 'paste' }" type="button" @click="importTab = 'paste'">粘贴内容</button>
          <button class="chip" :class="{ on: importTab === 'upload' }" type="button" @click="importTab = 'upload'">上传文件</button>
        </div>
        <div v-if="importTab === 'paste'" class="stack" style="gap: 18px">
          <div class="field">
            <label>文件名</label>
            <input v-model="importForm.filename" class="input" placeholder="pasted.md" />
            <div class="hint">仅用于版本记录，可与实际文件名不同</div>
          </div>
          <div class="field">
            <label>Markdown 内容 <span class="req">*</span></label>
            <textarea v-model="importForm.content" class="textarea" placeholder="# 规则集：客户数据保护&#10;&#10;## R-001 身份证号&#10;- 类别: 个人敏感信息&#10;- 方向: 入向"></textarea>
          </div>
        </div>
        <div v-else class="field">
          <label>选择 .md 文件 <span class="req">*</span></label>
          <input class="input" type="file" accept=".md,.markdown,text/markdown" @change="onImportFile" />
          <div class="hint">{{ importForm.filename || '支持 .md / .markdown，单文件不超过 1 MB' }}</div>
        </div>

        <div class="form-grid" style="margin-top: 22px">
          <div class="field">
            <label>导入模式</label>
            <div class="radio-row">
              <label class="radio-card" :class="{ on: importForm.mode === 'overwrite' }">
                <input v-model="importForm.mode" type="radio" value="overwrite" />
                <span>
                  <span class="rc-t">覆盖</span>
                  <span class="rc-s">以新文件为准，未出现的规则记为停用</span>
                </span>
              </label>
              <label class="radio-card" :class="{ on: importForm.mode === 'append' }">
                <input v-model="importForm.mode" type="radio" value="append" />
                <span>
                  <span class="rc-t">追加</span>
                  <span class="rc-s">保留生效版本中未出现在新文件的规则</span>
                </span>
              </label>
            </div>
          </div>
          <div class="field">
            <label>强制导入</label>
            <label class="checkbox"><input v-model="importForm.force" type="checkbox" />相同文件仍生成新版本</label>
            <div class="hint">未勾选时，与历史版本内容完全一致的文件会被拒绝导入</div>
          </div>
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
        <div v-if="(importResult.warnings || []).length" class="field" style="margin-top: 18px">
          <label>编译提示</label>
          <div class="code-box">
            <div v-for="(item, index) in importResult.warnings" :key="index">{{ item }}</div>
          </div>
        </div>
        <UiNotice tone="warn" title="已生成草稿，未生效" style="margin-top: 20px">
          草稿 v{{ importResult.version_no }} 尚未作用于请求；需在草稿卡点击「启用草稿」，二次确认后才会对后续请求生效，随时可回滚。
        </UiNotice>
      </template>

      <template #footer>
        <span class="left">{{ importResult ? '草稿不会自动启用' : '解析失败的行不会写入版本，不影响其他条' }}</span>
        <template v-if="importResult">
          <button class="btn" type="button" @click="importOpen = false">完成</button>
          <button class="btn primary" type="button" @click="closeImportAndActivate">去启用草稿</button>
        </template>
        <template v-else>
          <button class="btn" type="button" @click="importOpen = false">取消</button>
          <button class="btn primary" type="button" :disabled="importing" @click="submitImport">解析并生成草稿</button>
        </template>
      </template>
    </UiModal>

    <UiModal v-model="runOpen" title="规则试跑" sub="用生效版本对文本做一次判断，不产生真实调用与事件" size="md">
      <div class="stack" style="gap: 18px">
        <div class="field">
          <label>待检测文本 <span class="req">*</span></label>
          <textarea v-model="runForm.text" class="textarea" placeholder="粘贴一段请求内容，例如：请把这份名单发给 13800138000"></textarea>
        </div>
        <div class="field" style="max-width: 220px">
          <label>检测方向</label>
          <select v-model="runForm.direction" class="select">
            <option value="in">入向（请求内容）</option>
            <option value="out">出向（模型回复）</option>
          </select>
        </div>
        <template v-if="runResult">
          <div class="row-wrap">
            <UiBadge :text="`命中 ${(runResult.matched || []).length} 条规则`" :tone="runResult.matched?.length ? 'warn' : 'ok'" />
            <UiBadge :text="`结论 ${runResult.action === 'block' ? '阻断' : runResult.action === 'alert' ? '告警' : '放行'}`" :tone="actionTone(runResult.action)" dot />
            <span class="aux-3">试跑版本 {{ runResult.version_no ? `v${runResult.version_no}` : '—' }}</span>
          </div>
          <div class="aux">{{ runConclusion }}</div>
          <div class="card-body tight" style="border: 1px solid var(--line-3); border-radius: 8px">
            <UiTable :columns="matchedColumns" :rows="runResult.matched || []" empty="未命中任何规则">
              <template #cell-code="{ row }"><span class="mono">{{ row.code }}</span></template>
              <template #cell-name="{ row }"><span class="ell" :title="row.name">{{ row.name }}</span></template>
              <template #cell-action="{ row }">
                <UiBadge :text="label(ACTION_LABEL, row.action)" :tone="actionTone(row.action)" />
              </template>
              <template #cell-severity="{ row }">
                <UiBadge :text="label(SEVERITY_LABEL, row.severity)" :tone="severityTone(row.severity)" />
              </template>
              <template #cell-hit="{ row }"><span class="mono ell" :title="row.hit">{{ row.hit }}</span></template>
            </UiTable>
          </div>
          <div class="field">
            <label>脱敏片段</label>
            <div class="code-box">{{ runResult.snippet || '没有命中片段' }}</div>
          </div>
        </template>
      </div>
      <template #footer>
        <span class="left">试跑不落库，不改变事件与命中计数</span>
        <button class="btn" type="button" @click="runOpen = false">关闭</button>
        <button class="btn primary" type="button" :disabled="running" @click="submitRun">开始试跑</button>
      </template>
    </UiModal>

    <UiModal v-model="versionsOpen" title="规则版本历史" sub="启用与回滚都会写入操作记录；历史版本可随时回滚" size="lg">
      <div class="card-body tight" style="border: 1px solid var(--line-3); border-radius: 8px">
        <UiTable :columns="versionColumns" :rows="versions" empty="还没有导入过规则文件">
          <template #cell-version_no="{ row }">
            <div class="cell-2">
              <span class="mono">v{{ row.version_no }}</span>
              <span class="s">{{ formatDateTime(row.created_at) }}</span>
            </div>
          </template>
          <template #cell-status="{ row }">
            <UiBadge :text="label(STATUS_LABEL, row.status)" :tone="statusTone(row.status)" dot />
          </template>
          <template #cell-source_filename="{ row }">
            <span class="mono ell" :title="row.source_filename">{{ row.source_filename }}</span>
          </template>
          <template #cell-counts="{ row }"><span class="aux">通过 {{ row.pass_count }} · 失败 {{ row.fail_count }}</span></template>
          <template #cell-activated_at="{ row }"><span class="aux">{{ formatDateTime(row.activated_at) }}</span></template>
          <template #cell-operate="{ row }">
            <div class="actions" style="justify-content: flex-end">
              <button class="link muted" type="button" @click="openRaw(row)">原文</button>
              <button v-if="row.status === 'archived'" class="link" type="button" @click="askRollback(row)">回滚</button>
              <button v-else-if="row.status === 'draft'" class="link" type="button" @click="askActivateVersion(row)">启用</button>
              <span v-else class="aux-3">当前生效</span>
            </div>
          </template>
        </UiTable>
      </div>
    </UiModal>

    <UiModal v-model="rawOpen" :title="rawTitle" sub="版本原始 Markdown 文件" size="lg">
      <div class="code-box">{{ rawText || '该版本没有保留原文' }}</div>
      <template #footer>
        <button class="btn" type="button" @click="rawOpen = false">关闭</button>
      </template>
    </UiModal>

    <UiModal v-model="reportOpen" :title="reportTitle" sub="解析通过的行已写入该版本，失败行未写入">
      <div class="row-wrap" style="margin-bottom: 16px">
        <UiBadge :text="`通过 ${reportData.pass} 条`" tone="ok" />
        <UiBadge :text="`失败 ${reportData.fail} 条`" tone="warn" />
      </div>
      <div class="card-body tight" style="border: 1px solid var(--line-3); border-radius: 8px; max-height: 320px; overflow: auto">
        <UiTable :columns="failureColumns" :rows="reportData.failures" empty="没有解析失败项">
          <template #cell-line="{ row }"><span class="num">第 {{ row.line }} 行</span></template>
          <template #cell-rule_id="{ row }"><span class="mono">{{ row.rule_id || '—' }}</span></template>
          <template #cell-reason="{ row }"><span class="aux">{{ reasonText(row.reason) }}</span></template>
          <template #cell-detail="{ row }"><span class="aux">{{ row.detail || '—' }}</span></template>
        </UiTable>
      </div>
      <div class="field" style="margin-top: 18px">
        <label>未识别字段</label>
        <div v-if="reportData.ignored_fields.length" class="code-box">
          <div v-for="(item, index) in reportData.ignored_fields" :key="index">第 {{ item.line }} 行 · {{ item.field }}</div>
        </div>
        <div v-else class="aux-3">没有未识别字段。</div>
      </div>
      <template #footer>
        <span class="left">报告来自导入解析，未写入的行需要修正文件后重新导入</span>
        <button class="btn" type="button" @click="reportOpen = false">关闭</button>
      </template>
    </UiModal>

    <UiModal v-model="confirmOpen" :title="confirmState.title" :sub="confirmState.sub">
      <div class="stack" style="gap: 10px">
        <div v-for="(line, index) in confirmState.lines" :key="index" class="aux">{{ line }}</div>
      </div>
      <template #footer>
        <span class="left">{{ confirmState.hint }}</span>
        <button class="btn" type="button" @click="confirmOpen = false">取消</button>
        <button class="btn primary" type="button" :disabled="confirming" @click="runConfirm">{{ confirmState.ok }}</button>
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
import UiDrawer from '../components/UiDrawer.vue'
import UiSwitch from '../components/UiSwitch.vue'
import { api, query } from '../api/client'
import {
  ACTION_LABEL,
  DIRECTION_LABEL,
  SEVERITY_LABEL,
  STATUS_LABEL,
  actionTone,
  formatDateTime,
  formatInt,
  label,
  severityTone,
  statusTone
} from '../api/format'
import { errorText, toast } from '../composables/toast'

const MATCH_LABEL: Record<string, string> = { regex: '正则', keyword: '关键词', wordlist: '词表' }
const REASON_LABEL: Record<string, string> = {
  missing_field: '缺少必填字段',
  invalid_enum: '取值不在允许范围',
  duplicate_id: '版本内 ID 重复',
  regex_compile_error: '正则编译失败',
  regex_too_long: '正则表达式超长',
  wordlist_not_found: '引用的词表不存在',
  empty_section: '标题下没有字段',
  name_too_long: '名称超过 40 字',
  file_too_large: '文件超过 1 MB',
  too_many_sections: '段落数超过 500'
}

const loading = ref(false)
const rules = ref<any[]>([])
const versions = ref<any[]>([])
const activeVersion = ref<any>(null)
const draftVersion = ref<any>(null)
const draftDiff = ref<{ added: number; changed: number; removed: number } | null>(null)
const categories = ref<string[]>([])
const activeKeyCount = ref(0)

const filter = reactive({ q: '', category: '', direction: '', action: '', enabled: '' })

const ruleColumns = [
  { key: 'code', label: '规则 ID', width: '92px' },
  { key: 'name', label: '名称' },
  { key: 'category', label: '类别', width: '124px' },
  { key: 'direction', label: '方向', width: '68px' },
  { key: 'action', label: '动作', width: '76px' },
  { key: 'severity', label: '级别', width: '64px' },
  { key: 'match_type', label: '匹配方式', width: '92px' },
  { key: 'hits_7d', label: '7 日命中', width: '88px', align: 'right' as const },
  { key: 'enabled', label: '状态', width: '72px' },
  { key: 'operate', label: '操作', width: '68px', align: 'action' as const }
]
const failureColumns = [
  { key: 'line', label: '行号', width: '92px' },
  { key: 'rule_id', label: '规则 ID', width: '92px' },
  { key: 'reason', label: '原因', width: '150px' },
  { key: 'detail', label: '明细' }
]
const matchedColumns = [
  { key: 'code', label: '规则 ID', width: '92px' },
  { key: 'name', label: '名称' },
  { key: 'action', label: '动作', width: '76px' },
  { key: 'severity', label: '级别', width: '64px' },
  { key: 'hit', label: '命中内容', width: '160px' }
]
const versionColumns = [
  { key: 'version_no', label: '版本', width: '132px' },
  { key: 'status', label: '状态', width: '92px' },
  { key: 'source_filename', label: '来源文件' },
  { key: 'counts', label: '解析', width: '140px' },
  { key: 'activated_at', label: '启用时间', width: '140px' },
  { key: 'operate', label: '操作', width: '132px', align: 'action' as const }
]

const hitsTotal = computed(() => rules.value.reduce((sum, row) => sum + (row.hits_7d || 0), 0))
const ignoredCount = computed(() => (draftVersion.value?.parse_report?.ignored_fields || []).length)
const canRollback = computed(() => versions.value.some((item) => item.status === 'archived'))

function reasonText(reason: string | null | undefined) {
  if (!reason) return '—'
  return REASON_LABEL[reason] || reason
}

function currentQuery() {
  return {
    q: filter.q,
    category: filter.category,
    direction: filter.direction,
    action: filter.action,
    enabled: filter.enabled
  }
}

async function loadAll() {
  loading.value = true
  try {
    const [listData, versionData, keyData] = await Promise.all([
      api.get<any>(`/rules${query(currentQuery())}`),
      api.get<any>('/rules/versions'),
      api.get<any>('/keys')
    ])
    rules.value = listData.items || []
    activeVersion.value = listData.active_version || null
    draftVersion.value = listData.draft_version || null
    if (!filter.category) categories.value = listData.categories || []
    versions.value = versionData.items || []
    activeKeyCount.value = (keyData.items || []).filter((item: any) => item.status === 'active').length
    await loadDiff()
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    loading.value = false
  }
}

async function loadRules() {
  loading.value = true
  try {
    const data = await api.get<any>(`/rules${query(currentQuery())}`)
    rules.value = data.items || []
    activeVersion.value = data.active_version || null
    draftVersion.value = data.draft_version || null
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    loading.value = false
  }
}

async function loadDiff() {
  if (!draftVersion.value || !activeVersion.value) {
    draftDiff.value = null
    return
  }
  try {
    const [draftData, activeData] = await Promise.all([
      api.get<any>(`/rules${query({ version_id: draftVersion.value.id })}`),
      api.get<any>(`/rules${query({ version_id: activeVersion.value.id })}`)
    ])
    draftDiff.value = computeDiff(activeData.items || [], draftData.items || [])
  } catch {
    draftDiff.value = null
  }
}

function computeDiff(before: any[], after: any[]) {
  const beforeMap = new Map<string, any>(before.map((item: any) => [item.code, item] as [string, any]))
  const afterMap = new Map<string, any>(after.map((item: any) => [item.code, item] as [string, any]))
  let added = 0
  let changed = 0
  let removed = 0
  after.forEach((item: any) => {
    const old = beforeMap.get(item.code)
    if (!old) {
      added += 1
      return
    }
    const diff =
      old.pattern !== item.pattern ||
      old.action !== item.action ||
      old.direction !== item.direction ||
      old.severity !== item.severity ||
      old.match_type !== item.match_type ||
      old.wordlist_code !== item.wordlist_code
    if (diff) changed += 1
  })
  before.forEach((item: any) => {
    if (!afterMap.has(item.code)) removed += 1
  })
  return { added, changed, removed }
}

let searchTimer = 0
function onSearch() {
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => loadRules(), 320)
}

async function toggleRule(row: any, enabled: boolean) {
  if (!row) return
  try {
    const data = await api.patch<any>(`/rules/${row.id}`, { enabled })
    row.enabled = data.enabled
    if (detail.value && detail.value.id === row.id) detail.value = { ...detail.value, enabled: data.enabled }
    toast.ok(`${data.code} 已${data.enabled ? '启用' : '停用'}，对后续请求生效`)
  } catch (error) {
    toast.bad(errorText(error))
  }
}

const detailOpen = ref(false)
const detail = ref<any>(null)

function openDetail(row: any) {
  detail.value = row
  detailOpen.value = true
}

const importOpen = ref(false)
const importTab = ref<'paste' | 'upload'>('paste')
const importForm = reactive({ content: '', filename: 'pasted.md', mode: 'overwrite', force: false })
const importResult = ref<any>(null)
const importing = ref(false)

function openImport() {
  importTab.value = 'paste'
  importForm.content = ''
  importForm.filename = 'pasted.md'
  importForm.mode = 'overwrite'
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
    toast.bad('请粘贴或上传规则文件内容')
    return
  }
  importing.value = true
  try {
    importResult.value = await api.post<any>('/rules/import', {
      content: importForm.content,
      filename: importForm.filename || 'pasted.md',
      mode: importForm.mode,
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

function closeImportAndActivate() {
  importOpen.value = false
  askActivateDraft()
}

const runOpen = ref(false)
const runForm = reactive({ text: '', direction: 'in' })
const runResult = ref<any>(null)
const running = ref(false)

const runConclusion = computed(() => {
  if (!runResult.value) return ''
  const count = (runResult.value.matched || []).length
  if (!count) return '未命中任何规则，本次试跑结论为放行；如需拦截请补充规则后重新导入并启用。'
  if (runResult.value.action === 'block') return `命中规则中含阻断动作，本次请求将被拦截并返回 403 dlp_blocked，同时生成事件。`
  return `命中规则均为告警动作，请求正常放行，仅生成事件供人工在告警中心处置。`
})

function openRun() {
  runResult.value = null
  runForm.text = ''
  runForm.direction = 'in'
  runOpen.value = true
}

async function submitRun() {
  if (!runForm.text.trim()) {
    toast.bad('请输入待检测文本')
    return
  }
  running.value = true
  try {
    runResult.value = await api.post<any>('/rules/test-run', { text: runForm.text, direction: runForm.direction })
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    running.value = false
  }
}

const versionsOpen = ref(false)
const rawOpen = ref(false)
const rawTitle = ref('')
const rawText = ref('')

function openVersions() {
  versionsOpen.value = true
}

async function openRaw(row: any) {
  try {
    const data = await api.get<any>(`/rules/versions/${row.id}`)
    rawTitle.value = `v${row.version_no} 原文`
    rawText.value = data.raw_md || ''
    rawOpen.value = true
  } catch (error) {
    toast.bad(errorText(error))
  }
}

const reportOpen = ref(false)
const reportTitle = ref('')
const reportData = ref<{ pass: number; fail: number; failures: any[]; ignored_fields: any[] }>({ pass: 0, fail: 0, failures: [], ignored_fields: [] })

function openDraftReport() {
  if (!draftVersion.value) return
  const report = draftVersion.value.parse_report || {}
  reportTitle.value = `草稿 v${draftVersion.value.version_no} 校验报告`
  reportData.value = {
    pass: draftVersion.value.pass_count || 0,
    fail: draftVersion.value.fail_count || 0,
    failures: report.failures || [],
    ignored_fields: report.ignored_fields || []
  }
  reportOpen.value = true
}

const confirmOpen = ref(false)
const confirming = ref(false)
const confirmState = reactive({
  title: '',
  sub: '',
  lines: [] as string[],
  ok: '确认',
  hint: '',
  run: null as null | (() => Promise<void>)
})

function askConfirm(payload: { title: string; sub: string; lines: string[]; ok: string; hint: string; run: () => Promise<void> }) {
  confirmState.title = payload.title
  confirmState.sub = payload.sub
  confirmState.lines = payload.lines
  confirmState.ok = payload.ok
  confirmState.hint = payload.hint
  confirmState.run = payload.run
  confirmOpen.value = true
}

async function runConfirm() {
  const action = confirmState.run
  if (!action) return
  confirming.value = true
  try {
    await action()
    confirmOpen.value = false
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    confirming.value = false
  }
}

function askActivateDraft() {
  const draft = draftVersion.value
  if (!draft) return
  askConfirm({
    title: `启用草稿 v${draft.version_no}？`,
    sub: '启用后立即作用于后续请求，可随时回滚',
    lines: [
      `影响 ${activeKeyCount.value} 把在用私钥：启用后这些私钥的后续请求按新规则集判断。`,
      '启用后立即作用于后续请求，已产生的调用与事件不受影响。',
      activeVersion.value ? `当前生效版本 v${activeVersion.value.version_no} 将归档为历史版本，可回滚。` : '启用后该版本成为首个生效版本，可随时回滚到历史版本。',
      '本次操作写入操作记录。'
    ],
    ok: '启用',
    hint: '草稿启用前不影响任何请求',
    run: async () => {
      const data = await api.post<any>(`/rules/versions/${draft.id}/activate`)
      toast.ok(`规则版本 v${data.version_no} 已生效`)
      await loadAll()
    }
  })
}

function askAbandonDraft() {
  const draft = draftVersion.value
  if (!draft) return
  askConfirm({
    title: `放弃草稿 v${draft.version_no}？`,
    sub: '草稿与解析结果将被归档，不可恢复',
    lines: [
      '放弃后该草稿从待启用列表中移除，需要重新导入文件才能再次生成。',
      '当前生效版本与正在执行的规则不受影响。',
      '本次操作写入操作记录。'
    ],
    ok: '放弃草稿',
    hint: '放弃不会影响线上判断',
    run: async () => {
      await api.post<any>(`/rules/versions/${draft.id}/abandon`)
      toast.ok(`草稿 v${draft.version_no} 已放弃`)
      await loadAll()
    }
  })
}

function askRollback(row: any) {
  askConfirm({
    title: `回滚到 v${row.version_no}？`,
    sub: '回滚只影响后续请求',
    lines: [
      activeVersion.value ? `当前生效版本 v${activeVersion.value.version_no} 将归档为历史版本。` : '当前没有生效版本。',
      `回滚后后续请求按 v${row.version_no} 的规则集判断，已产生的调用与事件不变。`,
      '回滚后仍可再次切回其他历史版本。'
    ],
    ok: '回滚',
    hint: '历史版本保留，可反复切换',
    run: async () => {
      const data = await api.post<any>(`/rules/versions/${row.id}/rollback`)
      toast.ok(`已回滚到规则版本 v${data.version_no}`)
      await loadAll()
    }
  })
}

function askActivateVersion(row: any) {
  askConfirm({
    title: `启用版本 v${row.version_no}？`,
    sub: '启用后立即作用于后续请求',
    lines: [
      `影响 ${activeKeyCount.value} 把在用私钥的后续请求。`,
      activeVersion.value ? `当前生效版本 v${activeVersion.value.version_no} 将归档为历史版本，可回滚。` : '启用后该版本成为首个生效版本。',
      '本次操作写入操作记录。'
    ],
    ok: '启用',
    hint: '未生效的版本不影响线上判断',
    run: async () => {
      const data = await api.post<any>(`/rules/versions/${row.id}/activate`)
      toast.ok(`规则版本 v${data.version_no} 已生效`)
      await loadAll()
    }
  })
}

onMounted(() => loadAll())
</script>
