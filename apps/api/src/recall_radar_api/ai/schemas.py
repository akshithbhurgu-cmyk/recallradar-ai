from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field


class SopUpload(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    content: str = Field(min_length=30, max_length=50000)
    locale: str = Field(default="en-IN", max_length=16)


class WorkflowStart(BaseModel):
    incident_id: UUID
    language: str = Field(default="en", pattern="^(en|hi|bilingual)$")


class WorkflowResponse(BaseModel):
    id: UUID
    incident_id: UUID
    status: str
    draft: dict[str, object]
