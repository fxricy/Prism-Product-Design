"""管理面序列化：字段名、单位、格式统一（H-2 一致性）。"""

from __future__ import annotations

from typing import Any

from gov.common.period import iso
from gov.models import (
    ApiKey,
    BehaviorScenario,
    BehaviorVersion,
    Call,
    Channel,
    Department,
    Event,
    ListEntry,
    Member,
    PriceItem,
    PriceVersion,
    Rule,
    RuleVersion,
    SessionBan,
)


def dept_out(row: Department, member_count: int = 0, key_count: int = 0) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "code": row.code,
        "name": row.name,
        "parent_id": str(row.parent_id) if row.parent_id else None,
        "path": row.path,
        "status": row.status,
        "budget_unit": row.budget_unit,
        "monthly_budget": float(row.monthly_budget),
        "budget_used": float(row.budget_used),
        "period": row.period,
        "member_count": member_count,
        "key_count": key_count,
        "remark": row.remark,
    }


def member_out(row: Member, dept: Department | None = None, key_count: int = 0, usage: float = 0.0) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "employee_no": row.employee_no,
        "name": row.name,
        "account_id": row.account_id,
        "dept_id": str(row.dept_id),
        "dept_code": dept.code if dept else None,
        "dept_name": dept.name if dept else None,
        "status": row.status,
        "departed_at": iso(row.departed_at),
        "risk_flag": row.risk_flag,
        "key_count": key_count,
        "usage": round(usage, 2),
        "remark": row.remark,
    }


def key_out(row: ApiKey, member: Member | None = None, dept: Department | None = None, ban: dict | None = None) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "key_alias": row.key_alias,
        "secret_last4": row.secret_last4,
        "status": row.status,
        "member_id": str(row.member_id),
        "member_name": member.name if member else None,
        "employee_no": member.employee_no if member else None,
        "dept_id": str(row.dept_id),
        "dept_name": dept.name if dept else None,
        "dept_code": dept.code if dept else None,
        "purpose": row.purpose,
        "allowed_models": list(row.allowed_models or []),
        "quota_unit": row.quota_unit,
        "quota_limit": float(row.quota_limit),
        "quota_used": float(row.quota_used),
        "quota_remaining": max(0.0, float(row.quota_limit) - float(row.quota_used)),
        "period": row.period,
        "expires_at": iso(row.expires_at),
        "rpm": row.rpm,
        "tpm": row.tpm,
        "max_concurrency": row.max_concurrency,
        "sync_state": row.sync_state,
        "created_at": iso(row.created_at),
        "revoked_at": iso(row.revoked_at),
        "ban": ban,
    }


def rule_version_out(row: RuleVersion) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "version_no": row.version_no,
        "status": row.status,
        "source_filename": row.source_filename,
        "file_sha256": row.file_sha256,
        "parse_report": row.parse_report,
        "pass_count": row.pass_count,
        "fail_count": row.fail_count,
        "version_hash": row.version_hash,
        "created_by": row.created_by,
        "created_at": iso(row.created_at),
        "activated_by": row.activated_by,
        "activated_at": iso(row.activated_at),
        "previous_version_id": str(row.previous_version_id) if row.previous_version_id else None,
    }


def rule_out(row: Rule) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "code": row.code,
        "name": row.name,
        "category": row.category,
        "direction": row.direction,
        "action": row.action,
        "severity": row.severity,
        "match_type": row.match_type,
        "pattern": row.pattern,
        "wordlist_code": row.wordlist_code,
        "enabled": row.enabled,
        "description": row.description,
        "raw_snippet": row.raw_snippet,
        "line_no": row.line_no,
    }


def behavior_version_out(row: BehaviorVersion) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "version_no": row.version_no,
        "status": row.status,
        "source_filename": row.source_filename,
        "parse_report": row.parse_report,
        "pass_count": row.pass_count,
        "fail_count": row.fail_count,
        "created_by": row.created_by,
        "created_at": iso(row.created_at),
        "activated_at": iso(row.activated_at),
    }


def scenario_out(row: BehaviorScenario) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "code": row.code,
        "name": row.name,
        "dimension": row.dimension,
        "scope_type": row.scope_type,
        "scope_dept_ids": list(row.scope_dept_ids or []),
        "metric": row.metric,
        "threshold": float(row.threshold),
        "unit": row.unit,
        "window": row.window,
        "consecutive": row.consecutive,
        "action": row.action,
        "severity": row.severity,
        "ban_minutes": row.ban_minutes,
        "enabled": row.enabled,
        "priority": row.priority,
        "description": row.description,
        "baseline_days": row.baseline_days,
        "raw_snippet": row.raw_snippet,
        "line_no": row.line_no,
    }


