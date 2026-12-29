"""规则匹配执行器：编译缓存 + 入向/出向扫描 + 超时与降级（架构 8.4~8.6）。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import regex
from sqlalchemy import select

from gov.common.config import get_runtime_config
from gov.common.db import session_scope
from gov.common.errors import GovError
from gov.dlp.compiler import CompiledRuleSet, compile_ruleset
from gov.dlp.mask import build_snippet
from gov.models import Rule, RuleVersion, Wordlist


@dataclass
class RuleMatch:
    code: str
    name: str
    action: str
    severity: str
    hit: str
    start: int


@dataclass
class ScanResult:
    action: str = "pass"
    matches: list[RuleMatch] = field(default_factory=list)
    snippet: str | None = None
    truncated: bool = False
    elapsed_ms: int = 0
    error: str | None = None
    version_hash: str = ""
    version_no: int = 0

    @property
    def codes(self) -> list[str]:
        return [item.code for item in self.matches]

    @property
    def first(self) -> RuleMatch | None:
        return self.matches[0] if self.matches else None

    def as_detail(self) -> dict[str, Any]:
        return {
            "engine": "rule",
            "rule_codes": self.codes,
            "matched_rules": [
                {"code": m.code, "name": m.name, "action": m.action, "severity": m.severity} for m in self.matches
            ],
            "truncated": self.truncated,
            "elapsed_ms": self.elapsed_ms,
            "version_no": self.version_no,
        }


EMPTY_RULESET = CompiledRuleSet(version_hash="", version_no=0, rules=[])


class RuleEngine:
    """进程内规则集缓存；30 秒兜底刷新 + 显式 refresh()。"""

    def __init__(self) -> None:
        self._compiled: CompiledRuleSet = EMPTY_RULESET
        self._loaded_at: float = 0.0

    @property
    def compiled(self) -> CompiledRuleSet:
        return self._compiled

    async def refresh(self) -> CompiledRuleSet:
        async with session_scope() as session:
            version = (
                await session.execute(
                    select(RuleVersion).where(RuleVersion.status == "active").order_by(RuleVersion.activated_at.desc()).limit(1)
                )
            ).scalar_one_or_none()
            if version is None:
                self._compiled = EMPTY_RULESET
                self._loaded_at = time.time()
                return self._compiled
            rows = (await session.execute(select(Rule).where(Rule.rule_version_id == version.id))).scalars().all()
            wordlist_rows = (await session.execute(select(Wordlist))).scalars().all()
            wordlists = {row.code: list(row.words or []) for row in wordlist_rows}
        items = [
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
        ]
        self._compiled = compile_ruleset(items, wordlists, version_no=version.version_no)
        self._compiled.version_hash = version.version_hash or self._compiled.version_hash
        self._loaded_at = time.time()
        return self._compiled

    @property
    def loaded(self) -> bool:
        return self._loaded_at > 0

    def stale(self, ttl: float = 30.0) -> bool:
        return (time.time() - self._loaded_at) > ttl

    def scan(self, text: str, direction: str = "in") -> ScanResult:
        """同步扫描（调用方负责放入线程池）。"""
        started = time.perf_counter()
        cfg = get_runtime_config()
        ruleset = self._compiled
        payload = text or ""
        encoded = payload.encode()
        truncated = False
        if len(encoded) > cfg.dlp_scan_max_bytes:
            payload = encoded[: cfg.dlp_scan_max_bytes].decode("utf-8", "ignore")
            truncated = True

        result = ScanResult(version_hash=ruleset.version_hash, version_no=ruleset.version_no, truncated=truncated)
        budget_s = cfg.dlp_timeout_ms / 1000
        regex_timeout = cfg.dlp_regex_timeout_ms / 1000
        try:
            for rule in ruleset.rules:
                if not rule.applies_to(direction):
                    continue
                hit = _match_rule(rule, payload, regex_timeout)
                if hit is None:
                    continue
                start, end, hit_text = hit
                match = RuleMatch(
                    code=rule.code,
                    name=rule.name,
                    action=rule.action,
                    severity=rule.severity,
                    hit=hit_text,
                    start=start,
                )
                result.matches.append(match)
                if rule.action == "block":
                    result.action = "block"
                    result.snippet = build_snippet(payload, start, end)
                    break
                if result.action != "block":
                    result.action = "alert"
                    if result.snippet is None:
                        result.snippet = build_snippet(payload, start, end)
                if (time.perf_counter() - started) > budget_s:
                    result.error = "budget_exceeded"
                    break
        except TimeoutError:
            result.error = "regex_timeout"
        except Exception as exc:  # noqa: BLE001 - 降级由调用方按 fail_mode 处理
            result.error = f"scan_error:{type(exc).__name__}"
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        return result


def _match_rule(rule, text: str, timeout: float) -> tuple[int, int, str] | None:
    if rule.match_type == "regex" and rule.regex_obj is not None:
        found = rule.regex_obj.search(text, timeout=timeout)
        if found:
            return found.start(), found.end(), found.group(0)
        return None
    ac = rule.keyword_ac or rule.wordlist_ac
    if ac is not None:
        hits = ac.iter_matches(text)
        best: tuple[int, int, str] | None = None
        # 同类型规则共用自动机，必须按 rule_id 过滤，否则命中会串到排序靠前的规则（DEF-002）
        rule_id = id(rule)
        for start, end, (hit_rule_id, word) in hits:
            if hit_rule_id != rule_id:
                continue
            if best is None or start < best[0]:
                best = (start, end, word)
        return best
    return None


_match_rule.__test__ = False  # type: ignore[attr-defined]

engine = RuleEngine()


def normalize_scan_text(messages: list[dict[str, Any]]) -> str:
    """入向扫描文本：messages[*].content 拼接，role 以换行分隔（架构 8.5）。"""
    parts: list[str] = []
    for message in messages or []:
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for chunk in content:
                if isinstance(chunk, dict) and isinstance(chunk.get("text"), str):
                    parts.append(chunk["text"])
    return "\n".join(parts)


def completion_text(payload: dict[str, Any]) -> str:
    parts: list[str] = []
    for choice in payload.get("choices") or []:
        message = choice.get("message") or {}
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
    return "\n".join(parts)


def degrade_decision(fail_mode: str, result: ScanResult) -> tuple[str, GovError | None]:
    """fail-open 放行 + dlp_error；fail-closed 阻断（架构 8.5）。"""
    if fail_mode == "closed":
        from gov.common.errors import DlpBlocked

        return "block", DlpBlocked("内容检测异常，按 fail-closed 策略阻断", direction="in", degraded=True)
    return "pass", None
