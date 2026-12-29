"""Prometheus 指标（仅运维可见，不进入产品页面，不含任何比率类业务指标）。"""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

REQUESTS = Counter("gov_requests_total", "受管请求数", ["route", "status", "code"])
DURATION = Histogram("gov_request_duration_seconds", "阶段耗时", ["stage"], buckets=(0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1, 3, 10))
DLP_SCAN = Histogram("gov_dlp_scan_duration_seconds", "DLP 检测耗时", ["direction"], buckets=(0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1, 2))
DLP_ERRORS = Counter("gov_dlp_errors_total", "DLP 异常次数", ["reason"])
EVENTS = Counter("gov_events_total", "事件数", ["source", "action", "severity"])
QUOTA_DENIALS = Counter("gov_quota_denials_total", "额度拒绝数", ["quota_type"])
BANNED = Gauge("gov_banned_sessions", "封禁中会话数")
OUTBOX_PENDING = Gauge("gov_outbox_pending", "outbox 待处理任务", ["topic"])
LEDGER_LAG = Gauge("gov_ledger_lag_seconds", "记账延迟秒数")
LITELLM_UP = Gauge("litellm_up", "LiteLLM 健康", [])
