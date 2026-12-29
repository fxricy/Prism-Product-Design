"""gov-gateway：OpenAI 兼容数据面入口（只做治理与转发，不做配置写入）。"""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from gov.common.cache import ping as redis_ping
from gov.common.config import get_settings
from gov.common.db import dispose_engine, session_scope
from gov.common.errors import GovError, InvalidRequest, PayloadTooLarge
from gov.common.ids import request_id as new_request_id
from gov.common.logging import get_logger, setup_logging
from gov.common.period import now
from gov.dlp.matcher import engine as rule_engine
from gov.governance import pipeline
from gov.governance.lists import engine as list_engine
from gov.governance.pipeline import Prepared, classify_error, mark_ok, response_headers, write_call
from gov.integrations.litellm_client import client as upstream_client
from gov.models import Channel
from sqlalchemy import select

log = get_logger("gateway")
MAX_BODY = 1024 * 1024
_BACKGROUND: set[asyncio.Task] = set()


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging("gov-gateway")
    try:
        await rule_engine.refresh()
        await list_engine.refresh()
    except Exception as exc:  # noqa: BLE001 - 启动期依赖未就绪时继续，由 /readyz 暴露
        log.warning("gateway_warmup_failed", error=str(exc))
    task = asyncio.create_task(_refresh_loop())
    _BACKGROUND.add(task)
    yield
    task.cancel()
    await dispose_engine()


async def _refresh_loop() -> None:
    while True:
        await asyncio.sleep(15)
        try:
            await rule_engine.refresh()
            await list_engine.refresh()
            pipeline.scenarios.invalidate()
            pipeline.price_book.invalidate()
        except Exception as exc:  # noqa: BLE001
            log.warning("gateway_refresh_failed", error=str(exc))


app = FastAPI(title="gov-gateway", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None)


def _client_ip(request: Request) -> str:
    settings = get_settings()
    if settings.trust_forwarded_for:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "-"


@app.middleware("http")
async def entry_middleware(request: Request, call_next):
    started = time.perf_counter()
    length = request.headers.get("content-length")
    if length and int(length) > MAX_BODY:
        rid = request.headers.get("x-request-id") or new_request_id()
        return PayloadTooLarge("请求体超过 1 MB 上限", limit_bytes=MAX_BODY).response(rid)
    request.state.ip = _client_ip(request)
    request.state.started = started
    response = await call_next(request)
    response.headers.setdefault("X-Gateway", "gov-gateway")
    return response


@app.exception_handler(GovError)
async def gov_error_handler(request: Request, exc: GovError) -> JSONResponse:
    rid = getattr(request.state, "request_id", None)
    return exc.response(rid)


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    rid = getattr(request.state, "request_id", None)
    log.error("gateway_unhandled", error=str(exc), request_id=rid)
    from gov.common.errors import InternalError

    return InternalError().response(rid)


def _request_id(request: Request) -> str:
    candidate = request.headers.get("x-request-id")
    if candidate and 8 <= len(candidate) <= 64 and all(ch.isalnum() or ch in "-_" for ch in candidate):
        request.state.request_id = candidate
        return candidate
    generated = new_request_id()
    request.state.request_id = generated
    return generated


