"""私钥生命周期服务：发放 / 续期 / 回收 / 接入指引（M1）。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gov.admin.audit import log_audit
from gov.admin.serializers import key_out
from gov.common.config import get_settings
from gov.common.errors import InvalidRequest, NotFound
from gov.common.ids import key_alias as make_alias
from gov.common.period import iso, now, period_of
from gov.common.security import secret_last4, sha256_hex
from gov.governance.subjects import invalidate_key_cache
from gov.integrations.litellm_client import client as litellm
from gov.models import ApiKey, Department, Member


async def _next_alias(session: AsyncSession, member: Member) -> str:
    count = (
        await session.execute(select(func.count()).select_from(ApiKey).where(ApiKey.member_id == member.id))
    ).scalar_one()
    return make_alias(member.employee_no, int(count) + 1)


async def issue_key(session: AsyncSession, payload: dict[str, Any], actor: str, ip: str | None) -> dict[str, Any]:
    member = await session.get(Member, payload.get("member_id"))
    if member is None:
        raise NotFound("人员不存在")
    if member.status != "active":
        raise InvalidRequest("人员已停用，不能发放私钥")
    dept = await session.get(Department, member.dept_id)
    if dept is None or dept.status != "active":
        raise InvalidRequest("所属部门已停用")
    purpose = (payload.get("purpose") or "").strip()
    if not purpose:
        raise InvalidRequest("用途必填")
    models = [str(item) for item in payload.get("allowed_models") or []]
    if not models:
        raise InvalidRequest("至少选择一个可用模型")
    quota = payload.get("quota") or {}
    unit = quota.get("unit") or "token"
    if unit not in ("token", "request"):
        raise InvalidRequest("额度单位只能是 token 或 request")
    try:
        limit = Decimal(str(quota.get("limit") or 0))
    except Exception as exc:  # noqa: BLE001
        raise InvalidRequest("额度必须是数字") from exc
    if limit <= 0:
        raise InvalidRequest("额度必须大于 0")
    expires_raw = payload.get("expires_at")
    expires_at = _parse_date(expires_raw)
    limits = payload.get("limits") or {}
    alias = await _next_alias(session, member)

    generated = await litellm.generate_key(
        {
            "key_alias": alias,
            "models": models,
            "rpm_limit": int(limits.get("rpm") or 60),
            "tpm_limit": int(limits.get("tpm") or 90000),
            "max_parallel_requests": int(limits.get("max_concurrency") or 4),
            "metadata": {"key_id": "", "member_id": str(member.id), "dept_id": str(dept.id)},
            "budget_duration": "1mo",
        }
    )
    secret = generated.get("secret") or ""
    if not secret:
        raise InvalidRequest("上游未返回私钥明文，请检查 LiteLLM 连通性")

    row = ApiKey(
        key_alias=alias,
        key_hash=sha256_hex(secret),
        secret_last4=secret_last4(secret),
        litellm_key_id=generated.get("key_id"),
        member_id=member.id,
        dept_id=dept.id,
        purpose=purpose,
        allowed_models=models,
        quota_unit=unit,
        quota_limit=limit,
        quota_used=Decimal(0),
        period=period_of(),
        expires_at=expires_at,
        rpm=int(limits.get("rpm") or 60),
        tpm=int(limits.get("tpm") or 90000),
        max_concurrency=int(limits.get("max_concurrency") or 4),
        status="active",
        sync_state="synced",
        created_by=actor,
    )
    session.add(row)
    await session.flush()
    await log_audit(
        session,
        actor=actor,
        action_type="key.issue",
        object_type="api_key",
        object_id=str(row.id),
        summary=f"发放私钥 {alias} 给 {member.name}（{dept.name}）",
        after={"key_alias": alias, "allowed_models": models, "quota": {"unit": unit, "limit": float(limit)}},
        ip=ip,
    )
    data = key_out(row, member, dept)
    data["secret"] = secret
    data["base_url"] = get_settings().gateway_base_url
    return data


def _parse_date(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise InvalidRequest("有效期格式应为 YYYY-MM-DD") from exc
    from gov.common.period import TZ

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=TZ, hour=23, minute=59, second=59)
    return parsed


async def keys_list(session: AsyncSession, filters: dict[str, Any]) -> list[dict[str, Any]]:
    # 先按有效期刷新过期状态，再按状态过滤，保证 status=expired/active 直查结果准确（DEF-009）
    await session.execute(
        update(ApiKey)
        .where(ApiKey.status == "active", ApiKey.expires_at.is_not(None), ApiKey.expires_at < now())
        .values(status="expired")
    )
    await session.flush()
    query = select(ApiKey, Member, Department).join(Member, Member.id == ApiKey.member_id).join(
        Department, Department.id == ApiKey.dept_id
    )
    if filters.get("dept_id"):
        query = query.where(ApiKey.dept_id == filters["dept_id"])
    if filters.get("member_id"):
        query = query.where(ApiKey.member_id == filters["member_id"])
    if filters.get("status"):
        query = query.where(ApiKey.status == filters["status"])
    if filters.get("model"):
        query = query.where(ApiKey.allowed_models.any(filters["model"]))
    rows = (await session.execute(query.order_by(ApiKey.created_at.desc()))).all()
    current = now()
    result = []
    for api_key, member, dept in rows:
        if api_key.status == "active" and api_key.expires_at and api_key.expires_at < current:
            api_key.status = "expired"
            await session.flush()
        result.append(key_out(api_key, member, dept))
    keyword = (filters.get("q") or "").strip().lower()
    if keyword:
        result = [
            item
            for item in result
            if keyword
            in " ".join(
                str(item.get(field) or "").lower()
                for field in ("key_alias", "member_name", "employee_no", "purpose")
            )
        ]
    return result


async def renew_key(session: AsyncSession, key_id: str, payload: dict[str, Any], actor: str, ip: str | None) -> dict[str, Any]:
    row = await session.get(ApiKey, key_id)
    if row is None:
        raise NotFound("私钥不存在")
    before = {"expires_at": iso(row.expires_at), "quota_limit": float(row.quota_limit)}
    extend_days = payload.get("extend_days")
    reset_quota = bool(payload.get("reset_quota"))
    new_limit = payload.get("quota_limit")
    if extend_days:
        base = row.expires_at if row.expires_at and row.expires_at > now() else now()
        row.expires_at = base + timedelta(days=int(extend_days))
    if reset_quota:
        row.quota_used = Decimal(0)
        row.period = period_of()
        if row.status == "exhausted":
            row.status = "active"
    if new_limit is not None:
        row.quota_limit = Decimal(str(new_limit))
        if row.status == "exhausted" and float(row.quota_limit) > float(row.quota_used):
            row.status = "active"
    if row.status == "expired" and row.expires_at and row.expires_at > now():
        row.status = "active"
    if not extend_days and not reset_quota and new_limit is None:
        raise InvalidRequest("请指定续期方式（延长有效期 / 重置额度 / 调整额度）")
    await invalidate_key_cache(row.key_hash)
    await litellm.update_key(
        row.litellm_key_id or "",
        {"models": list(row.allowed_models or []), "rpm_limit": row.rpm, "tpm_limit": row.tpm},
    )
    await session.flush()
    await log_audit(
        session,
        actor=actor,
        action_type="key.renew",
        object_type="api_key",
        object_id=str(row.id),
        summary=f"续期私钥 {row.key_alias}",
        before=before,
        after={"expires_at": iso(row.expires_at), "quota_limit": float(row.quota_limit), "quota_used": float(row.quota_used)},
        ip=ip,
    )
    member = await session.get(Member, row.member_id)
    dept = await session.get(Department, row.dept_id)
    return key_out(row, member, dept)


async def revoke_key(session: AsyncSession, key_id: str, reason: str, actor: str, ip: str | None) -> dict[str, Any]:
    row = await session.get(ApiKey, key_id)
    if row is None:
        raise NotFound("私钥不存在")
    if row.status == "revoked":
        raise InvalidRequest("私钥已回收")
    row.status = "revoked"
    row.revoked_at = now()
    row.revoke_reason = reason or "管理员回收"
    await invalidate_key_cache(row.key_hash)
    ok = await litellm.delete_key(row.litellm_key_id or "")
    row.sync_state = "synced" if ok else "pending"
    await session.flush()
    await log_audit(
        session,
        actor=actor,
        action_type="key.revoke",
        object_type="api_key",
        object_id=str(row.id),
        summary=f"回收私钥 {row.key_alias}：{row.revoke_reason}",
        before={"status": "active"},
        after={"status": "revoked", "sync_state": row.sync_state},
        ip=ip,
    )
    member = await session.get(Member, row.member_id)
    dept = await session.get(Department, row.dept_id)
    return key_out(row, member, dept)


async def build_guide(session: AsyncSession, key_id: str) -> dict[str, Any]:
    row = await session.get(ApiKey, key_id)
    if row is None:
        raise NotFound("私钥不存在")
    settings = get_settings()
    models = list(row.allowed_models or [])
    model = models[0] if models else "gpt-4o-mini"
    base = settings.gateway_base_url.rstrip("/")
    curl = (
        f"curl {base}/chat/completions \\\n"
        f'  -H "Authorization: Bearer sk-****{row.secret_last4}" \\\n'
        f'  -H "Content-Type: application/json" \\\n'
        f'  -H "X-Session-Id: my-session-01" \\\n'
        f"  -d '{{\"model\":\"{model}\",\"messages\":[{{\"role\":\"user\",\"content\":\"你好\"}}]}}'"
    )
    python = (
        "from openai import OpenAI\n\n"
        f'client = OpenAI(base_url="{base}", api_key="sk-****{row.secret_last4}")\n'
        "resp = client.chat.completions.create(\n"
        f'    model="{model}",\n'
        '    messages=[{"role": "user", "content": "你好"}],\n'
        "    extra_headers={\"X-Session-Id\": \"my-session-01\"},\n"
        ")\n"
        "print(resp.choices[0].message.content)"
    )
    return {
        "key_alias": row.key_alias,
        "secret_last4": row.secret_last4,
        "base_url": base,
        "allowed_models": models,
        "purpose": row.purpose,
        "quota": {"unit": row.quota_unit, "limit": float(row.quota_limit), "used": float(row.quota_used)},
        "expires_at": iso(row.expires_at),
        "limits": {"rpm": row.rpm, "tpm": row.tpm, "max_concurrency": row.max_concurrency},
        "examples": {"curl": curl, "python": python},
        "error_codes": [
            {"http": 401, "code": "invalid_key", "message": "私钥无效、已停用或已过期"},
            {"http": 403, "code": "dlp_blocked", "message": "命中内容规则（入向/出向），同时生成告警事件"},
            {"http": 403, "code": "behavior_blocked", "message": "命中行为场景阈值"},
            {"http": 403, "code": "session_banned", "message": "会话封禁中"},
            {"http": 429, "code": "quota_key", "message": "私钥本月配额已用尽"},
            {"http": 429, "code": "quota_dept", "message": "所属部门本月总额已用尽"},
        ],
    }


async def member_keys(session: AsyncSession, member_id: str) -> list[ApiKey]:
    return (
        await session.execute(select(ApiKey).where(ApiKey.member_id == uuid.UUID(member_id)))
    ).scalars().all()
