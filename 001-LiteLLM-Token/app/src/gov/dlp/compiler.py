"""规则编译：正则（带超时）+ 关键词自动机 + 词表自动机，按 version_hash 缓存。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Iterable

import regex

from gov.dlp.automaton import AhoCorasick

SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}


@dataclass
class CompiledRule:
    code: str
    name: str
    action: str
    severity: str
    direction: str
    match_type: str
    pattern: str | None
    order: int
    keyword_ac: AhoCorasick | None = None
    wordlist_ac: AhoCorasick | None = None
    regex_obj: Any = None
    keywords: list[str] = field(default_factory=list)

    def applies_to(self, direction: str) -> bool:
        return self.direction in ("both", direction)


@dataclass
class CompiledRuleSet:
    version_hash: str
    version_no: int
    rules: list[CompiledRule]
    warnings: list[str] = field(default_factory=list)

    @property
    def enabled_count(self) -> int:
        return len(self.rules)


def _hash_ruleset(rules: list[dict[str, Any]]) -> str:
    payload = "|".join(
        f"{item['code']}:{item['action']}:{item['direction']}:{item['match_type']}:{item.get('pattern') or ''}:{int(bool(item.get('enabled', True)))}"
        for item in sorted(rules, key=lambda x: x["code"])
    )
    return hashlib.sha256(payload.encode()).hexdigest()[:32]


def compile_ruleset(
    rules: Iterable[dict[str, Any]],
    wordlists: dict[str, list[str]] | None = None,
    version_no: int = 0,
) -> CompiledRuleSet:
    """把规则行编译为可执行规则集。rules 项需含 code/name/action/severity/direction/match_type/pattern/enabled。"""
    items = [dict(item) for item in rules if item.get("enabled", True)]
    version_hash = _hash_ruleset(items)
    compiled: list[CompiledRule] = []
    warnings: list[str] = []

    keyword_ac = AhoCorasick()
    keyword_index: dict[int, CompiledRule] = {}
    wordlist_acs: dict[str, AhoCorasick] = {}
    wordlist_index: dict[str, dict[int, CompiledRule]] = {}

    for order, item in enumerate(items):
        rule = CompiledRule(
            code=item["code"],
            name=item.get("name", ""),
            action=item["action"],
            severity=item.get("severity", "medium"),
            direction=item.get("direction", "in"),
            match_type=item.get("match_type", "regex"),
            pattern=item.get("pattern"),
            order=order,
        )
        try:
            if rule.match_type == "regex" and rule.pattern:
                rule.regex_obj = regex.compile(rule.pattern)
            elif rule.match_type == "keyword" and rule.pattern:
                rule.keywords = [kw.strip() for kw in rule.pattern.split(",") if kw.strip()]
                keyword_index[id(rule)] = rule
                for kw in rule.keywords:
                    keyword_ac.add(kw, (id(rule), kw))
            elif rule.match_type == "wordlist":
                code = (item.get("wordlist_code") or "").strip().upper()
                words = (wordlists or {}).get(code, [])
                if not words:
                    warnings.append(f"{rule.code} 引用的词表 {code or '未知'} 为空或不存在，已跳过")
                    continue
                ac = wordlist_acs.get(code)
                if ac is None:
                    ac = AhoCorasick()
                    wordlist_acs[code] = ac
                    wordlist_index[code] = {}
                wordlist_index[code][id(rule)] = rule
                for word in words:
                    ac.add(word, (id(rule), word))
            else:
                warnings.append(f"{rule.code} 缺少可执行表达式，已跳过")
                continue
        except Exception as exc:  # noqa: BLE001 - 编译失败只跳过该条
            warnings.append(f"{rule.code} 编译失败：{exc}")
            continue
        compiled.append(rule)

    if len(keyword_ac):
        keyword_ac.build()
    for ac in wordlist_acs.values():
        ac.build()
    for rule in compiled:
        if rule.match_type == "keyword":
            rule.keyword_ac = keyword_ac
        elif rule.match_type == "wordlist":
            code = None
            for wl_code, index in wordlist_index.items():
                if id(rule) in index:
                    code = wl_code
                    break
            if code:
                rule.wordlist_ac = wordlist_acs[code]

    compiled.sort(key=lambda r: (SEVERITY_RANK.get(r.severity, 3), r.order))
    return CompiledRuleSet(version_hash=version_hash, version_no=version_no, rules=compiled, warnings=warnings)
