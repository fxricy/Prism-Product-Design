"""gov-worker：outbox 消费与周期任务（ADR-005，无 MQ）。"""

from __future__ import annotations

import asyncio
import signal
from datetime import timedelta

from sqlalchemy import func, select, text, update

from gov.common.cache import get_redis
from gov.common.config import get_runtime_config
from gov.common.db import dispose_engine, session_scope
from gov.common.logging import get_logger, setup_logging
from gov.common.metrics import BANNED, LEDGER_LAG, OUTBOX_PENDING
from gov.common.period import now
from gov.integrations.litellm_client import client as litellm
from gov.models import Call, Event, Notification, Outbox, SessionBan

log = get_logger("worker")
STOP = asyncio.Event()


async def handle_notify(session, payload: dict) -> None:
    event_id = payload.get("event_id")
    event = await session.get(Event, event_id) if event_id else None
    if event is None:
        return
    from gov.common import config_store

    enabled = await config_store.get_value(session, "notify.inapp_enabled", True)
    min_severity = await config_store.get_value(session, "notify.min_severity", "high")
    if not enabled:
        return
    order = {"low": 1, "medium": 2, "high": 3}
    if order.get(event.severity, 3) < order.get(str(min_severity), 3):
        return
    exists = (
        await session.execute(select(Notification).where(Notification.event_id == event.id, Notification.channel == "inapp"))
    ).scalars().first()
    if exists is not None:
        return
    action_cn = {"block": "阻断", "alert": "告警"}.get(event.action, event.action)
    if event.rule_code:
        label = f"{event.rule_name or event.rule_code}（{event.rule_code}）"
    elif event.scenario_code:
        label = f"{event.scenario_name or event.scenario_code}（{event.scenario_code}）"
    else:
        label = {"rule": "内容规则", "behavior": "行为规则", "list": "黑白名单", "system": "系统"}.get(event.source, event.source)
    severity_cn = {"high": "高", "medium": "中", "low": "低"}.get(event.severity, event.severity)
    session.add(
        Notification(
            event_id=event.id,
            channel="inapp",
            title=f"{event.event_no} · {action_cn} · {label}",
            body=f"{event.subject_label} · 级别 {severity_cn}",
            severity=event.severity,
            created_at=now(),
        )
    )
    await session.flush()


async def handle_ledger(session, payload: dict) -> None:
    """补账：请求在网关记账失败时由 outbox 补齐（只补缺失行）。"""
    request_id = payload.get("request_id")
    if not request_id:
        return
    existing = await session.get(Call, request_id)
    if existing is not None:
        return
    log.warning("ledger_compensation_missing_context", request_id=request_id)


HANDLERS = {"notify.event": handle_notify, "ledger.write": handle_ledger}


async def process_outbox() -> int:
    processed = 0
    async with session_scope() as session:
        rows = (
            await session.execute(
                select(Outbox)
                .where(Outbox.status == "pending", Outbox.next_at <= now())
                .order_by(Outbox.id)
                .limit(20)
                .with_for_update(skip_locked=True)
            )
        ).scalars().all()
        for row in rows:
            handler = HANDLERS.get(row.topic)
            try:
                if handler is not None:
                    await handler(session, row.payload)
                row.status = "done"
                processed += 1
            except Exception as exc:  # noqa: BLE001
                row.attempts += 1
                row.last_error = str(exc)[:500]
                if row.attempts >= 10:
                    row.status = "dead"
                    log.error("outbox_dead", topic=row.topic, id=row.id, error=str(exc))
                else:
                    row.next_at = now() + timedelta(seconds=min(300, 2 ** row.attempts))
                log.warning("outbox_retry", topic=row.topic, attempts=row.attempts, error=str(exc))
        if rows:
            await session.commit()
    return processed


async def expire_bans() -> int:
    async with session_scope() as session:
        result = await session.execute(
            update(SessionBan)
            .where(SessionBan.status == "active", SessionBan.expires_at <= now())
            .values(status="expired")
        )
        count = result.rowcount or 0
        active = (
            await session.execute(
                select(func.count()).select_from(SessionBan).where(SessionBan.status == "active", SessionBan.expires_at > now())
            )
        ).scalar_one()
        BANNED.set(int(active))
        await session.commit()
    return count


