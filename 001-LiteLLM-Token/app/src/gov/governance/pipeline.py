"""数据面治理管线：S0~S10（架构 2.3 / 4.2），顺序与短路语义严格按需求 5.1。"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gov.common.config import get_runtime_config
from gov.common.errors import (
    BehaviorBlocked,
    BlockListed,
    DlpBlocked,
    GovError,
    InternalError,
    ModelNotAllowed,
    SessionBanned,
    UpstreamError,
)
from gov.common.logging import get_logger
from gov.common.metrics import DLP_ERRORS, DLP_SCAN, REQUESTS
from gov.common.period import iso, now
from gov.dlp.mask import mask_text
from gov.dlp.behavior import BehaviorHit, engine as behavior_engine
from gov.dlp.matcher import ScanResult, completion_text, engine as rule_engine, normalize_scan_text
from gov.governance import events as event_service
from gov.governance import quota as quota_service
from gov.governance import ratelimit, session as session_service
from gov.governance.lists import engine as list_engine
from gov.governance.pricing import book as price_book, compute_cost, estimate_usage, usage_of
from gov.governance.subjects import Principal, resolve_principal
from gov.integrations.litellm_client import UpstreamResult, client as upstream_client
from gov.models import BehaviorScenario, BehaviorVersion, Call, Channel, Outbox

log = get_logger("gateway")


@dataclass
class Prepared:
    route: str
    request_id: str
    ip: str
    model: str
    stream: bool
    payload: dict[str, Any]
    model_tier: str = "standard"
    started_at: float = field(default_factory=time.perf_counter)
    principal: Principal | None = None
    session_id: str | None = None
    fingerprint: bool = False
    skip_content: bool = False
    dlp_in: ScanResult | None = None
    dlp_out: ScanResult | None = None
    dlp_action: str = "pass"
    dlp_direction: str | None = None
    hit_rules: list[str] = field(default_factory=list)
    quota: quota_service.QuotaState | None = None
    behavior_hit: BehaviorHit | None = None
    event_id: str | None = None
    stage_ms: dict[str, int] = field(default_factory=dict)
    forwarded: bool = False
    upstream_latency: int = 0
    retries: int = 0
    status: str = "ok"
    http_status: int = 200
    usage: dict[str, int] = field(default_factory=dict)
    estimated: bool = False
    cost: float = 0.0
    price_version_id: str | None = None
    price_version_no: int | None = None
    unit_prices: dict[str, Any] = field(default_factory=dict)
    upstream_model: str | None = None
    prompt_text: str = ""
    completion_text: str = ""

    @property
    def elapsed_ms(self) -> int:
        return int((time.perf_counter() - self.started_at) * 1000)

    def mark_stage(self, name: str, started: float) -> None:
        self.stage_ms[name] = int((time.perf_counter() - started) * 1000)


@dataclass
class ScenarioCache:
    scenarios: list[dict[str, Any]] = field(default_factory=list)
    loaded_at: float = 0.0

    async def load(self, session: AsyncSession, ttl: float = 30.0) -> list[dict[str, Any]]:
        if self.loaded_at and (time.time() - self.loaded_at) < ttl:
            return self.scenarios
        version = (
            await session.execute(
                select(BehaviorVersion).where(BehaviorVersion.status == "active").order_by(BehaviorVersion.activated_at.desc()).limit(1)
            )
        ).scalar_one_or_none()
        if version is None:
            self.scenarios = []
            self.loaded_at = time.time()
            return self.scenarios
        rows = (
            await session.execute(
                select(BehaviorScenario).where(
                    BehaviorScenario.behavior_version_id == version.id, BehaviorScenario.enabled.is_(True)
                )
            )
        ).scalars().all()
        self.scenarios = [
            {
                "id": str(row.id),
                "code": row.code,
                "name": row.name,
                "dimension": row.dimension,
                "scope_type": row.scope_type,
                "scope_dept_codes": list(row.scope_dept_ids or []),
                "metric": row.metric,
                "threshold": float(row.threshold),
                "unit": row.unit,
                "window": row.window,
                "consecutive": row.consecutive,
                "action": row.action,
                "severity": row.severity,
                "ban_minutes": row.ban_minutes,
                "priority": row.priority,
                "enabled": row.enabled,
                "baseline_days": row.baseline_days,
            }
            for row in rows
        ]
        self.loaded_at = time.time()
        return self.scenarios

    def invalidate(self) -> None:
        self.loaded_at = 0.0


scenarios = ScenarioCache()


def _behavior_ctx(prep: Prepared) -> dict[str, Any]:
    principal = prep.principal
    assert principal is not None
    return {
        "member_id": principal.member_id,
        "key_id": principal.key_id,
        "dept_code": principal.dept_code,
        "dept_id": principal.dept_id,
        "model": prep.model,
        "model_tier": prep.model_tier,
        "ip": prep.ip,
        "session_id": prep.session_id,
    }


async def _channel_state(session: AsyncSession, model: str) -> tuple[str | None, str]:
    """直查通道状态与档位：停用需立即生效，不走缓存（DEF-003）。"""
    row = (
        await session.execute(select(Channel.status, Channel.model_tier).where(Channel.public_name == model))
    ).first()
    if row is None:
        return None, "standard"
    return row[0], row[1] or "standard"


async def prepare(session: AsyncSession, prep: Prepared) -> None:
    """顺序执行 S1~S7；任一拒绝抛出 GovError（由调用方记账并返回）。"""
    stage = time.perf_counter()
    prep.principal = await resolve_principal(session, _bearer(prep.payload))
    principal = prep.principal
    prep.mark_stage("auth", stage)

    if prep.model and principal.allowed_models and prep.model not in principal.allowed_models:
        raise ModelNotAllowed(
            f"该私钥无权调用模型 {prep.model}",
            model=prep.model,
            allowed_models=principal.allowed_models,
        )
    channel_status, tier = await _channel_state(session, prep.model)
    prep.model_tier = tier
    if channel_status is not None and channel_status != "active":
        raise ModelNotAllowed(
            f"模型 {prep.model} 已停用，暂不可调用",
            model=prep.model,
            reason="model_disabled",
            channel_status=channel_status,
        )

    stage = time.perf_counter()
    black, white = await list_engine.check(prep.ip, principal.account_id, principal.dept_code, [principal.key_alias])
    prep.skip_content = white is not None
    prep.mark_stage("lists", stage)
    if black is not None:
        event = await event_service.record_event(
            session,
            source="list",
            action="block",
            severity="high",
            subject_type=black.object_type,
            subject_label=black.object_value,
            detail={"list_side": black.side, "object_type": black.object_type, "engine": "list", "entry_no": black.entry_no},
            snippet=None,
            member_id=principal.member_id,
            dept_id=principal.dept_id,
            key_id=principal.key_id,
            session_id=prep.session_id,
            request_id=prep.request_id,
            model=prep.model,
            ip=prep.ip,
        )
        if event is not None:
            prep.event_id = str(event.id)
        raise BlockListed(
            "命中黑名单，请求已阻断",
            list_entry_no=black.entry_no,
            object_type=black.object_type,
            object_value=black.object_value,
            event_id=prep.event_id,
        )

    stage = time.perf_counter()
    sidel, fingerprint = session_service.resolve_session(_session_header(prep.payload), principal.key_id, prep.ip)
    prep.session_id, prep.fingerprint = sidel, fingerprint
    await session_service.touch_session(
        session,
        prep.session_id,
        key_id=uuid.UUID(principal.key_id),
        member_id=uuid.UUID(principal.member_id),
        ip=prep.ip,
        fingerprint=fingerprint,
    )
    ban = await session_service.get_active_ban(prep.session_id)
    prep.mark_stage("session", stage)
    if ban is not None:
        remaining = _remaining_seconds(ban.get("expires_at"))
        raise SessionBanned(
            f"会话封禁中，剩余 {max(1, remaining // 60)} 分钟",
            session_id=prep.session_id,
            expires_at=ban.get("expires_at"),
            remaining_seconds=remaining,
            event_id=ban.get("source_event_id"),
            fingerprint=fingerprint,
        )

    cfg = get_runtime_config()
    dlp_reject: GovError | None = None
    stage = time.perf_counter()
    prep.prompt_text = normalize_scan_text(prep.payload.get("messages") or [])
    if prep.route == "embeddings":
        prep.prompt_text = _embeddings_text(prep.payload)
    if prep.skip_content:
        prep.dlp_action = "skipped"
    else:
        scan_started = time.perf_counter()
        result = await asyncio.to_thread(rule_engine.scan, prep.prompt_text, "in")
        DLP_SCAN.labels(direction="in").observe(time.perf_counter() - scan_started)
        prep.dlp_in = result
        prep.dlp_direction = "in"
        if result.error:
            DLP_ERRORS.labels(reason=result.error.split(":")[0]).inc()
            if cfg.dlp_fail_mode == "closed":
                prep.dlp_action = "block"
                dlp_reject = DlpBlocked("内容检测异常，按 fail-closed 策略阻断", direction="in", degraded=True)
                await event_service.record_event(
                    session,
                    source="system",
                    action="block",
                    severity="medium",
                    subject_type="system",
                    subject_label="DLP 检测异常",
                    detail={"engine": "rule", "reason": result.error, "degraded": True},
                    member_id=principal.member_id,
                    dept_id=principal.dept_id,
                    key_id=principal.key_id,
                    request_id=prep.request_id,
                    model=prep.model,
                    ip=prep.ip,
                )
            else:
                prep.dlp_action = "error"
        elif result.action == "block":
            first = result.first
            prep.dlp_action = "block"
            prep.hit_rules = result.codes
            event = await event_service.record_event(
                session,
                source="rule",
                action="block",
                severity=first.severity if first else "high",
                subject_type="member",
                subject_label=f"{principal.member_name}（{principal.employee_no}）",
                detail={**result.as_detail(), "direction": "in"},
                snippet=result.snippet,
                direction="in",
                rule_code=first.code if first else None,
                rule_name=first.name if first else None,
                member_id=principal.member_id,
                dept_id=principal.dept_id,
                key_id=principal.key_id,
                session_id=prep.session_id,
                request_id=prep.request_id,
                model=prep.model,
                ip=prep.ip,
            )
            if event is not None:
                prep.event_id = str(event.id)
            dlp_reject = DlpBlocked(
                f"请求命中规则 {first.code} {first.name}（入向，阻断）" if first else "请求命中内容规则，已阻断",
                rule_id=first.code if first else None,
                direction="in",
                event_id=prep.event_id,
                matched_rules=result.codes,
            )
        elif result.action == "alert":
            first = result.first
            prep.dlp_action = "alert"
            prep.hit_rules = result.codes
            event = await event_service.record_event(
                session,
                source="rule",
                action="alert",
                severity=first.severity if first else "medium",
                subject_type="member",
                subject_label=f"{principal.member_name}（{principal.employee_no}）",
                detail={**result.as_detail(), "direction": "in"},
                snippet=result.snippet,
                direction="in",
                rule_code=first.code if first else None,
                rule_name=first.name if first else None,
                member_id=principal.member_id,
                dept_id=principal.dept_id,
                key_id=principal.key_id,
                session_id=prep.session_id,
                request_id=prep.request_id,
                model=prep.model,
                ip=prep.ip,
            )
            if event is not None and prep.event_id is None:
                prep.event_id = str(event.id)
    prep.mark_stage("dlp_in", stage)

    # 行为统计：无论入向是否已阻断，均计入窗口（需求 5.1 / 架构 2.3 要点 2）
    stage = time.perf_counter()
    active_scenarios = await scenarios.load(session)
    prep.mark_stage("behavior_load", stage)
    stage = time.perf_counter()
    try:
        hits = await behavior_engine.record(_behavior_ctx(prep), active_scenarios)
    except Exception as exc:  # noqa: BLE001 - 行为引擎异常不阻断业务
        log.warning("behavior_engine_error", error=str(exc))
        hits = []
    prep.mark_stage("behavior", stage)
    if hits:
        hit = hits[0]
        prep.behavior_hit = hit
        subject_type, subject_label = _subject_of(hit.dimension, principal, prep)
        event = await event_service.record_event(
            session,
            source="behavior",
            action=hit.action,
            severity=hit.severity,
            subject_type=subject_type,
            subject_label=subject_label,
            scenario_code=hit.code,
            scenario_name=hit.name,
            detail={**hit.as_detail(), "session_id": prep.session_id},
            member_id=principal.member_id,
            dept_id=principal.dept_id,
            key_id=principal.key_id,
            session_id=prep.session_id,
            request_id=prep.request_id,
            model=prep.model,
            ip=prep.ip,
        )
        if event is not None and prep.event_id is None:
            prep.event_id = str(event.id)
        if hit.action == "block":
            if hit.ban_minutes:
                await session_service.ban_session(
                    session,
                    prep.session_id,
                    int(hit.ban_minutes),
                    f"行为场景 {hit.code} 阻断联动封禁",
                    key_id=uuid.UUID(principal.key_id),
                    member_id=uuid.UUID(principal.member_id),
                    created_by="system",
                    source_event_id=event.id if event is not None else None,
                )
                from gov.admin.audit import log_audit

                await log_audit(
                    session,
                    actor="system",
                    action_type="session.ban",
                    object_type="session",
                    object_id=prep.session_id,
                    summary=f"行为场景 {hit.code} {hit.name} 触发封禁 {hit.ban_minutes} 分钟",
                    after={"minutes": hit.ban_minutes, "scenario": hit.code},
                    ip=prep.ip,
                    request_id=prep.request_id,
                )
            if dlp_reject is None:
                dlp_reject = BehaviorBlocked(
                    f"请求命中行为场景 {hit.code} {hit.name}（{hit.metric} {hit.value:.0f} ≥ {hit.threshold:.0f}），已阻断",
                    scenario_id=hit.code,
                    metric=hit.metric,
                    threshold=hit.threshold,
                    window=hit.window,
                    event_id=prep.event_id,
                )

    if dlp_reject is not None:
        raise dlp_reject

    stage = time.perf_counter()
    prep.quota = await quota_service.check(
        session, principal.key_id, principal.dept_id, principal.key_alias, principal.dept_name
    )
    prep.mark_stage("quota", stage)

    stage = time.perf_counter()
    await ratelimit.check_rpm(principal.key_id, principal.rpm)
    prep.mark_stage("ratelimit", stage)


async def forward_chat(session: AsyncSession, prep: Prepared) -> UpstreamResult:
    principal = prep.principal
    assert principal is not None
    prep.forwarded = True
    payload = {key: value for key, value in prep.payload.items() if not key.startswith("_")}
    result = await upstream_client.chat(payload, _secret(prep))
    prep.upstream_latency = result.latency_ms
    prep.upstream_model = (result.payload or {}).get("model")
    if result.status_code >= 400:
        await _mark_failure(session, prep)
        if result.status_code in (429, 400, 403, 404):
            raise UpstreamError(
                "上游拒绝了本次请求",
                upstream_status=result.status_code,
                retryable=result.status_code == 429,
                upstream_message=mask_text(str((result.payload.get("error") or {}).get("message", ""))[:200]),
            )
        raise UpstreamError(
            "上游模型服务异常",
            upstream_status=result.status_code,
            retryable=True,
        ) from None
    await _post_success(session, prep, result.payload)
    return result


async def _post_success(session: AsyncSession, prep: Prepared, payload: dict[str, Any]) -> None:
    """出向检测、usage 与成本复算。"""
    principal = prep.principal
    assert principal is not None
    prep.completion_text = completion_text(payload)
    usage = usage_of(payload)
    if usage["total_tokens"] <= 0:
        usage = estimate_usage(prep.prompt_text, prep.completion_text)
        prep.estimated = True
    prep.usage = usage

    if not prep.skip_content and prep.route == "chat" and prep.completion_text:
        stage = time.perf_counter()
        scan_started = time.perf_counter()
        result = await asyncio.to_thread(rule_engine.scan, prep.completion_text, "out")
        DLP_SCAN.labels(direction="out").observe(time.perf_counter() - scan_started)
        prep.dlp_out = result
        if result.action in ("block", "alert"):
            first = result.first
            prep.hit_rules = list(dict.fromkeys(prep.hit_rules + result.codes))
            prep.dlp_action = result.action
            prep.dlp_direction = "out"
            event = await event_service.record_event(
                session,
                source="rule",
                action=result.action,
                severity=first.severity if first else "high",
                subject_type="member",
                subject_label=f"{principal.member_name}（{principal.employee_no}）",
                detail={**result.as_detail(), "direction": "out"},
                snippet=result.snippet,
                direction="out",
                rule_code=first.code if first else None,
                rule_name=first.name if first else None,
                member_id=principal.member_id,
                dept_id=principal.dept_id,
                key_id=principal.key_id,
                session_id=prep.session_id,
                request_id=prep.request_id,
                model=prep.model,
                ip=prep.ip,
            )
            if event is not None:
                prep.event_id = str(event.id)
        prep.mark_stage("dlp_out", stage)
        if result.action == "block":
            await _finalize_accounting(session, prep)
            raise DlpBlocked(
                f"模型回复命中规则 {result.first.code} {result.first.name}（出向，阻断）" if result.first else "模型回复命中内容规则，已阻断",
                rule_id=result.first.code if result.first else None,
                direction="out",
                event_id=prep.event_id,
                matched_rules=result.codes,
            )

    await _finalize_accounting(session, prep)


async def _finalize_accounting(session: AsyncSession, prep: Prepared) -> None:
    """成本复算 + 额度扣减 + 行为成本回填。"""
    principal = prep.principal
    assert principal is not None
    snapshot = await price_book.current(session)
    entry = None
    if snapshot is not None:
        entry = snapshot.items.get(prep.model or "")
        prep.price_version_id = snapshot.version_id
        prep.price_version_no = snapshot.version_no
        prep.unit_prices = entry.snapshot() if entry else {}
    cost = compute_cost(
        entry, prep.usage.get("prompt_tokens", 0), prep.usage.get("completion_tokens", 0), prep.usage.get("cached_tokens", 0)
    )
    prep.cost = float(cost)
    if prep.forwarded:
        await quota_service.consume(
            session,
            key_id=principal.key_id,
            dept_id=principal.dept_id,
            tokens=prep.usage.get("total_tokens", 0),
            requests=1,
            cost=prep.cost,
        )
        if prep.cost and prep.behavior_hit is None:
            try:
                await behavior_engine.add_cost(_behavior_ctx(prep), await scenarios.load(session), prep.cost)
            except Exception:  # noqa: BLE001
                pass


def _subject_of(dimension: str, principal: Principal, prep: Prepared) -> tuple[str, str]:
    """行为场景维度 → 可读的对象标签（避免把 UUID 直接展示给管理员）。"""
    if dimension == "key":
        return "key", principal.key_alias
    if dimension == "member":
        return "member", f"{principal.member_name}（{principal.employee_no}）"
    if dimension == "dept":
        return "dept", principal.dept_name
    if dimension == "model":
        return "model", prep.model or "-"
    if dimension == "ip":
        return "ip", prep.ip or "-"
    if dimension == "session":
        return "session", prep.session_id or "-"
    return "member", principal.member_name


async def _mark_failure(session: AsyncSession, prep: Prepared) -> None:
    try:
        active = await scenarios.load(session)
        for scenario in active:
            dim_value = behavior_engine.dim_value(scenario["dimension"], _behavior_ctx(prep))
            if not dim_value:
                continue
            redis = await _redis()
            minute = int(now().timestamp() // 60)
            key = f"bw:{scenario['id']}:{dim_value}"
            await redis.hincrby(key, f"{minute}:fail", 1)
    except Exception:  # noqa: BLE001
        pass


async def _redis():
    from gov.common.cache import get_redis

    return await get_redis()


async def write_call(session: AsyncSession, prep: Prepared) -> None:
    """记账：先同步写，失败落 outbox 由 worker 补账（M7-3）。"""
    principal = prep.principal
    if principal is None:
        return
    row = Call(
        request_id=prep.request_id,
        ts=now(),
        key_id=uuid.UUID(principal.key_id),
        key_alias=principal.key_alias,
        member_id=uuid.UUID(principal.member_id),
        dept_id=uuid.UUID(principal.dept_id),
        model=prep.model,
        upstream_model=prep.upstream_model,
        prompt_tokens=prep.usage.get("prompt_tokens", 0),
        completion_tokens=prep.usage.get("completion_tokens", 0),
        cached_tokens=prep.usage.get("cached_tokens", 0),
        total_tokens=prep.usage.get("total_tokens", 0),
        estimated=prep.estimated,
        cost=Decimal(str(round(prep.cost, 6))),
        price_version_id=uuid.UUID(prep.price_version_id) if prep.price_version_id else None,
        price_version_no=prep.price_version_no,
        unit_prices=prep.unit_prices,
        status=prep.status,
        http_status=prep.http_status,
        dlp_action=prep.dlp_action,
        dlp_direction=prep.dlp_direction,
        dlp_rules=prep.hit_rules,
        event_id=uuid.UUID(prep.event_id) if prep.event_id else None,
        session_id=prep.session_id,
        ip=prep.ip,
        stream=prep.stream,
        retries=prep.retries,
        latency_ms=prep.elapsed_ms,
        upstream_latency_ms=prep.upstream_latency,
        latency_breakdown=prep.stage_ms,
        ledger_state="written",
        created_at=now(),
    )
    try:
        existing = await session.get(Call, prep.request_id)
        if existing is None:
            session.add(row)
            await session.flush()
    except Exception as exc:  # noqa: BLE001 - 记账失败不影响响应
        log.warning("ledger_write_failed", error=str(exc), request_id=prep.request_id)
        try:
            session.add(
                Outbox(
                    topic="ledger.write",
                    payload={"request_id": prep.request_id},
                    status="pending",
                    attempts=0,
                    next_at=now(),
                    created_at=now(),
                    dedup_key=f"ledger:{prep.request_id}",
                )
            )
            await session.flush()
        except Exception:  # noqa: BLE001
            pass


def response_headers(prep: Prepared) -> dict[str, str]:
    headers = {
        "X-Request-Id": prep.request_id,
        "X-DLP-Result": _dlp_header(prep),
        "X-Session-Id": prep.session_id or "",
    }
    if prep.event_id:
        headers["X-Event-Id"] = prep.event_id
    if prep.quota is not None and prep.principal is not None:
        remaining = prep.quota.key_remaining
        if prep.principal.quota_unit == "token":
            remaining = max(0.0, remaining - prep.usage.get("total_tokens", 0))
        headers["X-Quota-Remaining"] = str(int(max(0.0, remaining)))
    return headers


def _dlp_header(prep: Prepared) -> str:
    inbound = prep.dlp_action if prep.dlp_direction != "out" else (prep.dlp_in.action if prep.dlp_in else "pass")
    if prep.stream:
        return f"in={inbound};out=skipped_stream"
    outbound = prep.dlp_out.action if prep.dlp_out else ("skipped" if prep.skip_content else "pass")
    if prep.skip_content:
        return "skipped"
    return f"in={inbound};out={outbound}"


def classify_error(err: GovError, prep: Prepared) -> None:
    prep.status = err.code
    prep.http_status = err.http_status
    REQUESTS.labels(route=prep.route, status="rejected", code=err.code).inc()


def mark_ok(prep: Prepared) -> None:
    prep.status = "ok"
    prep.http_status = 200
    REQUESTS.labels(route=prep.route, status="ok", code="ok").inc()


def _bearer(payload: dict[str, Any]) -> str | None:
    return payload.get("_bearer")


def _session_header(payload: dict[str, Any]) -> str | None:
    return payload.get("_session_header")


def _secret(prep: Prepared) -> str:
    return (prep.payload.get("_bearer") or "").replace("Bearer ", "").strip()


def _embeddings_text(payload: dict[str, Any]) -> str:
    value = payload.get("input")
    if isinstance(value, list):
        return "\n".join(str(item) for item in value)
    return str(value or "")


def _remaining_seconds(expires_at: str | None) -> int:
    if not expires_at:
        return 0
    from datetime import datetime

    try:
        expires = datetime.fromisoformat(expires_at)
    except ValueError:
        return 0
    return max(0, int((expires - now()).total_seconds()))


async def raise_internal(exc: Exception) -> None:
    log.error("gateway_internal_error", error=str(exc))
    raise InternalError() from exc


__all__ = [
    "Prepared",
    "prepare",
    "forward_chat",
    "write_call",
    "response_headers",
    "classify_error",
    "mark_ok",
    "scenarios",
    "iso",
    "UpstreamResult",
]
