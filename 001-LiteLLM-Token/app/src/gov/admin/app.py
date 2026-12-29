"""gov-admin：控制面 API + Vue 控制台静态资源同源托管（ADR-011）。"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from gov.admin import auth as admin_auth
from gov.admin import routes_console, routes_protect
from gov.common.cache import ping as redis_ping
from gov.common.config import get_settings
from gov.common.db import dispose_engine, session_scope
from gov.common.errors import GovError
from gov.common.logging import setup_logging
from gov.integrations.litellm_client import client as litellm


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging("gov-admin")
    yield
    await dispose_engine()


app = FastAPI(title="gov-admin", version="0.1.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")

app.include_router(routes_console.router)
app.include_router(routes_protect.router)


@app.exception_handler(GovError)
async def gov_error_handler(request: Request, exc: GovError) -> JSONResponse:
    return JSONResponse(status_code=exc.http_status, content=exc.body())


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    from gov.common.errors import InternalError
    from gov.common.logging import get_logger

    get_logger("admin").error("admin_unhandled", error=str(exc), path=request.url.path)
    return JSONResponse(status_code=500, content=InternalError().body())


@app.get("/healthz")
async def healthz() -> PlainTextResponse:
    return PlainTextResponse("ok")


@app.get("/readyz")
async def readyz() -> JSONResponse:
    checks: dict[str, str] = {}
    try:
        async with session_scope() as session:
            await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["database"] = f"error: {exc}"
    checks["redis"] = "ok" if await redis_ping() else "error"
    checks["litellm"] = "ok" if await litellm.health() else "error"
    ready = checks["database"] == "ok"
    return JSONResponse({"status": "ready" if ready else "degraded", "checks": checks}, status_code=200 if ready else 503)


@app.get("/metrics")
async def metrics():
    from fastapi.responses import Response

    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


_dist = Path(get_settings().static_dir)
if (_dist / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(_dist / "assets")), name="assets")


@app.get("/{full_path:path}")
async def spa(full_path: str):
    index = _dist / "index.html"
    candidate = _dist / full_path
    if full_path and candidate.is_file():
        return FileResponse(candidate)
    if index.is_file():
        return FileResponse(index)
    return JSONResponse(
        status_code=503,
        content={"error": {"code": "console_not_built", "message": "控制台尚未构建：请在 web/ 执行 npm run build"}},
    )
