"""行为引擎：分钟桶窗口统计 + 连续窗口判定 + 多场景冲突（架构第 9 章）。

窗口键：`bw:{scenario_id}:{dim_value}`（hash），field=`{epoch_minute}:{kind}`
kind ∈ req/fail/off/cost/hs；TTL = 窗口长度 + 10 分钟（day 窗口 3 天）。
连续窗口：`bsc:ok:{scene}:{dim}`（zset，score=win_index）、
`bsc:fired:{scene}:{dim}:{win_index}`（该窗口只触发一次）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from gov.common.cache import get_redis
from gov.common.period import day_start, epoch_minute, is_off_hours, window_seconds

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
ACTION_ORDER = {"block": 0, "alert": 1}


@dataclass
class BehaviorHit:
    scenario_id: str
    code: str
    name: str
    dimension: str
    metric: str
    unit: str
    value: float
    threshold: float
    window: str
    action: str
    severity: str
    ban_minutes: int | None
    dim_value: str
    priority: int
    also_hit: list[dict[str, Any]] = field(default_factory=list)

    def as_detail(self) -> dict[str, Any]:
        return {
            "engine": "behavior",
            "scenario_code": self.code,
            "scenario_name": self.name,
            "dimension": self.dimension,
            "dimension_value": self.dim_value,
            "metric": self.metric,
            "value": round(self.value, 4),
            "threshold": self.threshold,
            "window": self.window,
            "also_hit": self.also_hit,
        }


class BehaviorEngine:
    def __init__(self) -> None:
        self._baseline_cache: dict[tuple[str, str], tuple[float, float]] = {}

    # ------------------------------------------------------------------ 维度值
    @staticmethod
    def dim_value(scenario_dimension: str, ctx: dict[str, Any]) -> str | None:
        mapping = {
            "member": ctx.get("member_id"),
            "key": ctx.get("key_id"),
            "dept": ctx.get("dept_code"),
            "model": ctx.get("model"),
            "ip": ctx.get("ip"),
            "session": ctx.get("session_id"),
        }
        value = mapping.get(scenario_dimension)
        return str(value) if value else None

    def _in_scope(self, scenario: dict[str, Any], ctx: dict[str, Any]) -> bool:
        if scenario.get("scope_type", "all") == "all":
            return True
        scope = scenario.get("scope_dept_codes") or []
        return bool(scope) and ctx.get("dept_code") in scope

    # -------------------------------------------------------------- 窗口记账
    async def record(
        self,
        ctx: dict[str, Any],
        scenarios: list[dict[str, Any]],
        cost: float = 0.0,
        failed: bool = False,
    ) -> list[BehaviorHit]:
        """记录本次请求并判定；返回命中的场景（已按最严/优先排序）。"""
        if not scenarios:
            return []
        redis = await get_redis()
        minute = epoch_minute()
        off = is_off_hours()
        tier = ctx.get("model_tier") or "standard"
        hits: list[BehaviorHit] = []

        for scenario in scenarios:
            if not scenario.get("enabled", True):
                continue
            if not self._in_scope(scenario, ctx):
                continue
            dim_value = self.dim_value(scenario["dimension"], ctx)
            if not dim_value:
                continue
            window = scenario["window"]
            seconds = window_seconds(window)
            key = f"bw:{scenario['id']}:{dim_value}"
            last_tier_key = f"bw:lasttier:{scenario['dimension']}:{dim_value}"
            previous_tier = await redis.get(last_tier_key)
            switch = 1 if (tier == "high" and previous_tier not in (None, "high")) else 0
            pipe = redis.pipeline()
            pipe.hincrby(key, f"{minute}:req", 1)
            if failed:
                pipe.hincrby(key, f"{minute}:fail", 1)
            if off:
                pipe.hincrby(key, f"{minute}:off", 1)
            if cost:
                pipe.hincrbyfloat(key, f"{minute}:cost", round(float(cost), 6))
            if switch:
                pipe.hincrby(key, f"{minute}:hs", switch)
            pipe.expire(key, seconds + (3 * 86400 if window == "day" else 600))
            pipe.set(last_tier_key, tier, ex=86400)
            await pipe.execute()

            buckets = await redis.hgetall(key)
            value = self._compute_metric(
                scenario["metric"], buckets, window, minute, dim_value, scenario.get("baseline_days", 7)
            )
            if value is None:
                continue
            threshold = float(scenario["threshold"])
            # 阈值边界按需求 9.1 C-1「第 61 次起阻断」：超过阈值才触发（DEF-010）
            if value <= threshold:
                continue
            if not await self._window_reached(scenario, dim_value, window):
                continue
            hits.append(
                BehaviorHit(
                    scenario_id=str(scenario["id"]),
                    code=scenario["code"],
                    name=scenario["name"],
                    dimension=scenario["dimension"],
                    metric=scenario["metric"],
                    unit=scenario.get("unit", "count"),
                    value=value,
                    threshold=threshold,
                    window=window,
                    action=scenario["action"],
                    severity=scenario.get("severity", "medium"),
                    ban_minutes=scenario.get("ban_minutes"),
                    dim_value=dim_value,
                    priority=int(scenario.get("priority", 100)),
                )
            )
        if not hits:
            return []
        return self._resolve_conflict(hits)

    # -------------------------------------------------------------- 成本回填
    async def add_cost(self, ctx: dict[str, Any], scenarios: list[dict[str, Any]], cost: float) -> None:
        """响应结束后回填 window_cost（不重复计请求数）。"""
        if not cost or not scenarios:
            return
        redis = await get_redis()
        minute = epoch_minute()
        for scenario in scenarios:
            if not scenario.get("enabled", True) or not self._in_scope(scenario, ctx):
                continue
            dim_value = self.dim_value(scenario["dimension"], ctx)
            if not dim_value:
                continue
            seconds = window_seconds(scenario["window"])
            key = f"bw:{scenario['id']}:{dim_value}"
            pipe = redis.pipeline()
            pipe.hincrbyfloat(key, f"{minute}:cost", round(float(cost), 6))
            pipe.expire(key, seconds + (3 * 86400 if scenario["window"] == "day" else 600))
            await pipe.execute()

    # ------------------------------------------------------------ 指标计算
    def _compute_metric(
        self,
        metric: str,
        buckets: dict[str, str],
        window: str,
        minute: int,
        dim_value: str,
        baseline_days: int,
    ) -> float | None:
        seconds = window_seconds(window)
        span = seconds // 60
        if window == "day":
            start_minute = int(day_start().timestamp() // 60)
        else:
            start_minute = minute - span + 1
        totals = {"req": 0.0, "fail": 0.0, "off": 0.0, "cost": 0.0, "hs": 0.0}
        for field_name, raw in buckets.items():
            try:
                bucket_minute, kind = field_name.split(":", 1)
                bucket = int(bucket_minute)
            except ValueError:
                continue
            if bucket < start_minute or bucket > minute:
                continue
            if kind not in totals:
                continue
            try:
                totals[kind] += float(raw)
            except ValueError:
                continue
        if metric == "request_count":
            return totals["req"]
        if metric == "window_cost":
            return totals["cost"]
        if metric == "failure_rate":
            return (totals["fail"] / totals["req"] * 100) if totals["req"] else 0.0
        if metric == "off_hours_ratio":
            return (totals["off"] / totals["req"] * 100) if totals["req"] else 0.0
        if metric == "model_switch_count":
            return totals["hs"]
        if metric == "volume_vs_baseline":
            expected = self._expected_for_window(dim_value, window, baseline_days)
            if expected is None:
                return None
            return totals["req"] / max(expected, 1.0)
        return None

    def _expected_for_window(self, dim_value: str, window: str, baseline_days: int) -> float | None:
        """基线期望值：日均 × 窗口占比；数据不足 7 天返回 None（不触发）。"""
        daily = self._baseline_cache.get((dim_value, int(baseline_days)))
        if daily is None:
            daily = self._baseline_cache.get((dim_value, 7))
        if daily is None:
            return None
        minutes = window_seconds(window) / 60
        return daily * (minutes / 1440)

    def set_baseline(self, dim_value: str, daily_avg: float, days: int = 7) -> None:
        self._baseline_cache[(dim_value, int(days))] = float(daily_avg)

    def has_baseline(self, dim_value: str) -> bool:
        return any(key[0] == dim_value for key in self._baseline_cache)

    # ---------------------------------------------------------- 连续窗口判定
    async def _window_reached(self, scenario: dict[str, Any], dim_value: str, window: str) -> bool:
        redis = await get_redis()
        seconds = window_seconds(window)
        consecutive = max(1, int(scenario.get("consecutive", 1)))
        current = int(day_start().timestamp() // seconds) if window == "day" else int(datetime.now().timestamp() // seconds)
        ok_key = f"bsc:ok:{scenario['id']}:{dim_value}"
        pipe = redis.pipeline()
        pipe.zadd(ok_key, {str(current): current})
        pipe.zremrangebyscore(ok_key, "-inf", current - consecutive - 2)
        pipe.expire(ok_key, seconds * (consecutive + 3))
        await pipe.execute()
        scores = await redis.zrange(ok_key, 0, -1, withscores=True)
        present = {int(score) for _member, score in scores}
        needed = {current - offset for offset in range(consecutive)}
        if not needed <= present:
            return False
        fired_key = f"bsc:fired:{scenario['id']}:{dim_value}:{current}"
        if not await redis.set(fired_key, "1", nx=True, ex=seconds):
            return False
        return True

    # ------------------------------------------------------------ 冲突裁决
    def _resolve_conflict(self, hits: list[BehaviorHit]) -> list[BehaviorHit]:
        ordered = sorted(
            hits,
            key=lambda h: (ACTION_ORDER.get(h.action, 9), h.priority, SEVERITY_ORDER.get(h.severity, 9), h.code),
        )
        primary = ordered[0]
        primary.also_hit = [
            {"code": item.code, "name": item.name, "action": item.action, "metric": item.metric, "value": round(item.value, 4)}
            for item in ordered[1:]
        ]
        return [primary]


engine = BehaviorEngine()
