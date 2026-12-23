"""Signed access tokens and opaque credential-token hashing."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
from jwt import InvalidTokenError

from recall_radar_api.config import Settings

ACCESS_TOKEN_ISSUER = "recall-radar"
ACCESS_TOKEN_AUDIENCE = "recall-radar-api"


class AccessTokenError(ValueError):
    """The caller did not provide a current, valid RecallRadar access token."""


def utc_now() -> datetime:
    return datetime.now(UTC)


def create_access_token(
    *,
    settings: Settings,
    user_id: UUID,
    organization_id: UUID,
    membership_id: UUID,
    session_id: UUID,
) -> str:
    issued_at = utc_now()
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "org": str(organization_id),
        "membership": str(membership_id),
        "sid": str(session_id),
        "typ": "access",
        "iss": ACCESS_TOKEN_ISSUER,
        "aud": ACCESS_TOKEN_AUDIENCE,
        "iat": issued_at,
        "exp": issued_at + timedelta(minutes=settings.jwt_access_token_ttl_minutes),
        "jti": str(uuid4()),
    }
    return jwt.encode(payload, settings.jwt_access_token_secret, algorithm="HS256")


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_access_token_secret,
            algorithms=["HS256"],
            audience=ACCESS_TOKEN_AUDIENCE,
            issuer=ACCESS_TOKEN_ISSUER,
            options={"require": ["sub", "org", "membership", "sid", "exp", "iat", "jti"]},
        )
    except InvalidTokenError as error:
        raise AccessTokenError("invalid access token") from error
    if claims.get("typ") != "access":
        raise AccessTokenError("invalid access token type")
    return claims


def new_opaque_token() -> str:
    return secrets.token_urlsafe(48)


def hash_opaque_token(token: str, settings: Settings) -> str:
    """Use a keyed digest so a leaked database cannot test token guesses offline."""

    return hmac.new(
        settings.jwt_access_token_secret.encode("utf-8"), token.encode("utf-8"), hashlib.sha256
    ).hexdigest()
