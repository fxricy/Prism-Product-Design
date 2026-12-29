"""配置加载：环境变量（部署参数）> config.yaml（初始化/应急）> 内置默认值。

界面可改项存 DB `config_items`（source=ui/file/default），优先级高于文件，
由 `gov.common.config_store` 负责读取与合并（ADR-010）。
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[3]  # .../app


def _env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name, default)).expanduser()


class Settings(BaseSettings):
    """部署参数：来自 .env / 环境变量，界面不可改。"""

    model_config = SettingsConfigDict(env_prefix="GOV_", extra="ignore")

    app_name: str = "001-LiteLLM-Token"
    timezone: str = "Asia/Shanghai"
    console_port: int = 8080
    gateway_port: int = 4000

    # 数据通道
    database_url: str = "postgresql+asyncpg://gov:gov@localhost:5432/gov"
    redis_url: str = "redis://localhost:6379/0"
    redis_mode: str = "redis"  # redis | memory（本地无 Redis 时的等价替身）

    # LiteLLM 与上游
    litellm_base_url: str = "http://litellm:4001"
    litellm_master_key: str = "sk-gov-master-change-me"
    upstream_mode: str = "litellm"  # litellm | mock（无上游凭据时的演示替身）
    gateway_base_url: str = "http://localhost:4000/v1"

    # 安全
    secret_key: str = "dev-secret-key-change-me-please-32bytes"
    kek: str = ""  # 32 字节 base64/hex；为空时由 secret_key 派生（仅 demo）
    admin_username: str = "admin"
    admin_password: str = ""
    session_cookie_name: str = "gov_session"
    cookie_secure: bool = False

    # 运行
    env_label: str = "demo"
    config_file: str = str(BASE_DIR / "deploy/config/config.yaml")
    static_dir: str = str(BASE_DIR / "web/dist")
    log_level: str = "INFO"
    trust_forwarded_for: bool = True
    mock_latency_ms: int = 120

    def file_config(self) -> dict[str, Any]:
        path = Path(self.config_file)
        if not path.exists():
            return {}
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


@lru_cache
def get_settings() -> Settings:
    return Settings()


def file_value(cfg: dict[str, Any], dotted: str, default: Any = None) -> Any:
    node: Any = cfg
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


class RuntimeConfig:
    """部署级运行参数（只读展示，界面不可改：ADR-010 12.1）。"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._cfg = self.settings.file_config()

    def get(self, dotted: str, default: Any) -> Any:
        return file_value(self._cfg, dotted, default)

    @property
    def retention_calls_days(self) -> int:
        return int(self.get("retention.calls_days", 180))

    @property
    def retention_events_days(self) -> int:
        return int(self.get("retention.events_days", 180))

    @property
    def retention_audit_days(self) -> int:
        return int(self.get("retention.audit_days", 365))

    @property
    def dlp_scan_max_bytes(self) -> int:
        return int(self.get("dlp.scan_max_bytes", 131072))

    @property
    def dlp_timeout_ms(self) -> int:
        return int(self.get("dlp.timeout_ms", 2000))

    @property
    def dlp_regex_timeout_ms(self) -> int:
        return int(self.get("dlp.regex_timeout_ms", 100))

    @property
    def dlp_fail_mode(self) -> str:
        return str(self.get("dlp.fail_mode", "open"))

    @property
    def session_default_ban_minutes(self) -> int:
        return int(self.get("session.default_ban_minutes", 30))

    @property
    def session_fingerprint_ban_minutes(self) -> int:
        return int(self.get("session.fingerprint_ban_minutes", 15))

    @property
    def session_idle_timeout_minutes(self) -> int:
        return int(self.get("session.idle_timeout_minutes", 30))

    @property
    def work_hours(self) -> tuple[int, int]:
        raw = str(self.get("behavior.work_hours", "09:00-19:00"))
        start, _, end = raw.partition("-")
        return int(start.split(":")[0]), int(end.split(":")[0])

    @property
    def work_days(self) -> set[int]:
        raw = str(self.get("behavior.work_days", "1-5"))
        start, _, end = raw.partition("-")
        return set(range(int(start), int(end) + 1))

    @property
    def quota_default_unit(self) -> str:
        return str(self.get("quota.default_unit", "token"))


@lru_cache
def get_runtime_config() -> RuntimeConfig:
    return RuntimeConfig()


__all__ = [
    "Settings",
    "RuntimeConfig",
    "get_settings",
    "get_runtime_config",
    "file_value",
    "BASE_DIR",
    "Field",
]
