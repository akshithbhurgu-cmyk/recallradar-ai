from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class IncidentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    severity: str = Field(pattern="^(low|medium|high|critical)$")
    source_text: str = Field(min_length=3, max_length=10000)


class FactCreate(BaseModel):
    fact_key: str = Field(min_length=1, max_length=80)
    fact_value: str = Field(min_length=1, max_length=4000)
    evidence_note: str | None = Field(default=None, max_length=4000)


class PlanCreate(BaseModel):
    body: dict[str, object]


class ApprovalCreate(BaseModel):
    decision: str = Field(pattern="^(approve|edit|reject|request_further_investigation)$")
    reason: str = Field(min_length=3, max_length=4000)


class TaskCreate(BaseModel):
    response_plan_version_id: UUID
    assignee_user_id: UUID
    title: str = Field(min_length=3, max_length=200)
    due_at: datetime
    location_id: UUID | None = None


class EvidenceCreate(BaseModel):
    comment: str = Field(min_length=1, max_length=4000)
    quantity: float | None = None
    content_base64: str | None = None
    content_type: str = Field(default="image/jpeg", max_length=100)


class PolicyUpdate(BaseModel):
    escalation_threshold_minutes: list[int] = Field(min_length=1, max_length=5)


class IncidentResponse(BaseModel):
    id: UUID
    state: str
    title: str
    severity: str


class ReportResponse(BaseModel):
    id: UUID
    is_final: bool
    content: dict[str, object]
