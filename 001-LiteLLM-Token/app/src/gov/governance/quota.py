"""两级额度：先私钥、后部门；任一不足即 429（ADR-008）。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gov.common.errors import QuotaDept, QuotaKey
from gov.common.metrics import QUOTA_DENIALS
from gov.common.period import iso, period_of, period_reset_at
from gov.models import ApiKey, Department


@dataclass
class QuotaState:
    key_used: float
    key_limit: float
    key_unit: str
    dept_used: float
    dept_limit: float
    dept_unit: str
    period: str

    @property
    def key_remaining(self) -> float:
        return max(0.0, self.key_limit - self.key_used)

    @property
    def dept_remaining(self) -> float:
        return max(0.0, self.dept_limit - self.dept_used)


def _roll_period(api_key: ApiKey, dept: Department) -> bool:
    """跨账期惰性重置（period 为幂等键）。"""
    current = period_of()
    changed = False
    if (api_key.period or "") != current:
        api_key.period = current
        api_key.quota_used = Decimal(0)
        if api_key.status == "exhausted":
            api_key.status = "active"
        changed = True
    if (dept.period or "") != current:
        dept.period = current
        dept.budget_used = Decimal(0)
        changed = True
    return changed


async def load_state(session: AsyncSession, key_id: str, dept_id: str) -> QuotaState:
    api_key = await session.get(ApiKey, key_id)
    dept = await session.get(Department, dept_id)
    assert api_key is not None and dept is not None
    if _roll_period(api_key, dept):
        await session.flush()
    return QuotaState(
        key_used=float(api_key.quota_used),
        key_limit=float(api_key.quota_limit),
        key_unit=api_key.quota_unit,
        dept_used=float(dept.budget_used),
        dept_limit=float(dept.monthly_budget),
        dept_unit=dept.budget_unit,
        period=api_key.period,
    )


async def check(session: AsyncSession, key_id: str, dept_id: str, key_alias: str, dept_name: str) -> QuotaState:
    state = await load_state(session, key_id, dept_id)
    reset_at = iso(period_reset_at(state.period))
    if state.key_limit > 0 and state.key_used >= state.key_limit:
        QUOTA_DENIALS.labels(quota_type="key").inc()
        raise QuotaKey(
            "私钥本月配额已用尽，请续期或提额",
            quota_type="key",
            key=key_alias,
            quota_used=round(state.key_used, 2),
            quota_total=round(state.key_limit, 2),
            quota_unit=state.key_unit,
            remaining=0,
            reset_at=reset_at,
        )
    if state.dept_limit > 0 and state.dept_used >= state.dept_limit:
        QUOTA_DENIALS.labels(quota_type="dept").inc()
        raise QuotaDept(
            "所属部门本月总额已用尽，请联系管理员调整部门总额",
            quota_type="dept",
            dept=dept_name,
            key=key_alias,
            dept_used=round(state.dept_used, 2),
            dept_total=round(state.dept_limit, 2),
            quota_unit=state.dept_unit,
            reset_at=reset_at,
        )
    return state


async def consume(
    session: AsyncSession,
    *,
    key_id: str,
    dept_id: str,
    tokens: int = 0,
    requests: int = 1,
    cost: float = 0.0,
) -> tuple[float, float]:
    """按单位累加用量；返回 (私钥已用, 部门已用)。"""
    api_key = (
        await session.execute(select(ApiKey).where(ApiKey.id == key_id).with_for_update())
    ).scalar_one_or_none()
    dept = (
        await session.execute(select(Department).where(Department.id == dept_id).with_for_update())
    ).scalar_one_or_none()
    if api_key is None or dept is None:
        return 0.0, 0.0
    _roll_period(api_key, dept)
    key_delta = Decimal(tokens if api_key.quota_unit == "token" else requests)
    dept_delta = Decimal(tokens if dept.budget_unit == "token" else requests)
    api_key.quota_used = Decimal(api_key.quota_used) + key_delta
    dept.budget_used = Decimal(dept.budget_used) + dept_delta
    if api_key.quota_limit and api_key.quota_used >= api_key.quota_limit:
        api_key.status = "exhausted"
    await session.flush()
    return float(api_key.quota_used), float(dept.budget_used)
