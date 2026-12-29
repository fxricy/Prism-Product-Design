"""限流：网关侧 RPM 快速校验（LiteLLM 侧另有原生 RPM/TPM 兜底）。"""

from __future__ import annotations

from gov.common.cache import get_redis
from gov.common.errors import RateLimited
from gov.common.period import epoch_minute


async def check_rpm(key_id: str, rpm: int) -> int:
    if not rpm or rpm <= 0:
        return 0
    redis = await get_redis()
    key = f"rl:rpm:{key_id}:{epoch_minute()}"
    try:
        pipe = redis.pipeline()
        pipe.incr(key)
        pipe.expire(key, 120)
        count, _ = await pipe.execute()
    except Exception:  # noqa: BLE001 - Redis 不可用时放行，由 LiteLLM 兜底
        return 0
    if int(count) > rpm:
        retry_after = 60 - int(__import__("time").time()) % 60
        raise RateLimited(
            f"已超过私钥限流 {rpm} 次/分钟",
            limit_type="rpm",
            retry_after=retry_after,
            rpm=rpm,
        )
    return rpm - int(count)
