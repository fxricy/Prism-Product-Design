"""Redis 客户端：生产用 Redis 7；本地无 Redis 时以 fakeredis 作等价替身（GOV_REDIS_MODE=memory）。

Redis 只承载易失/可重建状态：鉴权缓存、封禁 TTL、限流计数、行为窗口、名单版本号、
管理员会话、配置版本。事实源永远是 Postgres。
"""

from __future__ import annotations

from typing import Any

from gov.common.config import get_settings

_client: Any = None
_fake_server: Any = None


async def get_redis() -> Any:
    global _client, _fake_server
    if _client is not None:
        return _client
    settings = get_settings()
    if settings.redis_mode == "memory":
        import fakeredis
        import fakeredis.aioredis as fakeredis_async

        _fake_server = fakeredis.FakeServer()
        _client = fakeredis_async.FakeRedis(server=_fake_server, decode_responses=True)
    else:
        import redis.asyncio as redis_async

        _client = redis_async.from_url(settings.redis_url, decode_responses=True)
    return _client


async def reset_redis() -> None:
    global _client
    if _client is not None:
        try:
            await _client.aclose()
        except Exception:  # noqa: BLE001 - 关闭失败不影响退出
            pass
    _client = None


async def ping() -> bool:
    try:
        client = await get_redis()
        return bool(await client.ping())
    except Exception:  # noqa: BLE001 - 就绪检查需要容错
        return False


KEY_PREFIX = {
    "auth": "auth:key:",
    "ban": "ban:",
    "ratelimit": "rl:",
    "rules": "rules:active:",
    "behavior": "bw:",
    "lists": "bw:lists",  # 名单版本号
    "admin": "admin:sess:",
}
