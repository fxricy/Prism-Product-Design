"""操作记录（只追加，含前后值）。"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gov.common.period import now
from gov.models import AuditLog


async def log_audit(
    session: AsyncSession,
    *,
    actor: str,
    action_type: str,
    object_type: str = "",
    object_id: str = "",
    summary: str = "",
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    result: str = "success",
    ip: str | None = None,
    request_id: str | None = None,
) -> None:
    session.add(
        AuditLog(
            ts=now(),
            actor=actor,
            action_type=action_type,
            object_type=object_type,
            object_id=str(object_id or ""),
            summary=summary,
            before=before,
            after=after,
            result=result,
            ip=ip,
            request_id=request_id,
        )
    )
    await session.flush()
