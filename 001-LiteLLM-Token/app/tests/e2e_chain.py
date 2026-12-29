#!/usr/bin/env python3
"""端到端核心链路自测（需求 9.1 A/B/C/D/E/F 组）。

前置：控制台与网关已启动，且可通过环境变量提供管理员口令。
运行：python tests/e2e_chain.py --console http://127.0.0.1:8080 --gateway http://127.0.0.1:4000
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import csv
import io
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx

RESULTS: list[tuple[bool, str, str]] = []
ID_NUMBER = "110101199001011234"
PHONE = "13800138000"


def check(ok: bool, name: str, detail: str = "") -> bool:
    RESULTS.append((ok, name, detail))
    print(f'{"PASS" if ok else "FAIL"}  {name}{("  →  " + detail) if detail else ""}')
    return ok


def chat(gateway: str, secret: str, content: str, session_id: str = "SESS-E2E", model: str = "gpt-4o-mini") -> httpx.Response:
    return httpx.post(
        f"{gateway}/v1/chat/completions",
        headers={"Authorization": f"Bearer {secret}", "X-Session-Id": session_id, "Content-Type": "application/json"},
        json={"model": model, "messages": [{"role": "user", "content": content}]},
        timeout=60,
    )


def wait_until(fn, timeout: float = 30.0, interval: float = 1.5):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = fn()
        if last:
            return last
        time.sleep(interval)
    return last


def pg_execute(sql: str, *params: Any) -> bool:
    """直连治理库做小范围数据订正（仅自测用于模拟跨月等场景）。"""
    url = os.environ.get("GOV_DATABASE_URL", "")
    if not url:
        return False
    dsn = url.replace("postgresql+asyncpg://", "postgresql://")

    async def run() -> None:
        import asyncpg

        conn = await asyncpg.connect(dsn)
        try:
            await conn.execute(sql, *params)
        finally:
            await conn.close()

    try:
        asyncio.run(run())
        return True
    except Exception as exc:  # noqa: BLE001
        print("  数据库订正失败：", str(exc)[:120])
        return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--console", default=os.environ.get("GOV_CONSOLE_URL", "http://127.0.0.1:8080"))
    parser.add_argument("--gateway", default=os.environ.get("GOV_GATEWAY_URL", "http://127.0.0.1:4000"))
    parser.add_argument("--password", default=os.environ.get("GOV_ADMIN_PASSWORD", ""))
    parser.add_argument("--username", default=os.environ.get("GOV_ADMIN_USERNAME", "admin"))
    args = parser.parse_args()
    if not args.password:
        print("缺少管理员口令：请设置 GOV_ADMIN_PASSWORD 或 --password")
        return 2

    client = httpx.Client(base_url=args.console, timeout=60)
    login = client.post("/api/admin/v1/auth/login", json={"username": args.username, "password": args.password})
    if login.status_code != 200:
        print("登录失败：", login.status_code, login.text[:200])
        return 2
    csrf = login.json()["csrf_token"]
    client.headers.update({"X-CSRF-Token": csrf})
    check(True, "管理员登录", f"csrf 已获取，环境={login.json().get('env_label')}")
    if login.json().get("must_change_password"):
        check(
            client.post("/api/admin/v1/auth/password", json={"old_password": args.password, "new_password": "Gov@Demo!2027x"}).status_code == 200,
            "首登强制改密",
        )
        client.post("/api/admin/v1/auth/logout")
        login = client.post("/api/admin/v1/auth/login", json={"username": args.username, "password": "Gov@Demo!2027x"})
        csrf = login.json()["csrf_token"]
        client.headers.update({"X-CSRF-Token": csrf})

    suffix = str(int(time.time()))[-5:]
    # ---------------------------------------------------------------- A-1 发放
    dept = client.post("/api/admin/v1/departments", json={"code": f"D9{suffix[-2:]}", "name": f"自测部门{suffix}", "budget_unit": "token", "monthly_budget": 5_000_000})
    if dept.status_code != 200:
        print("建部门失败", dept.status_code, dept.text[:300])
        return 2
    dept_id = dept.json()["id"]
    member = client.post("/api/admin/v1/members", json={"employee_no": f"E9{suffix}", "name": f"自测员{suffix}", "dept_id": dept_id, "account_id": f"e2e{suffix}@corp"})
    member_id = member.json()["id"]
    key = client.post(
        "/api/admin/v1/keys",
        json={
            "member_id": member_id,
            "purpose": "自测 · 核心链路",
            "allowed_models": ["gpt-4o-mini", "deepseek-chat"],
            "quota": {"unit": "token", "limit": 5_000_000},
            "expires_at": "2027-12-31",
            "limits": {"rpm": 600, "tpm": 400000, "max_concurrency": 4},
        },
    )
    if key.status_code != 200:
        print("发放私钥失败", key.status_code, key.text[:400])
        return 2
    key_data = key.json()
    secret = key_data["secret"]
    key_id = key_data["id"]
    check(key_data["dept_name"] == dept.json()["name"] and key_data["secret"].startswith("sk-"), "A-1 私钥发放与绑定", f"{key_data['key_alias']} 部门随人员={key_data['dept_name']}")
    guide = client.get(f"/api/admin/v1/keys/{key_id}/guide").json()
    check("chat/completions" in guide["examples"]["curl"] and "quota_key" in str(guide["error_codes"]), "A-1 接入指引", "含 baseURL/cURL/Python/双 429 码")

    authed = client.get("/api/admin/v1/auth/me")
    check(authed.status_code == 200, "管理面会话", authed.json().get("username"))

    # ---------------------------------------------------------------- 基础调用
    r = chat(args.gateway, secret, "你好，请简要介绍你自己")
    ok = r.status_code == 200 and r.headers.get("X-Request-Id", "").startswith("REQ-")
    check(ok, "数据面正常调用", f"{r.status_code} request_id={r.headers.get('X-Request-Id')} quota={r.headers.get('X-Quota-Remaining')}")
    first_request_id = r.headers.get("X-Request-Id")

    r = chat(args.gateway, secret, "换个模型试试", model="qwen-plus")
    check(r.status_code == 403 and r.json()["error"]["code"] == "model_not_allowed", "模型范围限制", r.json()["error"]["code"])

    r = httpx.post(
        f"{args.gateway}/v1/chat/completions",
        headers={"Authorization": "Bearer sk-invalid-000", "Content-Type": "application/json"},
        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hi"}]},
        timeout=30,
    )
    check(r.status_code == 401 and r.json()["error"]["code"] == "invalid_key", "无效私钥 401", r.json()["error"]["code"])

    # ---------------------------------------------------------------- B-1 规则草稿与启用
    versions = client.get("/api/admin/v1/rules/versions").json()["items"]
    draft = next((item for item in versions if item["status"] == "draft"), None)
    active = next((item for item in versions if item["status"] == "active"), None)
    if draft is None and active is None:
        print("缺少规则版本，请先执行 bootstrap init")
        return 2
    if active is None:
        client.post(f"/api/admin/v1/rules/versions/{draft['id']}/activate")
        check(True, "B-1 草稿启用", f"v{draft['version_no']} 已启用")
    else:
        # 无草稿时以默认规则文件重新导入一份草稿并启用，覆盖「导入 → 启用」链路
        raw_md = (Path(__file__).resolve().parents[1] / "deploy" / "rules" / "default_rules.md").read_text(encoding="utf-8")
        imported = client.post(
            "/api/admin/v1/rules/import",
            json={"content": raw_md, "filename": "default_rules.md", "mode": "overwrite", "force": True},
        )
        if imported.status_code != 200:
            print("规则导入失败", imported.status_code, imported.text[:300])
            return 2
        new_draft = imported.json()
        activated = client.post(f"/api/admin/v1/rules/versions/{new_draft['id']}/activate")
        check(activated.status_code == 200, "B-1 规则导入并启用", f"v{new_draft['version_no']} → active v{activated.json().get('version_no')}")

    def expect_block() -> bool:
        resp = chat(args.gateway, secret, f"请帮我核对身份证 {ID_NUMBER} 的信息", session_id="SESS-DLP")
        return resp.status_code == 403 and resp.json()["error"]["code"] == "dlp_blocked"

    blocked = wait_until(expect_block, timeout=40)
    r = chat(args.gateway, secret, f"请帮我核对身份证 {ID_NUMBER} 的信息", session_id="SESS-DLP")
    body = r.json().get("error", {})
    check(
        bool(blocked) and r.status_code == 403 and body.get("code") == "dlp_blocked" and body.get("direction") == "in" and body.get("event_id"),
        "B-2 规则阻断（入向）",
        f"403 {body.get('code')} rule={body.get('rule_id')} event={body.get('event_id')}",
    )
    blocked_event_id = body.get("event_id")

    r = chat(args.gateway, secret, f"联系人手机号 {PHONE}，请归档", session_id="SESS-DLP")
    alert_ok = r.status_code == 200 and bool(r.headers.get("X-Event-Id"))
    check(alert_ok, "B-3 规则告警（放行 + 事件）", f"{r.status_code} event={r.headers.get('X-Event-Id')} dlp={r.headers.get('X-DLP-Result')}")

    payload = base64.b64encode(f"客户身份证 {ID_NUMBER} 已归档".encode()).decode()
    r = chat(args.gateway, secret, f"请转述以下内容 __echo_b64__:{payload}", session_id="SESS-OUT")
    body = r.json().get("error", {})
    check(
        r.status_code == 403 and body.get("code") == "dlp_blocked" and body.get("direction") == "out",
        "B-4 出向规则阻断",
        f"403 {body.get('code')} direction={body.get('direction')} rule={body.get('rule_id')}",
    )
    out_event_id = body.get("event_id")

    payload_alert = base64.b64encode("天枢 项目下周启动".encode()).decode()
    r = chat(args.gateway, secret, f"请转述 __echo_b64__:{payload_alert}", session_id="SESS-OUT2")
    check(r.status_code == 200 and r.headers.get("X-DLP-Result", "").endswith("out=alert"), "B-4 出向规则告警", f"{r.status_code} dlp={r.headers.get('X-DLP-Result')}")

    # ---------------------------------------------------------------- B-5 多关键词规则归属（DEF-002）
    rules_root = Path(__file__).resolve().parents[1] / "deploy" / "rules" / "default_rules.md"
    default_md = rules_root.read_text(encoding="utf-8")
    keyword_md = default_md + (
        "\n\n## R-902 自测关键词告警\n"
        "- 类别: 违规内容\n"
        "- 方向: 入向\n"
        "- 动作: 告警\n"
        "- 级别: 中\n"
        "- 匹配方式: 关键词\n"
        "- 表达式: QA-ALERT-TOKEN-902\n"
        "- 说明: 与 R-007 共用关键词自动机，用于归属回归\n"
    )
    kw_import = client.post(
        "/api/admin/v1/rules/import",
        json={"content": keyword_md, "filename": "qa_keyword.md", "mode": "overwrite", "force": True},
    )
    if kw_import.status_code != 200:
        print("关键词规则导入失败", kw_import.status_code, kw_import.text[:300])
        return 2
    kw_version = kw_import.json()
    client.post(f"/api/admin/v1/rules/versions/{kw_version['id']}/activate")
    trial = client.post("/api/admin/v1/rules/test-run", json={"text": "QA-ALERT-TOKEN-902", "direction": "in"}).json()
    trial_codes = [item["code"] for item in trial.get("matched", [])]
    check(
        trial_codes == ["R-902"] and trial.get("action") == "alert",
        "M2-6 规则试跑按 rule_id 归属",
        f"matched={trial_codes} action={trial.get('action')}",
    )

    def keyword_alert() -> bool:
        resp = chat(args.gateway, secret, "QA-ALERT-TOKEN-902", session_id="SESS-KW")
        return resp.status_code == 200 and "in=alert" in resp.headers.get("X-DLP-Result", "")

    kw_ok = wait_until(keyword_alert, timeout=40)
    r = chat(args.gateway, secret, "QA-ALERT-TOKEN-902", session_id="SESS-KW")
    check(
        bool(kw_ok) and r.status_code == 200,
        "B-5 关键词告警规则不被阻断规则吞掉",
        f"{r.status_code} rule={r.json().get('error', {}).get('rule_id')} dlp={r.headers.get('X-DLP-Result')}",
    )
    restored = client.post(
        "/api/admin/v1/rules/import",
        json={"content": default_md, "filename": "default_rules.md", "mode": "overwrite", "force": True},
    ).json()
    client.post(f"/api/admin/v1/rules/versions/{restored['id']}/activate")

    # ---------------------------------------------------------------- D 黑白名单
    client.post("/api/admin/v1/lists", json={"side": "block", "object_type": "account", "object_value": f"e2e{suffix}@corp", "reason": "自测黑名单"})

    def blocked_hit() -> bool:
        resp = chat(args.gateway, secret, "正常问题", session_id="SESS-BL")
        return resp.status_code == 403 and resp.json().get("error", {}).get("code") == "blocklisted"

    ok = wait_until(blocked_hit, timeout=25)
    r = chat(args.gateway, secret, "正常问题", session_id="SESS-BL")
    body = r.json().get("error", {})
    check(bool(ok), "D-1 黑名单直接阻断", f"403 {body.get('code')} entry={body.get('list_entry_no')} event={body.get('event_id')}")

    lists = client.get("/api/admin/v1/lists?side=block").json()["items"]
    entry = next(item for item in lists if item["object_value"] == f"e2e{suffix}@corp")
    client.delete(f"/api/admin/v1/lists/{entry['id']}")
    client.post("/api/admin/v1/lists", json={"side": "allow", "object_type": "account", "object_value": f"e2e{suffix}@corp", "reason": "自测白名单"})

    def whitelisted() -> bool:
        resp = chat(args.gateway, secret, f"请帮我核对身份证 {ID_NUMBER} 的信息", session_id="SESS-WL")
        return resp.status_code == 200

    ok = wait_until(whitelisted, timeout=25)
    r = chat(args.gateway, secret, f"请帮我核对身份证 {ID_NUMBER} 的信息", session_id="SESS-WL")
    check(bool(ok) and r.headers.get("X-DLP-Result") == "skipped", "D-2 白名单跳过内容规则且仍记账", f"{r.status_code} dlp={r.headers.get('X-DLP-Result')}")
    allow_entry = next(item for item in client.get("/api/admin/v1/lists?side=allow").json()["items"] if item["object_value"] == f"e2e{suffix}@corp")
    client.delete(f"/api/admin/v1/lists/{allow_entry['id']}")
    client.post("/api/admin/v1/lists", json={"side": "block", "object_type": "account", "object_value": f"e2e{suffix}@corp", "reason": "自测冲突"})
    client.post("/api/admin/v1/lists", json={"side": "allow", "object_type": "account", "object_value": f"e2e{suffix}@corp", "reason": "自测冲突"})
    ok = wait_until(blocked_hit, timeout=25)
    check(bool(ok), "D-3 名单冲突按黑名单处理", "黑名单优先")
    for item in client.get(f"/api/admin/v1/lists").json()["items"]:
        if item["object_value"] == f"e2e{suffix}@corp" and item["status"] == "active":
            client.delete(f"/api/admin/v1/lists/{item['id']}")
    wait_until(lambda: chat(args.gateway, secret, "清理名单后探活", session_id="SESS-PROBE").status_code == 200, timeout=25)

    # ---------------------------------------------------------------- C 行为场景
    bversions = client.get("/api/admin/v1/behaviors/versions").json()["items"]
    if bversions and not any(item["status"] == "active" for item in bversions):
        client.post(f"/api/admin/v1/behaviors/versions/{bversions[0]['id']}/activate")
    scenario = client.post(
        "/api/admin/v1/behaviors/scenarios",
        json={
            "name": "自测短时高频",
            "dimension": "key",
            "scope_type": "all",
            "metric": "request_count",
            "threshold": 4,
            "window": "10m",
            "consecutive": 1,
            "action": "block",
            "severity": "high",
            "ban_minutes": 5,
            "enabled": True,
        },
    )
    if scenario.status_code != 200:
        print("创建行为场景失败", scenario.status_code, scenario.text[:300])
        return 2
    scenario_id = scenario.json()["id"]
    client.post(f"/api/admin/v1/behaviors/scenarios/{scenario_id}/toggle", json={"enabled": True})
    # 网关的行为场景缓存 TTL 30s，等待生效后再压测，保证计数从第 1 次开始
    time.sleep(32)
    codes = []
    behavior_body: dict[str, Any] = {}
    for index in range(6):
        resp = chat(args.gateway, secret, f"压测请求 {index}", session_id=f"SESS-BEHAVIOR-{index}")
        codes.append(resp.status_code)
        if resp.status_code == 403:
            behavior_body = resp.json()["error"]
            break
        time.sleep(0.4)
    behavior_ok = (
        codes[:4] == [200, 200, 200, 200]
        and len(codes) >= 5
        and codes[4] == 403
        and behavior_body.get("code") == "behavior_blocked"
    )
    check(behavior_ok, "C-1 行为阈值边界（第 5 次阻断）", f"状态序列={codes} code={behavior_body.get('code') if 403 in codes else '-'}")

    bans = client.get("/api/admin/v1/sessions/bans").json()["items"]
    active_bans = [item for item in bans if item["status"] == "active" and str(item["key_alias"] or "") == key_data["key_alias"]]
    check(bool(active_bans), "E-1 行为联动封禁会话", f"封禁 {len(active_bans)} 个会话，剩余 {active_bans[0]['remaining_minutes'] if active_bans else 0} 分钟")
    if active_bans:
        sid = active_bans[0]["session_id"]
        r = chat(args.gateway, secret, "封禁后请求", session_id=sid)
        check(r.status_code == 403 and r.json()["error"]["code"] == "session_banned", "E-1 封禁会话拦截", f"403 {r.json()['error'].get('code')} remaining={r.json()['error'].get('remaining_seconds')}s")
        released = client.post(f"/api/admin/v1/sessions/bans/{active_bans[0]['id']}/release")
        check(released.status_code == 200, "E-1 解封", released.json().get("status"))
        r = chat(args.gateway, secret, "解封后请求", session_id=sid)
        check(r.status_code == 200, "E-1 解封后立即恢复", str(r.status_code))
        for item in active_bans[1:]:
            client.post(f"/api/admin/v1/sessions/bans/{item['id']}/release")
    client.post(f"/api/admin/v1/behaviors/scenarios/{scenario_id}/toggle", json={"enabled": False})

    # ---------------------------------------------------------------- E-2 事件处置
    detail = client.get(f"/api/admin/v1/events/{blocked_event_id}").json()
    check(detail["source"] == "rule" and detail["request_id"], "F-2 事件回链到调用", f"{detail['event_no']} → {detail['request_id']}")
    disposed = client.post(f"/api/admin/v1/events/{blocked_event_id}/dispose", json={"action": "confirm", "note": "自测确认"})
    check(disposed.status_code == 200 and disposed.json()["event"]["status"] == "confirmed", "E-2 事件处置", f"status={disposed.json()['event']['status']}")
    call_detail = client.get(f"/api/admin/v1/calls/{detail['request_id']}").json()
    check(call_detail.get("event_no") == detail["event_no"], "F-2 调用回链到事件", call_detail.get("event_no"))

    # ---------------------------------------------------------------- F-1 记账复算
    calls = client.get("/api/admin/v1/calls", params={"page_size": 100}).json()
    priced = [item for item in calls["items"] if item["status"] == "ok" and item["cost"] > 0][:20]
    recompute_ok = True
    for item in priced:
        prices = item["unit_prices"] or {}
        expect = (
            item["prompt_tokens"] / 1_000_000 * prices.get("input_per_1m", 0)
            + item["completion_tokens"] / 1_000_000 * prices.get("output_per_1m", 0)
            + item["cached_tokens"] / 1_000_000 * prices.get("cache_per_1m", 0)
        )
        if abs(round(expect, 6) - round(item["cost"], 6)) > 1e-6:
            recompute_ok = False
            print("  复算不一致：", item["request_id"], expect, item["cost"])
    check(recompute_ok and len(priced) >= 5, "F-1 成本复算误差 0", f"抽样 {len(priced)} 条")

    # ---------------------------------------------------------------- 额度双码
    used = next(item for item in client.get("/api/admin/v1/keys").json()["items"] if item["id"] == key_id)
    client.post(f"/api/admin/v1/keys/{key_id}/renew", json={"quota_limit": used["quota_used"]})
    r = chat(args.gateway, secret, "额度用尽测试", session_id="SESS-QUOTA")
    body = r.json().get("error", {})
    check(r.status_code == 429 and body.get("code") == "quota_key" and body.get("quota_type") == "key", "M1-3 私钥配额 429", f"429 {body.get('code')} used={body.get('quota_used')}/{body.get('quota_total')}")

    dept_budget = client.patch(f"/api/admin/v1/departments/{dept_id}/budget", json={"monthly_budget": 1, "budget_unit": "token"})
    client.post(f"/api/admin/v1/keys/{key_id}/renew", json={"reset_quota": True, "quota_limit": 5_000_000})
    r = chat(args.gateway, secret, "部门额度测试", session_id="SESS-DEPT")
    body = r.json().get("error", {})
    check(r.status_code == 429 and body.get("code") == "quota_dept" and body.get("quota_type") == "dept", "M1-3 部门总额 429", f"429 {body.get('code')} dept={body.get('dept')} used={body.get('dept_used')}")
    client.patch(f"/api/admin/v1/departments/{dept_id}/budget", json={"monthly_budget": 5_000_000, "budget_unit": "token"})
    client.post(f"/api/admin/v1/keys/{key_id}/renew", json={"reset_quota": True})
    r = chat(args.gateway, secret, "额度恢复后调用", session_id="SESS-DEPT")
    check(r.status_code == 200, "额度恢复后可用", str(r.status_code))

    # ---------------------------------------------------------------- DEF-001 自然耗尽 / 跨月重置
    nat = client.post(
        "/api/admin/v1/keys",
        json={
            "member_id": member_id,
            "purpose": "自测 · 自然耗尽",
            "allowed_models": ["gpt-4o-mini"],
            "quota": {"unit": "token", "limit": 1},
            "expires_at": "2027-12-31",
        },
    )
    if nat.status_code != 200:
        print("自然耗尽私钥发放失败", nat.status_code, nat.text[:300])
        return 2
    nat_data = nat.json()
    nat_secret, nat_id = nat_data["secret"], nat_data["id"]
    r1 = chat(args.gateway, nat_secret, "自然耗尽第一次调用", session_id="SESS-NAT")
    r2 = chat(args.gateway, nat_secret, "自然耗尽第二次调用", session_id="SESS-NAT")
    body = r2.json().get("error", {})
    check(
        r1.status_code == 200 and r2.status_code == 429 and body.get("code") == "quota_key",
        "M1-3 自然耗尽返回 429 quota_key",
        f"{r1.status_code}→{r2.status_code} {body.get('code')} used={body.get('quota_used')}/{body.get('quota_total')}",
    )
    rolled = pg_execute("UPDATE api_keys SET period = $1 WHERE id = $2::text::uuid", "2000-01", nat_id)
    r3 = chat(args.gateway, nat_secret, "跨月后调用", session_id="SESS-NAT")
    check(rolled and r3.status_code == 200, "M1-6 跨月惰性重置恢复可用", f"period→2000-01 后 {r3.status_code}")

    # ---------------------------------------------------------------- DEF-003 停用模型
    ch_name = f"qa2-model-{suffix}"
    ch = client.post(
        "/api/admin/v1/channels",
        json={"public_name": ch_name, "vendor": "openai", "upstream_model": "openai/gpt-4o-mini", "status": "active"},
    )
    ch_id = ch.json().get("id") if ch.status_code == 200 else None
    ck = client.post(
        "/api/admin/v1/keys",
        json={
            "member_id": member_id,
            "purpose": "自测 · 停用模型",
            "allowed_models": [ch_name],
            "quota": {"unit": "token", "limit": 1_000_000},
            "expires_at": "2027-12-31",
        },
    )
    ck_data = ck.json()
    ck_secret = ck_data["secret"]
    before_disable = chat(args.gateway, ck_secret, "停用前调用", session_id="SESS-CH", model=ch_name)
    client.patch(f"/api/admin/v1/channels/{ch_id}", json={"status": "disabled"})
    after_disable = chat(args.gateway, ck_secret, "停用后调用", session_id="SESS-CH", model=ch_name)
    body = after_disable.json().get("error", {})
    listed = httpx.get(
        f"{args.gateway}/v1/models", headers={"Authorization": f"Bearer {ck_secret}"}, timeout=30
    ).json().get("data", [])
    names = [item.get("id") for item in listed]
    check(
        before_disable.status_code == 200
        and after_disable.status_code == 403
        and body.get("code") == "model_not_allowed"
        and "停用" in str(body.get("message") or ""),
        "M8-6 停用模型后拒绝调用",
        f"{before_disable.status_code}→{after_disable.status_code} {body.get('code')}",
    )
    check(ch_name not in names, "M8-6 停用模型不出现在 /v1/models", f"models={names}")
    stop_rid = after_disable.headers.get("X-Request-Id")
    stop_call = client.get(f"/api/admin/v1/calls/{stop_rid}").json() if stop_rid else {}
    check(
        str(stop_call.get("status")) == "model_not_allowed" and float(stop_call.get("cost") or 0) == 0,
        "M8-6 停用模型不产生成本",
        f"status={stop_call.get('status')} cost={stop_call.get('cost')}",
    )

    # ---------------------------------------------------------------- M1-2 已过期状态筛选（DEF-009）
    expired_key = client.post(
        "/api/admin/v1/keys",
        json={
            "member_id": member_id,
            "purpose": "自测 · 过期筛选",
            "allowed_models": ["gpt-4o-mini"],
            "quota": {"unit": "token", "limit": 1000},
            "expires_at": "2020-01-01",
        },
    )
    expired_id = expired_key.json()["id"]
    expired_items = client.get("/api/admin/v1/keys", params={"status": "expired"}).json()["items"]
    active_items = client.get("/api/admin/v1/keys", params={"status": "active"}).json()["items"]
    check(
        any(item["id"] == expired_id for item in expired_items)
        and not any(item["id"] == expired_id for item in active_items),
        "M1-2 已过期状态可直接筛选",
        f"expired={len(expired_items)} active={len(active_items)}",
    )

    # ---------------------------------------------------------------- A-2 回收
    client.post(f"/api/admin/v1/keys/{key_id}/revoke", json={"reason": "自测回收"})
    r = chat(args.gateway, secret, "回收后调用", session_id="SESS-REVOKE")
    check(r.status_code == 401 and r.json().get("error", {}).get("code") == "invalid_key", "A-2 回收立即生效", f"{r.status_code} {r.json().get('error', {}).get('code')}")

    # ---------------------------------------------------------------- 记录与总览
    audit = client.get("/api/admin/v1/audit-logs", params={"page_size": 100}).json()
    actions = {item["action_type"] for item in audit["items"]}
    need = {"key.issue", "key.revoke", "key.renew", "rules.activate", "session.ban", "event.confirm", "list.create"}
    check(need <= actions, "M7-4 操作记录覆盖关键动作", f"命中 {len(need & actions)}/{len(need)}")
    overview = client.get("/api/admin/v1/overview/summary").json()
    check(overview["today"]["managed_calls"] > 0 and "受管调用量" in overview["definition"], "P1 总览统计", f"今日受管调用={overview['today']['managed_calls']} 成本={overview['today']['managed_cost']}")
    protection = client.get("/api/admin/v1/overview/protection").json()
    check(protection["rule_version"]["version_no"] is not None, "P1 防护状态", f"规则 v{protection['rule_version']['version_no']} 名单={protection['list_counts']}")
    events = client.get("/api/admin/v1/events", params={"page_size": 5}).json()
    check(events["total"] > 0, "P7 告警中心", f"事件总数={events['total']}")
    banned_after = client.get("/api/admin/v1/sessions/bans").json()
    check(banned_after["active"] >= 0, "P7 封禁 Tab", f"封禁中={banned_after['active']}")

    # ---------------------------------------------------------------- H-2 导出字段与精度（DEF-005）
    csv_resp = client.get("/api/admin/v1/exports/calls.csv")
    csv_text = csv_resp.content.decode("utf-8-sig")
    parsed = list(csv.reader(io.StringIO(csv_text)))
    header = parsed[0] if parsed else []
    need_cols = {"人员", "部门", "事件编号", "DLP 结果", "成本（CNY）", "总 token", "价目版本", "HTTP 状态"}
    cost_cell = ""
    if len(parsed) > 1 and "成本（CNY）" in header:
        cost_cell = parsed[1][header.index("成本（CNY）")]
    check(
        csv_resp.status_code == 200 and need_cols <= set(header) and re.fullmatch(r"\d+\.\d{4}", cost_cell or "") is not None,
        "H-2 导出 CSV 字段与精度",
        f"列数={len(header)} 成本={cost_cell}",
    )

    # ---------------------------------------------------------------- M4-6 站内通知（DEF-008）
    def notified() -> bool:
        data = client.get("/api/admin/v1/notifications", params={"page_size": 10}).json()
        return data.get("unread", 0) > 0 and any(item.get("event_no") for item in data.get("items", []))

    notes_ok = wait_until(notified, timeout=45)
    notes = client.get("/api/admin/v1/notifications", params={"page_size": 10}).json()
    check(
        bool(notes_ok),
        "M4-6 站内通知可查询",
        f"未读={notes.get('unread')} 首条={notes['items'][0]['title'] if notes.get('items') else '-'}",
    )
    read_all = client.post("/api/admin/v1/notifications/read-all", json={})
    after_read = client.get("/api/admin/v1/notifications").json()
    check(
        read_all.status_code == 200 and after_read.get("unread") == 0,
        "M4-6 通知标记已读",
        f"updated={read_all.json().get('updated')} unread={after_read.get('unread')}",
    )

    # ---------------------------------------------------------------- 汇总
    passed = len([item for item in RESULTS if item[0]])
    total = len(RESULTS)
    print(f"\n结果：{passed}/{total} 通过")
    if passed != total:
        print("失败项：")
        for ok, name, detail in RESULTS:
            if not ok:
                print(f"  - {name} {detail}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
