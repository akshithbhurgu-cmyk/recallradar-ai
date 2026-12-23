"""HTTP adapters for the Phase 2 identity and tenant-bound authorization API."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status

from recall_radar_api.auth.dependencies import (
    enforce_permission,
    get_auth_service,
    get_current_context,
)
from recall_radar_api.auth.schemas import (
    AuditEventResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    InvitationResponse,
    InviteMemberRequest,
    LoginRequest,
    MessageResponse,
    OrganizationResponse,
    ResetPasswordRequest,
    SignupRequest,
    StorageAccessRequest,
    StorageAccessResponse,
    StorageDownloadResponse,
    TokenResponse,
    UserSummary,
)
from recall_radar_api.auth.service import AuthContext, AuthService, DomainError

router = APIRouter(tags=["identity"])


def _set_refresh_cookie(response: Response, refresh_token: str, service: AuthService) -> None:
    settings = service._settings  # Cookie policy is a transport concern, not client input.
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=settings.app_env in {"staging", "production"},
        samesite="lax",
        max_age=settings.jwt_refresh_token_ttl_days * 24 * 60 * 60,
        path="/auth",
    )


def _clear_refresh_cookie(response: Response, service: AuthService) -> None:
    response.delete_cookie(
        key="refresh_token",
        path="/auth",
        secure=service._settings.app_env in {"staging", "production"},
        httponly=True,
        samesite="lax",
    )


@router.post("/auth/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def signup(
    payload: SignupRequest,
    response: Response,
    request: Request,
    service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    try:
        bundle = await service.signup(
            organization_name=payload.organization_name,
            organization_slug=payload.organization_slug,
            full_name=payload.full_name,
            email=payload.email,
            password=payload.password,
            request_id=request.state.request_id,
        )
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    _set_refresh_cookie(response, bundle.refresh_token, service)
    return bundle.response


@router.post("/auth/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    request: Request,
    service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    try:
        bundle = await service.login(
            organization_slug=payload.organization_slug,
            email=payload.email,
            password=payload.password,
            request_id=request.state.request_id,
        )
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    _set_refresh_cookie(response, bundle.refresh_token, service)
    return bundle.response


@router.post("/auth/refresh", response_model=TokenResponse)
async def refresh(
    response: Response,
    request: Request,
    refresh_token: str | None = Cookie(default=None),
    service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    try:
        bundle = await service.refresh(
            refresh_token=refresh_token, request_id=request.state.request_id
        )
    except DomainError as error:
        _clear_refresh_cookie(response, service)
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    _set_refresh_cookie(response, bundle.refresh_token, service)
    return bundle.response


@router.post("/auth/logout", response_model=MessageResponse)
async def logout(
    response: Response,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    await service.logout(context, request.state.request_id)
    _clear_refresh_cookie(response, service)
    return MessageResponse(message="Signed out.")


@router.post("/auth/logout-all", response_model=MessageResponse)
async def logout_all(
    response: Response,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    await service.logout_all(context, request.state.request_id)
    _clear_refresh_cookie(response, service)
    return MessageResponse(message="All sessions in this organization were signed out.")


@router.get("/auth/me", response_model=UserSummary)
async def current_user(context: AuthContext = Depends(get_current_context)) -> UserSummary:
    return UserSummary(
        id=context.user_id,
        email=context.email,
        full_name=context.full_name,
        role=context.role_key,
        permissions=sorted(context.permissions),
    )


@router.post("/auth/forgot-password", response_model=ForgotPasswordResponse)
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    service: AuthService = Depends(get_auth_service),
) -> ForgotPasswordResponse:
    try:
        reset_token = await service.forgot_password(
            organization_slug=payload.organization_slug,
            email=payload.email,
            request_id=request.state.request_id,
        )
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    # Email delivery is deliberately not introduced until notifications.  A
    # development-only token makes the recovery flow testable without leaking
    # credentials in shared environments.
    return ForgotPasswordResponse(
        message="If the account exists, password-recovery instructions have been created.",
        reset_token=reset_token if service._settings.app_env == "development" else None,
    )


@router.post("/auth/reset-password", response_model=MessageResponse)
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    try:
        await service.reset_password(
            token=payload.token,
            new_password=payload.new_password,
            request_id=request.state.request_id,
        )
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    return MessageResponse(message="Password updated. Sign in with the new password.")


@router.post("/auth/change-password", response_model=MessageResponse)
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    try:
        await service.change_password(
            context=context,
            current_password=payload.current_password,
            new_password=payload.new_password,
            request_id=request.state.request_id,
        )
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    return MessageResponse(message="Password updated. Sign in again to continue.")


@router.post("/organizations/members/invitations", response_model=InvitationResponse)
async def invite_member(
    payload: InviteMemberRequest,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
) -> InvitationResponse:
    await enforce_permission(
        request=request, service=service, context=context, permission="membership:manage"
    )
    try:
        invitation_token = await service.invite_member(
            context=context,
            email=payload.email,
            full_name=payload.full_name,
            role_key=payload.role_key,
            request_id=request.state.request_id,
        )
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    return InvitationResponse(
        message="Invitation created.",
        invitation_token=invitation_token if service._settings.app_env == "development" else None,
    )


@router.get("/organizations/{organization_id}", response_model=OrganizationResponse)
async def get_organization(
    organization_id: UUID,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
) -> OrganizationResponse:
    await enforce_permission(
        request=request, service=service, context=context, permission="organization:read"
    )
    try:
        organization = await service.organization(
            context=context, organization_id=organization_id, request_id=request.state.request_id
        )
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    return OrganizationResponse(id=organization.id, slug=organization.slug, name=organization.name)


@router.post("/storage/access-check", response_model=StorageAccessResponse)
async def storage_access_check(
    payload: StorageAccessRequest,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
) -> StorageAccessResponse:
    try:
        object_key = await service.authorize_storage_key(
            context=context, object_key=payload.object_key, request_id=request.state.request_id
        )
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    return StorageAccessResponse(object_key=object_key)


@router.get("/storage/download/{object_key:path}", response_model=StorageDownloadResponse)
async def storage_download(
    object_key: str,
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
) -> StorageDownloadResponse:
    try:
        download_url = await service.presign_storage_download(
            context=context, object_key=object_key, request_id=request.state.request_id
        )
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    return StorageDownloadResponse(
        object_key=object_key,
        download_url=download_url,
        expires_in_seconds=service._settings.s3_presign_ttl_seconds,
    )


@router.get("/audit-events", response_model=list[AuditEventResponse])
async def list_audit_events(
    request: Request,
    context: AuthContext = Depends(get_current_context),
    service: AuthService = Depends(get_auth_service),
) -> list[AuditEventResponse]:
    await enforce_permission(
        request=request, service=service, context=context, permission="audit:read"
    )
    events = await service.audit_events(context=context)
    return [
        AuditEventResponse(
            id=event.id,
            event_type=event.event_type,
            outcome=event.outcome,
            target_type=event.target_type,
            target_id=event.target_id,
            request_id=event.request_id,
            created_at=event.created_at,
        )
        for event in events
    ]