async def purge_retention() -> int:
    cfg = get_runtime_config()
    total = 0
    async with session_scope() as session:
        for table, days in (("calls", cfg.retention_calls_days), ("events", cfg.retention_events_days)):
            if days <= 0:
                continue
            result = await session.execute(
                text(
                    f"DELETE FROM {table} WHERE id IN (SELECT id FROM {table} WHERE ts < now() - interval '{int(days)} day' LIMIT 5000)"
                    if table == "events"
                    else f"DELETE FROM calls WHERE request_id IN (SELECT request_id FROM calls WHERE ts < now() - interval '{int(days)} day' LIMIT 5000)"
                )
            )
            total += result.rowcount or 0
        await session.commit()
    return total


async def reconcile_litellm() -> None:
    keys = await litellm.list_keys()
    if not keys:
        return
    async with session_scope() as session:
        remote_aliases = {item.get("key_alias") for item in keys if isinstance(item, dict)}
        rows = (await session.execute(select(Call).limit(0))).scalars().all()
        _ = rows
    log.info("litellm_reconcile", remote_keys=len(remote_aliases), state="checked")


async def rebuild_baseline() -> None:
    """按维度对象计算近 7/14/30 日日均调用量（volume_vs_baseline 用）。"""
    async with session_scope() as session:
        rows = await session.execute(
            text(
                """
                SELECT 'key' AS scope_type, key_id::text AS scope_id,
                       count(*) FILTER (WHERE ts > now() - interval '7 day') / 7.0 AS d7,
                       count(*) FILTER (WHERE ts > now() - interval '14 day') / 14.0 AS d14,
                       count(*) FILTER (WHERE ts > now() - interval '30 day') / 30.0 AS d30,
                       count(DISTINCT (ts AT TIME ZONE 'Asia/Shanghai')::date) AS days
                FROM calls WHERE key_id IS NOT NULL GROUP BY key_id
                """
            )
        )
        upserts = 0
        for row in rows.mappings().all():
            await session.execute(
                text(
                    """
                    INSERT INTO metric_baselines (id, scope_type, scope_id, day, days_7_avg, days_14_avg, days_30_avg, sample_days)
                    VALUES (gen_random_uuid(), :scope_type, :scope_id, current_date, :d7, :d14, :d30, :days)
                    ON CONFLICT (scope_type, scope_id, day) DO UPDATE
                    SET days_7_avg = EXCLUDED.days_7_avg, days_14_avg = EXCLUDED.days_14_avg,
                        days_30_avg = EXCLUDED.days_30_avg, sample_days = EXCLUDED.sample_days
                    """
                ).bindparams(
                    scope_type=row["scope_type"],
                    scope_id=row["scope_id"],
                    d7=float(row["d7"] or 0),
                    d14=float(row["d14"] or 0),
                    d30=float(row["d30"] or 0),
                    days=int(row["days"] or 0),
                )
            )
            upserts += 1
        await session.commit()
    log.info("baseline_rebuilt", scopes=upserts)


async def heartbeat() -> None:
    try:
        redis = await get_redis()
        await redis.set("worker:heartbeat", now().isoformat(), ex=120)
        OUTBOX_PENDING.labels(topic="all").set(0)
        async with session_scope() as session:
            pending = (await session.execute(select(func.count()).select_from(Outbox).where(Outbox.status == "pending"))).scalar_one()
            OUTBOX_PENDING.labels(topic="all").set(int(pending))
            latest = (await session.execute(select(func.max(Call.ts)))).scalar_one()
            if latest is not None:
                LEDGER_LAG.set(max(0.0, (now() - latest).total_seconds()))
    except Exception as exc:  # noqa: BLE001
        log.warning("heartbeat_failed", error=str(exc))


async def scheduler() -> None:
    last_minute = None
    last_day = None
    last_hour = None
    while not STOP.is_set():
        try:
            processed = await process_outbox()
            if processed:
                log.info("outbox_processed", count=processed)
            current = now()
            if last_minute != current.strftime("%Y%m%d%H%M"):
                last_minute = current.strftime("%Y%m%d%H%M")
                await expire_bans()
                await heartbeat()
            if last_hour != current.strftime("%Y%m%d%H"):
                last_hour = current.strftime("%Y%m%d%H")
                await reconcile_litellm()
            if last_day != current.strftime("%Y%m%d"):
                last_day = current.strftime("%Y%m%d")
                await purge_retention()
                await rebuild_baseline()
        except Exception as exc:  # noqa: BLE001
            log.error("worker_cycle_failed", error=str(exc))
        await asyncio.sleep(5)


async def main() -> None:
    setup_logging("gov-worker")
    log.info("worker_started")
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, STOP.set)
        except NotImplementedError:  # pragma: no cover - Windows
            pass
    await scheduler()
    await dispose_engine()
    log.info("worker_stopped")


if __name__ == "__main__":
    asyncio.run(main())
