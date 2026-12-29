"""自检：容器/数据库/缓存/规则/价目/账务/安全（架构 5.5），输出 JSON 与摘要。

用法：python -m gov.selfcheck [--json]
FAIL 退出码 2，WARN 退出码 0。
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from sqlalchemy import delete, select, text

from gov.common.cache import get_redis, ping as redis_ping
from gov.common.config import BASE_DIR, get_settings
from gov.common.db import dispose_engine, session_scope
from gov.common.period import iso, now
from gov.integrations.litellm_client import client as litellm
from gov.models import Call, Channel, Credential, PriceVersion, RuleVersion, Wordlist

CHECKS: list[dict[str, str]] = []


def add(group: str, item: str, result: str, detail: str = "") -> None:
    CHECKS.append({"group": group, "item": item, "result": result, "detail": detail})


async def run_checks() -> dict:
    settings = get_settings()
    add("基础", "时区", "PASS", settings.timezone)
    add("基础", "上游模式", "PASS", settings.upstream_mode)

    try:
        async with session_scope() as session:
            version = (await session.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
            tables = (await session.execute(text("SELECT count(*) FROM pg_tables WHERE schemaname='public'"))).scalar_one()
            add("数据库", "连接", "PASS", "SELECT 1 成功")
            add("数据库", "迁移版本", "PASS", str(version))
            add("数据库", "表数量", "PASS" if int(tables) >= 29 else "WARN", f"{tables} 张表")
            try:
                probe_id = f"SELFCHECK-{int(now().timestamp() * 1000)}"
                session.add(Call(request_id=probe_id, ts=now(), created_at=now()))
                await session.flush()
                await session.execute(delete(Call).where(Call.request_id == probe_id))
                await session.flush()
                add("数据库", "写测试", "PASS", "插入并删除探针行")
            except Exception as exc:  # noqa: BLE001
                add("数据库", "写测试", "FAIL", str(exc)[:120])
                await session.rollback()

            active_rule = (await session.execute(select(RuleVersion).where(RuleVersion.status == "active").limit(1))).scalar_one_or_none()
            draft_rule = (await session.execute(select(RuleVersion).where(RuleVersion.status == "draft").limit(1))).scalar_one_or_none()
            detail = f"v{active_rule.version_no}" if active_rule else "尚无生效版本"
            if draft_rule is not None:
                detail += f"，草稿 v{draft_rule.version_no}（未生效）"
            add("规则", "生效版本", "PASS", detail)
            words = (await session.execute(select(Wordlist))).scalars().all()
            add("规则", "词表", "PASS" if words else "WARN", f"{len(words)} 个词表")

            price = (await session.execute(select(PriceVersion).where(PriceVersion.status == "active").limit(1))).scalar_one_or_none()
            add("价目", "生效版本", "PASS" if price else "FAIL", f"v{price.version_no} {price.currency}" if price else "缺少生效价目")
            channels = (await session.execute(select(Channel))).scalars().all()
            creds = (await session.execute(select(Credential).where(Credential.status == "active"))).scalars().all()
            add("模型", "通道", "PASS" if channels else "WARN", f"{len(channels)} 个通道，{len(creds)} 个已配置凭据")
    except Exception as exc:  # noqa: BLE001
        add("数据库", "连接", "FAIL", str(exc)[:160])

    if await redis_ping():
        redis = await get_redis()
        await redis.set("selfcheck:probe", "1", ex=10)
        value = await redis.get("selfcheck:probe")
        ttl = await redis.ttl("selfcheck:probe")
        add("缓存", "读写与 TTL", "PASS" if value == "1" and ttl > 0 else "FAIL", f"ttl={ttl}s")
        heartbeat = await redis.get("worker:heartbeat")
        if settings.redis_mode == "memory":
            add("缓存", "worker 心跳", "PASS", "memory 模式不跨进程，跳过校验")
        else:
            add("缓存", "worker 心跳", "PASS" if heartbeat else "WARN", heartbeat or "尚未写入（worker 未启动？）")
    else:
        add("缓存", "连接", "FAIL", "Redis PING 失败")

    ok = await litellm.health()
    add("LiteLLM", "健康检查", "PASS" if ok else "WARN", "可达" if ok else "不可达（mock 模式视为通过）")

    canonical = BASE_DIR / "deploy" / "rules" / "default_rules.md"
    if canonical.exists():
        from gov.dlp.parser import parse_rules

        outcome = parse_rules(canonical.read_text(encoding="utf-8"))
        add("规则包", "默认规则解析", "PASS" if outcome.fail_count == 0 else "WARN", f"通过 {outcome.pass_count} / 失败 {outcome.fail_count}")
    else:
        add("规则包", "默认规则解析", "WARN", "未找到默认规则包")

    summary = "FAIL" if any(item["result"] == "FAIL" for item in CHECKS) else ("WARN" if any(item["result"] == "WARN" for item in CHECKS) else "PASS")
    report = {"ran_at": iso(now()), "summary": summary, "checks": CHECKS}
    out_dir = BASE_DIR / "reports"
    out_dir.mkdir(exist_ok=True)
    path = out_dir / f"selfcheck-{now():%Y%m%d%H%M%S}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["report_path"] = str(path)
    return report


async def main() -> None:
    report = await run_checks()
    await dispose_engine()
    if "--json" in sys.argv:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        width = max(len(item["item"]) for item in report["checks"])
        for item in report["checks"]:
            print(f'{item["result"]:5} {item["group"]:6} {item["item"]:<{width}}  {item["detail"]}')
        print(f'\n自检结论：{report["summary"]}  报告：{report["report_path"]}')
    sys.exit(2 if report["summary"] == "FAIL" else 0)


if __name__ == "__main__":
    asyncio.run(main())
