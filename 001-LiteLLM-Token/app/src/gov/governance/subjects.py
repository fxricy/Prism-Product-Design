"""调用主体解析：私钥 → 人员 → 部门（鉴权与缓存，架构 3.3）。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gov.common.cache import get_redis
from gov.common.errors import InvalidKey
from gov.common.period import iso, period_of
from gov.common.security import sha256_hex
from gov.models import ApiKey, Department, Member

CACHE_TTL = 60


@dataclass
class Principal:
    key_id: str
    key_alias: str
    key_hash: str
    secret_last4: str
    member_id: str
    member_name: str
    employee_no: str
    account_id: str
    dept_id: str
    dept_code: str
    dept_name: str
    dept_path: str
    allowed_models: list[str]
    quota_unit: str
    quota_limit: float
    quota_used: float
    period: str
    rpm: int
    tpm: int
    max_concurrency: int
    expires_at: str | None
    purpose: str
    status: str
    member_status: str = "active"

    @property
    def dept_ancestors(self) -> list[str]:
        return [part for part in (self.dept_path or "").strip("/").split("/") if part]

    def cache_payload(self) -> dict[str, Any]:
        return asdict(self)


def _cache_key(key_hash: str) -> str:
    return f"auth:key:{key_hash[:16]}"


async def invalidate_key_cache(key_hash: str) -> None:
    redis = await get_redis()
    try:
        await redis.delete(_cache_key(key_hash))
    except Exception:  # noqa: BLE001 - 缓存删除失败由 TTL 兜底
        pass


async def resolve_principal(session: AsyncSession, bearer: str | None) -> Principal:
    if not bearer or not bearer.strip():
        raise InvalidKey("缺少 Authorization: Bearer 私钥")
    secret = bearer.strip()
    if secret.lower().startswith("bearer "):
        secret = secret[7:].strip()
    key_hash = sha256_hex(secret)
    redis = await get_redis()
    try:
        cached = await redis.get(_cache_key(key_hash))
    except Exception:  # noqa: BLE001 - Redis 不可用时退化为读库
        cached = None
    if cached:
        data = json.loads(cached)
        principal = Principal(**data)
        # 状态位直查：私钥回收 / 人员停用 / 过期需要“立即”生效，不能等缓存 TTL
        status_row = (
            await session.execute(
                select(ApiKey.status, ApiKey.expires_at, Member.status)
                .join(Member, Member.id == ApiKey.member_id)
                .where(ApiKey.key_hash == key_hash)
            )
        ).first()
        if status_row is None:
            await invalidate_key_cache(key_hash)
            raise InvalidKey()
        principal.status = status_row[0]
        principal.expires_at = iso(status_row[1])
        principal.member_status = status_row[2]
        if principal.status not in ("active", "exhausted") or principal.member_status != "active":
            await invalidate_key_cache(key_hash)
        _ensure_usable(principal)
        return principal

    row = (
        await session.execute(
            select(ApiKey, Member, Department)
            .join(Member, Member.id == ApiKey.member_id)
            .join(Department, Department.id == ApiKey.dept_id)
            .where(ApiKey.key_hash == key_hash)
        )
    ).first()
    if row is None:
        raise InvalidKey()
    api_key, member, dept = row
    principal = Principal(
        key_id=str(api_key.id),
        key_alias=api_key.key_alias,
        key_hash=api_key.key_hash,
        secret_last4=api_key.secret_last4,
        member_id=str(member.id),
        member_name=member.name,
        employee_no=member.employee_no,
        account_id=member.account_id,
        dept_id=str(dept.id),
        dept_code=dept.code,
        dept_name=dept.name,
        dept_path=dept.path,
        allowed_models=list(api_key.allowed_models or []),
        quota_unit=api_key.quota_unit,
        quota_limit=float(api_key.quota_limit),
        quota_used=float(api_key.quota_used),
        period=api_key.period or period_of(),
        rpm=api_key.rpm,
        tpm=api_key.tpm,
        max_concurrency=api_key.max_concurrency,
        expires_at=iso(api_key.expires_at),
        purpose=api_key.purpose,
        status=api_key.status,
        member_status=member.status,
    )
    _ensure_usable(principal)
    try:
        await redis.set(_cache_key(key_hash), json.dumps(principal.cache_payload(), ensure_ascii=False), ex=CACHE_TTL)
    except Exception:  # noqa: BLE001
        pass
    return principal


def _ensure_usable(principal: Principal) -> None:
    # exhausted 为历史版本写入的额度耗尽标记：不阻断鉴权，交给 quota.check() 返回 429（DEF-001）
    if principal.status not in ("active", "exhausted"):
        raise InvalidKey(f"私钥状态为 {principal.status}", key_alias=principal.key_alias)
    if principal.member_status != "active":
        raise InvalidKey("私钥所属人员已停用", key_alias=principal.key_alias)
    if principal.expires_at:
        try:
            expires = datetime.fromisoformat(principal.expires_at)
            from gov.common.period import now

            if expires < now():
                raise InvalidKey("私钥已过期", key_alias=principal.key_alias)
        except ValueError:
            pass


def quota_reset_needed(api_key: ApiKey) -> bool:
    return (api_key.period or "") != period_of()


def to_float(value: Decimal | float | int | None) -> float:
    return float(value) if value is not None else 0.0


def key_public(api_key: ApiKey) -> dict[str, Any]:
    return {
        "id": str(api_key.id),
        "key_alias": api_key.key_alias,
        "secret_last4": api_key.secret_last4,
        "status": api_key.status,
        "quota_unit": api_key.quota_unit,
        "quota_limit": float(api_key.quota_limit),
        "quota_used": float(api_key.quota_used),
        "period": api_key.period,
        "expires_at": iso(api_key.expires_at),
        "allowed_models": list(api_key.allowed_models or []),
        "purpose": api_key.purpose,
        "rpm": api_key.rpm,
        "tpm": api_key.tpm,
        "max_concurrency": api_key.max_concurrency,
        "sync_state": api_key.sync_state,
    }
