from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field


class DocumentUpload(BaseModel):
    incident_id: UUID
    file_name: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=100)
    content_base64: str = Field(min_length=1)


class FactCorrection(BaseModel):
    fact_key: str = Field(min_length=1, max_length=80)
    fact_value: str = Field(min_length=1, max_length=4000)
    note: str = Field(min_length=1, max_length=4000)


class FactCandidate(BaseModel):
    fact_key: str
    fact_value: str
    confidence: float = Field(ge=0, le=1)
    signals: dict[str, float]


class RunResponse(BaseModel):
    id: UUID
    attempt: int
    status: str
    extractor: str
    ocr_provider: str | None
    facts: list[FactCandidate]
    error_message: str | None


class DocumentResponse(BaseModel):
    id: UUID
    incident_id: UUID
    file_name: str
    status: str
    sha256: str
    runs: list[RunResponse] = []
