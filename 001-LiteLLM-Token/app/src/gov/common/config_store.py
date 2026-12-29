"""配置项（DB 优先，文件初始化/应急，默认兜底）—— ADR-010 与架构第 12 章。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gov.common.config import get_runtime_config, get_settings
from gov.common.period import now
from gov.models import ConfigItem

# key -> (默认值, 类型, 是否需重启, 只读)
SPEC: dict[str, tuple[Any, str, bool, bool]] = {
    "notify.inapp_enabled": (True, "bool", False, False),
    "notify.min_severity": ("high", "enum", False, False),
    "notify.digest": ("realtime", "enum", False, False),
    "notify.recipients": ([], "string[]", False, False),
    "notify.channels": ({"inapp": True, "email": False, "webhook": False}, "object", False, True),
    "session.idle_timeout_minutes": (30, "int", False, False),
    "quota.default_unit": ("token", "enum", False, False),
    "quota.period": ("calendar_month", "enum", False, True),
    "retention.days": (180, "int", False, True),
    "dlp.fail_mode": ("open", "enum", False, False),
    "dlp.timeout_ms": (2000, "int", False, True),
    "env.label": ("demo", "enum", False, False),
    "gateway.base_url": ("", "string", False, True),
}

FILE_MAP = {
    "notify.min_severity": "notify.min_severity",
    "session.idle_timeout_minutes": "session.idle_timeout_minutes",
    "quota.default_unit": "quota.default_unit",
    "retention.days": "retention.calls_days",
    "dlp.fail_mode": "dlp.fail_mode",
    "dlp.timeout_ms": "dlp.timeout_ms",
    "env.label": "server.env_label",
}


def _file_or_default(key: str) -> tuple[Any, str]:
    default, _type, _restart, _readonly = SPEC[key]
    runtime = get_runtime_config()
    dotted = FILE_MAP.get(key)
    if dotted:
        value = runtime.get(dotted, default)
        if value != default:
            return value, "file"
    return default, "default"


async def ensure_seeded(session: AsyncSession) -> None:
    rows = {row.key: row for row in (await session.execute(select(ConfigItem))).scalars().all()}
    changed = False
    for key, (default, value_type, need_restart, _readonly) in SPEC.items():
        if key in rows:
            continue
        value, source = _file_or_default(key)
        if key == "gateway.base_url":
            value, source = get_settings().gateway_base_url, "file"
        session.add(
            ConfigItem(
                key=key,
                value={"v": value},
                value_type=value_type,
                source=source,
                need_restart=need_restart,
                updated_by="system",
                updated_at=now(),
            )
        )
        changed = True
    if changed:
        await session.flush()


async def load_all(session: AsyncSession) -> dict[str, dict[str, Any]]:
    """返回 {key: {value, source, value_type, readonly, need_restart}}。"""
    rows = {row.key: row for row in (await session.execute(select(ConfigItem))).scalars().all()}
    result: dict[str, dict[str, Any]] = {}
    for key, (default, value_type, need_restart, readonly) in SPEC.items():
        row = rows.get(key)
        if row is None:
            value, source = _file_or_default(key)
        else:
            value, source = row.value.get("v"), row.source
            if source == "default":
                file_value, file_source = _file_or_default(key)
                if file_source == "file":
                    value, source = file_value, "file"
        result[key] = {
            "value": value,
            "source": source,
            "value_type": value_type,
            "readonly": readonly,
            "need_restart": need_restart,
            "default": default,
        }
    return result


async def get_value(session: AsyncSession, key: str, fallback: Any = None) -> Any:
    data = await load_all(session)
    if key in data:
        return data[key]["value"]
    return fallback


async def save_values(session: AsyncSession, updates: dict[str, Any], actor: str = "admin") -> list[dict[str, Any]]:
    """写入界面配置，返回变更明细（供审计）。"""
    rows = {row.key: row for row in (await session.execute(select(ConfigItem))).scalars().all()}
    changes: list[dict[str, Any]] = []
    for key, new_value in updates.items():
        if key not in SPEC:
            continue
        default, value_type, need_restart, readonly = SPEC[key]
        if readonly:
            continue
        row = rows.get(key)
        old_value = row.value.get("v") if row else _file_or_default(key)[0]
        if row is None:
            row = ConfigItem(
                key=key,
                value={"v": new_value},
                value_type=value_type,
                source="ui",
                need_restart=need_restart,
                updated_by=actor,
                updated_at=now(),
            )
            session.add(row)
        else:
            row.value = {"v": new_value}
            row.source = "ui"
            row.updated_by = actor
            row.updated_at = now()
        if old_value != new_value:
            changes.append({"key": key, "before": old_value, "after": new_value})
    await session.flush()
    return changes