def event_out(row: Event) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "event_no": row.event_no,
        "ts": iso(row.ts),
        "source": row.source,
        "rule_code": row.rule_code,
        "rule_name": row.rule_name,
        "scenario_code": row.scenario_code,
        "scenario_name": row.scenario_name,
        "direction": row.direction,
        "action": row.action,
        "severity": row.severity,
        "status": row.status,
        "subject_type": row.subject_type,
        "subject_label": row.subject_label,
        "member_id": str(row.member_id) if row.member_id else None,
        "dept_id": str(row.dept_id) if row.dept_id else None,
        "key_id": str(row.key_id) if row.key_id else None,
        "session_id": row.session_id,
        "request_id": row.request_id,
        "model": row.model,
        "ip": row.ip,
        "snippet_masked": row.snippet_masked,
        "detail": row.detail,
        "handled_by": row.handled_by,
        "handled_at": iso(row.handled_at),
        "handle_note": row.handle_note,
        "version": row.version,
    }


def call_out(row: Call) -> dict[str, Any]:
    return {
        "request_id": row.request_id,
        "ts": iso(row.ts),
        "key_alias": row.key_alias,
        "key_id": str(row.key_id) if row.key_id else None,
        "member_id": str(row.member_id) if row.member_id else None,
        "dept_id": str(row.dept_id) if row.dept_id else None,
        "model": row.model,
        "upstream_model": row.upstream_model,
        "prompt_tokens": row.prompt_tokens,
        "completion_tokens": row.completion_tokens,
        "cached_tokens": row.cached_tokens,
        "total_tokens": row.total_tokens,
        "estimated": row.estimated,
        "cost": float(row.cost),
        "price_version_no": row.price_version_no,
        "price_version_id": str(row.price_version_id) if row.price_version_id else None,
        "unit_prices": row.unit_prices,
        "status": row.status,
        "http_status": row.http_status,
        "dlp_action": row.dlp_action,
        "dlp_direction": row.dlp_direction,
        "dlp_rules": list(row.dlp_rules or []),
        "event_id": str(row.event_id) if row.event_id else None,
        "session_id": row.session_id,
        "ip": row.ip,
        "stream": row.stream,
        "latency_ms": row.latency_ms,
        "upstream_latency_ms": row.upstream_latency_ms,
        "latency_breakdown": row.latency_breakdown,
        "ledger_state": row.ledger_state,
    }


def ban_out(row: SessionBan, event_no: str | None = None, remaining_seconds: int = 0, key_alias: str | None = None) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "session_id": row.session_id,
        "key_alias": key_alias,
        "reason": row.reason,
        "minutes": row.minutes,
        "status": row.status,
        "started_at": iso(row.started_at),
        "expires_at": iso(row.expires_at),
        "released_at": iso(row.released_at),
        "remaining_seconds": remaining_seconds,
        "remaining_minutes": max(0, remaining_seconds // 60),
        "source_event_id": str(row.source_event_id) if row.source_event_id else None,
        "source_event_no": event_no,
        "created_by": row.created_by,
    }


def list_out(row: ListEntry, conflict: bool = False, event_no: str | None = None) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "entry_no": row.entry_no,
        "side": row.side,
        "object_type": row.object_type,
        "object_value": row.object_value,
        "reason": row.reason,
        "source": row.source,
        "source_event_id": str(row.source_event_id) if row.source_event_id else None,
        "source_event_no": event_no,
        "expires_at": iso(row.expires_at),
        "status": row.status,
        "created_by": row.created_by,
        "created_at": iso(row.created_at),
        "conflict": conflict,
    }


def channel_out(row: Channel, credential_last4: str | None = None) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "public_name": row.public_name,
        "vendor": row.vendor,
        "upstream_model": row.upstream_model,
        "api_base": row.api_base,
        "timeout_s": row.timeout_s,
        "retries": row.retries,
        "status": row.status,
        "model_tier": row.model_tier,
        "credential_last4": credential_last4,
        "last_test_at": iso(row.last_test_at),
        "last_test_ok": row.last_test_ok,
        "last_test_message": row.last_test_message,
        "remark": row.remark,
    }


def price_version_out(row: PriceVersion, items: list[PriceItem] | None = None) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "version_no": row.version_no,
        "status": row.status,
        "currency": row.currency,
        "effective_from": row.effective_from.isoformat(),
        "published_by": row.published_by,
        "published_at": iso(row.published_at),
        "remark": row.remark,
        "items": [
            {
                "model": item.model,
                "input_per_1m": float(item.input_per_1m),
                "output_per_1m": float(item.output_per_1m),
                "cache_per_1m": float(item.cache_per_1m),
            }
            for item in (items or [])
        ],
    }
