from __future__ import annotations

import base64
import hashlib
import re
from datetime import UTC, datetime
from pathlib import PurePath
from typing import Protocol
from uuid import UUID, uuid4

import fitz  # type: ignore[import-untyped]
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from recall_radar_api.auth.service import AuthContext, DomainError
from recall_radar_api.config import Settings
from recall_radar_api.db.models import (
    AuditEvent,
    Document,
    DocumentProcessingRun,
    FactEvidence,
    Incident,
    IncidentFact,
)
from recall_radar_api.db.tenant import set_tenant_context
from recall_radar_api.documents.schemas import DocumentUpload, FactCandidate, FactCorrection
from recall_radar_api.storage import TenantObjectStorage, build_tenant_object_key


class OcrProvider(Protocol):
    name: str

    def extract(self, content: bytes, content_type: str) -> tuple[str, float]: ...


class UnavailableOcrProvider:
    """Explicit fallback until a locally selected OCR provider is configured."""

    name = "unconfigured"

    def extract(self, content: bytes, content_type: str) -> tuple[str, float]:
        del content, content_type
        return "", 0.0


class MalwareScanner(Protocol):
    def scan(self, content: bytes) -> bool: ...


class SignatureMalwareScanner:
    """Hook boundary; rejects the standard EICAR marker in local development."""

    def scan(self, content: bytes) -> bool:
        return b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" not in content


