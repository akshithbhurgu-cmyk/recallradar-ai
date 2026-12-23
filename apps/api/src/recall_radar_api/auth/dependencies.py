"""FastAPI dependencies that derive tenant context from verified sessions only."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from recall_radar_api.auth.service import AuthContext, AuthService, DomainError

_bearer = HTTPBearer(auto_error=False)


def get_auth_service(request: Request) -> AuthService:
    return AuthService(
        session_factory=request.app.state.session_factory,
        redis=request.app.state.redis,
        settings=request.app.state.settings,
    )


async def get_current_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    service: AuthService = Depends(get_auth_service),
) -> AuthContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication is required."
        )
    try:
        return await service.authenticate_access_token(credentials.credentials)
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error


async def enforce_permission(
    *, request: Request, service: AuthService, context: AuthContext, permission: str
) -> None:
    if context.allows(permission):
        return
    await service.audit_permission_denied(
        context=context, permission=permission, request_id=request.state.request_id
    )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN, detail="You are not allowed to perform this action."
    )
