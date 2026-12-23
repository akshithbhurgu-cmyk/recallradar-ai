"""HTTP contracts for Phase 2 identity flows."""

from __future__ import annotations

import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

_SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class SignupRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=160)
    organization_slug: str = Field(min_length=2, max_length=63)
    full_name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("organization_slug")
    @classmethod
    def validate_slug(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not _SLUG.fullmatch(normalized):
            raise ValueError("organization_slug must use lowercase letters, numbers, and hyphens")
        return normalized


class LoginRequest(BaseModel):
    organization_slug: str = Field(min_length=2, max_length=63)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("organization_slug")
    @classmethod
    def normalize_slug(cls, value: str) -> str:
        return value.strip().lower()


class UserSummary(BaseModel):
    id: UUID
    email: str
    full_name: str
    role: str
    permissions: list[str]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    organization_id: UUID
    user: UserSummary


class MessageResponse(BaseModel):
    message: str


class ForgotPasswordRequest(BaseModel):
    organization_slug: str = Field(min_length=2, max_length=63)
    email: str = Field(min_length=3, max_length=320)


class ForgotPasswordResponse(MessageResponse):
    reset_token: str | None = None


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=512)
    new_password: str = Field(min_length=12, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class InviteMemberRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    full_name: str = Field(min_length=2, max_length=160)
    role_key: str = Field(min_length=3, max_length=80)


class InvitationResponse(MessageResponse):
    invitation_token: str | None = None


class OrganizationResponse(BaseModel):
    id: UUID
    slug: str
    name: str


class StorageAccessRequest(BaseModel):
    object_key: str = Field(min_length=1, max_length=1024)


class StorageAccessResponse(BaseModel):
    object_key: str
    status: str = "authorized"


class StorageDownloadResponse(BaseModel):
    object_key: str
    download_url: str
    expires_in_seconds: int


class AuditEventResponse(BaseModel):
    id: UUID
    event_type: str
    outcome: str
    target_type: str | None
    target_id: str | None
    request_id: str
    created_at: datetime
