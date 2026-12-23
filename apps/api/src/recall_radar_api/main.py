from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import structlog
from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from recall_radar_api.ai.router import router as ai_router
from recall_radar_api.auth.router import router as auth_router
from recall_radar_api.auth.service import DomainError
from recall_radar_api.config import Settings, get_settings
from recall_radar_api.documents.router import router as documents_router
from recall_radar_api.incidents.router import router as incidents_router
from recall_radar_api.logging import configure_logging
from recall_radar_api.observability import (
    capture_unhandled_errors,
    configure_observability,
    instrument_database,
)
from recall_radar_api.operational.router import router as operational_router
from recall_radar_api.traceability.router import router as traceability_router

logger = structlog.get_logger(__name__)


def _request_id(value: str | None) -> str:
    """Accept only a UUID supplied by a client; otherwise generate a safe correlation ID."""

    if value:
        try:
            return str(UUID(value))
        except ValueError:
            pass
    return str(uuid4())


def create_app(settings: Settings | None = None) -> FastAPI:
    """Application factory keeps configuration explicit and testable."""

    active_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        app.state.engine = create_async_engine(
            str(active_settings.database_url), pool_pre_ping=True
        )
        instrument_database(app.state.engine, active_settings)
        app.state.session_factory = async_sessionmaker(
            app.state.engine, expire_on_commit=False, autoflush=False
        )
        app.state.redis = Redis.from_url(str(active_settings.redis_url), decode_responses=True)
        app.state.settings = active_settings
        yield
        await app.state.redis.aclose()
        await app.state.engine.dispose()

    app = FastAPI(
        title="RecallRadar India API",
        version="0.1.0",
        docs_url=None if active_settings.app_env == "production" else "/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    configure_observability(app, active_settings)
    app.middleware("http")(capture_unhandled_errors)

    @app.exception_handler(DomainError)
    async def domain_error_handler(_: Request, error: DomainError) -> JSONResponse:
        return JSONResponse(status_code=error.status_code, content={"detail": error.detail})

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = _request_id(request.headers.get("X-Request-ID"))
        request.state.request_id = request_id
        structlog.contextvars.bind_contextvars(request_id=request_id)
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.unbind_contextvars("request_id")
        response.headers["X-Request-ID"] = request_id
        return response

    @app.get("/health/live", tags=["health"])
    async def liveness() -> dict[str, str]:
        return {"status": "ok", "service": active_settings.app_name}

    @app.get("/health/ready", tags=["health"])
    async def readiness(request: Request) -> Response:
        dependencies: dict[str, str] = {}
        engine: AsyncEngine = request.app.state.engine
        redis: Redis = request.app.state.redis
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            dependencies["database"] = "ok"
        except Exception:  # Dependency details must not be exposed by a health endpoint.
            dependencies["database"] = "unavailable"
        try:
            await redis.ping()
            dependencies["redis"] = "ok"
        except Exception:
            dependencies["redis"] = "unavailable"

        is_ready = all(value == "ok" for value in dependencies.values())
        return JSONResponse(
            status_code=status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "ok" if is_ready else "unavailable", "dependencies": dependencies},
        )

    app.include_router(auth_router)
    app.include_router(ai_router)
    app.include_router(documents_router)
    app.include_router(incidents_router)
    app.include_router(operational_router)
    app.include_router(traceability_router)

    return app


app = create_app()
