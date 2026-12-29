"""会话识别与封禁（架构第 10 章）。Redis 负责立即生效，Postgres 负责事实。"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gov.common.cache import get_redis
from gov.common.config import get_runtime_config
from gov.common.ids import fingerprint_session, session_id_ok
from gov.common.period import iso, now
from gov.models import Session, SessionBan


def resolve_session(x_session_id: str | None, key_id: str, ip: str | None) -> tuple[str, bool]:
    if session_id_ok(x_session_id):
        return (x_session_id or "").strip(), False
    return fingerprint_session(key_id, ip or "-"), True


async def get_active_ban(session_id: str) -> dict[str, Any] | None:
    """封禁判定直查 Postgres：解封/到期必须立即生效（Redis 仅作观察用标记）。"""
    from gov.common.db import session_scope

    async with session_scope() as session:
        row = (
            await session.execute(
                select(SessionBan)
                .where(
                    SessionBan.session_id == session_id,
                    SessionBan.status == "active",
                    SessionBan.expires_at > now(),
                )
                .order_by(SessionBan.expires_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        return _ban_payload(row)


def _ban_payload(row: SessionBan) -> dict[str, Any]:
    return {
        "ban_id": str(row.id),
        "session_id": row.session_id,
        "expires_at": iso(row.expires_at),
        "minutes": row.minutes,
        "reason": row.reason,
        "source_event_id": str(row.source_event_id) if row.source_event_id else None,
    }


async def ban_session(
    session: AsyncSession,
    session_id: str,
    minutes: int,
    reason: str,
    *,
    key_id: uuid.UUID | None = None,
    member_id: uuid.UUID | None = None,
    created_by: str = "admin",
    source_event_id: uuid.UUID | None = None,
) -> SessionBan:
    """重复封禁取 max(现有到期, 新到期)，不叠加多条 active 记录。"""
    current = now()
    existing = (
        await session.execute(
            select(SessionBan).where(SessionBan.session_id == session_id, SessionBan.status == "active")
        )
    ).scalar_one_or_none()
    new_expiry = current + timedelta(minutes=minutes)
    if existing is not None and existing.expires_at > current:
        if new_expiry > existing.expires_at:
            existing.expires_at = new_expiry
            existing.minutes = int((new_expiry - existing.started_at).total_seconds() // 60)
            existing.reason = reason
            if source_event_id:
                existing.source_event_id = source_event_id
        row = existing
    else:
        row = SessionBan(
            session_id=session_id,
            key_id=key_id,
            member_id=member_id,
            reason=reason,
            minutes=minutes,
            status="active",
            started_at=current,
            expires_at=new_expiry,
            source_event_id=source_event_id,
            created_by=created_by,
        )
        if existing is not None:
            existing.status = "expired"
        session.add(row)
    await session.flush()
    ttl = max(1, int((row.expires_at - current).total_seconds()))
    redis = await get_redis()
    try:
        await redis.set(f"ban:{session_id}", json.dumps(_ban_payload(row), ensure_ascii=False), ex=ttl)
    except Exception:  # noqa: BLE001
        pass
    return row


async def release_ban(session: AsyncSession, ban: SessionBan, actor: str = "admin") -> None:
    ban.status = "released"
    ban.released_at = now()
    await session.flush()
    redis = await get_redis()
    try:
        await redis.delete(f"ban:{ban.session_id}")
    except Exception:  # noqa: BLE001
        pass


async def touch_session(
    session: AsyncSession, session_id: str, *, key_id: uuid.UUID | None, member_id: uuid.UUID | None, ip: str | None, fingerprint: bool
) -> None:
    current = now()
    row = await session.get(Session, session_id)
    if row is None:
        session.add(
            Session(
                session_id=session_id,
                key_id=key_id,
                member_id=member_id,
                ip=ip,
                fingerprint=fingerprint,
                first_seen=current,
                last_seen=current,
                request_count=1,
            )
        )
    else:
        row.last_seen = current
        row.request_count = (row.request_count or 0) + 1
        if ip:
            row.ip = ip
    await session.flush()


def default_ban_minutes(fingerprint: bool) -> int:
    cfg = get_runtime_config()
    return cfg.session_fingerprint_ban_minutes if fingerprint else cfg.session_default_ban_minutes
