export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 }).format(value)
}

export function formatInt(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 0 }).format(value)
}

export function formatCost(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  if (value === 0) return '0.00'
  if (value < 0.01) return value.toFixed(4)
  return value.toFixed(2)
}

export function formatPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined) return '—'
  return `${(value * 100).toFixed(digits)}%`
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '—'
  return formatDateTime(value).slice(0, 10)
}

export function shortId(value: string | null | undefined, size = 8): string {
  if (!value) return '—'
  return value.length <= size ? value : value.slice(0, size)
}

export function daysLeft(value: string | null | undefined): number | null {
  if (!value) return null
  const diff = new Date(value).getTime() - Date.now()
  return Math.floor(diff / 86400000)
}

export function relativeTime(value: string | null | undefined): string {
  if (!value) return '—'
  const diff = Date.now() - new Date(value).getTime()
  if (Number.isNaN(diff)) return value
  const minutes = Math.floor(diff / 60000)
  if (minutes < 1) return '刚刚'
  if (minutes < 60) return `${minutes} 分钟前`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} 小时前`
  return `${Math.floor(hours / 24)} 天前`
}

export const METRIC_LABEL: Record<string, string> = {
  request_count: '请求次数',
  window_cost: '窗口成本',
  failure_rate: '失败率',
  off_hours_ratio: '非工作时段占比',
  model_switch_count: '高阶模型切换次数',
  volume_vs_baseline: '调用量相对基线'
}

export const DIMENSION_LABEL: Record<string, string> = {
  member: '账号',
  key: '私钥',
  dept: '部门',
  model: '模型',
  ip: 'IP',
  session: '会话'
}

export const WINDOW_LABEL: Record<string, string> = {
  '10m': '10 分钟',
  '15m': '15 分钟',
  '30m': '30 分钟',
  '60m': '60 分钟',
  day: '当日'
}

export const UNIT_LABEL: Record<string, string> = {
  count: '次',
  cny: '元',
  percent: '%',
  times: '倍',
  token: 'token',
  request: '次'
}

export const ACTION_LABEL: Record<string, string> = { block: '阻断', alert: '告警', confirm: '确认', false_positive: '误报' }
export const SEVERITY_LABEL: Record<string, string> = { high: '高', medium: '中', low: '低' }
export const DIRECTION_LABEL: Record<string, string> = { in: '入向', out: '出向', both: '双向' }
export const SOURCE_LABEL: Record<string, string> = { rule: '内容规则', behavior: '行为规则', list: '名单', system: '系统' }
export const STATUS_LABEL: Record<string, string> = {
  ok: '正常',
  model_not_allowed: '模型越权',
  blocklisted: '黑名单',
  session_banned: '会话封禁',
  dlp_blocked: '内容阻断',
  behavior_blocked: '行为阻断',
  quota_key: '私钥额度',
  quota_dept: '部门额度',
  rate_limited: '限流',
  upstream_error: '上游异常',
  pending: '待处置',
  confirmed: '已确认',
  false_positive: '误报',
  active: '生效中',
  draft: '草稿',
  archived: '已归档',
  revoked: '已回收',
  expired: '已过期',
  exhausted: '额度用尽',
  disabled: '已停用',
  released: '已解封',
  inactive: '已停用'
}

export function label(map: Record<string, string>, key: string | null | undefined): string {
  if (!key) return '—'
  return map[key] || key
}

export function severityTone(severity: string | null | undefined): string {
  if (severity === 'high') return 'bad'
  if (severity === 'medium') return 'warn'
  return 'plain'
}

export function actionTone(action: string | null | undefined): string {
  return action === 'block' ? 'bad' : action === 'alert' ? 'warn' : 'plain'
}

export function statusTone(status: string | null | undefined): string {
  if (!status) return 'plain'
  if (['ok', 'active', 'confirmed', 'synced'].includes(status)) return 'ok'
  if (['pending', 'draft', 'exhausted', 'warn', 'expired'].includes(status)) return 'warn'
  if (['revoked', 'blocklisted', 'dlp_blocked', 'behavior_blocked', 'session_banned', 'upstream_error', 'rate_limited', 'false_positive'].includes(status)) return 'bad'
  return 'plain'
}

export function downloadCsv(resource: string) {
  window.open(`/api/admin/v1/exports/${resource}.csv`, '_blank')
}
