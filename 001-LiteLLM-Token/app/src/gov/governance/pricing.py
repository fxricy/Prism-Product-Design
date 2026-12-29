"""价目版本与成本复算（ADR-012：任选 20 条误差 0）。"""

from __future__ import annotations

import time
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gov.models import PriceItem, PriceVersion

QUANT = Decimal("0.000001")


@dataclass
class PriceEntry:
    model: str
    input_per_1m: Decimal
    output_per_1m: Decimal
    cache_per_1m: Decimal

    def snapshot(self) -> dict[str, float]:
        return {
            "input_per_1m": float(self.input_per_1m),
            "output_per_1m": float(self.output_per_1m),
            "cache_per_1m": float(self.cache_per_1m),
        }


@dataclass
class PriceBookSnapshot:
    version_id: str
    version_no: int
    currency: str
    items: dict[str, PriceEntry]


class PriceBook:
    def __init__(self, ttl: float = 60.0) -> None:
        self._snapshot: PriceBookSnapshot | None = None
        self._loaded_at = 0.0
        self._ttl = ttl

    async def current(self, session: AsyncSession) -> PriceBookSnapshot | None:
        if self._snapshot is not None and (time.time() - self._loaded_at) < self._ttl:
            return self._snapshot
        version = (
            await session.execute(
                select(PriceVersion).where(PriceVersion.status == "active").order_by(PriceVersion.version_no.desc()).limit(1)
            )
        ).scalar_one_or_none()
        if version is None:
            return None
        rows = (await session.execute(select(PriceItem).where(PriceItem.version_id == version.id))).scalars().all()
        items = {
            row.model: PriceEntry(
                model=row.model,
                input_per_1m=Decimal(row.input_per_1m),
                output_per_1m=Decimal(row.output_per_1m),
                cache_per_1m=Decimal(row.cache_per_1m),
            )
            for row in rows
        }
        self._snapshot = PriceBookSnapshot(
            version_id=str(version.id), version_no=version.version_no, currency=version.currency, items=items
        )
        self._loaded_at = time.time()
        return self._snapshot

    def invalidate(self) -> None:
        self._snapshot = None
        self._loaded_at = 0.0


book = PriceBook()


def compute_cost(
    entry: PriceEntry | None,
    prompt_tokens: int,
    completion_tokens: int,
    cached_tokens: int,
) -> Decimal:
    if entry is None:
        return Decimal(0)
    million = Decimal(1_000_000)
    cost = (
        Decimal(prompt_tokens) / million * entry.input_per_1m
        + Decimal(completion_tokens) / million * entry.output_per_1m
        + Decimal(cached_tokens) / million * entry.cache_per_1m
    )
    return cost.quantize(QUANT, rounding=ROUND_HALF_UP)


def usage_of(payload: dict[str, Any]) -> dict[str, int]:
    usage = payload.get("usage") or {}
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or usage.get("cached_tokens") or 0)
    total = int(usage.get("total_tokens") or (prompt + completion))
    return {"prompt_tokens": prompt, "completion_tokens": completion, "cached_tokens": cached, "total_tokens": total}


def estimate_usage(prompt_text: str, completion_text: str) -> dict[str, int]:
    prompt = max(1, len(prompt_text) // 4)
    completion = max(1, len(completion_text) // 4)
    return {"prompt_tokens": prompt, "completion_tokens": completion, "cached_tokens": 0, "total_tokens": prompt + completion}
