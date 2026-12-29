"""Markdown 规则文件解析器（需求 6.1/6.2/6.3，架构 8.1~8.3）。

契约：
- `##`/`###` 标题为一条规则/场景的边界，标题首个 ID token 为编号；
- 标题下必须是 `- 键: 值`（支持全角冒号），未识别字段忽略但进报告；
- 代码块（```）内文本不参与解析；
- 逐条校验，失败不影响其他条，报告带行号与原因码。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

import regex

MAX_FILE_BYTES = 1024 * 1024
MAX_SECTIONS = 500

REASON_TEXT = {
    "missing_field": "缺少必填字段",
    "invalid_enum": "取值不在允许范围",
    "duplicate_id": "版本内 ID 重复",
    "regex_compile_error": "正则编译失败",
    "regex_too_long": "正则表达式超长",
    "wordlist_not_found": "引用的词表不存在",
    "empty_section": "标题下没有字段",
    "name_too_long": "名称超过 40 字",
    "scope_dept_missing": "指定部门范围但未给出部门",
    "threshold_out_of_range": "阈值超出取值范围",
    "ban_without_block": "告警动作填写封禁会话已被忽略",
    "file_too_large": "文件超过 1 MB",
    "too_many_sections": "段落数超过 500",
}

DIRECTION_MAP = {
    "入向": "in", "in": "in", "ingress": "in", "入": "in",
    "出向": "out", "out": "out", "egress": "out", "出": "out",
    "双向": "both", "both": "both", "全部": "both",
}
ACTION_MAP = {"阻断": "block", "拦截": "block", "block": "block", "告警": "alert", "warn": "alert", "alert": "alert"}
SEVERITY_MAP = {"高": "high", "中": "medium", "低": "low", "high": "high", "medium": "medium", "low": "low"}
MATCH_MAP = {"正则": "regex", "regex": "regex", "关键词": "keyword", "keyword": "keyword", "词表": "wordlist", "wordlist": "wordlist"}
DIMENSION_MAP = {
    "账号": "member", "人员": "member", "member": "member",
    "私钥": "key", "key": "key",
    "部门": "dept", "dept": "dept",
    "模型": "model", "model": "model",
    "ip": "ip", "IP": "ip",
    "会话": "session", "session": "session",
}
METRIC_MAP = {
    "请求次数": "request_count", "请求数": "request_count", "request_count": "request_count",
    "窗口成本": "window_cost", "成本": "window_cost", "window_cost": "window_cost",
    "失败率": "failure_rate", "failure_rate": "failure_rate",
    "非工作时段占比": "off_hours_ratio", "off_hours_ratio": "off_hours_ratio",
    "高阶模型切换次数": "model_switch_count", "模型切换次数": "model_switch_count", "model_switch_count": "model_switch_count",
    "调用量相对基线": "volume_vs_baseline", "volume_vs_baseline": "volume_vs_baseline",
}
WINDOW_MAP = {
    "10分钟": "10m", "15分钟": "15m", "30分钟": "30m", "60分钟": "60m", "当日": "day", "当天": "day",
    "10m": "10m", "15m": "15m", "30m": "30m", "60m": "60m", "day": "day",
}
METRIC_UNIT = {
    "request_count": "count",
    "window_cost": "cny",
    "failure_rate": "percent",
    "off_hours_ratio": "percent",
    "model_switch_count": "times",
    "volume_vs_baseline": "times",
}


@dataclass
class ParsedRule:
    code: str
    name: str
    category: str
    direction: str
    action: str
    severity: str
    match_type: str
    pattern: str | None
    wordlist_code: str | None
    description: str | None
    raw_snippet: str
    line_no: int


@dataclass
class ParsedScenario:
    code: str
    name: str
    dimension: str
    scope_type: str
    scope_dept_codes: list[str]
    metric: str
    threshold: float
    unit: str
    window: str
    consecutive: int
    action: str
    severity: str
    ban_minutes: int | None
    description: str | None
    raw_snippet: str
    line_no: int


@dataclass
class ParseOutcome:
    meta: dict[str, Any] = field(default_factory=dict)
    rules: list[ParsedRule] = field(default_factory=list)
    scenarios: list[ParsedScenario] = field(default_factory=list)
    failures: list[dict[str, Any]] = field(default_factory=list)
    ignored_fields: list[dict[str, Any]] = field(default_factory=list)
    pass_count: int = 0
    fail_count: int = 0

    def report(self) -> dict[str, Any]:
        return {
            "meta": self.meta,
            "pass": self.pass_count,
            "fail": self.fail_count,
            "failures": self.failures,
            "ignored_fields": self.ignored_fields,
        }


@dataclass
class _Section:
    line_no: int
    heading: str
    fields: list[tuple[int, str, str]]
    raw: str


def normalize_text(raw: str) -> str:
    text = raw.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    return text


def file_sha256(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _split_sections(text: str) -> tuple[list[_Section], dict[str, Any]]:
    lines = text.split("\n")
    sections: list[_Section] = []
    meta: dict[str, Any] = {}
    current: _Section | None = None
    in_code = False
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            if current is not None:
                current.raw += line + "\n"
            continue
        if in_code:
            if current is not None:
                current.raw += line + "\n"
            continue
        if stripped.startswith("# "):
            title = stripped[2:].strip()
            meta.setdefault("title", title.split("：", 1)[-1].split(":", 1)[-1].strip() or title)
            continue
        if stripped.startswith(">"):
            body = stripped[1:].strip()
            key, sep, value = _split_kv(body)
            if sep:
                meta[key] = value
            continue
        if stripped.startswith("## ") or stripped.startswith("### "):
            heading = stripped.lstrip("#").strip()
            current = _Section(line_no=idx, heading=heading, fields=[], raw=line + "\n")
            sections.append(current)
            continue
        if current is None:
            continue
        current.raw += line + "\n"
        if not stripped:
            continue
        if stripped.startswith("- ") or stripped.startswith("* "):
            key, sep, value = _split_kv(stripped[2:].strip())
            if sep:
                current.fields.append((idx, key, value))
    return sections, meta


_KV_RE = re.compile(r"^([^:：]+)[:：]\s*(.*)$")


def _split_kv(text: str) -> tuple[str, bool, str]:
    match = _KV_RE.match(text.strip())
    if not match:
        return text.strip(), False, ""
    return match.group(1).strip(), True, match.group(2).strip()


def _split_values(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"[,，、;；]", value) if part.strip()]


def _section_code(heading: str) -> tuple[str, str]:
    match = re.match(r"^([A-Za-z]{1,4}-\d{2,4})\s*(.*)$", heading)
    if match:
        return match.group(1).upper(), match.group(2).strip()
    return "", heading


def _fail(outcome: ParseOutcome, line_no: int, code: str, reason: str, detail: str = "", extra: dict | None = None) -> None:
    item = {"line": line_no, "rule_id": code, "reason": reason, "detail": detail or REASON_TEXT.get(reason, "")}
    if extra:
        item.update(extra)
    outcome.failures.append(item)
    outcome.fail_count += 1


RULE_FIELD_ALIASES = {
    "类别": "category", "分类": "category",
    "方向": "direction", "检测方向": "direction",
    "动作": "action",
    "级别": "severity", "严重级别": "severity",
    "匹配方式": "match_type",
    "表达式": "pattern", "正则": "pattern", "关键词": "pattern",
    "词表": "wordlist",
    "说明": "description", "描述": "description",
}


def parse_rules(raw: str, known_wordlists: set[str] | None = None) -> ParseOutcome:
    """解析规则文件；返回结构化规则与逐条报告。"""
    text = normalize_text(raw)
    if len(text.encode()) > MAX_FILE_BYTES:
        outcome = ParseOutcome(meta={})
        _fail(outcome, 0, "", "file_too_large", f"{len(text.encode())} bytes")
        return outcome
    sections, meta = _split_sections(text)
    outcome = ParseOutcome(meta=meta)
    if len(sections) > MAX_SECTIONS:
        _fail(outcome, 0, "", "too_many_sections", f"{len(sections)} sections")
        return outcome

    seen: set[str] = set()
    wordlists = known_wordlists or set()
    for section in sections:
        code, name = _section_code(section.heading)
        if not section.fields:
            _fail(outcome, section.line_no, code, "empty_section", section.heading)
            continue
        data: dict[str, str] = {}
        for line_no, key, value in section.fields:
            field_name = RULE_FIELD_ALIASES.get(key.strip())
            if not field_name:
                outcome.ignored_fields.append({"line": line_no, "field": key})
                continue
            data.setdefault(field_name, value)

        if not code:
            _fail(outcome, section.line_no, "", "missing_field", "缺少规则 ID（形如 R-001）")
            continue
        if code in seen:
            _fail(outcome, section.line_no, code, "duplicate_id", "保留首次出现的规则")
            continue

        required = ["category", "direction", "action", "severity", "match_type"]
        missing = [key for key in required if not data.get(key)]
        if missing:
            _fail(outcome, section.line_no, code, "missing_field", "缺少字段: " + ", ".join(missing))
            continue
        if not name:
            _fail(outcome, section.line_no, code, "missing_field", "标题缺少名称")
            continue
        if len(name) > 40:
            _fail(outcome, section.line_no, code, "name_too_long", f"{len(name)} 字")
            continue

        directions = [DIRECTION_MAP.get(item.lower(), DIRECTION_MAP.get(item, "")) for item in _split_values(data["direction"])]
        directions = [item for item in directions if item]
        if not directions:
            _fail(outcome, section.line_no, code, "invalid_enum", f"方向={data['direction']}")
            continue
        direction = "both" if len(set(directions)) > 1 or "both" in directions else directions[0]

        action = ACTION_MAP.get(data["action"].strip().lower(), ACTION_MAP.get(data["action"].strip(), ""))
        if not action:
            _fail(outcome, section.line_no, code, "invalid_enum", f"动作={data['action']}")
            continue
        severity = SEVERITY_MAP.get(data["severity"].strip().lower(), SEVERITY_MAP.get(data["severity"].strip(), ""))
        if not severity:
            _fail(outcome, section.line_no, code, "invalid_enum", f"级别={data['severity']}")
            continue
        match_type = MATCH_MAP.get(data["match_type"].strip().lower(), MATCH_MAP.get(data["match_type"].strip(), ""))
        if not match_type:
            _fail(outcome, section.line_no, code, "invalid_enum", f"匹配方式={data['match_type']}")
            continue

        pattern: str | None = None
        wordlist_code: str | None = None
        if match_type == "wordlist":
            wordlist_code = (data.get("wordlist") or "").strip().upper()
            if not wordlist_code:
                _fail(outcome, section.line_no, code, "missing_field", "缺少字段: 词表")
                continue
            if wordlists and wordlist_code not in wordlists:
                _fail(outcome, section.line_no, code, "wordlist_not_found", wordlist_code)
                continue
        else:
            pattern = (data.get("pattern") or "").strip()
            if not pattern:
                _fail(outcome, section.line_no, code, "missing_field", "缺少字段: 表达式")
                continue
            if match_type == "regex":
                if len(pattern) > 2000:
                    _fail(outcome, section.line_no, code, "regex_too_long", f"{len(pattern)} 字符")
                    continue
                try:
                    regex.compile(pattern)
                except Exception as exc:  # noqa: BLE001 - 报告需要错误摘要
                    _fail(outcome, section.line_no, code, "regex_compile_error", str(exc))
                    continue
            else:
                keywords = _split_values(pattern)
                if not keywords:
                    _fail(outcome, section.line_no, code, "missing_field", "关键词为空")
                    continue
                long_kw = [kw for kw in keywords if len(kw) > 64]
                if long_kw:
                    _fail(outcome, section.line_no, code, "invalid_enum", "关键词长度超过 64: " + long_kw[0][:20])
                    continue
                if len(keywords) > 2000:
                    _fail(outcome, section.line_no, code, "invalid_enum", "关键词数量超过 2000")
                    continue
                pattern = ",".join(dict.fromkeys(keywords))

        seen.add(code)
        outcome.rules.append(
            ParsedRule(
                code=code,
                name=name,
                category=data["category"],
                direction=direction,
                action=action,
                severity=severity,
                match_type=match_type,
                pattern=pattern,
                wordlist_code=wordlist_code,
                description=data.get("description"),
                raw_snippet=section.raw.strip()[:1000],
                line_no=section.line_no,
            )
        )
        outcome.pass_count += 1
    return outcome


SCENARIO_FIELD_ALIASES = {
    "统计维度": "dimension", "维度": "dimension",
    "范围": "scope",
    "部门": "depts", "指定部门": "depts",
    "指标": "metric",
    "阈值": "threshold",
    "窗口": "window",
    "连续窗口数": "consecutive", "连续窗口": "consecutive",
    "动作": "action",
    "级别": "severity",
    "封禁会话": "ban",
    "说明": "description", "描述": "description",
}


def _parse_ban_minutes(value: str) -> int | None:
    match = re.match(r"^(\d+)\s*分钟?$", value.strip())
    if not match:
        return None
    return int(match.group(1))


def parse_behaviors(raw: str, dept_codes: set[str] | None = None) -> ParseOutcome:
    """解析行为规则文件（与内容规则共用结构，字段表不同）。"""
    text = normalize_text(raw)
    if len(text.encode()) > MAX_FILE_BYTES:
        outcome = ParseOutcome(meta={})
        _fail(outcome, 0, "", "file_too_large")
        return outcome
    sections, meta = _split_sections(text)
    outcome = ParseOutcome(meta=meta)
    if len(sections) > MAX_SECTIONS:
        _fail(outcome, 0, "", "too_many_sections")
        return outcome

    seen: set[str] = set()
    for section in sections:
        code, name = _section_code(section.heading)
        if not section.fields:
            _fail(outcome, section.line_no, code, "empty_section", section.heading)
            continue
        data: dict[str, str] = {}
        for line_no, key, value in section.fields:
            field_name = SCENARIO_FIELD_ALIASES.get(key.strip())
            if not field_name:
                outcome.ignored_fields.append({"line": line_no, "field": key})
                continue
            data.setdefault(field_name, value)
        if not code:
            _fail(outcome, section.line_no, "", "missing_field", "缺少场景 ID（形如 B-001）")
            continue
        if code in seen:
            _fail(outcome, section.line_no, code, "duplicate_id")
            continue

        required = ["dimension", "scope", "metric", "threshold", "window", "consecutive", "action", "severity"]
        missing = [key for key in required if not data.get(key)]
        if missing:
            _fail(outcome, section.line_no, code, "missing_field", "缺少字段: " + ", ".join(missing))
            continue
        if not name or len(name) > 40:
            _fail(outcome, section.line_no, code, "name_too_long" if name else "missing_field", name)
            continue

        dimension = DIMENSION_MAP.get(data["dimension"].strip(), DIMENSION_MAP.get(data["dimension"].strip().lower(), ""))
        if not dimension:
            _fail(outcome, section.line_no, code, "invalid_enum", f"统计维度={data['dimension']}")
            continue

        scope_raw = data["scope"].strip()
        if scope_raw in ("全部部门", "全部", "all"):
            scope_type = "all"
            dept_codes_list: list[str] = []
        elif scope_raw in ("指定部门", "指定", "depts"):
            scope_type = "depts"
            dept_codes_list = [item.upper() for item in _split_values(data.get("depts", ""))]
            if not dept_codes_list:
                _fail(outcome, section.line_no, code, "scope_dept_missing")
                continue
            if dept_codes and not set(dept_codes_list) <= dept_codes:
                unknown = sorted(set(dept_codes_list) - dept_codes)
                _fail(outcome, section.line_no, code, "scope_dept_missing", "部门不存在: " + ",".join(unknown))
                continue
        else:
            _fail(outcome, section.line_no, code, "invalid_enum", f"范围={scope_raw}")
            continue

        metric = METRIC_MAP.get(data["metric"].strip(), METRIC_MAP.get(data["metric"].strip().lower(), ""))
        if not metric:
            _fail(outcome, section.line_no, code, "invalid_enum", f"指标={data['metric']}")
            continue

        try:
            threshold = float(data["threshold"].strip())
        except ValueError:
            _fail(outcome, section.line_no, code, "invalid_enum", f"阈值={data['threshold']}")
            continue
        if threshold <= 0 or (METRIC_UNIT[metric] == "percent" and threshold > 100):
            _fail(outcome, section.line_no, code, "threshold_out_of_range", str(threshold))
            continue

        window = WINDOW_MAP.get(data["window"].strip())
        if not window:
            _fail(outcome, section.line_no, code, "invalid_enum", f"窗口={data['window']}")
            continue
        try:
            consecutive = int(data["consecutive"].strip())
        except ValueError:
            consecutive = 0
        if consecutive < 1 or consecutive > 5:
            _fail(outcome, section.line_no, code, "invalid_enum", f"连续窗口数={data['consecutive']}")
            continue

        action = ACTION_MAP.get(data["action"].strip(), ACTION_MAP.get(data["action"].strip().lower(), ""))
        if not action:
            _fail(outcome, section.line_no, code, "invalid_enum", f"动作={data['action']}")
            continue
        severity = SEVERITY_MAP.get(data["severity"].strip(), SEVERITY_MAP.get(data["severity"].strip().lower(), ""))
        if not severity:
            _fail(outcome, section.line_no, code, "invalid_enum", f"级别={data['severity']}")
            continue

        ban_minutes: int | None = None
        if data.get("ban"):
            parsed_ban = _parse_ban_minutes(data["ban"])
            if parsed_ban is None or not (1 <= parsed_ban <= 1440):
                _fail(outcome, section.line_no, code, "invalid_enum", f"封禁会话={data['ban']}")
                continue
            if action != "block":
                outcome.ignored_fields.append({"line": section.line_no, "field": "封禁会话（告警动作不封禁）"})
            else:
                ban_minutes = parsed_ban

        seen.add(code)
        outcome.scenarios.append(
            ParsedScenario(
                code=code,
                name=name,
                dimension=dimension,
                scope_type=scope_type,
                scope_dept_codes=dept_codes_list,
                metric=metric,
                threshold=threshold,
                unit=METRIC_UNIT[metric],
                window=window,
                consecutive=consecutive,
                action=action,
                severity=severity,
                ban_minutes=ban_minutes,
                description=data.get("description"),
                raw_snippet=section.raw.strip()[:1000],
                line_no=section.line_no,
            )
        )
        outcome.pass_count += 1
    return outcome


def parse_wordlists(raw: str) -> list[dict[str, Any]]:
    """词表文件：`## WS-001 名称` + `- 词条: a,b,c`。"""
    sections, _meta = _split_sections(normalize_text(raw))
    result: list[dict[str, Any]] = []
    for section in sections:
        code, name = _section_code(section.heading)
        if not code:
            continue
        words: list[str] = []
        for _line_no, key, value in section.fields:
            if key in ("词条", "关键词", "words"):
                words.extend(_split_values(value))
        if words:
            result.append({"code": code, "name": name or code, "words": list(dict.fromkeys(words)), "raw_md": section.raw})
    return result