class DocumentService:
    allowed_types = {
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
    }

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        storage: TenantObjectStorage,
        settings: Settings,
        ocr: OcrProvider | None = None,
        scanner: MalwareScanner | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._storage = storage
        self._settings = settings
        self._ocr = ocr or UnavailableOcrProvider()
        self._scanner = scanner or SignatureMalwareScanner()

    @staticmethod
    def _decode(data: str) -> bytes:
        try:
            return base64.b64decode(data, validate=True)
        except ValueError as error:
            raise DomainError(
                422, "invalid_document_content", "Document content must be valid base64."
            ) from error

    def _validate_upload(self, data: DocumentUpload, content: bytes) -> None:
        suffix = PurePath(data.file_name).suffix.lower()
        if self.allowed_types.get(suffix) != data.content_type:
            raise DomainError(
                422,
                "invalid_document_type",
                "File extension and content type must be allowed and match.",
            )
        if len(content) > self._settings.document_max_upload_bytes:
            raise DomainError(
                413, "document_too_large", "Document exceeds the configured upload limit."
            )
        if not self._scanner.scan(content):
            raise DomainError(422, "malware_detected", "Document failed malware scan.")

    async def upload(self, context: AuthContext, data: DocumentUpload, request_id: str) -> Document:
        content = self._decode(data.content_base64)
        self._validate_upload(data, content)
        digest = hashlib.sha256(content).hexdigest()
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            incident = await session.scalar(select(Incident).where(Incident.id == data.incident_id))
            if incident is None:
                raise DomainError(404, "incident_not_found", "Incident was not found.")
            existing = await session.scalar(select(Document).where(Document.sha256 == digest))
            if existing is not None:
                raise DomainError(409, "duplicate_document", f"Duplicate document: {existing.id}")
            document = Document(
                organization_id=context.organization_id,
                incident_id=incident.id,
                uploaded_by_user_id=context.user_id,
                file_name=PurePath(data.file_name).name,
                content_type=data.content_type,
                size_bytes=len(content),
                sha256=digest,
                object_key=build_tenant_object_key(
                    context.organization_id,
                    f"incidents/{incident.id}/documents/{digest}/{PurePath(data.file_name).name}",
                ),
                status="queued",
            )
            session.add(document)
            await session.flush()
            self._storage.put_bytes(document.object_key, content, document.content_type)
            await self._audit(session, context, "document.upload", str(document.id), request_id)
            return document

    async def get(
        self, context: AuthContext, document_id: UUID
    ) -> tuple[Document, list[DocumentProcessingRun]]:
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            document = await session.scalar(select(Document).where(Document.id == document_id))
            if document is None:
                raise DomainError(404, "document_not_found", "Document was not found.")
            runs = list(
                (
                    await session.scalars(
                        select(DocumentProcessingRun)
                        .where(DocumentProcessingRun.document_id == document_id)
                        .order_by(DocumentProcessingRun.attempt.desc())
                    )
                ).all()
            )
            return document, runs

    async def process(
        self, context: AuthContext, document_id: UUID, request_id: str
    ) -> tuple[Document, DocumentProcessingRun]:
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            document = await session.scalar(select(Document).where(Document.id == document_id))
            if document is None:
                raise DomainError(404, "document_not_found", "Document was not found.")
            count = len(
                (
                    await session.scalars(
                        select(DocumentProcessingRun.id).where(
                            DocumentProcessingRun.document_id == document_id
                        )
                    )
                ).all()
            )
            if count >= self._settings.document_max_processing_attempts:
                document.status = "dead_letter"
                raise DomainError(
                    409,
                    "dead_letter",
                    "Maximum processing attempts reached; document is dead-lettered.",
                )
            run = DocumentProcessingRun(
                organization_id=context.organization_id,
                document_id=document.id,
                attempt=count + 1,
                status="running",
                extractor="pymupdf",
                ocr_provider=None,
            )
            session.add(run)
            await session.flush()
            try:
                content = self._storage.get_bytes(document.object_key)
                text, quality = self._extract(content, document.content_type)
                if not text.strip():
                    text, quality = self._ocr.extract(content, document.content_type)
                    run.ocr_provider = self._ocr.name
                facts = self._facts(text, quality)
                run.extracted_text = text or None
                run.facts_json = [item.model_dump() for item in facts]
                run.status = "completed" if facts else "manual_required"
                document.status = run.status
            except Exception as error:
                run.status = "failed"
                run.error_message = "document processing failed"
                document.status = (
                    "dead_letter"
                    if run.attempt >= self._settings.document_max_processing_attempts
                    else "failed"
                )
                if isinstance(error, DomainError):
                    raise
            finally:
                run.finished_at = datetime.now(UTC)
            await self._audit(session, context, "document.process", str(document.id), request_id)
            return document, run

    @staticmethod
    def _extract(content: bytes, content_type: str) -> tuple[str, float]:
        if content_type != "application/pdf":
            return "", 0.0
        pdf = fitz.open(stream=content, filetype="pdf")
        try:
            text = "\n".join(page.get_text("text") for page in pdf).strip()
        finally:
            pdf.close()
        return text, 1.0 if text else 0.0

    @staticmethod
    def _facts(text: str, quality: float) -> list[FactCandidate]:
        candidates: list[FactCandidate] = []
        patterns = {
            "batch_code": r"(?:batch(?:\s*(?:code|no\.?))?\s*[:#-]?\s*)([A-Z0-9][A-Z0-9._/-]{2,})",
            "expiry_date": r"(?:expiry|exp(?:iry)?\s*date)\s*[:#-]?\s*(\d{4}-\d{2}-\d{2}|\d{2}[/-]\d{2}[/-]\d{4})",
        }
        for key, pattern in patterns.items():
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                value = match.group(1).upper() if key == "batch_code" else match.group(1)
                signals = {"ocr_quality": quality, "text_presence": 1.0, "format_validity": 1.0}
                candidates.append(
                    FactCandidate(
                        fact_key=key,
                        fact_value=value,
                        confidence=round(sum(signals.values()) / 3, 2),
                        signals=signals,
                    )
                )
        return candidates

    async def correct(
        self, context: AuthContext, document_id: UUID, data: FactCorrection, request_id: str
    ) -> IncidentFact:
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            document = await session.scalar(select(Document).where(Document.id == document_id))
            if document is None:
                raise DomainError(404, "document_not_found", "Document was not found.")
            fact = IncidentFact(
                organization_id=context.organization_id,
                incident_id=document.incident_id,
                fact_key=data.fact_key,
                fact_value=data.fact_value,
                is_confirmed=True,
                confirmed_by_user_id=context.user_id,
            )
            session.add(fact)
            await session.flush()
            session.add(
                FactEvidence(
                    organization_id=context.organization_id,
                    incident_fact_id=fact.id,
                    evidence_type="document_manual_correction",
                    note=f"document_id={document.id}; {data.note}",
                )
            )
            await self._audit(session, context, "document.fact_confirm", str(fact.id), request_id)
            return fact

    @staticmethod
    async def _audit(
        session: AsyncSession, context: AuthContext, event: str, target: str, request_id: str
    ) -> None:
        session.add(
            AuditEvent(
                id=uuid4(),
                organization_id=context.organization_id,
                actor_user_id=context.user_id,
                event_type=event,
                outcome="success",
                target_type="document",
                target_id=target,
                request_id=request_id,
                metadata_json={},
            )
        )
