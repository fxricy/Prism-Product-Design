"""时间、账期与工作时段（统一 Asia/Shanghai 口径）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from gov.common.config import get_runtime_config

TZ = ZoneInfo("Asia/Shanghai")
UTC = timezone.utc


def now() -> datetime:
    return datetime.now(tz=TZ)


def to_local(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(TZ)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return to_local(dt).isoformat(timespec="seconds")


def period_of(dt: datetime | None = None) -> str:
    return to_local(dt or now()).strftime("%Y-%m")


def period_reset_at(period: str | None = None) -> datetime:
    """账期结束（下月 1 日 00:00 +08）。"""
    p = period or period_of()
    year, month = (int(x) for x in p.split("-"))
    if month == 12:
        year, month = year + 1, 1
    else:
        month += 1
    return datetime(year, month, 1, tzinfo=TZ)


def prev_period(period: str) -> str:
    year, month = (int(x) for x in period.split("-"))
    return f"{year - 1}-12" if month == 1 else f"{year}-{month - 1:02d}"


def day_start(dt: datetime | None = None) -> datetime:
    return to_local(dt or now()).replace(hour=0, minute=0, second=0, microsecond=0)


def is_off_hours(dt: datetime | None = None) -> bool:
    cfg = get_runtime_config()
    local = to_local(dt or now())
    start, end = cfg.work_hours
    return local.isoweekday() not in cfg.work_days or not (start <= local.hour < end)


def epoch_minute(dt: datetime | None = None) -> int:
    return int((dt or now()).timestamp() // 60)


def window_seconds(window: str) -> int:
    table = {"10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "day": 86400}
    return table[window]


def days_ago(days: int) -> datetime:
    return now() - timedelta(days=days)
