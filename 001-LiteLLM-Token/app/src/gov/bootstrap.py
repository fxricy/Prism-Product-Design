"""首启初始化与演示数据：迁移、管理员、价目 v1、默认规则（草稿）、通道骨架、系统设置。

用法：
  python -m gov.bootstrap migrate
  python -m gov.bootstrap init --non-interactive
  python -m gov.bootstrap seed-demo
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from gov.common.config import BASE_DIR, get_settings
from gov.common.db import session_scope
from gov.common.logging import setup_logging
from gov.common.period import now, period_of
from gov.common.security import hash_password, sha256_hex, secret_last4
from gov.models import (
    AdminUser,
    ApiKey,
    BehaviorScenario,
    BehaviorSet,
    BehaviorVersion,
    Channel,
    Department,
    Member,
    PriceItem,
    PriceVersion,
    Rule,
    RuleSet,
    RuleVersion,
    Wordlist,
)
from gov.common.ids import api_secret, key_alias
from gov.dlp.parser import file_sha256, parse_behaviors, parse_rules, parse_wordlists

DEPLOY_DIR = BASE_DIR / "deploy"


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "src/gov/migrations"))
    command.upgrade(cfg, "head")
    print("数据库迁移完成（head）")


async def init_admin() -> str | None:
    settings = get_settings()
    password = settings.admin_password or secrets.token_urlsafe(12)
    async with session_scope() as session:
        exists = (await session.execute(select(AdminUser).where(AdminUser.username == settings.admin_username))).scalars().first()
        if exists is not None:
            print(f"管理员 {settings.admin_username} 已存在，跳过")
            return None
        session.add(
            AdminUser(
                username=settings.admin_username,
                password_hash=hash_password(password),
                must_change_password=True,
                status="active",
            )
        )
        await session.commit()
    print(f"管理员已创建：{settings.admin_username} / {password}（首登需改密，密码仅打印一次）")
    return password


async def seed_config() -> None:
    from gov.common import config_store

    async with session_scope() as session:
        await config_store.ensure_seeded(session)
        await session.commit()


async def seed_prices() -> None:
    async with session_scope() as session:
        exists = (await session.execute(select(PriceVersion).where(PriceVersion.version_no == 1))).scalars().first()
        if exists is not None:
            print("价目 v1 已存在，跳过")
            return
        csv_path = DEPLOY_DIR / "prices" / "prices_v1.csv"
        rows: list[tuple[str, float, float, float]] = []
        if csv_path.exists():
            for line in csv_path.read_text(encoding="utf-8").splitlines()[1:]:
                if not line.strip():
                    continue
                model, inp, out, cache = [part.strip() for part in line.split(",")[:4]]
                rows.append((model, float(inp), float(out), float(cache)))
        if not rows:
            rows = [
                ("gpt-4o-mini", 1.1, 4.4, 0.55),
                ("deepseek-chat", 1.0, 2.0, 0.5),
                ("qwen-plus", 0.8, 2.0, 0.4),
            ]
        version = PriceVersion(version_no=1, status="active", currency="CNY", effective_from=now().date(), published_by="system", published_at=now(), remark="内置价目 v1")
        session.add(version)
        await session.flush()
        for model, inp, out, cache in rows:
            session.add(PriceItem(version_id=version.id, model=model, input_per_1m=Decimal(str(inp)), output_per_1m=Decimal(str(out)), cache_per_1m=Decimal(str(cache))))
        await session.commit()
    print(f"价目 v1 已导入（{len(rows)} 个模型，CNY）")


async def seed_wordlists() -> list[str]:
    path = DEPLOY_DIR / "rules" / "wordlists.md"
    if not path.exists():
        return []
    items = parse_wordlists(path.read_text(encoding="utf-8"))
    async with session_scope() as session:
        codes: list[str] = []
        for item in items:
            exists = (await session.execute(select(Wordlist).where(Wordlist.code == item["code"]))).scalars().first()
            if exists is not None:
                exists.words = item["words"]
                exists.raw_md = item["raw_md"]
            else:
                session.add(Wordlist(code=item["code"], name=item["name"], words=item["words"], raw_md=item["raw_md"], status="active"))
            codes.append(item["code"])
        await session.commit()
    print(f"词表已导入：{codes}")
    return codes


async def seed_rules_draft() -> None:
    path = DEPLOY_DIR / "rules" / "default_rules.md"
    if not path.exists():
        print("未找到默认规则包，跳过")
        return
    raw = path.read_text(encoding="utf-8")
    async with session_scope() as session:
        exists = (await session.execute(select(RuleVersion).where(RuleVersion.version_no == 1))).scalars().first()
        if exists is not None:
            print("规则版本 v1 已存在，跳过")
            return
        words = {row.code for row in (await session.execute(select(Wordlist))).scalars().all()}
        outcome = parse_rules(raw, words)
        rule_set = (await session.execute(select(RuleSet))).scalars().first()
        if rule_set is None:
            rule_set = RuleSet(name="默认规则集", description="首启导入的示例规则包（草稿态）", status="active")
            session.add(rule_set)
            await session.flush()
        version = RuleVersion(
            rule_set_id=rule_set.id,
            version_no=1,
            status="draft",
            source_filename="default_rules.md",
            file_sha256=file_sha256(raw),
            raw_md=raw,
            parse_report=outcome.report(),
            pass_count=outcome.pass_count,
            fail_count=outcome.fail_count,
            created_by="system",
            created_at=now(),
            version_hash=file_sha256(raw)[:32],
        )
        session.add(version)
        await session.flush()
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
        await session.commit()
    print(f"默认规则已导入为草稿 v1：通过 {outcome.pass_count} 条 / 失败 {outcome.fail_count} 条（未生效）")


async def seed_behavior_draft() -> None:
    path = DEPLOY_DIR / "rules" / "behavior_rules.md"
    if not path.exists():
        return
    raw = path.read_text(encoding="utf-8")
    async with session_scope() as session:
        exists = (await session.execute(select(BehaviorVersion).where(BehaviorVersion.version_no == 1))).scalars().first()
        if exists is not None:
            print("行为规则 v1 已存在，跳过")
            return
        dept_codes = {row.code for row in (await session.execute(select(Department))).scalars().all()}
        outcome = parse_behaviors(raw, dept_codes)
        behavior_set = (await session.execute(select(BehaviorSet))).scalars().first()
        if behavior_set is None:
            behavior_set = BehaviorSet(name="默认行为集", description="首启导入的示例行为规则（默认停用）", status="active")
            session.add(behavior_set)
            await session.flush()
        version = BehaviorVersion(
            behavior_set_id=behavior_set.id,
            version_no=1,
            status="draft",
            source_filename="behavior_rules.md",
            file_sha256=file_sha256(raw),
            raw_md=raw,
            parse_report=outcome.report(),
            pass_count=outcome.pass_count,
            fail_count=outcome.fail_count,
            created_by="system",
            created_at=now(),
        )
        session.add(version)
        await session.flush()
        for item in outcome.scenarios:
            session.add(
                BehaviorScenario(
                    behavior_version_id=version.id,
                    code=item.code,
                    name=item.name,
                    dimension=item.dimension,
                    scope_type=item.scope_type,
                    scope_dept_ids=[],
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
        await session.commit()
    print(f"示例行为规则已导入 v1：通过 {outcome.pass_count} 条（默认停用）")


async def seed_channels() -> None:
    async with session_scope() as session:
        exists = (await session.execute(select(Channel))).scalars().first()
        if exists is not None:
            print("模型通道已存在，跳过")
            return
        presets = [
            ("gpt-4o-mini", "openai", "openai/gpt-4o-mini", "standard"),
            ("deepseek-chat", "deepseek", "deepseek/deepseek-chat", "standard"),
            ("qwen-plus", "aliyun", "dashscope/qwen-plus", "high"),
        ]
        # mock 上游无需真实 Key，骨架直接置为启用以便内部演示；litellm 模式保持停用待填 Key
        mock_mode = get_settings().upstream_mode == "mock"
        for public_name, vendor, upstream, tier in presets:
            session.add(
                Channel(
                    public_name=public_name,
                    vendor=vendor,
                    upstream_model=upstream,
                    api_base=None,
                    timeout_s=60,
                    retries=1,
                    status="active" if mock_mode else "disabled",
                    model_tier=tier,
                    remark="mock 演示上游（无需真实 Key）" if mock_mode else "首启骨架，填入上游 Key 后启用",
                )
            )
        await session.commit()
    print("模型通道骨架已创建（mock 模式为启用，其余为停用待填 Key）" if mock_mode else "模型通道骨架已创建（停用状态，待填 Key）")


async def seed_demo_org() -> None:
    async with session_scope() as session:
        if (await session.execute(select(Department))).scalars().first() is not None:
            print("已存在部门数据，跳过演示组织")
            return
        dep = Department(code="D01", name="研发部", path="/D01/", status="active", budget_unit="token", monthly_budget=Decimal(50_000_000), budget_used=0, period=period_of())
        dep2 = Department(code="D02", name="市场部", path="/D02/", status="active", budget_unit="token", monthly_budget=Decimal(20_000_000), budget_used=0, period=period_of())
        session.add_all([dep, dep2])
        await session.flush()
        members = [
            Member(employee_no="E1008", name="陈晨", dept_id=dep.id, account_id="chenchen@corp", status="active", risk_flag=False),
            Member(employee_no="E1009", name="张伟", dept_id=dep.id, account_id="zhangwei@corp", status="active", risk_flag=False),
            Member(employee_no="E2001", name="李悦", dept_id=dep2.id, account_id="liyue@corp", status="active", risk_flag=False),
        ]
        session.add_all(members)
        await session.flush()
        for index, member in enumerate(members):
            secret = api_secret()
            session.add(
                ApiKey(
                    key_alias=key_alias(member.employee_no, 1),
                    key_hash=sha256_hex(secret),
                    secret_last4=secret_last4(secret),
                    litellm_key_id=f"demo-{member.employee_no}",
                    member_id=member.id,
                    dept_id=member.dept_id,
                    purpose="IDE 插件 · 日常问答" if index == 0 else "脚本批量调用",
                    allowed_models=["gpt-4o-mini", "deepseek-chat", "qwen-plus"],
                    quota_unit="token",
                    quota_limit=Decimal(10_000_000),
                    quota_used=0,
                    period=period_of(),
                    expires_at=now().replace(year=now().year + 1),
                    rpm=120,
                    tpm=200000,
                    max_concurrency=4,
                    status="active",
                    sync_state="synced",
                    created_by="system",
                )
            )
            print(f"演示私钥：{key_alias(member.employee_no, 1)} → {member.name} 明文 {secret}")
        await session.commit()
    print("演示组织与私钥已创建（明文仅此处打印，数据库只存 SHA-256）")


async def run(args: argparse.Namespace) -> None:
    import asyncio

    setup_logging("gov-bootstrap")
    if args.command == "migrate":
        await asyncio.to_thread(migrate)
        return
    if args.command == "init":
        await asyncio.to_thread(migrate)
        await init_admin()
        await seed_config()
        await seed_prices()
        await seed_wordlists()
        await seed_rules_draft()
        await seed_behavior_draft()
        await seed_channels()
        if args.with_demo_data or os.environ.get("GOV_SEED_DEMO", "0") == "1":
            await seed_demo_org()
        print("初始化完成。下一步：登录控制台启用规则草稿、配置上游 Key。")
        return
    if args.command == "seed-demo":
        await seed_demo_org()
        return
    if args.command == "seed-rules":
        await seed_wordlists()
        await seed_rules_draft()
        return
    print("未知命令", file=sys.stderr)
    sys.exit(2)


def main() -> None:
    parser = argparse.ArgumentParser(description="001-LiteLLM-Token 初始化工具")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="迁移 + 管理员 + 价目 + 默认规则草稿 + 通道骨架")
    init.add_argument("--non-interactive", action="store_true", help="不交互（部署脚本使用）")
    init.add_argument("--with-demo-data", action="store_true", help="额外写入演示部门/人员/私钥")
    sub.add_parser("migrate", help="仅执行数据库迁移")
    sub.add_parser("seed-demo", help="写入演示组织与私钥")
    sub.add_parser("seed-rules", help="重新导入默认规则与词表（草稿）")
    args = parser.parse_args()
    import asyncio

    asyncio.run(run(args))


if __name__ == "__main__":
    main()
