"""LiteLLM 客户端：密钥签发/吊销、模型热加载、健康检查与对话转发。

所有 LiteLLM 调用收敛于此（ADR-002 / 架构 3.3、3.6）。
`GOV_UPSTREAM_MODE=mock` 时为本地演示替身：不连接任何外部服务，
用于无上游凭据的离线自测（真实部署走 litellm 模式）。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, AsyncIterator

import httpx

from gov.common.config import get_settings
from gov.common.ids import api_secret
from gov.common.logging import get_logger
from gov.common.metrics import LITELLM_UP

log = get_logger("litellm")


@dataclass
class UpstreamResult:
    status_code: int
    payload: dict[str, Any]
    latency_ms: int
    retries: int = 0
    error: str | None = None


class LiteLLMClient:
    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def mock(self) -> bool:
        return self.settings.upstream_mode == "mock"

    def _headers(self, secret: str | None = None) -> dict[str, str]:
        token = secret or self.settings.litellm_master_key
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    # ---------------------------------------------------------------- 密钥
    async def generate_key(self, params: dict[str, Any]) -> dict[str, Any]:
        """返回 {secret, key_id}；mock 模式本地生成。"""
        if self.mock:
            return {"secret": api_secret(), "key_id": f"mock-{int(time.time() * 1000)}"}
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                f"{self.settings.litellm_base_url}/key/generate", json=params, headers=self._headers()
            )
            response.raise_for_status()
            data = response.json()
        return {"secret": data.get("key") or data.get("token"), "key_id": data.get("key_id") or data.get("token")}

    async def update_key(self, key_id: str, params: dict[str, Any]) -> bool:
        if self.mock:
            return True
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.post(
                    f"{self.settings.litellm_base_url}/key/update",
                    json={"key": key_id, **params},
                    headers=self._headers(),
                )
                return response.status_code < 300
        except Exception as exc:  # noqa: BLE001 - 失败降级为 sync_pending
            log.warning("litellm_update_key_failed", error=str(exc))
            return False

    async def delete_key(self, key_id: str) -> bool:
        if self.mock:
            return True
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.post(
                    f"{self.settings.litellm_base_url}/key/delete",
                    json={"keys": [key_id]},
                    headers=self._headers(),
                )
                return response.status_code < 300
        except Exception as exc:  # noqa: BLE001
            log.warning("litellm_delete_key_failed", error=str(exc))
            return False

    async def list_keys(self) -> list[dict[str, Any]]:
        if self.mock:
            return []
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.get(
                    f"{self.settings.litellm_base_url}/key/list", headers=self._headers()
                )
                response.raise_for_status()
                data = response.json()
                return data.get("keys", []) if isinstance(data, dict) else []
        except Exception as exc:  # noqa: BLE001
            log.warning("litellm_list_keys_failed", error=str(exc))
            return []

    async def upsert_model(self, model: dict[str, Any]) -> bool:
        if self.mock:
            return True
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post(
                    f"{self.settings.litellm_base_url}/model/new", json=model, headers=self._headers()
                )
                return response.status_code < 300
        except Exception as exc:  # noqa: BLE001
            log.warning("litellm_model_sync_failed", error=str(exc))
            return False

    # ---------------------------------------------------------------- 健康
    async def health(self) -> bool:
        if self.mock:
            LITELLM_UP.set(1)
            return True
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                response = await client.get(f"{self.settings.litellm_base_url}/health/liveliness")
                ok = response.status_code < 400
        except Exception:  # noqa: BLE001
            ok = False
        LITELLM_UP.set(1 if ok else 0)
        return ok

    # ---------------------------------------------------------------- 转发
    async def chat(self, payload: dict[str, Any], secret: str) -> UpstreamResult:
        started = time.perf_counter()
        if self.mock:
            return self._mock_chat(payload, started)
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                response = await client.post(
                    f"{self.settings.litellm_base_url}/v1/chat/completions",
                    json=payload,
                    headers=self._headers(secret),
                )
            latency = int((time.perf_counter() - started) * 1000)
            try:
                body = response.json()
            except json.JSONDecodeError:
                body = {"raw": response.text[:500]}
            return UpstreamResult(status_code=response.status_code, payload=body, latency_ms=latency)
        except httpx.TimeoutException:
            return UpstreamResult(504, {"error": {"message": "上游超时"}}, int((time.perf_counter() - started) * 1000), error="timeout")
        except Exception as exc:  # noqa: BLE001
            return UpstreamResult(502, {"error": {"message": str(exc)}}, int((time.perf_counter() - started) * 1000), error=str(exc))

    async def embeddings(self, payload: dict[str, Any], secret: str) -> UpstreamResult:
        started = time.perf_counter()
        if self.mock:
            inputs = payload.get("input")
            texts = inputs if isinstance(inputs, list) else [inputs or ""]
            tokens = sum(max(1, len(str(text)) // 4) for text in texts)
            return UpstreamResult(
                status_code=200,
                payload={
                    "object": "list",
                    "model": payload.get("model"),
                    "data": [{"object": "embedding", "index": i, "embedding": [0.01] * 8} for i, _ in enumerate(texts)],
                    "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
                },
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                response = await client.post(
                    f"{self.settings.litellm_base_url}/v1/embeddings", json=payload, headers=self._headers(secret)
                )
            return UpstreamResult(
                status_code=response.status_code,
                payload=response.json(),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            return UpstreamResult(502, {"error": {"message": str(exc)}}, 0, error=str(exc))

    async def stream_chat(self, payload: dict[str, Any], secret: str) -> AsyncIterator[bytes]:
        if self.mock:
            for chunk in self._mock_stream(payload):
                yield chunk
            return
        headers = self._headers(secret)
        async with httpx.AsyncClient(timeout=120) as client:
            async with client.stream(
                "POST", f"{self.settings.litellm_base_url}/v1/chat/completions", json=payload, headers=headers
            ) as response:
                async for chunk in response.aiter_raw():
                    yield chunk

    # ---------------------------------------------------------------- mock
    def _mock_chat(self, payload: dict[str, Any], started: float) -> UpstreamResult:
        time.sleep(self.settings.mock_latency_ms / 1000)
        messages = payload.get("messages") or []
        prompt_text = "\n".join(str(item.get("content", "")) for item in messages)
        reply = "【演示上游】已收到请求，本条回复由 gov-gateway 的 mock 上游生成。"
        marker = "__echo__:"
        b64_marker = "__echo_b64__:"
        if b64_marker in prompt_text:
            import base64

            try:
                reply = base64.b64decode(prompt_text.split(b64_marker, 1)[1].strip()).decode("utf-8")[:400]
            except Exception:  # noqa: BLE001
                reply = "【演示上游】base64 参数解析失败"
        elif marker in prompt_text:
            reply = prompt_text.split(marker, 1)[1].strip()[:400] or reply
        if payload.get("mock_error"):
            return UpstreamResult(500, {"error": {"message": "mock upstream error"}}, 0, error="mock_error")
        prompt_tokens = max(1, len(prompt_text) // 4)
        completion_tokens = max(1, len(reply) // 4)
        body = {
            "id": f"chatcmpl-mock-{int(time.time() * 1000)}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": payload.get("model"),
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": reply},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
                "prompt_tokens_details": {"cached_tokens": int(prompt_tokens * 0.2)},
            },
        }
        return UpstreamResult(200, body, int((time.perf_counter() - started) * 1000))

    def _mock_stream(self, payload: dict[str, Any]) -> list[bytes]:
        model = payload.get("model", "mock")
        chunks = ["【演示上游】", "流式响应", "：出向内容检测本期跳过。"]
        frames: list[bytes] = []
        for index, text in enumerate(chunks):
            data = {
                "id": "chatcmpl-mock-stream",
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "model": model,
                "choices": [{"index": 0, "delta": {"content": text} if index else {"role": "assistant", "content": text}}],
            }
            frames.append(f"data: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
        frames.append(b"data: [DONE]\n\n")
        return frames


client = LiteLLMClient()
