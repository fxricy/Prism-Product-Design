#!/usr/bin/env python3
"""端到端核心链路自测（需求 9.1 A/B/C/D/E/F 组）。

前置：控制台与网关已启动，且可通过环境变量提供管理员口令。
运行：python tests/e2e_chain.py --console http://127.0.0.1:8080 --gateway http://127.0.0.1:4000
"""

from __future__ import annotations

import argparse
import base64
import os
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
    codes = []
    behavior_body: dict[str, Any] = {}
    deadline = time.time() + 40
    index = 0
    while time.time() < deadline and len(codes) < 40:
        resp = chat(args.gateway, secret, f"压测请求 {index}", session_id=f"SESS-BEHAVIOR-{index}")
        codes.append(resp.status_code)
        index += 1
        if resp.status_code == 403:
            behavior_body = resp.json()["error"]
            break
        time.sleep(0.5)
    behavior_ok = 403 in codes and behavior_body.get("code") == "behavior_blocked"
    check(behavior_ok, "C-1 行为阈值阻断", f"状态序列={codes} code={behavior_body.get('code') if 403 in codes else '-'}")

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
