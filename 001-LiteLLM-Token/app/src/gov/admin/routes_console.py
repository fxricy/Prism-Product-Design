"""控制面路由（一）：认证、总览、组织、私钥、额度、调用明细、操作记录。"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gov.admin import auth as admin_auth
from gov.admin.audit import log_audit
from gov.admin.serializers import call_out, dept_out, key_out, member_out
from gov.admin.services_keys import build_guide, issue_key, keys_list, renew_key, revoke_key
from gov.common.db import get_session
from gov.common.errors import Conflict, InvalidRequest, NotFound
from gov.common.period import iso, now, period_of, period_reset_at
from gov.models import (
    ApiKey,
    AuditLog,
    Call,
    Department,
    Event,
    EventAction,
    ListEntry,
    Member,
    Notification,
    SessionBan,
)

router = APIRouter(prefix="/api/admin/v1")


def _actor(request: Request) -> str:
    admin = getattr(request.state, "admin", None)
    return getattr(admin, "username", "admin")


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


async def _paginate(session: AsyncSession, query, page: int, page_size: int) -> tuple[list[Any], int]:
    total = (await session.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    rows = (await session.execute(query.limit(page_size).offset((page - 1) * page_size))).scalars().all()
    return list(rows), int(total)


# ---------------------------------------------------------------- 认证
@router.post("/auth/login")
async def login(payload: dict[str, Any], request: Request, session: AsyncSession = Depends(get_session)):
    token, csrf, user = await admin_auth.login(
        session,
        str(payload.get("username") or ""),
        str(payload.get("password") or ""),
        _ip(request) or "-",
        request.headers.get("user-agent", ""),
    )
    await log_audit(session, actor=user.username, action_type="admin.login", object_type="admin_user", object_id=str(user.id), summary="管理员登录", ip=_ip(request))
    from gov.common import config_store

    env_label = await config_store.get_value(session, "env.label", "demo")
    await session.commit()
    response = JSONResponse(
        {
            "username": user.username,
            "csrf_token": csrf,
            "must_change_password": user.must_change_password,
            "env_label": env_label,
        }
    )
    from gov.common.config import get_settings

    response.set_cookie(
        get_settings().session_cookie_name,
        token,
        httponly=True,
        samesite="strict",
        secure=get_settings().cookie_secure,
        max_age=8 * 3600,
        path="/",
    )
    return response


@router.post("/auth/logout")
async def logout(request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    from gov.common.config import get_settings

    token = request.cookies.get(get_settings().session_cookie_name) or ""
    await admin_auth.logout(session, token)
    await session.commit()
    response = JSONResponse({"ok": True})
    response.delete_cookie(get_settings().session_cookie_name, path="/")
    return response


@router.get("/auth/me")
async def me(request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    from gov.common import config_store

    env = await config_store.get_value(session, "env.label", "demo")
    return {
        "username": admin.username,
        "csrf_token": admin_auth.csrf_of(request),
        "must_change_password": admin.must_change_password,
        "env_label": env,
        "last_login_at": iso(admin.last_login_at),
    }


@router.post("/auth/password")
async def change_password(payload: dict[str, Any], request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    await admin_auth.change_password(session, admin, str(payload.get("old_password") or ""), str(payload.get("new_password") or ""))
    await log_audit(session, actor=admin.username, action_type="admin.password", object_type="admin_user", object_id=str(admin.id), summary="修改管理员密码", ip=_ip(request))
    await session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- 总览
@router.get("/overview/summary")
async def overview_summary(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    today = await session.execute(
        text(
            """
            SELECT
              (SELECT count(*) FROM calls WHERE ts >= date_trunc('day', now() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai') AS calls_today,
              (SELECT coalesce(sum(cost),0) FROM calls WHERE ts >= date_trunc('day', now() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai') AS cost_today,
              (SELECT count(*) FROM events WHERE ts >= date_trunc('day', now() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai') AS hits_today,
              (SELECT count(*) FROM events WHERE status = 'pending') AS pending_events,
              (SELECT count(*) FROM calls WHERE status <> 'ok' AND ts >= date_trunc('day', now() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai') AS blocked_today,
              (SELECT count(*) FROM session_bans WHERE status = 'active' AND expires_at > now()) AS active_bans,
              (SELECT count(*) FROM calls) AS calls_total,
              (SELECT coalesce(sum(cost),0) FROM calls) AS cost_total
            """
        )
    )
    row = today.mappings().one()
    month = await session.execute(
        text(
            """
            SELECT count(*) AS calls, coalesce(sum(cost),0) AS cost
            FROM calls WHERE to_char(ts AT TIME ZONE 'Asia/Shanghai','YYYY-MM') = :period
            """
        ).bindparams(period=period_of())
    )
    month_row = month.mappings().one()
    return {
        "today": {
            "managed_calls": int(row["calls_today"]),
            "managed_cost": round(float(row["cost_today"]), 4),
            "hits": int(row["hits_today"]),
            "pending_events": int(row["pending_events"]),
            "blocked": int(row["blocked_today"]),
            "active_bans": int(row["active_bans"]),
        },
        "month": {"period": period_of(), "managed_calls": int(month_row["calls"]), "managed_cost": round(float(month_row["cost"]), 4)},
        "total": {"managed_calls": int(row["calls_total"]), "managed_cost": round(float(row["cost_total"]), 4)},
        "definition": "受管调用量=通过私钥鉴权并进入治理管线的请求数（不含 401 invalid_key）；受管成本=已转发并取得 usage 的成本之和",
    }


@router.get("/overview/trend")
async def overview_trend(days: int = Query(7, ge=1, le=30), session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    calls = await session.execute(
        text(
            """
            SELECT to_char(d.day,'MM-DD') AS label, coalesce(c.cnt,0) AS calls, coalesce(c.cost,0) AS cost
            FROM generate_series(current_date - (:days - 1), current_date, interval '1 day') AS d(day)
            LEFT JOIN (
              SELECT (ts AT TIME ZONE 'Asia/Shanghai')::date AS day, count(*) AS cnt, sum(cost) AS cost
              FROM calls GROUP BY 1
            ) c ON c.day = d.day
            ORDER BY d.day
            """
        ).bindparams(days=days)
    )
    events = await session.execute(
        text(
            """
            SELECT to_char(d.day,'MM-DD') AS label, coalesce(e.cnt,0) AS hits
            FROM generate_series(current_date - (:days - 1), current_date, interval '1 day') AS d(day)
            LEFT JOIN (
              SELECT (ts AT TIME ZONE 'Asia/Shanghai')::date AS day, count(*) AS cnt
              FROM events GROUP BY 1
            ) e ON e.day = d.day
            ORDER BY d.day
            """
        ).bindparams(days=days)
    )
    hit_map = {row["label"]: int(row["hits"]) for row in events.mappings().all()}
    return {
        "points": [
            {"label": row["label"], "calls": int(row["calls"]), "cost": round(float(row["cost"]), 4), "hits": hit_map.get(row["label"], 0)}
            for row in calls.mappings().all()
        ]
    }


@router.get("/overview/protection")
async def overview_protection(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    from gov.models import BehaviorScenario, BehaviorVersion, RuleVersion

    active_rule = (
        await session.execute(select(RuleVersion).where(RuleVersion.status == "active").order_by(RuleVersion.activated_at.desc()).limit(1))
    ).scalar_one_or_none()
    draft_rule = (
        await session.execute(select(RuleVersion).where(RuleVersion.status == "draft").order_by(RuleVersion.version_no.desc()).limit(1))
    ).scalar_one_or_none()
    active_behavior = (
        await session.execute(
            select(BehaviorVersion).where(BehaviorVersion.status == "active").order_by(BehaviorVersion.activated_at.desc()).limit(1)
        )
    ).scalar_one_or_none()
    enabled_scenarios = 0
    if active_behavior is not None:
        enabled_scenarios = (
            await session.execute(
                select(func.count()).select_from(BehaviorScenario).where(
                    BehaviorScenario.behavior_version_id == active_behavior.id, BehaviorScenario.enabled.is_(True)
                )
            )
        ).scalar_one()
    black = (await session.execute(select(func.count()).select_from(ListEntry).where(ListEntry.side == "block", ListEntry.status == "active"))).scalar_one()
    white = (await session.execute(select(func.count()).select_from(ListEntry).where(ListEntry.side == "allow", ListEntry.status == "active"))).scalar_one()
    bans = (
        await session.execute(select(func.count()).select_from(SessionBan).where(SessionBan.status == "active", SessionBan.expires_at > now()))
    ).scalar_one()
    return {
        "rule_version": {
            "version_no": active_rule.version_no if active_rule else None,
            "status": active_rule.status if active_rule else None,
            "activated_at": iso(active_rule.activated_at) if active_rule else None,
            "pass_count": active_rule.pass_count if active_rule else 0,
        },
        "draft": {"version_no": draft_rule.version_no, "created_at": iso(draft_rule.created_at)} if draft_rule else None,
        "enabled_scenarios": int(enabled_scenarios),
        "list_counts": {"block": int(black), "allow": int(white)},
        "active_bans": int(bans),
    }


@router.get("/overview/alerts")
async def overview_alerts(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    soon = now() + timedelta(days=7)
    expiring = (
        await session.execute(
            select(ApiKey).where(ApiKey.status == "active", ApiKey.expires_at.is_not(None), ApiKey.expires_at <= soon).order_by(ApiKey.expires_at)
        )
    ).scalars().all()
    near_quota = (
        await session.execute(
            text(
                """
                SELECT key_alias, quota_unit, quota_limit, quota_used
                FROM api_keys
                WHERE status = 'active' AND quota_limit > 0 AND quota_used >= quota_limit * 0.8
                ORDER BY quota_used / quota_limit DESC LIMIT 10
                """
            )
        )
    ).mappings().all()
    return {
        "expiring": [
            {"key_alias": row.key_alias, "expires_at": iso(row.expires_at), "days_left": max(0, (row.expires_at - now()).days)}
            for row in expiring[:10]
        ],
        "near_quota": [
            {
                "key_alias": row["key_alias"],
                "quota_unit": row["quota_unit"],
                "quota_limit": float(row["quota_limit"]),
                "quota_used": float(row["quota_used"]),
                "usage_ratio": round(float(row["quota_used"]) / float(row["quota_limit"]), 4) if float(row["quota_limit"]) else 0,
            }
            for row in near_quota
        ],
    }


# ---------------------------------------------------------------- 部门与人员
@router.get("/departments")
async def list_departments(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    rows = (await session.execute(select(Department).order_by(Department.code))).scalars().all()
    members = dict(
        (await session.execute(select(Member.dept_id, func.count()).group_by(Member.dept_id))).all()
    )
    keys = dict((await session.execute(select(ApiKey.dept_id, func.count()).group_by(ApiKey.dept_id))).all())
    return {"items": [dept_out(row, int(members.get(row.id, 0)), int(keys.get(row.id, 0))) for row in rows]}


@router.post("/departments")
async def create_department(payload: dict[str, Any], request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    name = (payload.get("name") or "").strip()
    code = (payload.get("code") or "").strip().upper()
    if not name or not code:
        raise InvalidRequest("部门名称与编码必填")
    exists = (await session.execute(select(Department).where(Department.code == code))).scalars().first()
    if exists is not None:
        raise Conflict("部门编码已存在")
    parent = None
    if payload.get("parent_id"):
        parent = await session.get(Department, payload["parent_id"])
        if parent is None:
            raise NotFound("父部门不存在")
    path = f"{parent.path}{code}/" if parent else f"/{code}/"
    row = Department(
        code=code,
        name=name,
        parent_id=parent.id if parent else None,
        path=path,
        status="active",
        budget_unit=payload.get("budget_unit") or "token",
        monthly_budget=payload.get("monthly_budget") or 0,
        budget_used=0,
        period=period_of(),
        remark=payload.get("remark"),
    )
    session.add(row)
    await session.flush()
    await log_audit(session, actor=_actor(request), action_type="dept.create", object_type="department", object_id=str(row.id), summary=f"新建部门 {row.name}（{row.code}）", after={"code": code, "name": name}, ip=_ip(request))
    await session.commit()
    return dept_out(row)


@router.patch("/departments/{dept_id}")
async def update_department(dept_id: str, payload: dict[str, Any], request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Department, dept_id)
    if row is None:
        raise NotFound("部门不存在")
    before = {"name": row.name, "status": row.status}
    if payload.get("name"):
        row.name = payload["name"].strip()
    if payload.get("status") in ("active", "disabled"):
        row.status = payload["status"]
    if payload.get("remark") is not None:
        row.remark = payload["remark"]
    await session.flush()
    await log_audit(session, actor=_actor(request), action_type="dept.update", object_type="department", object_id=str(row.id), summary=f"修改部门 {row.name}", before=before, after={"name": row.name, "status": row.status}, ip=_ip(request))
    await session.commit()
    return dept_out(row)


@router.patch("/departments/{dept_id}/budget")
async def update_budget(dept_id: str, payload: dict[str, Any], request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Department, dept_id)
    if row is None:
        raise NotFound("部门不存在")
    before = {"monthly_budget": float(row.monthly_budget), "budget_unit": row.budget_unit}
    if payload.get("budget_unit") in ("token", "request"):
        row.budget_unit = payload["budget_unit"]
    if payload.get("monthly_budget") is not None:
        try:
            value = float(payload["monthly_budget"])
        except (TypeError, ValueError) as exc:
            raise InvalidRequest("部门总额必须是数字") from exc
        if value < 0:
            raise InvalidRequest("部门总额不能为负数")
        row.monthly_budget = value
    await session.flush()
    await log_audit(session, actor=_actor(request), action_type="dept.budget.update", object_type="department", object_id=str(row.id), summary=f"调整部门总额 {row.name} → {float(row.monthly_budget):.0f} {row.budget_unit}", before=before, after={"monthly_budget": float(row.monthly_budget), "budget_unit": row.budget_unit}, ip=_ip(request))
    await session.commit()
    return dept_out(row)


@router.delete("/departments/{dept_id}")
async def delete_department(dept_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Department, dept_id)
    if row is None:
        raise NotFound("部门不存在")
    member_count = (await session.execute(select(func.count()).select_from(Member).where(Member.dept_id == row.id))).scalar_one()
    key_count = (await session.execute(select(func.count()).select_from(ApiKey).where(ApiKey.dept_id == row.id))).scalar_one()
    if member_count or key_count:
        raise InvalidRequest(f"该部门下仍有 {member_count} 名人员、{key_count} 把私钥，不能删除")
    await log_audit(session, actor=_actor(request), action_type="dept.delete", object_type="department", object_id=str(row.id), summary=f"删除部门 {row.name}", before={"code": row.code}, ip=_ip(request))
    await session.delete(row)
    await session.commit()
    return {"ok": True}


@router.get("/members")
async def list_members(dept_id: str | None = None, q: str | None = None, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    query = select(Member).order_by(Member.created_at.desc())
    if dept_id:
        query = query.where(Member.dept_id == dept_id)
    if q:
        like = f"%{q.strip()}%"
        query = query.where(Member.name.ilike(like) | Member.employee_no.ilike(like) | Member.account_id.ilike(like))
    rows = (await session.execute(query)).scalars().all()
    depts = {row.id: row for row in (await session.execute(select(Department))).scalars().all()}
    key_counts = dict((await session.execute(select(ApiKey.member_id, func.count()).group_by(ApiKey.member_id))).all())
    usage = dict(
        (
            await session.execute(
                select(ApiKey.member_id, func.coalesce(func.sum(ApiKey.quota_used), 0)).group_by(ApiKey.member_id)
            )
        ).all()
    )
    return {
        "items": [
            member_out(row, depts.get(row.dept_id), int(key_counts.get(row.id, 0)), float(usage.get(row.id, 0))) for row in rows
        ]
    }


@router.post("/members")
async def create_member(payload: dict[str, Any], request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    employee_no = (payload.get("employee_no") or "").strip()
    name = (payload.get("name") or "").strip()
    dept_id = payload.get("dept_id")
    if not employee_no or not name or not dept_id:
        raise InvalidRequest("工号、姓名、部门必填")
    dept = await session.get(Department, dept_id)
    if dept is None:
        raise NotFound("部门不存在")
    exists = (await session.execute(select(Member).where(Member.employee_no == employee_no))).scalars().first()
    if exists is not None:
        raise Conflict("工号已存在")
    account_id = (payload.get("account_id") or f"{employee_no.lower()}@corp").strip()
    clash = (await session.execute(select(Member).where(Member.account_id == account_id))).scalars().first()
    if clash is not None:
        raise Conflict("调用主体标识已存在")
    row = Member(employee_no=employee_no, name=name, dept_id=dept.id, account_id=account_id, status="active", risk_flag=False, remark=payload.get("remark"))
    session.add(row)
    await session.flush()
    await log_audit(session, actor=_actor(request), action_type="member.create", object_type="member", object_id=str(row.id), summary=f"新增人员 {name}（{employee_no}）", after={"name": name, "dept": dept.name}, ip=_ip(request))
    await session.commit()
    return member_out(row, dept)


@router.patch("/members/{member_id}")
async def update_member(member_id: str, payload: dict[str, Any], request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Member, member_id)
    if row is None:
        raise NotFound("人员不存在")
    before = {"name": row.name, "dept_id": str(row.dept_id)}
    if payload.get("name"):
        row.name = payload["name"].strip()
    if payload.get("dept_id"):
        dept = await session.get(Department, payload["dept_id"])
        if dept is None:
            raise NotFound("部门不存在")
        row.dept_id = dept.id
    if payload.get("remark") is not None:
        row.remark = payload["remark"]
    await session.flush()
    await log_audit(session, actor=_actor(request), action_type="member.update", object_type="member", object_id=str(row.id), summary=f"修改人员 {row.name}", before=before, after={"name": row.name, "dept_id": str(row.dept_id)}, ip=_ip(request))
    await session.commit()
    dept = await session.get(Department, row.dept_id)
    return member_out(row, dept)


@router.post("/members/{member_id}/disable")
async def disable_member(member_id: str, payload: dict[str, Any], request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Member, member_id)
    if row is None:
        raise NotFound("人员不存在")
    mode = payload.get("mode") or "revoke_keys"
    keys = (await session.execute(select(ApiKey).where(ApiKey.member_id == row.id, ApiKey.status == "active"))).scalars().all()
    revoked = 0
    from gov.governance.subjects import invalidate_key_cache
    from gov.integrations.litellm_client import client as litellm

    if mode == "revoke_keys":
        for key in keys:
            key.status = "revoked"
            key.revoked_at = now()
            key.revoke_reason = "人员停用联动回收"
            await invalidate_key_cache(key.key_hash)
            await litellm.delete_key(key.litellm_key_id or "")
            revoked += 1
    else:
        for key in keys:
            pass
        if keys:
            row.risk_flag = True
    row.status = "inactive"
    row.departed_at = now()
    await session.flush()
    await log_audit(
        session,
        actor=_actor(request),
        action_type="member.disable",
        object_type="member",
        object_id=str(row.id),
        summary=f"停用人员 {row.name}（{'回收 ' + str(revoked) + ' 把私钥' if mode == 'revoke_keys' else '仅停用档案，保留私钥并标记风险'}）",
        before={"status": "active"},
        after={"status": "inactive", "revoked_keys": revoked, "mode": mode},
        ip=_ip(request),
    )
    await session.commit()
    dept = await session.get(Department, row.dept_id)
    return {"member": member_out(row, dept), "revoked_keys": revoked, "mode": mode}


@router.post("/members/{member_id}/enable")
async def enable_member(member_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Member, member_id)
    if row is None:
        raise NotFound("人员不存在")
    row.status = "active"
    row.departed_at = None
    row.risk_flag = False
    await session.flush()
    await log_audit(session, actor=_actor(request), action_type="member.enable", object_type="member", object_id=str(row.id), summary=f"恢复人员档案 {row.name}", before={"status": "inactive"}, after={"status": "active"}, ip=_ip(request))
    await session.commit()
    dept = await session.get(Department, row.dept_id)
    return member_out(row, dept)


# ---------------------------------------------------------------- 私钥
@router.get("/keys")
async def list_keys(
    dept_id: str | None = None,
    member_id: str | None = None,
    status: str | None = None,
    model: str | None = None,
    q: str | None = None,
    session: AsyncSession = Depends(get_session),
    admin=Depends(admin_auth.current_admin),
):
    items = await keys_list(session, {"dept_id": dept_id, "member_id": member_id, "status": status, "model": model, "q": q})
    bans = (
        await session.execute(select(SessionBan).where(SessionBan.status == "active", SessionBan.expires_at > now()))
    ).scalars().all()
    by_key: dict[str, dict[str, Any]] = {}
    for ban in bans:
        if ban.key_id:
            by_key[str(ban.key_id)] = {
                "session_id": ban.session_id,
                "remaining_minutes": max(0, int((ban.expires_at - now()).total_seconds() // 60)),
            }
    for item in items:
        item["ban"] = by_key.get(item["id"])
    await session.commit()
    return {"items": items}


@router.post("/keys")
async def create_key(payload: dict[str, Any], request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    data = await issue_key(session, payload, _actor(request), _ip(request))
    await session.commit()
    return data


@router.get("/keys/{key_id}/guide")
async def get_guide(key_id: str, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    return await build_guide(session, key_id)


@router.get("/keys/{key_id}")
async def get_key(key_id: str, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(ApiKey, key_id)
    if row is None:
        raise NotFound("私钥不存在")
    member = await session.get(Member, row.member_id)
    dept = await session.get(Department, row.dept_id)
    period_row = (
        await session.execute(
            text(
                """
                SELECT count(*) AS calls, coalesce(sum(total_tokens),0) AS tokens, coalesce(sum(cost),0) AS cost
                FROM calls WHERE key_id = :key_id AND ts >= now() - interval '30 day'
                """
            ).bindparams(key_id=row.id)
        )
    ).mappings().one()
    data = key_out(row, member, dept)
    data["usage_30d"] = {"calls": int(period_row["calls"]), "tokens": int(period_row["tokens"]), "cost": round(float(period_row["cost"]), 4)}
    return data


@router.post("/keys/{key_id}/renew")
async def renew(key_id: str, payload: dict[str, Any], request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    data = await renew_key(session, key_id, payload, _actor(request), _ip(request))
    await session.commit()
    return data


@router.post("/keys/{key_id}/revoke")
async def revoke(key_id: str, payload: dict[str, Any], request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    data = await revoke_key(session, key_id, str(payload.get("reason") or ""), _actor(request), _ip(request))
    await session.commit()
    return data


# ---------------------------------------------------------------- 额度
@router.get("/quotas")
async def quotas(dept_id: str | None = None, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    dept_query = select(Department).order_by(Department.code)
    depts = (await session.execute(dept_query)).scalars().all()
    keys = await keys_list(session, {"dept_id": dept_id})
    key_rows = [item for item in keys if item["status"] in ("active", "exhausted", "expired", "disabled")]
    summary = await session.execute(
        text(
            """
            SELECT
              (SELECT count(*) FROM api_keys WHERE quota_limit > 0 AND quota_used >= quota_limit) AS exhausted,
              (SELECT coalesce(sum(cost),0) FROM calls WHERE to_char(ts AT TIME ZONE 'Asia/Shanghai','YYYY-MM') = :period) AS month_cost
            """
        ).bindparams(period=period_of())
    )
    row = summary.mappings().one()
    await session.commit()
    return {
        "period": period_of(),
        "reset_at": iso(period_reset_at()),
        "departments": [
            {
                "id": str(dept.id),
                "code": dept.code,
                "name": dept.name,
                "budget_unit": dept.budget_unit,
                "monthly_budget": float(dept.monthly_budget),
                "budget_used": float(dept.budget_used),
                "usage_ratio": round(float(dept.budget_used) / float(dept.monthly_budget), 4) if float(dept.monthly_budget) else 0,
                "period": dept.period,
            }
            for dept in depts
        ],
        "keys": key_rows,
        "summary": {"exhausted_keys": int(row["exhausted"]), "month_cost": round(float(row["month_cost"]), 4)},
    }


@router.get("/quota-denials")
async def quota_denials(limit: int = Query(50, ge=1, le=200), session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    rows = await session.execute(
        text(
            """
            SELECT request_id, ts, key_alias, status, model,
                   count(*) OVER (PARTITION BY key_alias, status) AS total_count
            FROM calls WHERE status IN ('quota_key','quota_dept') ORDER BY ts DESC LIMIT :limit
            """
        ).bindparams(limit=limit)
    )
    return {
        "items": [
            {
                "request_id": row["request_id"],
                "ts": iso(row["ts"]),
                "key_alias": row["key_alias"],
                "limit_type": row["status"],
                "total_count": int(row["total_count"]),
                "model": row["model"],
                "note": "私钥配额耗尽，需续期或提额" if row["status"] == "quota_key" else "部门总额耗尽，需管理员调整部门总额",
            }
            for row in rows.mappings().all()
        ]
    }


@router.post("/quotas/simulate-error")
async def simulate_error(payload: dict[str, Any], session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    """拒绝码演示：生成两种 429 响应体示例（不产生真实调用）。"""
    key = await session.get(ApiKey, payload.get("key_id")) if payload.get("key_id") else (await session.execute(select(ApiKey).where(ApiKey.status == "active"))).scalars().first()
    if key is None:
        raise NotFound("没有可用私钥")
    dept = await session.get(Department, key.dept_id)
    request_id = "REQ-" + uuid.uuid4().hex[:8].upper()
    reset_at = iso(period_reset_at())
    key_body = {
        "error": {
            "code": "quota_key",
            "message": "私钥本月配额已用尽，请续期或提额",
            "quota_type": "key",
            "key": key.key_alias,
            "quota_used": float(key.quota_limit),
            "quota_total": float(key.quota_limit),
            "quota_unit": key.quota_unit,
            "reset_at": reset_at,
            "request_id": request_id,
        }
    }
    dept_body = {
        "error": {
            "code": "quota_dept",
            "message": "所属部门本月总额已用尽，请联系管理员调整部门总额",
            "quota_type": "dept",
            "dept": dept.name if dept else "",
            "key": key.key_alias,
            "dept_used": float(dept.monthly_budget) if dept else 0,
            "dept_total": float(dept.monthly_budget) if dept else 0,
            "quota_unit": dept.budget_unit if dept else "token",
            "reset_at": reset_at,
            "request_id": request_id,
        }
    }
    rate_body = {
        "error": {
            "code": "rate_limited",
            "message": f"已超过私钥限流 {key.rpm} 次/分钟",
            "limit_type": "rpm",
            "retry_after": 42,
            "request_id": request_id,
        }
    }
    return {
        "key_alias": key.key_alias,
        "samples": [
            {"title": "私钥配额耗尽", "http_status": 429, "body": key_body},
            {"title": "部门总额耗尽", "http_status": 429, "body": dept_body},
            {"title": "限流超限", "http_status": 429, "body": rate_body},
        ],
    }


# ---------------------------------------------------------------- 调用明细
@router.get("/calls")
async def list_calls(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    dept_id: str | None = None,
    key_id: str | None = None,
    model: str | None = None,
    request_id: str | None = None,
    session_id: str | None = None,
    start: str | None = None,
    end: str | None = None,
    session: AsyncSession = Depends(get_session),
    admin=Depends(admin_auth.current_admin),
):
    query = select(Call).order_by(Call.ts.desc())
    if status:
        if status == "blocked":
            query = query.where(Call.status.in_(["blocklisted", "session_banned", "dlp_blocked", "behavior_blocked"]))
        else:
            query = query.where(Call.status == status)
    if dept_id:
        query = query.where(Call.dept_id == dept_id)
    if key_id:
        query = query.where(Call.key_id == key_id)
    if model:
        query = query.where(Call.model == model)
    if request_id:
        query = query.where(Call.request_id.ilike(f"%{request_id.strip()}%"))
    if session_id:
        query = query.where(Call.session_id == session_id)
    if start:
        from datetime import datetime

        query = query.where(Call.ts >= datetime.fromisoformat(start))
    if end:
        from datetime import datetime

        query = query.where(Call.ts <= datetime.fromisoformat(end))
    rows, total = await _paginate(session, query, page, page_size)
    members = {row.id: row.name for row in (await session.execute(select(Member))).scalars().all()}
    depts = {row.id: row.name for row in (await session.execute(select(Department))).scalars().all()}
    items = []
    for row in rows:
        item = call_out(row)
        item["member_name"] = members.get(row.member_id)
        item["dept_name"] = depts.get(row.dept_id)
        items.append(item)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/calls/{request_id}")
async def call_detail(request_id: str, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Call, request_id)
    if row is None:
        raise NotFound("调用明细不存在")
    data = call_out(row)
    member = await session.get(Member, row.member_id) if row.member_id else None
    dept = await session.get(Department, row.dept_id) if row.dept_id else None
    data["member_name"] = member.name if member else None
    data["dept_name"] = dept.name if dept else None
    data["recompute"] = {
        "formula": "cost = prompt/1e6*input + completion/1e6*output + cached/1e6*cache",
        "unit_prices": row.unit_prices or {},
        "price_version_no": row.price_version_no,
        "estimated": row.estimated,
    }
    if row.event_id:
        event = await session.get(Event, row.event_id)
        data["event_no"] = event.event_no if event else None
    return data


# ---------------------------------------------------------------- 操作记录
@router.get("/audit-logs")
async def list_audit(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    action_type: str | None = None,
    q: str | None = None,
    start: str | None = None,
    end: str | None = None,
    session: AsyncSession = Depends(get_session),
    admin=Depends(admin_auth.current_admin),
):
    query = select(AuditLog).order_by(AuditLog.ts.desc())
    if action_type:
        query = query.where(AuditLog.action_type == action_type)
    if q:
        like = f"%{q.strip()}%"
        query = query.where(AuditLog.summary.ilike(like) | AuditLog.object_id.ilike(like) | AuditLog.actor.ilike(like))
    if start:
        from datetime import datetime

        query = query.where(AuditLog.ts >= datetime.fromisoformat(start))
    if end:
        from datetime import datetime

        query = query.where(AuditLog.ts <= datetime.fromisoformat(end))
    rows, total = await _paginate(session, query, page, page_size)
    return {
        "items": [
            {
                "id": row.id,
                "ts": iso(row.ts),
                "actor": row.actor,
                "action_type": row.action_type,
                "object_type": row.object_type,
                "object_id": row.object_id,
                "summary": row.summary,
                "before": row.before,
                "after": row.after,
                "result": row.result,
                "ip": row.ip,
            }
            for row in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/audit-logs/{log_id}")
async def audit_detail(log_id: int, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(AuditLog, log_id)
    if row is None:
        raise NotFound("操作记录不存在")
    return {
        "id": row.id,
        "ts": iso(row.ts),
        "actor": row.actor,
        "action_type": row.action_type,
        "object_type": row.object_type,
        "object_id": row.object_id,
        "summary": row.summary,
        "before": row.before,
        "after": row.after,
        "result": row.result,
        "ip": row.ip,
    }


@router.get("/meta/permissions")
async def meta_permissions(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    """前端初始化用：当前管理员、可选枚举与字典。"""
    from gov.models import BehaviorScenario, Channel

    models = [
        {"public_name": row.public_name, "vendor": row.vendor, "status": row.status, "tier": row.model_tier}
        for row in (await session.execute(select(Channel).order_by(Channel.public_name))).scalars().all()
    ]
    depts = [{"id": str(row.id), "code": row.code, "name": row.name} for row in (await session.execute(select(Department).order_by(Department.code))).scalars().all()]
    return {
        "admin": admin.username,
        "env_label": "demo",
        "models": models,
        "departments": depts,
        "enums": {
            "key_status": ["active", "disabled", "revoked", "expired", "exhausted"],
            "call_status": ["ok", "model_not_allowed", "blocklisted", "session_banned", "dlp_blocked", "behavior_blocked", "quota_key", "quota_dept", "rate_limited", "upstream_error"],
            "metrics": ["request_count", "window_cost", "failure_rate", "off_hours_ratio", "model_switch_count", "volume_vs_baseline"],
            "dimensions": ["member", "key", "dept", "model", "ip", "session"],
            "windows": ["10m", "15m", "30m", "60m", "day"],
        },
    }


# ---------------------------------------------------------------- 站内通知（M4-6 / J-3）
@router.get("/notifications")
async def notifications_list(
    unread: bool = False,
    page_size: int = Query(20, ge=1, le=50),
    session: AsyncSession = Depends(get_session),
    admin=Depends(admin_auth.current_admin),
):
    """站内通知：默认最近 20 条 + 未读数；unread=true 只看未读。"""
    query = (
        select(Notification, Event.event_no, Event.request_id)
        .outerjoin(Event, Event.id == Notification.event_id)
        .where(Notification.channel == "inapp")
        .order_by(Notification.created_at.desc())
        .limit(page_size)
    )
    if unread:
        query = query.where(Notification.read_at.is_(None))
    rows = (await session.execute(query)).all()
    unread_count = (
        await session.execute(
            select(func.count()).select_from(Notification).where(Notification.channel == "inapp", Notification.read_at.is_(None))
        )
    ).scalar_one()
    return {
        "unread": int(unread_count),
        "items": [
            {
                "id": str(row.id),
                "title": row.title,
                "body": row.body,
                "severity": row.severity,
                "created_at": iso(row.created_at),
                "read_at": iso(row.read_at),
                "event_id": str(row.event_id) if row.event_id else None,
                "event_no": event_no,
                "request_id": request_id,
            }
            for row, event_no, request_id in rows
        ],
    }


@router.post("/notifications/{notification_id}/read")
async def notification_read(notification_id: str, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Notification, notification_id)
    if row is None:
        raise NotFound("通知不存在")
    if row.read_at is None:
        row.read_at = now()
    await session.commit()
    return {"id": str(row.id), "read_at": iso(row.read_at)}


@router.post("/notifications/read-all")
async def notifications_read_all(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    result = await session.execute(
        text("UPDATE notifications SET read_at = now() WHERE channel = 'inapp' AND read_at IS NULL")
    )
    await session.commit()
    return {"updated": int(result.rowcount or 0)}
