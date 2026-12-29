"""事件写入：编号、去重、站内通知投递（架构 6.6 / 13.3）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gov.common.cache import get_redis
from gov.common.ids import event_no
from gov.common.metrics import EVENTS
from gov.common.period import now
from gov.models import Event, Outbox

SEVERITY_LEVEL = {"low": 1, "medium": 2, "high": 3}


async def _daily_serial(session: AsyncSession, day: str) -> int:
    prefix = f"EVT-{day}-"
    latest = (
        await session.execute(select(func.max(Event.event_no)).where(Event.event_no.like(f"{prefix}%")))
    ).scalar_one_or_none()
    if not latest:
        return 0
    try:
        return int(str(latest).rsplit("-", 1)[1])
    except (ValueError, IndexError):
        return 0


async def next_event_no(session: AsyncSession, offset: int = 0) -> str:
    """事件编号按天递增，以数据库当日最大值为准（多进程安全，冲突重试）。"""
    day = now().strftime("%Y%m%d")
    return event_no(await _daily_serial(session, day) + 1 + offset)


def dedup_key(source: str, subject_label: str, object_code: str | None, ts: datetime) -> str:
    return f"{source}|{subject_label}|{object_code or '-'}|{int(ts.timestamp() // 60)}"


async def record_event(
    session: AsyncSession,
    *,
    source: str,
    action: str,
    severity: str,
    subject_type: str,
    subject_label: str,
    detail: dict[str, Any] | None = None,
    snippet: str | None = None,
    direction: str | None = None,
    rule_code: str | None = None,
    rule_name: str | None = None,
    scenario_code: str | None = None,
    scenario_name: str | None = None,
    member_id: uuid.UUID | str | None = None,
    dept_id: uuid.UUID | str | None = None,
    key_id: uuid.UUID | str | None = None,
    session_id: str | None = None,
    request_id: str | None = None,
    model: str | None = None,
    ip: str | None = None,
) -> Event | None:
    ts = now()
    key = dedup_key(source, subject_label, rule_code or scenario_code, ts)
    existing = (await session.execute(select(Event).where(Event.dedup_key == key))).scalar_one_or_none()
    if existing is not None:
        return existing
    event = Event(
        event_no="",
        ts=ts,
        source=source,
        rule_code=rule_code,
        rule_name=rule_name,
        scenario_code=scenario_code,
        scenario_name=scenario_name,
        direction=direction,
        action=action,
        severity=severity,
        status="pending",
        subject_type=subject_type,
        subject_label=subject_label,
        member_id=_uuid(member_id),
        dept_id=_uuid(dept_id),
        key_id=_uuid(key_id),
        session_id=session_id,
        request_id=request_id,
        call_id=request_id,
        model=model,
        ip=ip,
        snippet_masked=snippet,
        detail=detail or {},
        dedup_key=key,
    )
    inserted = False
    for attempt in range(6):
        event.event_no = await next_event_no(session, offset=attempt)
        try:
            async with session.begin_nested():
                session.add(event)
                await session.flush()
            inserted = True
            break
        except IntegrityError:
            session.expunge(event)
            continue
    if not inserted:
        return (await session.execute(select(Event).where(Event.dedup_key == key))).scalar_one_or_none()
    EVENTS.labels(source=source, action=action, severity=severity).inc()
    await _enqueue_notification(session, event)
    return event


async def _enqueue_notification(session: AsyncSession, event: Event) -> None:
    row = Outbox(
        topic="notify.event",
        payload={"event_id": str(event.id), "severity": event.severity, "title": event.event_no},
        status="pending",
        attempts=0,
        next_at=now(),
        created_at=now(),
        dedup_key=f"notify:{event.dedup_key}",
    )
    try:
        async with session.begin_nested():
            session.add(row)
            await session.flush()
    except IntegrityError:
        return


async def dispose_event(
    session: AsyncSession,
    event: Event,
    *,
    action: str,
    note: str | None,
    actor: str = "admin",
) -> None:
    from gov.models import EventAction

    before = event.status
    event.status = "confirmed" if action == "confirm" else "false_positive"
    event.handled_by = actor
    event.handled_at = now()
    event.handle_note = note
    event.version = (event.version or 1) + 1
    session.add(
        EventAction(
            event_id=event.id,
            ts=now(),
            actor=actor,
            action=action,
            note=note,
            before_status=before,
            after_status=event.status,
        )
    )
    await session.flush()


async def find_event(session: AsyncSession, event_id: str) -> Event | None:
    return (await session.execute(select(Event).where(Event.id == event_id))).scalar_one_or_none()


def _uuid(value: uuid.UUID | str | None) -> uuid.UUID | None:
    if value is None:
        return None
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None