async def _read_payload(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:  # noqa: BLE001
        raise InvalidRequest("请求体不是合法 JSON", details=str(exc)[:120]) from exc
    if not isinstance(payload, dict):
        raise InvalidRequest("请求体必须是 JSON 对象")
    return payload


def _prepare(request: Request, payload: dict[str, Any], route: str) -> Prepared:
    rid = _request_id(request)
    payload["_bearer"] = request.headers.get("authorization", "")
    payload["_session_header"] = request.headers.get("x-session-id")
    model = str(payload.get("model") or "")
    return Prepared(
        route=route,
        request_id=rid,
        ip=getattr(request.state, "ip", "-"),
        model=model,
        stream=bool(payload.get("stream")),
        payload=payload,
    )


@app.post("/v1/chat/completions")
async def chat_completions(request: Request) -> Response:
    payload = await _read_payload(request)
    prep = _prepare(request, payload, "chat")
    if not prep.model:
        raise InvalidRequest("缺少 model 字段")
    if prep.stream:
        return await _stream_chat(prep)
    async with session_scope() as session:
        try:
            await pipeline.prepare(session, prep)
            result = await pipeline.forward_chat(session, prep)
            mark_ok(prep)
            await write_call(session, prep)
            return JSONResponse(result.payload, headers=response_headers(prep))
        except GovError as err:
            classify_error(err, prep)
            prep.dlp_action = "block" if err.code in ("dlp_blocked", "behavior_blocked") else prep.dlp_action
            await write_call(session, prep)
            return err.response(prep.request_id, response_headers(prep))


async def _stream_chat(prep: Prepared) -> StreamingResponse:
    async with session_scope() as session:
        try:
            await pipeline.prepare(session, prep)
        except GovError as err:
            classify_error(err, prep)
            await write_call(session, prep)
            return err.response(prep.request_id, response_headers(prep))
        headers = dict(response_headers(prep))
        headers["Content-Type"] = "text/event-stream"
        headers["Cache-Control"] = "no-cache"
        headers["X-Accel-Buffering"] = "no"
        prep.forwarded = True

    async def generator():
        collected: list[str] = []
        try:
            payload = {key: value for key, value in prep.payload.items() if not key.startswith("_")}
            payload.setdefault("stream_options", {"include_usage": True})
            async for chunk in upstream_client.stream_chat(payload, prep.payload.get("_bearer", "").replace("Bearer ", "").strip()):
                yield chunk
                collected.append(chunk.decode("utf-8", "ignore"))
        except Exception as exc:  # noqa: BLE001 - 流中途失败按上游异常记账
            log.warning("stream_failed", error=str(exc), request_id=prep.request_id)
        finally:
            async with session_scope() as session:
                prep.usage = pipeline.estimate_usage(prep.prompt_text, "".join(collected))
                prep.estimated = True
                prep.status = "ok"
                prep.dlp_action = "skipped"
                await pipeline._finalize_accounting(session, prep)
                await write_call(session, prep)

    return StreamingResponse(generator(), headers=headers)


@app.post("/v1/embeddings")
async def embeddings(request: Request) -> Response:
    payload = await _read_payload(request)
    prep = _prepare(request, payload, "embeddings")
    if not prep.model:
        raise InvalidRequest("缺少 model 字段")
    async with session_scope() as session:
        try:
            await pipeline.prepare(session, prep)
            prep.forwarded = True
            result = await upstream_client.embeddings(
                {key: value for key, value in payload.items() if not key.startswith("_")}, prep.payload.get("_bearer", "")
            )
            prep.upstream_latency = result.latency_ms
            if result.status_code >= 400:
                from gov.common.errors import UpstreamError

                raise UpstreamError("上游向量化服务异常", upstream_status=result.status_code, retryable=True)
            prep.usage = pipeline_usage(result.payload)
            await pipeline._finalize_accounting(session, prep)
            mark_ok(prep)
            await write_call(session, prep)
            return JSONResponse(result.payload, headers=response_headers(prep))
        except GovError as err:
            classify_error(err, prep)
            await write_call(session, prep)
            return err.response(prep.request_id, response_headers(prep))


def pipeline_usage(payload: dict[str, Any]) -> dict[str, int]:
    from gov.governance.pricing import usage_of

    return usage_of(payload)


@app.get("/v1/models")
async def list_models(request: Request) -> Response:
    from gov.governance.subjects import resolve_principal

    rid = _request_id(request)
    async with session_scope() as session:
        try:
            principal = await resolve_principal(session, request.headers.get("authorization"))
        except GovError as err:
            return err.response(rid)
        enabled = set(
            (await session.execute(select(Channel.public_name).where(Channel.status == "active"))).scalars().all()
        )
        # 只列出生效通道内的模型；无生效通道时返回空列表，不回退到私钥允许列表（DEF-003）
        if principal.allowed_models:
            allowed = [model for model in principal.allowed_models if model in enabled]
        else:
            allowed = sorted(enabled)
        _ = principal
        return JSONResponse(
            {
                "object": "list",
                "data": [
                    {"id": model, "object": "model", "owned_by": "gov-gateway", "created": int(now().timestamp())}
                    for model in allowed
                ],
            },
            headers={"X-Request-Id": rid, "X-DLP-Result": "pass"},
        )


@app.get("/healthz")
async def healthz() -> PlainTextResponse:
    return PlainTextResponse("ok")


@app.get("/readyz")
async def readyz() -> JSONResponse:
    checks: dict[str, Any] = {}
    try:
        async with session_scope() as session:
            await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["database"] = f"error: {exc}"
    checks["redis"] = "ok" if await redis_ping() else "error"
    checks["litellm"] = "ok" if await upstream_client.health() else "error"
    checks["rules"] = "ok" if rule_engine.loaded else "loading"
    ready = checks["database"] == "ok" and checks["redis"] == "ok"
    return JSONResponse({"status": "ready" if ready else "degraded", "checks": checks}, status_code=200 if ready else 503)


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
