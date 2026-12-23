"""HTTP contracts for Phase 3 operational data workflows."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class CsvPreviewRequest(BaseModel):
    resource_type: str = Field(pattern="^(locations|suppliers|ingredients)$")
    csv_content: str = Field(min_length=1, max_length=1_000_000)
    idempotency_key: str = Field(min_length=8, max_length=128)


class ImportRowResponse(BaseModel):
    row_number: int
    status: str
    errors: list[str]


class ImportJobResponse(BaseModel):
    id: UUID
    resource_type: str
    status: str
    total_rows: int
    valid_rows: int
    rows: list[ImportRowResponse]
    created_at: datetime
    committed_at: datetime | None


class OperationalOverviewResponse(BaseModel):
    counts: dict[str, int]


class LocationResponse(BaseModel):
    id: UUID
    code: str
    name: str
    location_type: str
    city: str
