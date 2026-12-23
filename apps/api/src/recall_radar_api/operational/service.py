"""Tenant-safe operational data and CSV import application service."""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from recall_radar_api.auth.service import AuthContext, DomainError
from recall_radar_api.db.models import (
    AuditEvent,
    ImportJob,
    ImportRow,
    Ingredient,
    Location,
    Supplier,
)
from recall_radar_api.db.tenant import set_tenant_context
from recall_radar_api.operational.schemas import ImportJobResponse, ImportRowResponse

_IMPORT_COLUMNS = {
    "locations": ("code", "name", "location_type", "city"),
    "suppliers": ("name", "gstin"),
    "ingredients": ("name", "default_unit"),
}


@dataclass(frozen=True)
class ValidatedRow:
    row_number: int
    payload: dict[str, str]
    errors: list[str]


class OperationalService:
    def __init__(self, *, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def overview(self, context: AuthContext) -> dict[str, int]:
        table_names = (
            "locations",
            "suppliers",
            "supplier_products",
            "ingredients",
            "recipes",
            "recipe_versions",
            "menu_items",
            "batches",
            "inventory_events",
            "stock_balances",
            "transfers",
        )
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            return {
                name: int(
                    (await session.execute(text(f"SELECT count(*) FROM {name}"))).scalar_one()
                )
                for name in table_names
            }

    async def locations(self, context: AuthContext) -> list[Location]:
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            result = await session.scalars(
                select(Location)
                .where(Location.organization_id == context.organization_id)
                .order_by(Location.code)
            )
            return list(result)

    async def preview_import(
        self,
        *,
        context: AuthContext,
        resource_type: str,
        csv_content: str,
        idempotency_key: str,
        request_id: str,
    ) -> ImportJobResponse:
        content_hash = hashlib.sha256(csv_content.encode("utf-8")).hexdigest()
        rows = self._validate_csv(resource_type, csv_content)
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            existing = await session.scalar(
                select(ImportJob).where(
                    ImportJob.organization_id == context.organization_id,
                    ImportJob.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                if (
                    existing.content_sha256 != content_hash
                    or existing.resource_type != resource_type
                ):
                    raise DomainError(
                        409,
                        "idempotency_conflict",
                        "The idempotency key was used for different data.",
                    )
                return await self._job_response(session, existing)
            job = ImportJob(
                organization_id=context.organization_id,
                initiated_by_user_id=context.user_id,
                resource_type=resource_type,
                idempotency_key=idempotency_key,
                content_sha256=content_hash,
                total_rows=len(rows),
                valid_rows=sum(not row.errors for row in rows),
            )
            session.add(job)
            await session.flush()
            session.add_all(
                [
                    ImportRow(
                        organization_id=context.organization_id,
                        import_job_id=job.id,
                        row_number=row.row_number,
                        status="invalid" if row.errors else "valid",
                        payload_json=row.payload,
                        errors_json=row.errors,
                    )
                    for row in rows
                ]
            )
            self._audit(session, context, "operational.import_preview", request_id, str(job.id))
            await session.flush()
            return await self._job_response(session, job)

    async def commit_import(
        self, *, context: AuthContext, import_job_id: UUID, request_id: str
    ) -> ImportJobResponse:
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            job = await session.scalar(
                select(ImportJob)
                .where(
                    ImportJob.id == import_job_id,
                    ImportJob.organization_id == context.organization_id,
                )
                .with_for_update()
            )
            if job is None:
                raise DomainError(404, "import_not_found", "The import job was not found.")
            if job.status == "committed":
                return await self._job_response(session, job)
            rows = list(
                await session.scalars(
                    select(ImportRow)
                    .where(ImportRow.import_job_id == job.id)
                    .order_by(ImportRow.row_number)
                )
            )
            if any(row.status != "valid" for row in rows):
                raise DomainError(
                    422, "import_has_errors", "Fix all invalid rows before committing this import."
                )
            for row in rows:
                self._add_import_record(
                    session, context.organization_id, job.resource_type, row.payload_json
                )
                row.status = "committed"
            job.status = "committed"
            job.committed_at = datetime.now(UTC)
            self._audit(session, context, "operational.import_commit", request_id, str(job.id))
            await session.flush()
            return await self._job_response(session, job)

    def _validate_csv(self, resource_type: str, csv_content: str) -> list[ValidatedRow]:
        required_columns = _IMPORT_COLUMNS[resource_type]
        reader = csv.DictReader(io.StringIO(csv_content))
        if reader.fieldnames is None:
            raise DomainError(422, "invalid_csv", "CSV must include a header row.")
        headers = {header.strip() for header in reader.fieldnames if header}
        missing = [column for column in required_columns if column not in headers]
        if missing:
            raise DomainError(
                422, "missing_columns", f"Missing required columns: {', '.join(missing)}."
            )
        validated: list[ValidatedRow] = []
        for row_number, source in enumerate(reader, start=2):
            payload = {column: (source.get(column) or "").strip() for column in required_columns}
            errors = [f"{column} is required" for column in required_columns if not payload[column]]
            if resource_type == "locations" and payload["location_type"] not in {
                "central_kitchen",
                "warehouse",
                "outlet",
            }:
                errors.append("location_type must be central_kitchen, warehouse, or outlet")
            validated.append(ValidatedRow(row_number=row_number, payload=payload, errors=errors))
        if not validated:
            raise DomainError(422, "empty_csv", "CSV must contain at least one data row.")
        return validated

    def _add_import_record(
        self,
        session: AsyncSession,
        organization_id: UUID,
        resource_type: str,
        payload: dict[str, Any],
    ) -> None:
        if resource_type == "locations":
            session.add(Location(organization_id=organization_id, **payload))
        elif resource_type == "suppliers":
            session.add(
                Supplier(
                    organization_id=organization_id,
                    name=str(payload["name"]),
                    normalized_name=str(payload["name"]).casefold(),
                    gstin=str(payload["gstin"]) or None,
                )
            )
        else:
            session.add(Ingredient(organization_id=organization_id, **payload))

    async def _job_response(self, session: AsyncSession, job: ImportJob) -> ImportJobResponse:
        rows = list(
            await session.scalars(
                select(ImportRow)
                .where(ImportRow.import_job_id == job.id)
                .order_by(ImportRow.row_number)
            )
        )
        return ImportJobResponse(
            id=job.id,
            resource_type=job.resource_type,
            status=job.status,
            total_rows=job.total_rows,
            valid_rows=job.valid_rows,
            rows=[
                ImportRowResponse(
                    row_number=row.row_number, status=row.status, errors=row.errors_json
                )
                for row in rows
            ],
            created_at=job.created_at,
            committed_at=job.committed_at,
        )

    def _audit(
        self,
        session: AsyncSession,
        context: AuthContext,
        event_type: str,
        request_id: str,
        target_id: str,
    ) -> None:
        session.add(
            AuditEvent(
                organization_id=context.organization_id,
                actor_user_id=context.user_id,
                event_type=event_type,
                outcome="success",
                target_type="import_job",
                target_id=target_id,
                request_id=request_id,
                metadata_json={},
            )
        )
