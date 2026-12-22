import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse

from app.api.routes import (
    auth,
    channels,
    decisions,
    github,
    keys,
    memory_map,
    messages,
    onboarding,
    private_chat,
    reactions,
    search,
    voice,
    workspace_keys,
    workspaces,
)
from app.api.ws import router as ws_router
from app.core.config import get_settings, validate_runtime_settings
from app.core.context import clear_context, set_request_id
from app.core.logging import configure_logging
from app.core.metrics import increment, observe, render_prometheus, set_gauge
from app.core.redis import close_redis, get_redis

logger = logging.getLogger("app.request")


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        validate_runtime_settings(settings)
        configure_logging()
        yield
        await close_redis()

    app = FastAPI(title=settings.app_name, lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("x-request-id", "").strip()[:128]
        if not request_id:
            request_id = str(uuid4())
        clear_context()
        set_request_id(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
            elapsed_ms = (time.perf_counter() - started) * 1000
            increment(
                "http_requests_total",
                method=request.method,
                status=str(response.status_code),
            )
            observe("http_request_duration_seconds", elapsed_ms / 1000, method=request.method)
            logger.info(
                "request complete method=%s path=%s status=%s duration_ms=%.1f",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
            )
            response.headers["X-Request-ID"] = request_id
            return response
        except Exception:
            logger.exception(
                "request failed method=%s path=%s duration_ms=%.1f",
                request.method,
                request.url.path,
                (time.perf_counter() - started) * 1000,
            )
            raise
        finally:
            clear_context()

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics", response_class=PlainTextResponse)
    async def metrics() -> PlainTextResponse:
        if not settings.metrics_enabled:
            return PlainTextResponse("not found\n", status_code=404)
        try:
            depth = await get_redis().llen("rq:queue:default")
            set_gauge("index_queue_depth", float(depth))
        except Exception:
            logger.warning("could not read queue depth")
        return PlainTextResponse(
            render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    app.include_router(auth.router)
    app.include_router(keys.router)
    app.include_router(workspace_keys.router)
    app.include_router(workspaces.router)
    app.include_router(channels.router)
    app.include_router(messages.router)
    app.include_router(reactions.router)
    app.include_router(decisions.router)
    app.include_router(search.router)
    app.include_router(onboarding.router)
    app.include_router(memory_map.router)
    app.include_router(voice.router)
    app.include_router(private_chat.router)
    app.include_router(github.router)
    app.include_router(ws_router)
    return app


app = create_app()
