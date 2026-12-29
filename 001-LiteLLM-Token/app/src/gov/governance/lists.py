"""黑白名单：进程内全量缓存 + 30 秒兜底刷新（架构第 11 章）。"""

from __future__ import annotations

import ipaddress
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from gov.common.db import session_scope
from gov.common.period import now
from gov.models import ListEntry


@dataclass
class ListHit:
    side: str
    entry_no: str
    object_type: str
    object_value: str
    reason: str
    entry_id: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "side": self.side,
            "entry_no": self.entry_no,
            "object_type": self.object_type,
            "object_value": self.object_value,
            "reason": self.reason,
        }


class ListEngine:
    def __init__(self) -> None:
        self._loaded_at: float = 0.0
        self._black_ips: list[tuple[Any, ListHit]] = []
        self._black_accounts: dict[str, ListHit] = {}
        self._black_depts: dict[str, ListHit] = {}
        self._white_ips: list[tuple[Any, ListHit]] = []
        self._white_accounts: dict[str, ListHit] = {}
        self._white_depts: dict[str, ListHit] = {}

    async def refresh(self) -> None:
        async with session_scope() as session:
            rows = (
                await session.execute(
                    select(ListEntry).where(
                        ListEntry.status == "active",
                    )
                )
            ).scalars().all()
        current = now()
        black_ips: list[tuple[Any, ListHit]] = []
        black_accounts: dict[str, ListHit] = {}
        black_depts: dict[str, ListHit] = {}
        white_ips: list[tuple[Any, ListHit]] = []
        white_accounts: dict[str, ListHit] = {}
        white_depts: dict[str, ListHit] = {}
        for row in rows:
            if row.expires_at is not None and row.expires_at <= current:
                continue
            hit = ListHit(
                side=row.side,
                entry_no=row.entry_no,
                object_type=row.object_type,
                object_value=row.object_value,
                reason=row.reason,
                entry_id=str(row.id),
            )
            if row.object_type == "ip":
                try:
                    network = ipaddress.ip_network(row.object_value, strict=False)
                except ValueError:
                    continue
                (black_ips if row.side == "block" else white_ips).append((network, hit))
            elif row.object_type == "account":
                target = black_accounts if row.side == "block" else white_accounts
                target[row.object_value.strip().lower()] = hit
            elif row.object_type == "dept":
                target = black_depts if row.side == "block" else white_depts
                target[row.object_value.strip().upper()] = hit
        self._black_ips, self._white_ips = black_ips, white_ips
        self._black_accounts, self._white_accounts = black_accounts, white_accounts
        self._black_depts, self._white_depts = black_depts, white_depts
        self._loaded_at = time.time()

    def stale(self, ttl: float = 5.0) -> bool:
        return (time.time() - self._loaded_at) > ttl

    async def ensure(self) -> None:
        if self.stale():
            await self.refresh()

    @staticmethod
    def _match_ip(networks: list[tuple[Any, ListHit]], ip: str | None) -> ListHit | None:
        if not ip:
            return None
        try:
            address = ipaddress.ip_address(ip)
        except ValueError:
            return None
        for network, hit in networks:
            if address in network:
                return hit
        return None

    async def check(self, ip: str | None, account: str | None, dept_code: str | None, aliases: list[str] | None = None) -> tuple[ListHit | None, ListHit | None]:
        """返回 (黑名单命中, 白名单命中)；黑名单优先（D-3）。"""
        await self.ensure()
        account_keys = [value.strip().lower() for value in ([account] if account else []) + list(aliases or []) if value]
        black = self._match_ip(self._black_ips, ip)
        if black is None:
            for key in account_keys:
                if key in self._black_accounts:
                    black = self._black_accounts[key]
                    break
        if black is None and dept_code:
            black = self._black_depts.get(dept_code.upper())
        if black is not None:
            return black, None
        white = self._match_ip(self._white_ips, ip)
        if white is None:
            for key in account_keys:
                if key in self._white_accounts:
                    white = self._white_accounts[key]
                    break
        if white is None and dept_code:
            white = self._white_depts.get(dept_code.upper())
        return None, white


engine = ListEngine()
