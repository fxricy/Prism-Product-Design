"""规则集服务：导入解析 → 草稿 → 启用/回滚/放弃 → 单条启停 → 试跑（M2 / 架构第 8 章）。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gov.admin.audit import log_audit
from gov.admin.serializers import rule_out, rule_version_out
from gov.common.cache import get_redis
from gov.common.errors import DuplicateImport, InvalidRequest, NotFound
from gov.common.period import now
from gov.dlp.compiler import compile_ruleset
from gov.dlp.mask import build_snippet
from gov.dlp.parser import file_sha256, parse_rules
from gov.models import ApiKey, Rule, RuleSet, RuleVersion, Wordlist


async def _ensure_set(session: AsyncSession) -> RuleSet:
    row = (await session.execute(select(RuleSet).order_by(RuleSet.created_at))).scalars().first()
    if row is None:
        row = RuleSet(name="默认规则集", description="由管理员 Markdown 文件导入", status="active")
        session.add(row)
        await session.flush()
    return row


async def _active_version(session: AsyncSession) -> RuleVersion | None:
    return (
        await session.execute(
            select(RuleVersion).where(RuleVersion.status == "active").order_by(RuleVersion.activated_at.desc()).limit(1)
        )
    ).scalar_one_or_none()


async def import_rules(
    session: AsyncSession,
    *,
    raw_md: str,
    filename: str | None,
    mode: str,
    force: bool,
    actor: str,
    ip: str | None,
) -> dict[str, Any]:
    if mode not in ("overwrite", "append"):
        raise InvalidRequest("导入模式只能是 overwrite 或 append")
    digest = file_sha256(raw_md)
    if not force:
        exists = (
            await session.execute(select(RuleVersion).where(RuleVersion.file_sha256 == digest))
        ).scalars().first()
        if exists is not None:
            raise DuplicateImport("相同文件已导入过，如需重导请勾选强制导入")
    words = {row.code for row in (await session.execute(select(Wordlist))).scalars().all()}
    outcome = parse_rules(raw_md, words)
    if outcome.pass_count == 0:
        raise InvalidRequest("全部规则解析失败，未生成新版本", details=outcome.failures[:10])

    rule_set = await _ensure_set(session)
    max_no = (
        await session.execute(select(func.coalesce(func.max(RuleVersion.version_no), 0)).where(RuleVersion.rule_set_id == rule_set.id))
    ).scalar_one()
    active = await _active_version(session)
    version = RuleVersion(
        rule_set_id=rule_set.id,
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
        previous_version_id=active.id if active else None,
    )
    session.add(version)
    await session.flush()

    existing_items: list[dict[str, Any]] = []
    added, changed, removed = 0, 0, 0
    if mode == "append" and active is not None:
        old_rules = (
            await session.execute(select(Rule).where(Rule.rule_version_id == active.id))
        ).scalars().all()
        new_codes = {item.code for item in outcome.rules}
        for old in old_rules:
            if old.code in new_codes:
                continue
            session.add(
                Rule(
                    rule_version_id=version.id,
                    code=old.code,
                    name=old.name,
                    category=old.category,
                    direction=old.direction,
                    action=old.action,
                    severity=old.severity,
                    match_type=old.match_type,
                    pattern=old.pattern,
                    wordlist_code=old.wordlist_code,
                    enabled=old.enabled,
                    description=old.description,
                    raw_snippet=old.raw_snippet,
                    line_no=old.line_no,
                )
            )
            existing_items.append(
                {
                    "code": old.code,
                    "name": old.name,
                    "action": old.action,
                    "severity": old.severity,
                    "direction": old.direction,
                    "match_type": old.match_type,
                    "pattern": old.pattern,
                    "wordlist_code": old.wordlist_code,
                    "enabled": old.enabled,
                }
            )

    for item in outcome.rules:
        session.add(
            Rule(
                rule_version_id=version.id,
                code=item.code,
                name=item.name,
                category=item.category,
                direction=item.direction,
                action=item.action,
                severity=item.severity,
                match_type=item.match_type,
                pattern=item.pattern,
                wordlist_code=item.wordlist_code,
                enabled=True,
                description=item.description,
                raw_snippet=item.raw_snippet,
                line_no=item.line_no,
            )
        )
        previous = next((row for row in existing_items if row["code"] == item.code), None)
        if previous is None:
            added += 1
        elif previous.get("pattern") != item.pattern or previous.get("action") != item.action:
            changed += 1

    if mode == "overwrite" and active is not None:
        old_rules = (await session.execute(select(Rule).where(Rule.rule_version_id == active.id))).scalars().all()
        new_codes = {item.code for item in outcome.rules}
        removed = len([row for row in old_rules if row.code not in new_codes])
        changed = len([row for row in old_rules if row.code in new_codes]) - added if old_rules else 0
        changed = max(0, changed)

    await session.flush()
    compiled = compile_ruleset(
        [
            {
                "code": item.code,
                "name": item.name,
                "action": item.action,
                "severity": item.severity,
                "direction": item.direction,
                "match_type": item.match_type,
                "pattern": item.pattern,
                "wordlist_code": item.wordlist_code,
                "enabled": True,
            }
            for item in outcome.rules
        ],
        {row.code: list(row.words or []) for row in (await session.execute(select(Wordlist))).scalars().all()},
        version_no=version.version_no,
    )
    version.version_hash = compiled.version_hash
    affected = (
        await session.execute(select(func.count()).select_from(ApiKey).where(ApiKey.status == "active"))
    ).scalar_one()
    await session.flush()
    await log_audit(
        session,
        actor=actor,
        action_type="rules.import",
        object_type="rule_version",
        object_id=str(version.id),
        summary=f"导入规则文件 {version.source_filename}，生成草稿 v{version.version_no}（通过 {outcome.pass_count} / 失败 {outcome.fail_count}）",
        after={"version_no": version.version_no, "pass": outcome.pass_count, "fail": outcome.fail_count},
        ip=ip,
    )
    data = rule_version_out(version)
    data.update(
        {
            "diff": {"added": added, "changed": changed, "removed": removed},
            "affected_keys": int(affected),
            "failures": outcome.failures,
            "ignored_fields": outcome.ignored_fields,
            "warnings": compiled.warnings,
            "mode": mode,
        }
    )
    return data


async def activate_version(session: AsyncSession, version_id: str, actor: str, ip: str | None, *, reason: str = "启用草稿") -> dict[str, Any]:
    version = await session.get(RuleVersion, version_id)
    if version is None:
        raise NotFound("规则版本不存在")
    if version.status == "active":
        raise InvalidRequest("该版本已生效")
    current = await _active_version(session)
    if current is not None and current.id != version.id:
        current.status = "archived"
    version.status = "active"
    version.activated_by = actor
    version.activated_at = now()
    version.previous_version_id = current.id if current else None
    await session.flush()
    rule_count = (
        await session.execute(select(func.count()).select_from(Rule).where(Rule.rule_version_id == version.id))
    ).scalar_one()
    await log_audit(
        session,
        actor=actor,
        action_type="rules.activate" if reason == "启用草稿" else "rules.rollback",
        object_type="rule_version",
        object_id=str(version.id),
        summary=f"{reason}规则版本 v{version.version_no}（{rule_count} 条规则）",
        after={"version_no": version.version_no, "status": "active"},
        ip=ip,
    )
    try:
        redis = await get_redis()
        await redis.publish("gov:rules:reload", str(version.version_hash))
        await redis.set(f"rules:active:{version.version_hash}", str(version.id), ex=86400)
    except Exception:  # noqa: BLE001 - pub/sub 失败由网关轮询兜底
        pass
    return rule_version_out(version)


async def abandon_version(session: AsyncSession, version_id: str, actor: str, ip: str | None) -> dict[str, Any]:
    version = await session.get(RuleVersion, version_id)
    if version is None:
        raise NotFound("规则版本不存在")
    if version.status != "draft":
        raise InvalidRequest("只有草稿版本可以放弃")
    version.status = "archived"
    await session.flush()
    await log_audit(
        session,
        actor=actor,
        action_type="rules.abandon",
        object_type="rule_version",
        object_id=str(version.id),
        summary=f"放弃规则草稿 v{version.version_no}",
        ip=ip,
    )
    return rule_version_out(version)


async def toggle_rule(session: AsyncSession, rule_id: str, enabled: bool, actor: str, ip: str | None) -> dict[str, Any]:
    rule = await session.get(Rule, rule_id)
    if rule is None:
        raise NotFound("规则不存在")
    before = rule.enabled
    rule.enabled = enabled
    await session.flush()
    await log_audit(
        session,
        actor=actor,
        action_type="rules.toggle",
        object_type="rule",
        object_id=str(rule.id),
        summary=f"{'启用' if enabled else '停用'}规则 {rule.code} {rule.name}",
        before={"enabled": before},
        after={"enabled": enabled},
        ip=ip,
    )
    try:
        redis = await get_redis()
        await redis.publish("gov:rules:reload", "toggle")
    except Exception:  # noqa: BLE001
        pass
    return rule_out(rule)


async def test_run(session: AsyncSession, text: str, direction: str = "in") -> dict[str, Any]:
    """规则试跑：不产生真实调用与事件（M2-6）。"""
    active = await _active_version(session)
    if active is None:
        return {"matched": [], "action": "pass", "snippet": None, "version_no": None, "note": "当前没有生效规则版本"}
    rows = (await session.execute(select(Rule).where(Rule.rule_version_id == active.id))).scalars().all()
    words = {row.code: list(row.words or []) for row in (await session.execute(select(Wordlist))).scalars().all()}
    compiled = compile_ruleset(
        [
            {
                "code": row.code,
                "name": row.name,
                "action": row.action,
                "severity": row.severity,
                "direction": row.direction,
                "match_type": row.match_type,
                "pattern": row.pattern,
                "wordlist_code": row.wordlist_code,
                "enabled": row.enabled,
            }
            for row in rows
        ],
        words,
        version_no=active.version_no,
    )
    matched: list[dict[str, Any]] = []
    action = "pass"
    snippet = None
    for rule in compiled.rules:
        if not rule.applies_to(direction):
            continue
        hit = None
        if rule.regex_obj is not None:
            found = rule.regex_obj.search(text)
            if found:
                hit = (found.start(), found.end(), found.group(0))
        elif rule.keyword_ac is not None or rule.wordlist_ac is not None:
            ac = rule.keyword_ac or rule.wordlist_ac
            hits = ac.iter_matches(text) if ac else []
            if hits:
                start, end, (_rid, word) = hits[0]
                hit = (start, end, word)
        if hit:
            matched.append({"code": rule.code, "name": rule.name, "action": rule.action, "severity": rule.severity, "hit": hit[2]})
            if snippet is None:
                snippet = build_snippet(text, hit[0], hit[1])
            if rule.action == "block":
                action = "block"
                break
            action = "alert"
    return {"matched": matched, "action": action, "snippet": snippet, "version_no": active.version_no}


async def rules_of_version(session: AsyncSession, version_id: str) -> list[dict[str, Any]]:
    rows = (
        await session.execute(select(Rule).where(Rule.rule_version_id == version_id).order_by(Rule.line_no))
    ).scalars().all()
    return [rule_out(row) for row in rows]


async def list_versions(session: AsyncSession) -> list[dict[str, Any]]:
    rows = (await session.execute(select(RuleVersion).order_by(RuleVersion.version_no.desc()))).scalars().all()
    return [rule_version_out(row) for row in rows]


async def resolve_version_id(session: AsyncSession, version_id: str | None) -> uuid.UUID | None:
    if version_id:
        return uuid.UUID(version_id)
    active = await _active_version(session)
    return active.id if active else None
