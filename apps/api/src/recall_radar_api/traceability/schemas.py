"""HTTP contracts for deterministic impact analysis."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field


class ImpactRunRequest(BaseModel):
    batch_identifier: str = Field(min_length=1, max_length=100)
    supplier: str | None = Field(default=None, max_length=160)
    product: str | None = Field(default=None, max_length=160)
    location_id: UUID | None = None
    manufactured_from: date | None = None
    manufactured_to: date | None = None
    expires_from: date | None = None
    expires_to: date | None = None


class ImpactNodeResponse(BaseModel):
    id: UUID
    node_type: str
    entity_id: UUID
    classification: str
    label: str
    explanation: str
    path: list[dict[str, str]]


class ImpactEdgeResponse(BaseModel):
    from_node_id: UUID
    to_node_id: UUID
    edge_type: str
    explanation: str


class ImpactRunResponse(BaseModel):
    id: UUID
    status: str
    snapshot_sha256: str
    created_at: datetime
    nodes: list[ImpactNodeResponse]
    edges: list[ImpactEdgeResponse]
