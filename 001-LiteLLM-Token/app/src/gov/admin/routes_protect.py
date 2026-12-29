"""控制面路由（二）：规则、行为场景、告警中心、封禁、名单、模型与价目、系统与通知、导出。"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gov.admin import auth as admin_auth
from gov.admin.audit import log_audit
from gov.admin.serializers import (
    ban_out,
    behavior_version_out,
    channel_out,
    event_out,
    list_out,
    price_version_out,
    scenario_out,
)
from gov.admin.services_behavior import (
    activate_version as activate_behavior,
    import_behaviors,
    list_scenarios,
    preview_threshold,
    toggle_scenario,
    upsert_scenario,
)
from gov.admin.services_rules import (
    abandon_version,
    activate_version,
    import_rules,
    list_versions,
    rules_of_version,
    test_run,
    toggle_rule,
)
from gov.common.db import get_session
from gov.common.errors import InvalidRequest, NotFound
from gov.common.period import iso, now
from gov.common.security import csv_safe, decrypt_secret, encrypt_secret, secret_last4
from gov.governance import events as event_service
from gov.governance import session as session_service
from gov.governance.lists import engine as list_engine
from gov.integrations.litellm_client import client as litellm
from gov.models import (
    BehaviorScenario,
    BehaviorVersion,
    Call,
    Channel,
    Credential,
    Department,
    Event,
    EventAction,
    ListEntry,
    Member,
    Outbox,
    PriceItem,
    PriceVersion,
    Rule,
    RuleVersion,
    SessionBan,
)

router = APIRouter(prefix="/api/admin/v1")


def _actor(request: Request) -> str:
    admin = getattr(request.state, "admin", None)
    return getattr(admin, "username", "admin")


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


async def _payload(request: Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


# ---------------------------------------------------------------- 规则
@router.post("/rules/import")
async def rules_import(
    request: Request,
    session: AsyncSession = Depends(get_session),
    admin=Depends(admin_auth.current_admin),
    file: UploadFile | None = File(None),
    mode: str = Form("overwrite"),
    force: bool = Form(False),
    content: str | None = Form(None),
    filename: str | None = Form(None),
):
    if file is not None:
        raw = (await file.read()).decode("utf-8", "ignore")
        name = file.filename or "rules.md"
    else:
        body = await _payload(request)
        raw = content or body.get("content") or ""
        name = filename or body.get("filename") or "pasted.md"
        mode = body.get("mode") or mode
        force = bool(body.get("force", force))
    if not raw.strip():
        raise InvalidRequest("规则文件内容为空")
    data = await import_rules(session, raw_md=raw, filename=name, mode=mode, force=force, actor=_actor(request), ip=_ip(request))
    await session.commit()
    return data


@router.get("/rules/versions")
async def rule_versions(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    return {"items": await list_versions(session)}


@router.get("/rules/versions/{version_id}")
async def rule_version_detail(version_id: str, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    version = await session.get(RuleVersion, version_id)
    if version is None:
        raise NotFound("规则版本不存在")
    data = next((item for item in await list_versions(session) if item["id"] == version_id), None)
    data = data or {}
    data["raw_md"] = version.raw_md
    data["rules"] = await rules_of_version(session, version_id)
    return data


@router.post("/rules/versions/{version_id}/activate")
async def rule_activate(version_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    data = await activate_version(session, version_id, _actor(request), _ip(request))
    await session.commit()
    return data


@router.post("/rules/versions/{version_id}/rollback")
async def rule_rollback(version_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    data = await activate_version(session, version_id, _actor(request), _ip(request), reason="回滚到")
    await session.commit()
    return data


@router.post("/rules/versions/{version_id}/abandon")
async def rule_abandon(version_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    data = await abandon_version(session, version_id, _actor(request), _ip(request))
    await session.commit()
    return data


@router.get("/rules")
async def rules_list(
    version_id: str | None = None,
    category: str | None = None,
    direction: str | None = None,
    action: str | None = None,
    enabled: bool | None = None,
    q: str | None = None,
    session: AsyncSession = Depends(get_session),
    admin=Depends(admin_auth.current_admin),
):
    active = (
        await session.execute(select(RuleVersion).where(RuleVersion.status == "active").order_by(RuleVersion.activated_at.desc()).limit(1))
    ).scalar_one_or_none()
    draft = (
        await session.execute(select(RuleVersion).where(RuleVersion.status == "draft").order_by(RuleVersion.version_no.desc()).limit(1))
    ).scalar_one_or_none()
    target = version_id or (active.id if active else None)
    items: list[dict[str, Any]] = []
    if target:
        items = await rules_of_version(session, str(target))
        for item in items:
            hits = (
                await session.execute(
                    text(
                        """
                        SELECT count(*) FROM events WHERE source='rule' AND rule_code=:code AND ts > now() - interval '7 day'
                        """
                    ).bindparams(code=item["code"])
                )
            ).scalar_one()
            item["hits_7d"] = int(hits)
    if category:
        items = [item for item in items if item["category"] == category]
    if direction:
        items = [item for item in items if item["direction"] in (direction, "both")]
    if action:
        items = [item for item in items if item["action"] == action]
    if enabled is not None:
        items = [item for item in items if item["enabled"] is enabled]
    if q:
        keyword = q.strip().lower()
        items = [item for item in items if keyword in f"{item['code']} {item['name']}".lower()]
    return {
        "items": items,
        "active_version": next((v for v in await list_versions(session) if v["status"] == "active"), None),
        "draft_version": next((v for v in await list_versions(session) if v["status"] == "draft"), None),
        "categories": sorted({item["category"] for item in items}) if items else [],
    }


@router.patch("/rules/{rule_id}")
async def rule_toggle(rule_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    body = await _payload(request)
    if "enabled" not in body:
        raise InvalidRequest("缺少 enabled 字段")
    data = await toggle_rule(session, rule_id, bool(body["enabled"]), _actor(request), _ip(request))
    await session.commit()
    return data


@router.post("/rules/test-run")
async def rules_test_run(request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    body = await _payload(request)
    text_value = str(body.get("text") or "")
    if not text_value.strip():
        raise InvalidRequest("请输入待检测文本")
    return await test_run(session, text_value, str(body.get("direction") or "in"))


# ---------------------------------------------------------------- 行为场景
@router.get("/behaviors/scenarios")
async def behaviors_list(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    items = await list_scenarios(session)
    version = (
        await session.execute(select(BehaviorVersion).where(BehaviorVersion.status == "active").order_by(BehaviorVersion.activated_at.desc()).limit(1))
    ).scalar_one_or_none()
    for item in items:
        hits = (
            await session.execute(
                text("SELECT count(*) FROM events WHERE source='behavior' AND scenario_code=:code AND ts > now() - interval '7 day'").bindparams(
                    code=item["code"]
                )
            )
        ).scalar_one()
        item["hits_7d"] = int(hits)
    return {
        "items": items,
        "version": behavior_version_out(version) if version else None,
        "kpi": {
            "enabled": len([item for item in items if item["enabled"]]),
            "hits_7d": int(
                (await session.execute(text("SELECT count(*) FROM events WHERE source='behavior' AND ts > now() - interval '7 day'"))).scalar_one()
            ),
            "with_ban": len([item for item in items if item["ban_minutes"]]),
        },
    }


@router.get("/behaviors/versions")
async def behaviors_versions(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    rows = (await session.execute(select(BehaviorVersion).order_by(BehaviorVersion.version_no.desc()))).scalars().all()
    return {"items": [behavior_version_out(row) for row in rows]}


@router.post("/behaviors/versions/{version_id}/activate")
async def behaviors_activate(version_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    data = await activate_behavior(session, version_id, _actor(request), _ip(request))
    await session.commit()
    return data


@router.post("/behaviors/import")
async def behaviors_import(
    request: Request,
    session: AsyncSession = Depends(get_session),
    admin=Depends(admin_auth.current_admin),
    file: UploadFile | None = File(None),
    force: bool = Form(False),
    content: str | None = Form(None),
    filename: str | None = Form(None),
):
    if file is not None:
        raw = (await file.read()).decode("utf-8", "ignore")
        name = file.filename or "behavior.md"
    else:
        body = await _payload(request)
        raw = content or body.get("content") or ""
        name = filename or body.get("filename") or "pasted.md"
        force = bool(body.get("force", force))
    if not raw.strip():
        raise InvalidRequest("行为规则内容为空")
    data = await import_behaviors(session, raw_md=raw, filename=name, force=force, actor=_actor(request), ip=_ip(request))
    await session.commit()
    return data


@router.post("/behaviors/scenarios")
async def behavior_create(request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    body = await _payload(request)
    data = await upsert_scenario(session, body, _actor(request), _ip(request))
    await session.commit()
    return data


@router.patch("/behaviors/scenarios/{scenario_id}")
async def behavior_update(scenario_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    body = await _payload(request)
    data = await upsert_scenario(session, body, _actor(request), _ip(request), scenario_id=scenario_id)
    await session.commit()
    return data


@router.post("/behaviors/scenarios/{scenario_id}/toggle")
async def behavior_toggle(scenario_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    body = await _payload(request)
    data = await toggle_scenario(session, scenario_id, body.get("enabled"), _actor(request), _ip(request))
    await session.commit()
    return data


@router.post("/behaviors/preview")
async def behavior_preview(request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    body = await _payload(request)
    return await preview_threshold(session, body)


# ---------------------------------------------------------------- 告警中心
@router.get("/events")
async def events_list(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    source: str | None = None,
    severity: str | None = None,
    action: str | None = None,
    q: str | None = None,
    today: bool = False,
    only_block: bool = False,
    session: AsyncSession = Depends(get_session),
    admin=Depends(admin_auth.current_admin),
):
    query = select(Event).order_by(Event.ts.desc())
    if status:
        query = query.where(Event.status == status)
    if source:
        query = query.where(Event.source == source)
    if severity:
        query = query.where(Event.severity == severity)
    if action:
        query = query.where(Event.action == action)
    if today:
        query = query.where(Event.ts >= datetime.now().replace(hour=0, minute=0, second=0, microsecond=0))
    if only_block:
        query = query.where(Event.action == "block")
    if q:
        like = f"%{q.strip()}%"
        query = query.where(
            Event.subject_label.ilike(like) | Event.rule_code.ilike(like) | Event.scenario_code.ilike(like) | Event.event_no.ilike(like)
        )
    total = (await session.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    rows = (await session.execute(query.limit(page_size).offset((page - 1) * page_size))).scalars().all()
    return {"items": [event_out(row) for row in rows], "total": int(total), "page": page, "page_size": page_size}


@router.get("/events/{event_id}")
async def event_detail(event_id: str, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Event, event_id)
    if row is None:
        raise NotFound("事件不存在")
    data = event_out(row)
    timeline = (
        await session.execute(select(EventAction).where(EventAction.event_id == row.id).order_by(EventAction.ts))
    ).scalars().all()
    data["timeline"] = [
        {
            "ts": iso(item.ts),
            "actor": item.actor,
            "action": item.action,
            "note": item.note,
            "before_status": item.before_status,
            "after_status": item.after_status,
        }
        for item in timeline
    ]
    if row.call_id:
        call = await session.get(Call, row.call_id)
        if call is not None:
            data["call"] = {
                "request_id": call.request_id,
                "status": call.status,
                "model": call.model,
                "cost": float(call.cost),
                "tokens": call.total_tokens,
                "ts": iso(call.ts),
            }
    ban = None
    if row.session_id:
        ban_row = (
            await session.execute(
                select(SessionBan).where(SessionBan.session_id == row.session_id, SessionBan.status == "active").order_by(SessionBan.started_at.desc()).limit(1)
            )
        ).scalar_one_or_none()
        if ban_row is not None:
            ban = ban_out(ban_row, remaining_seconds=max(0, int((ban_row.expires_at - now()).total_seconds())))
    data["ban"] = ban
    return data


@router.post("/events/{event_id}/dispose")
async def event_dispose(event_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Event, event_id)
    if row is None:
        raise NotFound("事件不存在")
    body = await _payload(request)
    action = body.get("action")
    if action not in ("confirm", "false_positive"):
        raise InvalidRequest("处置动作只能是 confirm 或 false_positive")
    if row.status != "pending":
        raise InvalidRequest("该事件已处置")
    await event_service.dispose_event(session, row, action=action, note=body.get("note"), actor=_actor(request))
    await log_audit(
        session,
        actor=_actor(request),
        action_type="event.confirm" if action == "confirm" else "event.false_positive",
        object_type="event",
        object_id=str(row.id),
        summary=f"{'确认' if action == 'confirm' else '标记误报'}事件 {row.event_no}",
        before={"status": "pending"},
        after={"status": row.status, "note": body.get("note")},
        ip=_ip(request),
    )
    also = body.get("also") or {}
    created_list = None
    created_ban = None
    if also.get("add_blocklist"):
        payload = also["add_blocklist"]
        created_list = await _create_list_entry(
            session,
            side=payload.get("side") or "block",
            object_type=payload.get("object_type") or "account",
            object_value=payload.get("object_value") or row.subject_label,
            reason=payload.get("reason") or f"由事件 {row.event_no} 处置加入",
            expires_at=payload.get("expires_at"),
            source="event",
            source_event_id=row.id,
            actor=_actor(request),
            ip=_ip(request),
        )
    if also.get("ban_session") and row.session_id:
        minutes = int(also["ban_session"].get("minutes") or 30)
        ban_row = await session_service.ban_session(
            session,
            row.session_id,
            minutes,
            f"由事件 {row.event_no} 处置封禁",
            key_id=row.key_id,
            member_id=row.member_id,
            created_by=_actor(request),
            source_event_id=row.id,
        )
        created_ban = ban_out(ban_row, remaining_seconds=minutes * 60)
        await log_audit(
            session,
            actor=_actor(request),
            action_type="session.ban",
            object_type="session",
            object_id=row.session_id,
            summary=f"封禁会话 {row.session_id} {minutes} 分钟（来源事件 {row.event_no}）",
            after={"minutes": minutes},
            ip=_ip(request),
        )
    await session.commit()
    return {"event": event_out(row), "list_entry": created_list, "ban": created_ban}


@router.post("/events/batch-dispose")
async def events_batch_dispose(request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    body = await _payload(request)
    ids = body.get("ids") or []
    action = body.get("action")
    if action not in ("confirm", "false_positive"):
        raise InvalidRequest("处置动作只能是 confirm 或 false_positive")
    if not ids:
        raise InvalidRequest("请选择要处置的事件")
    from sqlalchemy.exc import IntegrityError

    done = 0
    for event_id in ids:
        row = await session.get(Event, event_id)
        if row is None or row.status != "pending":
            continue
        await event_service.dispose_event(session, row, action=action, note=body.get("note"), actor=_actor(request))
        done += 1
    if done:
        await log_audit(
            session,
            actor=_actor(request),
            action_type="event.batch",
            object_type="event",
            object_id="",
            summary=f"批量{'确认' if action == 'confirm' else '标记误报'} {done} 条事件",
            after={"count": done},
            ip=_ip(request),
        )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise InvalidRequest("部分事件已被其他人处置，请刷新后重试") from None
    return {"disposed": done}


# ---------------------------------------------------------------- 封禁
@router.get("/sessions/bans")
async def bans_list(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    rows = (
        await session.execute(select(SessionBan).order_by(SessionBan.started_at.desc()).limit(100))
    ).scalars().all()
    now_ts = now()
    items = []
    for row in rows:
        event_no = None
        if row.source_event_id:
            event = await session.get(Event, row.source_event_id)
            event_no = event.event_no if event else None
        key_alias = None
        if row.key_id:
            from gov.models import ApiKey

            api_key = await session.get(ApiKey, row.key_id)
            key_alias = api_key.key_alias if api_key else None
        effective = "released" if row.status == "released" else ("expired" if row.expires_at <= now_ts else row.status)
        item = ban_out(row, event_no, max(0, int((row.expires_at - now_ts).total_seconds())), key_alias)
        item["status"] = effective
        items.append(item)
    return {"items": items, "active": len([item for item in items if item["status"] == "active"])}


@router.post("/sessions/{session_id}/ban")
async def ban_session(session_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    body = await _payload(request)
    minutes = int(body.get("minutes") or 30)
    if not 1 <= minutes <= 1440:
        raise InvalidRequest("封禁时长需在 1~1440 分钟之间")
    row = await session_service.ban_session(
        session, session_id, minutes, str(body.get("reason") or "管理员封禁"), created_by=_actor(request)
    )
    await log_audit(
        session,
        actor=_actor(request),
        action_type="session.ban",
        object_type="session",
        object_id=session_id,
        summary=f"封禁会话 {session_id} {minutes} 分钟",
        after={"minutes": minutes},
        ip=_ip(request),
    )
    await session.commit()
    return ban_out(row, remaining_seconds=minutes * 60)


@router.post("/sessions/bans/{ban_id}/release")
async def release_ban(ban_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(SessionBan, ban_id)
    if row is None:
        raise NotFound("封禁记录不存在")
    if row.status != "active":
        raise InvalidRequest("该封禁已失效")
    await session_service.release_ban(session, row, _actor(request))
    await log_audit(
        session,
        actor=_actor(request),
        action_type="session.unban",
        object_type="session",
        object_id=row.session_id,
        summary=f"解封会话 {row.session_id}",
        before={"status": "active"},
        after={"status": "released"},
        ip=_ip(request),
    )
    await session.commit()
    return ban_out(row, remaining_seconds=0)


# ---------------------------------------------------------------- 黑白名单
@router.get("/lists")
async def lists_list(side: str | None = None, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    query = select(ListEntry).order_by(ListEntry.created_at.desc())
    if side:
        query = query.where(ListEntry.side == side)
    rows = (await session.execute(query)).scalars().all()
    black = {(row.object_type, row.object_value.upper() if row.object_type != "ip" else row.object_value) for row in rows if row.side == "block" and row.status == "active"}
    items = []
    for row in rows:
        key = (row.object_type, row.object_value.upper() if row.object_type != "ip" else row.object_value)
        source_event_no = None
        if row.source_event_id:
            event = await session.get(Event, row.source_event_id)
            source_event_no = event.event_no if event else None
        items.append(list_out(row, conflict=row.side == "allow" and key in black, event_no=source_event_no))
    return {"items": items}


async def _create_list_entry(
    session: AsyncSession,
    *,
    side: str,
    object_type: str,
    object_value: str,
    reason: str,
    expires_at: Any,
    source: str,
    source_event_id: uuid.UUID | None,
    actor: str,
    ip: str | None,
) -> dict[str, Any]:
    if side not in ("block", "allow"):
        raise InvalidRequest("名单类型只能是 block 或 allow")
    if object_type not in ("ip", "account", "dept"):
        raise InvalidRequest("对象类型只能是 ip / account / dept")
    value = (object_value or "").strip()
    if not value:
        raise InvalidRequest("对象值必填")
    if not reason or not reason.strip():
        raise InvalidRequest("原因必填")
    if object_type != "ip":
        value = value.upper() if object_type == "dept" else value.lower()
    count = (
        await session.execute(select(func.count()).select_from(ListEntry).where(ListEntry.side == side))
    ).scalar_one()
    prefix = "L-B" if side == "block" else "L-W"
    entry_no = f"{prefix}{int(count) + 1:02d}"
    while (await session.execute(select(ListEntry).where(ListEntry.entry_no == entry_no))).scalars().first() is not None:
        count += 1
        entry_no = f"{prefix}{int(count) + 1:02d}"
    expires = None
    if expires_at:
        try:
            expires = datetime.fromisoformat(str(expires_at))
        except ValueError as exc:
            raise InvalidRequest("有效期格式应为 ISO 时间") from exc
    row = ListEntry(
        entry_no=entry_no,
        side=side,
        object_type=object_type,
        object_value=value,
        reason=reason.strip(),
        source=source,
        source_event_id=source_event_id,
        expires_at=expires,
        status="active",
        created_by=actor,
    )
    session.add(row)
    await session.flush()
    await log_audit(
        session,
        actor=actor,
        action_type="list.create",
        object_type="list_entry",
        object_id=str(row.id),
        summary=f"新增{'黑' if side == 'block' else '白'}名单 {object_type}={value}",
        after={"side": side, "object_type": object_type, "object_value": value, "expires_at": iso(expires)},
        ip=ip,
    )
    await list_engine.refresh()
    return list_out(row)


@router.post("/lists")
async def lists_create(request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    body = await _payload(request)
    data = await _create_list_entry(
        session,
        side=str(body.get("side") or "block"),
        object_type=str(body.get("object_type") or "ip"),
        object_value=str(body.get("object_value") or ""),
        reason=str(body.get("reason") or ""),
        expires_at=body.get("expires_at"),
        source="manual",
        source_event_id=None,
        actor=_actor(request),
        ip=_ip(request),
    )
    await session.commit()
    return data


@router.patch("/lists/{entry_id}")
async def lists_update(entry_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(ListEntry, entry_id)
    if row is None:
        raise NotFound("名单项不存在")
    body = await _payload(request)
    before = {"reason": row.reason, "expires_at": iso(row.expires_at), "status": row.status}
    if body.get("reason"):
        row.reason = body["reason"].strip()
    if "expires_at" in body:
        row.expires_at = datetime.fromisoformat(body["expires_at"]) if body["expires_at"] else None
    if body.get("status") in ("active", "revoked"):
        row.status = body["status"]
    await session.flush()
    await log_audit(
        session,
        actor=_actor(request),
        action_type="list.update",
        object_type="list_entry",
        object_id=str(row.id),
        summary=f"修改名单 {row.entry_no}",
        before=before,
        after={"reason": row.reason, "expires_at": iso(row.expires_at), "status": row.status},
        ip=_ip(request),
    )
    await list_engine.refresh()
    await session.commit()
    return list_out(row)


@router.delete("/lists/{entry_id}")
async def lists_delete(entry_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(ListEntry, entry_id)
    if row is None:
        raise NotFound("名单项不存在")
    row.status = "revoked"
    await session.flush()
    await log_audit(
        session,
        actor=_actor(request),
        action_type="list.delete",
        object_type="list_entry",
        object_id=str(row.id),
        summary=f"移除名单 {row.entry_no} {row.object_type}={row.object_value}",
        before={"status": "active"},
        after={"status": "revoked"},
        ip=_ip(request),
    )
    await list_engine.refresh()
    await session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- 模型与凭据
@router.get("/channels")
async def channels_list(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    rows = (await session.execute(select(Channel).order_by(Channel.public_name))).scalars().all()
    items = []
    for row in rows:
        credential = (
            await session.execute(
                select(Credential).where(Credential.channel_id == row.id, Credential.status == "active").order_by(Credential.version.desc())
            )
        ).scalars().first()
        items.append(channel_out(row, credential.secret_last4 if credential else None))
    return {"items": items}


@router.post("/channels")
async def channels_create(request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    body = await _payload(request)
    public_name = (body.get("public_name") or "").strip()
    if not public_name:
        raise InvalidRequest("对外模型名必填")
    exists = (await session.execute(select(Channel).where(Channel.public_name == public_name))).scalars().first()
    if exists is not None:
        raise InvalidRequest("对外模型名已存在")
    row = Channel(
        public_name=public_name,
        vendor=body.get("vendor") or "openai",
        upstream_model=body.get("upstream_model") or public_name,
        api_base=body.get("api_base"),
        timeout_s=int(body.get("timeout_s") or 60),
        retries=int(body.get("retries") or 1),
        status=body.get("status") or "disabled",
        model_tier=body.get("model_tier") or "standard",
        remark=body.get("remark"),
    )
    session.add(row)
    await session.flush()
    await litellm.upsert_model(
        {
            "model_name": row.public_name,
            "litellm_params": {"model": row.upstream_model, "api_base": row.api_base, "api_key": "os.environ/UPSTREAM_KEY"},
        }
    )
    await log_audit(
        session,
        actor=_actor(request),
        action_type="channel.create",
        object_type="channel",
        object_id=str(row.id),
        summary=f"新增模型通道 {row.public_name}（{row.vendor}）",
        after={"public_name": row.public_name, "upstream_model": row.upstream_model},
        ip=_ip(request),
    )
    await session.commit()
    return channel_out(row)


@router.patch("/channels/{channel_id}")
async def channels_update(channel_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Channel, channel_id)
    if row is None:
        raise NotFound("模型通道不存在")
    body = await _payload(request)
    before = {"upstream_model": row.upstream_model, "api_base": row.api_base, "status": row.status, "model_tier": row.model_tier}
    if body.get("upstream_model"):
        row.upstream_model = body["upstream_model"]
    if body.get("api_base") is not None:
        row.api_base = body["api_base"]
    if body.get("timeout_s"):
        row.timeout_s = int(body["timeout_s"])
    if body.get("retries") is not None:
        row.retries = int(body["retries"])
    if body.get("model_tier") in ("standard", "high"):
        row.model_tier = body["model_tier"]
    if body.get("status") in ("active", "disabled"):
        row.status = body["status"]
    if body.get("remark") is not None:
        row.remark = body["remark"]
    await session.flush()
    await log_audit(
        session,
        actor=_actor(request),
        action_type="channel.update",
        object_type="channel",
        object_id=str(row.id),
        summary=f"修改模型通道 {row.public_name}",
        before=before,
        after={"upstream_model": row.upstream_model, "api_base": row.api_base, "status": row.status, "model_tier": row.model_tier},
        ip=_ip(request),
    )
    await session.commit()
    return channel_out(row)


@router.post("/channels/{channel_id}/disable")
async def channels_disable(channel_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Channel, channel_id)
    if row is None:
        raise NotFound("模型通道不存在")
    row.status = "disabled"
    await session.flush()
    await log_audit(
        session,
        actor=_actor(request),
        action_type="channel.disable",
        object_type="channel",
        object_id=str(row.id),
        summary=f"停用模型通道 {row.public_name}（调用将返回可读错误，历史明细不受影响）",
        before={"status": "active"},
        after={"status": "disabled"},
        ip=_ip(request),
    )
    await session.commit()
    return channel_out(row)


@router.post("/channels/{channel_id}/test")
async def channels_test(channel_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Channel, channel_id)
    if row is None:
        raise NotFound("模型通道不存在")
    ok = await litellm.health()
    row.last_test_at = now()
    row.last_test_ok = ok
    row.last_test_message = "上游可达" if ok else "上游不可达，请检查 API Base 与凭据"
    await session.flush()
    await session.commit()
    return {"ok": ok, "message": row.last_test_message, "tested_at": iso(row.last_test_at)}


@router.get("/channels/{channel_id}/credentials")
async def credentials_get(channel_id: str, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Channel, channel_id)
    if row is None:
        raise NotFound("模型通道不存在")
    items = (
        await session.execute(select(Credential).where(Credential.channel_id == row.id).order_by(Credential.version.desc()))
    ).scalars().all()
    return {
        "items": [
            {
                "id": str(item.id),
                "version": item.version,
                "secret_last4": item.secret_last4,
                "status": item.status,
                "created_by": item.created_by,
                "created_at": iso(item.created_at),
                "rotated_at": iso(item.rotated_at),
            }
            for item in items
        ]
    }


@router.put("/channels/{channel_id}/credentials")
async def credentials_put(channel_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Channel, channel_id)
    if row is None:
        raise NotFound("模型通道不存在")
    body = await _payload(request)
    secret = str(body.get("secret") or "").strip()
    if len(secret) < 8:
        raise InvalidRequest("上游 Key 至少 8 位")
    data = await _upsert_credential(session, row, secret, _actor(request), _ip(request), "credential.rotate")
    await session.commit()
    return data


async def _upsert_credential(session: AsyncSession, channel: Channel, secret: str, actor: str, ip: str | None, action_type: str) -> dict[str, Any]:
    from sqlalchemy import update as sa_update

    existing = (
        await session.execute(select(Credential).where(Credential.channel_id == channel.id, Credential.status == "active"))
    ).scalars().all()
    version = 1
    for item in existing:
        version = max(version, item.version + 1)
        item.status = "retired"
    new_row = Credential(channel_id=channel.id, version=version, ciphertext="", secret_last4=secret_last4(secret), status="active", created_by=actor, rotated_at=now())
    session.add(new_row)
    await session.flush()
    new_row.ciphertext = encrypt_secret(secret, f"{new_row.id}:{version}")
    await session.flush()
    await log_audit(
        session,
        actor=actor,
        action_type=action_type,
        object_type="credential",
        object_id=str(new_row.id),
        summary=f"更新模型通道 {channel.public_name} 的上游凭据（v{version}，仅回显末四位）",
        after={"version": version, "secret_last4": new_row.secret_last4},
        ip=ip,
    )
    _ = sa_update
    return {"version": version, "secret_last4": new_row.secret_last4, "status": "active"}


@router.post("/channels/{channel_id}/credentials/rotate")
async def credentials_rotate(channel_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(Channel, channel_id)
    if row is None:
        raise NotFound("模型通道不存在")
    body = await _payload(request)
    secret = str(body.get("secret") or "").strip()
    if len(secret) < 8:
        raise InvalidRequest("新 Key 至少 8 位")
    data = await _upsert_credential(session, row, secret, _actor(request), _ip(request), "credential.rotate")
    await session.commit()
    return data


# ---------------------------------------------------------------- 价目
@router.get("/prices/versions")
async def price_versions(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    rows = (await session.execute(select(PriceVersion).order_by(PriceVersion.version_no.desc()))).scalars().all()
    items = []
    for row in rows:
        price_items = (await session.execute(select(PriceItem).where(PriceItem.version_id == row.id))).scalars().all()
        items.append(price_version_out(row, list(price_items)))
    return {"items": items}


@router.post("/prices/versions")
async def price_create(request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    body = await _payload(request)
    items = body.get("items") or []
    if not items:
        raise InvalidRequest("至少提供一条单价")
    max_no = (await session.execute(select(func.coalesce(func.max(PriceVersion.version_no), 0)))).scalar_one()
    effective = body.get("effective_from")
    row = PriceVersion(
        version_no=int(max_no) + 1,
        status="draft",
        currency=body.get("currency") or "CNY",
        effective_from=datetime.fromisoformat(effective).date() if effective else now().date(),
        remark=body.get("remark"),
    )
    session.add(row)
    await session.flush()
    for item in items:
        session.add(
            PriceItem(
                version_id=row.id,
                model=str(item["model"]),
                input_per_1m=Decimal(str(item.get("input_per_1m") or 0)),
                output_per_1m=Decimal(str(item.get("output_per_1m") or 0)),
                cache_per_1m=Decimal(str(item.get("cache_per_1m") or 0)),
            )
        )
    await session.flush()
    await log_audit(
        session,
        actor=_actor(request),
        action_type="price.publish",
        object_type="price_version",
        object_id=str(row.id),
        summary=f"新建价目版本 v{row.version_no}（未发布）",
        after={"version_no": row.version_no, "items": len(items)},
        ip=_ip(request),
    )
    await session.commit()
    price_items = (await session.execute(select(PriceItem).where(PriceItem.version_id == row.id))).scalars().all()
    return price_version_out(row, list(price_items))


@router.post("/prices/versions/{version_id}/publish")
async def price_publish(version_id: str, request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    row = await session.get(PriceVersion, version_id)
    if row is None:
        raise NotFound("价目版本不存在")
    if row.status == "active":
        raise InvalidRequest("该版本已生效")
    current = (
        await session.execute(select(PriceVersion).where(PriceVersion.status == "active"))
    ).scalars().all()
    for item in current:
        item.status = "archived"
    row.status = "active"
    row.published_by = _actor(request)
    row.published_at = now()
    await session.flush()
    from gov.governance.pricing import book

    book.invalidate()
    await log_audit(
        session,
        actor=_actor(request),
        action_type="price.publish",
        object_type="price_version",
        object_id=str(row.id),
        summary=f"发布价目版本 v{row.version_no}（新调用按新价计费，历史明细不变）",
        after={"version_no": row.version_no},
        ip=_ip(request),
    )
    await session.commit()
    price_items = (await session.execute(select(PriceItem).where(PriceItem.version_id == row.id))).scalars().all()
    return price_version_out(row, list(price_items))


@router.get("/prices/items")
async def price_items(version_id: str | None = None, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    if version_id:
        version = await session.get(PriceVersion, version_id)
    else:
        version = (
            await session.execute(select(PriceVersion).where(PriceVersion.status == "active").order_by(PriceVersion.version_no.desc()).limit(1))
        ).scalar_one_or_none()
    if version is None:
        return {"version": None, "items": []}
    rows = (await session.execute(select(PriceItem).where(PriceItem.version_id == version.id))).scalars().all()
    return {"version": price_version_out(version), "items": price_version_out(version, list(rows))["items"]}


# ---------------------------------------------------------------- 系统与通知
@router.get("/settings")
async def settings_get(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    from gov.common import config_store
    from gov.common.config import get_runtime_config, get_settings

    data = await config_store.load_all(session)
    runtime = get_runtime_config()
    settings = get_settings()
    return {
        "groups": data,
        "readonly_env": {
            "retention_calls_days": runtime.retention_calls_days,
            "retention_events_days": runtime.retention_events_days,
            "retention_audit_days": runtime.retention_audit_days,
            "dlp_timeout_ms": runtime.dlp_timeout_ms,
            "dlp_regex_timeout_ms": runtime.dlp_regex_timeout_ms,
            "console_port": settings.console_port,
            "gateway_port": settings.gateway_port,
            "timezone": settings.timezone,
            "env_label": settings.env_label,
            "gateway_base_url": settings.gateway_base_url,
        },
    }


@router.put("/settings")
async def settings_put(request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    from gov.common import config_store

    body = await _payload(request)
    values = body.get("values") or {}
    if not isinstance(values, dict) or not values:
        raise InvalidRequest("没有需要保存的配置")
    changes = await config_store.save_values(session, values, _actor(request))
    if changes:
        await log_audit(
            session,
            actor=_actor(request),
            action_type="settings.save",
            object_type="config",
            object_id="",
            summary=f"保存系统配置 {len(changes)} 项",
            before={item["key"]: item["before"] for item in changes},
            after={item["key"]: item["after"] for item in changes},
            ip=_ip(request),
        )
    await session.commit()
    return {"changed": changes}


@router.get("/system/selfcheck/last")
async def selfcheck_last(session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    checks: list[dict[str, Any]] = []
    try:
        version = (await session.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
        checks.append({"group": "数据库", "item": "迁移版本", "result": "PASS", "detail": str(version)})
    except Exception as exc:  # noqa: BLE001
        checks.append({"group": "数据库", "item": "迁移版本", "result": "FAIL", "detail": str(exc)})
    table_count = (await session.execute(text("SELECT count(*) FROM pg_tables WHERE schemaname='public'"))).scalar_one()
    checks.append({"group": "数据库", "item": "表数量", "result": "PASS" if table_count >= 29 else "WARN", "detail": f"{table_count} 张表"})
    from gov.common.cache import ping as redis_ping

    checks.append({"group": "缓存", "item": "Redis", "result": "PASS" if await redis_ping() else "FAIL", "detail": "PING"})
    ok = await litellm.health()
    checks.append({"group": "LiteLLM", "item": "健康检查", "result": "PASS" if ok else "WARN", "detail": "可达" if ok else "不可达（mock 模式下为通过）"})
    active_rule = (
        await session.execute(select(RuleVersion).where(RuleVersion.status == "active").limit(1))
    ).scalar_one_or_none()
    checks.append({"group": "规则", "item": "生效版本", "result": "PASS", "detail": f"v{active_rule.version_no}" if active_rule else "尚未启用（草稿态）"})
    price_row = (
        await session.execute(select(PriceVersion).where(PriceVersion.status == "active").limit(1))
    ).scalar_one_or_none()
    checks.append(
        {"group": "价目", "item": "生效版本", "result": "PASS" if price_row else "FAIL", "detail": f"v{price_row.version_no} {price_row.currency}" if price_row else "缺少生效价目"}
    )
    from gov.common.config import get_settings

    checks.append(
        {
            "group": "安全",
            "item": "初始口令已修改",
            "result": "PASS" if not admin.must_change_password else "WARN",
            "detail": "已修改" if not admin.must_change_password else "仍为初始口令，请尽快修改",
        }
    )
    checks.append({"group": "环境", "item": "调用入口", "result": "PASS", "detail": get_settings().gateway_base_url})
    summary = "FAIL" if any(item["result"] == "FAIL" for item in checks) else ("WARN" if any(item["result"] == "WARN" for item in checks) else "PASS")
    return {"ran_at": iso(now()), "summary": summary, "checks": checks}


# ---------------------------------------------------------------- 导出
@router.get("/exports/{resource}.csv")
async def export_csv(resource: str, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    from gov.common.config import get_settings

    prefix = get_settings().env_label
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    if resource == "events":
        header = ["event_no", "ts", "source", "action", "severity", "status", "subject_type", "subject_label", "rule_code", "scenario_code", "request_id", "session_id"]
        writer.writerow(header)
        rows = (await session.execute(select(Event).order_by(Event.ts.desc()).limit(5000))).scalars().all()
        for row in rows:
            writer.writerow([csv_safe(value) for value in [row.event_no, iso(row.ts), row.source, row.action, row.severity, row.status, row.subject_type, row.subject_label, row.rule_code, row.scenario_code, row.request_id, row.session_id]])
    elif resource == "calls":
        # 字段、单位与精度对齐调用明细页/详情（H-2 / DEF-005）：成本 4 位小数，状态用中文标签
        status_cn = {
            "ok": "正常",
            "model_not_allowed": "模型越权/停用",
            "blocklisted": "黑名单",
            "session_banned": "会话封禁",
            "dlp_blocked": "内容阻断",
            "behavior_blocked": "行为阻断",
            "quota_key": "私钥额度",
            "quota_dept": "部门额度",
            "rate_limited": "限流",
            "upstream_error": "上游异常",
            "invalid_key": "私钥无效",
            "internal_error": "内部异常",
            "timeout": "超时",
        }
        writer.writerow(
            [
                "请求 ID",
                "时间",
                "人员",
                "部门",
                "私钥",
                "模型",
                "上游模型",
                "输入 token",
                "输出 token",
                "缓存 token",
                "总 token",
                "用量是否估算",
                "成本（CNY）",
                "价目版本",
                "状态",
                "HTTP 状态",
                "DLP 结果",
                "命中规则",
                "事件编号",
                "会话 ID",
                "耗时（ms）",
                "上游耗时（ms）",
                "重试次数",
                "是否流式",
            ]
        )
        rows = (
            await session.execute(
                select(Call, Member.name, Department.name, Event.event_no)
                .outerjoin(Member, Member.id == Call.member_id)
                .outerjoin(Department, Department.id == Call.dept_id)
                .outerjoin(Event, Event.id == Call.event_id)
                .order_by(Call.ts.desc())
                .limit(5000)
            )
        ).all()
        for row, member_name, dept_name, event_no in rows:
            action = row.dlp_action or "pass"
            if action == "skipped":
                dlp_text = "skipped"
            elif row.dlp_direction == "out":
                dlp_text = f"in=pass;out={action}"
            else:
                dlp_text = f"in={action};out={'skipped_stream' if row.stream else 'pass'}"
            writer.writerow(
                [
                    csv_safe(value)
                    for value in [
                        row.request_id,
                        iso(row.ts),
                        member_name or "",
                        dept_name or "",
                        row.key_alias or "",
                        row.model or "",
                        row.upstream_model or "",
                        row.prompt_tokens,
                        row.completion_tokens,
                        row.cached_tokens,
                        row.total_tokens,
                        "是" if row.estimated else "否",
                        f"{float(row.cost):.4f}",
                        row.price_version_no,
                        status_cn.get(row.status, row.status),
                        row.http_status,
                        dlp_text,
                        ",".join(row.dlp_rules or []),
                        event_no or "",
                        row.session_id or "",
                        row.latency_ms,
                        row.upstream_latency_ms,
                        row.retries,
                        "是" if row.stream else "否",
                    ]
                ]
            )
    elif resource == "audit-logs":
        writer.writerow(["id", "ts", "actor", "action_type", "object_type", "object_id", "summary", "result"])
        from gov.models import AuditLog

        rows = (await session.execute(select(AuditLog).order_by(AuditLog.ts.desc()).limit(5000))).scalars().all()
        for row in rows:
            writer.writerow([csv_safe(value) for value in [row.id, iso(row.ts), row.actor, row.action_type, row.object_type, row.object_id, row.summary, row.result]])
    elif resource == "lists":
        writer.writerow(["entry_no", "side", "object_type", "object_value", "reason", "source", "expires_at", "status", "created_at"])
        rows = (await session.execute(select(ListEntry).order_by(ListEntry.created_at.desc()).limit(5000))).scalars().all()
        for row in rows:
            writer.writerow([csv_safe(value) for value in [row.entry_no, row.side, row.object_type, row.object_value, row.reason, row.source, iso(row.expires_at), row.status, iso(row.created_at)]])
    else:
        raise NotFound("不支持的导出资源")
    filename = f"{prefix}-{resource}-{now():%Y%m%d%H%M}.csv"
    return Response(
        content=buffer.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------- 维护
@router.post("/system/config/apply-from-file")
async def apply_from_file(request: Request, session: AsyncSession = Depends(get_session), admin=Depends(admin_auth.current_admin)):
    """应急通道：把 config.yaml 的值写回 DB（写审计）。"""
    from gov.common import config_store
    from gov.common.config import get_runtime_config

    runtime = get_runtime_config()
    updates = {key: runtime.get(dotted, None) for key, dotted in config_store.FILE_MAP.items()}
    updates = {key: value for key, value in updates.items() if value is not None}
    changes = await config_store.save_values(session, updates, _actor(request))
    await log_audit(
        session,
        actor=_actor(request),
        action_type="config.file_apply",
        object_type="config",
        object_id="",
        summary=f"从 config.yaml 应用配置 {len(changes)} 项",
        after={item["key"]: item["after"] for item in changes},
        ip=_ip(request),
    )
    await session.commit()
    return {"changed": changes}
