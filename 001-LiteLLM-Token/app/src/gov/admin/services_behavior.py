"""行为场景服务：导入（默认停用）→ 启用/停用 → 编辑（M3 / 架构 8.7）。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gov.admin.audit import log_audit
from gov.admin.serializers import behavior_version_out, scenario_out
from gov.common.errors import DuplicateImport, InvalidRequest, NotFound
from gov.common.period import now
from gov.dlp.parser import file_sha256, parse_behaviors
from gov.models import BehaviorScenario, BehaviorSet, BehaviorVersion, Department


async def _ensure_set(session: AsyncSession) -> BehaviorSet:
    row = (await session.execute(select(BehaviorSet).order_by(BehaviorSet.created_at))).scalars().first()
    if row is None:
        row = BehaviorSet(name="默认行为集", description="由管理员 Markdown 文件导入", status="active")
        session.add(row)
        await session.flush()
    return row


async def active_version(session: AsyncSession) -> BehaviorVersion | None:
    return (
        await session.execute(
            select(BehaviorVersion).where(BehaviorVersion.status == "active").order_by(BehaviorVersion.activated_at.desc()).limit(1)
        )
    ).scalar_one_or_none()


async def import_behaviors(
    session: AsyncSession,
    *,
    raw_md: str,
    filename: str | None,
    force: bool,
    actor: str,
    ip: str | None,
) -> dict[str, Any]:
    digest = file_sha256(raw_md)
    if not force:
        exists = (
            await session.execute(select(BehaviorVersion).where(BehaviorVersion.file_sha256 == digest))
        ).scalars().first()
        if exists is not None:
            raise DuplicateImport("相同行为规则文件已导入过，如需重导请勾选强制导入")
    dept_codes = {row.code for row in (await session.execute(select(Department))).scalars().all()}
    outcome = parse_behaviors(raw_md, dept_codes)
    if outcome.pass_count == 0:
        raise InvalidRequest("全部行为场景解析失败，未生成新版本", details=outcome.failures[:10])

    behavior_set = await _ensure_set(session)
    max_no = (
        await session.execute(
            select(func.coalesce(func.max(BehaviorVersion.version_no), 0)).where(BehaviorVersion.behavior_set_id == behavior_set.id)
        )
    ).scalar_one()
    version = BehaviorVersion(
        behavior_set_id=behavior_set.id,
        version_no=int(max_no) + 1,
        status="draft",
        source_filename=filename or "pasted.md",
        file_sha256=digest,
        raw_md=raw_md,
        parse_report=outcome.report(),
        pass_count=outcome.pass_count,
        fail_count=outcome.fail_count,
        created_by=actor,
        created_at=now(),
    )
    session.add(version)
    await session.flush()
    dept_map = {row.code: str(row.id) for row in (await session.execute(select(Department))).scalars().all()}
    for item in outcome.scenarios:
        session.add(
            BehaviorScenario(
                behavior_version_id=version.id,
                code=item.code,
                name=item.name,
                dimension=item.dimension,
                scope_type=item.scope_type,
                scope_dept_ids=[dept_map[code] for code in item.scope_dept_codes if code in dept_map],
                metric=item.metric,
                threshold=Decimal(str(item.threshold)),
                unit=item.unit,
                window=item.window,
                consecutive=item.consecutive,
                action=item.action,
                severity=item.severity,
                ban_minutes=item.ban_minutes,
                enabled=False,
                priority=100,
                description=item.description,
                baseline_days=7,
                raw_snippet=item.raw_snippet,
                line_no=item.line_no,
            )
        )
    await session.flush()
    await log_audit(
        session,
        actor=actor,
        action_type="behaviors.import",
        object_type="behavior_version",
        object_id=str(version.id),
        summary=f"导入行为规则 {version.source_filename}，生成 v{version.version_no}（通过 {outcome.pass_count} / 失败 {outcome.fail_count}，默认停用）",
        after={"version_no": version.version_no, "pass": outcome.pass_count, "fail": outcome.fail_count},
        ip=ip,
    )
    data = behavior_version_out(version)
    data.update({"failures": outcome.failures, "ignored_fields": outcome.ignored_fields})
    return data


async def activate_version(session: AsyncSession, version_id: str, actor: str, ip: str | None) -> dict[str, Any]:
    version = await session.get(BehaviorVersion, version_id)
    if version is None:
        raise NotFound("行为版本不存在")
    current = await active_version(session)
    if current is not None and current.id != version.id:
        current.status = "archived"
    version.status = "active"
    version.activated_at = now()
    await session.flush()
    await log_audit(
        session,
        actor=actor,
        action_type="behaviors.import",
        object_type="behavior_version",
        object_id=str(version.id),
        summary=f"启用行为规则版本 v{version.version_no}",
        ip=ip,
    )
    return behavior_version_out(version)


async def toggle_scenario(session: AsyncSession, scenario_id: str, enabled: bool | None, actor: str, ip: str | None) -> dict[str, Any]:
    row = await session.get(BehaviorScenario, scenario_id)
    if row is None:
        raise NotFound("行为场景不存在")
    before = row.enabled
    row.enabled = (not before) if enabled is None else bool(enabled)
    await session.flush()
    await log_audit(
        session,
        actor=actor,
        action_type="behaviors.toggle",
        object_type="behavior_scenario",
        object_id=str(row.id),
        summary=f"{'启用' if row.enabled else '停用'}行为场景 {row.code} {row.name}",
        before={"enabled": before},
        after={"enabled": row.enabled},
        ip=ip,
    )
    return scenario_out(row)


async def upsert_scenario(session: AsyncSession, payload: dict[str, Any], actor: str, ip: str | None, scenario_id: str | None = None) -> dict[str, Any]:
    version = await active_version(session)
    if version is None:
        raise InvalidRequest("请先导入并启用一个行为规则版本")
    if scenario_id:
        row = await session.get(BehaviorScenario, scenario_id)
        if row is None:
            raise NotFound("行为场景不存在")
        before = scenario_out(row)
    else:
        row = None
        before = None
    dimension = payload.get("dimension") or "key"
    metric = payload.get("metric") or "request_count"
    threshold = payload.get("threshold")
    if threshold is None or float(threshold) <= 0:
        raise InvalidRequest("阈值必须大于 0")
    if metric in ("failure_rate", "off_hours_ratio") and float(threshold) > 100:
        raise InvalidRequest("百分比指标阈值不得超过 100")
    window = payload.get("window") or "10m"
    consecutive = int(payload.get("consecutive") or 1)
    if not 1 <= consecutive <= 5:
        raise InvalidRequest("连续窗口数需在 1~5 之间")
    action = payload.get("action") or "alert"
    ban_minutes = payload.get("ban_minutes")
    if action != "block":
        ban_minutes = None
    if row is None:
        code = payload.get("code") or f"B-{len(await _scenarios(session, version.id)) + 1:03d}"
        row = BehaviorScenario(
            behavior_version_id=version.id,
            code=code,
            name=payload.get("name") or code,
            dimension=dimension,
            scope_type=payload.get("scope_type") or "all",
            scope_dept_ids=list(payload.get("scope_dept_ids") or []),
            metric=metric,
            threshold=Decimal(str(threshold)),
            unit=payload.get("unit") or "count",
            window=window,
            consecutive=consecutive,
            action=action,
            severity=payload.get("severity") or "medium",
            ban_minutes=ban_minutes,
            enabled=bool(payload.get("enabled", False)),
            priority=int(payload.get("priority") or 100),
            description=payload.get("description"),
            baseline_days=int(payload.get("baseline_days") or 7),
            raw_snippet="",
            line_no=0,
        )
        session.add(row)
    else:
        row.name = payload.get("name") or row.name
        row.dimension = dimension
        row.metric = metric
        row.threshold = Decimal(str(threshold))
        row.window = window
        row.consecutive = consecutive
        row.action = action
        row.severity = payload.get("severity") or row.severity
        row.ban_minutes = ban_minutes
        row.scope_type = payload.get("scope_type") or row.scope_type
        row.scope_dept_ids = list(payload.get("scope_dept_ids") or row.scope_dept_ids or [])
        row.description = payload.get("description", row.description)
        row.priority = int(payload.get("priority") or row.priority)
        row.baseline_days = int(payload.get("baseline_days") or row.baseline_days)
    await session.flush()
    await log_audit(
        session,
        actor=actor,
        action_type="behaviors.update",
        object_type="behavior_scenario",
        object_id=str(row.id),
        summary=f"{'新建' if before is None else '编辑'}行为场景 {row.code} {row.name}",
        before=before,
        after=scenario_out(row),
        ip=ip,
    )
    return scenario_out(row)


async def _scenarios(session: AsyncSession, version_id) -> list[BehaviorScenario]:
    return (
        await session.execute(
            select(BehaviorScenario).where(BehaviorScenario.behavior_version_id == version_id).order_by(BehaviorScenario.code)
        )
    ).scalars().all()


async def list_scenarios(session: AsyncSession, include_archived: bool = False) -> list[dict[str, Any]]:
    version = await active_version(session)
    if version is None:
        return []
    rows = await _scenarios(session, version.id)
    return [scenario_out(row) for row in rows]


async def preview_threshold(session: AsyncSession, payload: dict[str, Any]) -> dict[str, Any]:
    """阈值试算（P2 记录项）：用近 7 日明细回放，返回会触发的请求数。"""
    from sqlalchemy import text as sql_text

    metric = payload.get("metric") or "request_count"
    threshold = float(payload.get("threshold") or 0)
    window = payload.get("window") or "10m"
    minutes = {"10m": 10, "15m": 15, "30m": 30, "60m": 60, "day": 1440}.get(window, 10)
    row = (
        await session.execute(
            sql_text(
                """
                SELECT count(*) FROM (
                  SELECT date_bin(:bucket, ts, timestamptz '2000-01-01') AS bucket, count(*) AS c
                  FROM calls WHERE ts > now() - interval '7 day'
                  GROUP BY 1
                ) t WHERE t.c >= :threshold
                """
            ).bindparams(bucket=f"{minutes} minutes", threshold=threshold)
        )
    ).first()
    hits = int(row[0]) if row else 0
    return {
        "metric": metric,
        "threshold": threshold,
        "window": window,
        "would_trigger_windows": hits,
        "note": "基于近 7 日调用明细回放；仅作参考，不产生真实调用（记录项）",
    }
