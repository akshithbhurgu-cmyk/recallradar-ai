"""Optional production telemetry with safe local structured-error fallback."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import sentry_sdk
import structlog
from fastapi import FastAPI, Request, Response
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from sqlalchemy.ext.asyncio import AsyncEngine

from recall_radar_api.config import Settings

logger = structlog.get_logger(__name__)
_provider_configured = False


def configure_observability(app: FastAPI, settings: Settings) -> None:
    """Wire Sentry and OpenTelemetry when their deployment endpoints are configured."""
    global _provider_configured
    if settings.sentry_dsn:
        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.app_env,
            traces_sample_rate=settings.sentry_traces_sample_rate,
            send_default_pii=False,
        )
    if settings.otel_exporter_otlp_endpoint and not _provider_configured:
        provider = TracerProvider(
            resource=Resource.create({"service.name": settings.otel_service_name})
        )
        provider.add_span_processor(
            BatchSpanProcessor(
                OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint)
            )
        )
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)
        RedisInstrumentor().instrument(tracer_provider=provider)
        _provider_configured = True


def configure_worker_observability(settings: Settings) -> None:
    """Initialize the same error and trace pipeline in a standalone worker process."""
    global _provider_configured
    if settings.sentry_dsn:
        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.app_env,
            traces_sample_rate=settings.sentry_traces_sample_rate,
            send_default_pii=False,
        )
    if settings.otel_exporter_otlp_endpoint and not _provider_configured:
        provider = TracerProvider(
            resource=Resource.create({"service.name": f"{settings.otel_service_name}-worker"})
        )
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint))
        )
        trace.set_tracer_provider(provider)
        RedisInstrumentor().instrument(tracer_provider=provider)
        _provider_configured = True


def instrument_database(engine: AsyncEngine, settings: Settings) -> None:
    if settings.otel_exporter_otlp_endpoint:
        SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine)


async def capture_unhandled_errors(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Keep local failures searchable even when no external Sentry DSN is supplied."""
    try:
        return await call_next(request)
    except Exception:
        logger.exception(
            "unhandled_request_error",
            request_id=getattr(request.state, "request_id", None),
            method=request.method,
            path=request.url.path,
        )
        raise
