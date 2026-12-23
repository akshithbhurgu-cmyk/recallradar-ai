"""Dedicated optional OCR-profile worker; no OCR vendor is hard-coded."""

import asyncio
import os
from uuid import UUID

import dramatiq
from dramatiq.brokers.redis import RedisBroker
from opentelemetry import trace
from pydantic import PostgresDsn, RedisDsn
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from recall_radar_api.auth.service import AuthContext
from recall_radar_api.config import Settings
from recall_radar_api.documents.service import DocumentService
from recall_radar_api.observability import configure_worker_observability, instrument_database
from recall_radar_api.storage import TenantObjectStorage

dramatiq.set_broker(RedisBroker(url=os.environ["REDIS_URL"]))  # type: ignore[no-untyped-call]


@dramatiq.actor(queue_name="document_ocr")
def process_document(organization_id: str, user_id: str, document_id: str) -> None:
    settings = Settings(
        database_url=PostgresDsn(os.environ["DATABASE_URL"]),
        redis_url=RedisDsn(os.environ["REDIS_URL"]),
    )
    configure_worker_observability(settings)
    engine = create_async_engine(str(settings.database_url))
    instrument_database(engine, settings)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    service = DocumentService(factory, TenantObjectStorage(settings), settings)
    context = AuthContext(
        organization_id=UUID(organization_id),
        user_id=UUID(user_id),
        membership_id=UUID(int=0),
        session_id=UUID(int=0),
        email="worker@local",
        full_name="OCR worker",
        role_key="system",
        permissions=frozenset({"incident:manage"}),
    )
    with trace.get_tracer(__name__).start_as_current_span("document.process") as span:
        span.set_attribute("document.id", document_id)
        asyncio.run(service.process(context, UUID(document_id), "worker"))
    asyncio.run(engine.dispose())
