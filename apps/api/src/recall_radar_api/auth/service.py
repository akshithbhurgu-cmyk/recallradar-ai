"""Domain services for authentication, authorization, and tenant audit events."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from redis.asyncio import Redis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from recall_radar_api.auth.passwords import hash_password, needs_rehash, verify_password
from recall_radar_api.auth.schemas import TokenResponse, UserSummary
from recall_radar_api.auth.tokens import (
    AccessTokenError,
    create_access_token,
    decode_access_token,
    hash_opaque_token,
    new_opaque_token,
    utc_now,
)
from recall_radar_api.config import Settings
from recall_radar_api.db.models import (
    AuditEvent,
    CredentialTokenIndex,
    Organization,
    OrganizationDirectory,
    OrganizationMembership,
    PasswordResetToken,
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    Session,
    User,
)
from recall_radar_api.db.tenant import set_tenant_context


class DomainError(Exception):
    def __init__(self, status_code: int, code: str, detail: str) -> None:
        self.status_code = status_code
        self.code = code
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class AuthContext:
    organization_id: UUID
    user_id: UUID
    membership_id: UUID
    session_id: UUID
    email: str
    full_name: str
    role_key: str
    permissions: frozenset[str]

    def allows(self, permission: str) -> bool:
        return permission in self.permissions


@dataclass(frozen=True)
class AuthBundle:
    response: TokenResponse
    refresh_token: str


def normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
        raise DomainError(422, "invalid_email", "A valid email address is required.")
    return normalized


class AuthService:
    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        redis: Redis,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._redis = redis
        self._settings = settings

    async def signup(
        self,
        *,
        organization_name: str,
        organization_slug: str,
        full_name: str,
        email: str,
        password: str,
        request_id: str,
    ) -> AuthBundle:
        normalized_email = normalize_email(email)
        organization_id = uuid4()
        async with self._session_factory() as session:
            async with session.begin():
                existing = await session.scalar(
                    select(OrganizationDirectory).where(
                        OrganizationDirectory.slug == organization_slug
                    )
                )
                if existing is not None:
                    raise DomainError(
                        409, "organization_exists", "That organization identifier is unavailable."
                    )
                existing_user = await session.scalar(
                    select(User).where(User.email == normalized_email)
                )
                if existing_user is not None:
                    raise DomainError(
                        409, "account_exists", "An account with that email already exists."
                    )

                await set_tenant_context(session, organization_id)
                role = await self._get_role(session, "organization_administrator")
                organization = Organization(
                    id=organization_id,
                    name=organization_name.strip(),
                    slug=organization_slug,
                )
                user = User(
                    id=uuid4(),
                    email=normalized_email,
                    full_name=full_name.strip(),
                    password_hash=hash_password(password),
                )
                membership = OrganizationMembership(
                    id=uuid4(),
                    organization_id=organization_id,
                    user_id=user.id,
                    role_id=role.id,
                    status="active",
                )
                session.add_all(
                    [
                        organization,
                        OrganizationDirectory(
                            slug=organization_slug, organization_id=organization_id, is_active=True
                        ),
                    ]
                )
                await session.flush()
                session.add(user)
                await session.flush()
                session.add(membership)
                # Explicitly flush the new tenant graph before appending audit
                # events and credentials that reference it by scalar UUID.
                await session.flush()
                permissions = await self._permissions_for_role(session, role.id)
                bundle = await self._issue_session(
                    session=session,
                    organization_id=organization_id,
                    user=user,
                    membership=membership,
                    role=role,
                    permissions=permissions,
                )
                self._audit(
                    session,
                    organization_id=organization_id,
                    actor_user_id=user.id,
                    event_type="auth.signup",
                    outcome="success",
                    request_id=request_id,
                    target_type="organization",
                    target_id=str(organization_id),
                )
            return bundle

    async def login(
        self,
        *,
        organization_slug: str,
        email: str,
        password: str,
        request_id: str,
    ) -> AuthBundle:
        normalized_email = normalize_email(email)
        rate_key = self._login_rate_key(organization_slug, normalized_email)
        await self._ensure_login_not_limited(rate_key)
        directory = await self._directory_for_slug(organization_slug)
        if directory is None:
            await self._register_failed_login(rate_key)
            raise DomainError(
                401, "invalid_credentials", "Invalid email, password, or organization."
            )

        identity: tuple[OrganizationMembership, User, Role] | None = None
        async with self._session_factory() as session:
            async with session.begin():
                await set_tenant_context(session, directory.organization_id)
                identity = await self._identity_for_email(
                    session, normalized_email, active_only=True
                )
                if identity is None or not verify_password(identity[1].password_hash, password):
                    self._audit(
                        session,
                        organization_id=directory.organization_id,
                        actor_user_id=None,
                        event_type="auth.login",
                        outcome="denied",
                        request_id=request_id,
                        metadata={"reason": "invalid_credentials"},
                    )
                else:
                    membership, user, role = identity
                    if needs_rehash(user.password_hash or ""):
                        user.password_hash = hash_password(password)
                    permissions = await self._permissions_for_role(session, role.id)
                    bundle = await self._issue_session(
                        session=session,
                        organization_id=directory.organization_id,
                        user=user,
                        membership=membership,
                        role=role,
                        permissions=permissions,
                    )
                    self._audit(
                        session,
                        organization_id=directory.organization_id,
                        actor_user_id=user.id,
                        event_type="auth.login",
                        outcome="success",
                        request_id=request_id,
                        target_type="session",
                        target_id=str(bundle.response.user.id),
                    )
                    identity = None
            if identity is None and "bundle" in locals():
                await self._clear_failed_logins(rate_key)
                return bundle

        await self._register_failed_login(rate_key)
        raise DomainError(401, "invalid_credentials", "Invalid email, password, or organization.")

    async def refresh(self, *, refresh_token: str | None, request_id: str) -> AuthBundle:
        if not refresh_token:
            raise DomainError(401, "invalid_refresh_token", "Refresh token is missing or invalid.")
        token_hash = hash_opaque_token(refresh_token, self._settings)
        # The opaque credential index is intentionally non-tenant operational
        # metadata. It reveals no usable data and supplies the tenant context
        # required before the RLS-protected token row can be queried.
        async with self._session_factory() as session:
            index = await session.get(CredentialTokenIndex, token_hash)
        if index is None or index.token_type != "refresh" or index.expires_at <= utc_now():
            raise DomainError(401, "invalid_refresh_token", "Refresh token is missing or invalid.")

        replay_detected = False
        bundle: AuthBundle | None = None
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, index.organization_id)
            refresh_token_row = await session.get(
                RefreshToken, index.record_id, with_for_update=True
            )
            if refresh_token_row is None:
                raise DomainError(
                    401, "invalid_refresh_token", "Refresh token is missing or invalid."
                )
            active_session = await session.get(
                Session, refresh_token_row.session_id, with_for_update=True
            )
            if active_session is None or refresh_token_row.expires_at <= utc_now():
                raise DomainError(
                    401, "invalid_refresh_token", "Refresh token is missing or invalid."
                )
            if refresh_token_row.used_at is not None:
                replay_detected = True
                now = utc_now()
                await session.execute(
                    update(RefreshToken)
                    .where(RefreshToken.family_id == refresh_token_row.family_id)
                    .values(revoked_at=now)
                )
                active_session.revoked_at = now
                active_session.revocation_reason = "refresh_token_reuse"
                self._audit(
                    session,
                    organization_id=index.organization_id,
                    actor_user_id=active_session.user_id,
                    event_type="auth.refresh_token_reuse",
                    outcome="denied",
                    request_id=request_id,
                    target_type="session",
                    target_id=str(active_session.id),
                )
            elif refresh_token_row.revoked_at is not None or active_session.revoked_at is not None:
                raise DomainError(
                    401, "invalid_refresh_token", "Refresh token is missing or invalid."
                )
            else:
                refresh_token_row.used_at = utc_now()
                refresh_token_row.revoked_at = refresh_token_row.used_at
                identity = await self._identity_for_user(
                    session, active_session.user_id, active_only=True
                )
                if identity is None:
                    raise DomainError(
                        401, "invalid_refresh_token", "Refresh token is missing or invalid."
                    )
                membership, user, role = identity
                if membership.id != active_session.membership_id:
                    raise DomainError(
                        401, "invalid_refresh_token", "Refresh token is missing or invalid."
                    )
                permissions = await self._permissions_for_role(session, role.id)
                bundle = await self._issue_session(
                    session=session,
                    organization_id=index.organization_id,
                    user=user,
                    membership=membership,
                    role=role,
                    permissions=permissions,
                    session_id=active_session.id,
                    family_id=refresh_token_row.family_id,
                    replacing=refresh_token_row,
                )
                active_session.last_seen_at = utc_now()
                self._audit(
                    session,
                    organization_id=index.organization_id,
                    actor_user_id=user.id,
                    event_type="auth.refresh",
                    outcome="success",
                    request_id=request_id,
                    target_type="session",
                    target_id=str(active_session.id),
                )
        if replay_detected:
            raise DomainError(
                401,
                "refresh_token_reuse_detected",
                "Refresh token reuse was detected; the session family was revoked.",
            )
        if bundle is None:
            raise DomainError(401, "invalid_refresh_token", "Refresh token is missing or invalid.")
        return bundle

    async def authenticate_access_token(self, access_token: str) -> AuthContext:
        try:
            claims = decode_access_token(access_token, self._settings)
            organization_id = UUID(str(claims["org"]))
            user_id = UUID(str(claims["sub"]))
            membership_id = UUID(str(claims["membership"]))
            session_id = UUID(str(claims["sid"]))
        except (AccessTokenError, KeyError, ValueError) as error:
            raise DomainError(401, "invalid_access_token", "Authentication is required.") from error

        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, organization_id)
            active_session = await session.get(Session, session_id)
            if (
                active_session is None
                or active_session.revoked_at is not None
                or active_session.user_id != user_id
                or active_session.membership_id != membership_id
            ):
                raise DomainError(401, "invalid_access_token", "Authentication is required.")
            identity = await self._identity_for_user(session, user_id, active_only=True)
            if identity is None:
                raise DomainError(401, "invalid_access_token", "Authentication is required.")
            membership, user, role = identity
            if membership.id != membership_id:
                raise DomainError(401, "invalid_access_token", "Authentication is required.")
            permissions = frozenset(await self._permissions_for_role(session, role.id))
            return AuthContext(
                organization_id=organization_id,
                user_id=user_id,
                membership_id=membership_id,
                session_id=session_id,
                email=user.email,
                full_name=user.full_name,
                role_key=role.key,
                permissions=permissions,
            )

    async def logout(self, context: AuthContext, request_id: str) -> None:
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            await self._revoke_session(session, context.session_id, "logout")
            self._audit(
                session,
                organization_id=context.organization_id,
                actor_user_id=context.user_id,
                event_type="auth.logout",
                outcome="success",
                request_id=request_id,
                target_type="session",
                target_id=str(context.session_id),
            )

    async def logout_all(self, context: AuthContext, request_id: str) -> None:
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            session_ids = select(Session.id).where(
                Session.organization_id == context.organization_id,
                Session.user_id == context.user_id,
                Session.revoked_at.is_(None),
            )
            now = utc_now()
            await session.execute(
                update(RefreshToken)
                .where(RefreshToken.session_id.in_(session_ids))
                .values(revoked_at=now)
            )
            await session.execute(
                update(Session)
                .where(
                    Session.organization_id == context.organization_id,
                    Session.user_id == context.user_id,
                    Session.revoked_at.is_(None),
                )
                .values(revoked_at=now, revocation_reason="logout_all")
            )
            self._audit(
                session,
                organization_id=context.organization_id,
                actor_user_id=context.user_id,
                event_type="auth.logout_all",
                outcome="success",
                request_id=request_id,
            )

    async def forgot_password(
        self, *, organization_slug: str, email: str, request_id: str
    ) -> str | None:
        normalized_email = normalize_email(email)
        directory = await self._directory_for_slug(organization_slug)
        if directory is None:
            return None
        token: str | None = None
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, directory.organization_id)
            identity = await self._identity_for_email(session, normalized_email, active_only=True)
            if identity is not None:
                membership, user, _ = identity
                token = await self._issue_password_token(
                    session=session,
                    organization_id=directory.organization_id,
                    user_id=user.id,
                    purpose="password_reset",
                )
                self._audit(
                    session,
                    organization_id=directory.organization_id,
                    actor_user_id=user.id,
                    event_type="auth.password_reset_requested",
                    outcome="success",
                    request_id=request_id,
                    target_type="membership",
                    target_id=str(membership.id),
                )
        return token

    async def reset_password(self, *, token: str, new_password: str, request_id: str) -> None:
        token_hash = hash_opaque_token(token, self._settings)
        async with self._session_factory() as session:
            index = await session.get(CredentialTokenIndex, token_hash)
        if (
            index is None
            or index.token_type not in {"password_reset", "invitation"}
            or index.expires_at <= utc_now()
        ):
            raise DomainError(400, "invalid_reset_token", "The reset link is invalid or expired.")
        async with self._session_factory() as session:
            async with session.begin():
                await set_tenant_context(session, index.organization_id)
                reset = await session.get(PasswordResetToken, index.record_id, with_for_update=True)
                if reset is None or reset.used_at is not None or reset.expires_at <= utc_now():
                    raise DomainError(
                        400, "invalid_reset_token", "The reset link is invalid or expired."
                    )
                user = await session.get(User, reset.user_id)
                if user is None:
                    raise DomainError(
                        400, "invalid_reset_token", "The reset link is invalid or expired."
                    )
                user.password_hash = hash_password(new_password)
                user.is_active = True
                reset.used_at = utc_now()
                await session.delete(index)
                if reset.purpose == "invitation":
                    membership = await self._membership_for_user(session, user.id)
                    if membership is not None:
                        membership.status = "active"
                await self._revoke_user_sessions(
                    session, index.organization_id, user.id, "password_reset"
                )
                self._audit(
                    session,
                    organization_id=index.organization_id,
                    actor_user_id=user.id,
                    event_type="auth.password_reset_completed",
                    outcome="success",
                    request_id=request_id,
                )

    async def change_password(
        self, *, context: AuthContext, current_password: str, new_password: str, request_id: str
    ) -> None:
        async with self._session_factory() as session:
            async with session.begin():
                await set_tenant_context(session, context.organization_id)
                user = await session.get(User, context.user_id)
                if user is None or not verify_password(user.password_hash, current_password):
                    self._audit(
                        session,
                        organization_id=context.organization_id,
                        actor_user_id=context.user_id,
                        event_type="auth.password_change",
                        outcome="denied",
                        request_id=request_id,
                    )
                    invalid_current_password = True
                else:
                    invalid_current_password = False
                    user.password_hash = hash_password(new_password)
                    await self._revoke_user_sessions(
                        session, context.organization_id, context.user_id, "password_changed"
                    )
                    self._audit(
                        session,
                        organization_id=context.organization_id,
                        actor_user_id=context.user_id,
                        event_type="auth.password_change",
                        outcome="success",
                        request_id=request_id,
                    )
            if invalid_current_password:
                raise DomainError(400, "invalid_current_password", "Current password is incorrect.")

    async def invite_member(
        self,
        *,
        context: AuthContext,
        email: str,
        full_name: str,
        role_key: str,
        request_id: str,
    ) -> str:
        self.require_permission(context, "membership:manage")
        normalized_email = normalize_email(email)
        async with self._session_factory() as session:
            async with session.begin():
                await set_tenant_context(session, context.organization_id)
                role = await self._get_role(session, role_key)
                if (
                    role.organization_id is not None
                    and role.organization_id != context.organization_id
                ):
                    raise DomainError(
                        422,
                        "invalid_role",
                        "The selected role is not available in this organization.",
                    )
                user = await session.scalar(select(User).where(User.email == normalized_email))
                if user is None:
                    user = User(
                        id=uuid4(),
                        email=normalized_email,
                        full_name=full_name.strip(),
                        is_active=True,
                    )
                    session.add(user)
                    await session.flush()
                existing = await self._membership_for_user(session, user.id)
                if existing is not None:
                    raise DomainError(
                        409, "membership_exists", "This person already belongs to the organization."
                    )
                membership = OrganizationMembership(
                    id=uuid4(),
                    organization_id=context.organization_id,
                    user_id=user.id,
                    role_id=role.id,
                    status="invited",
                )
                session.add(membership)
                await session.flush()
                token = await self._issue_password_token(
                    session=session,
                    organization_id=context.organization_id,
                    user_id=user.id,
                    purpose="invitation",
                )
                self._audit(
                    session,
                    organization_id=context.organization_id,
                    actor_user_id=context.user_id,
                    event_type="membership.invited",
                    outcome="success",
                    request_id=request_id,
                    target_type="membership",
                    target_id=str(membership.id),
                )
            return token

    async def organization(
        self, *, context: AuthContext, organization_id: UUID, request_id: str
    ) -> Organization:
        self.require_permission(context, "organization:read")
        async with self._session_factory() as session:
            denied = False
            organization: Organization | None = None
            async with session.begin():
                await set_tenant_context(session, context.organization_id)
                organization = await session.get(Organization, organization_id)
                if organization is None:
                    denied = True
                    self._audit(
                        session,
                        organization_id=context.organization_id,
                        actor_user_id=context.user_id,
                        event_type="tenant.organization_read",
                        outcome="denied",
                        request_id=request_id,
                        target_type="organization",
                        target_id=str(organization_id),
                    )
            if denied:
                raise DomainError(404, "not_found", "Organization was not found.")
            assert organization is not None
            return organization

    async def authorize_storage_key(
        self, *, context: AuthContext, object_key: str, request_id: str
    ) -> str:
        from recall_radar_api.storage import ObjectKeyDenied, authorize_tenant_object_key

        async with self._session_factory() as session:
            denied = False
            try:
                authorized_key = authorize_tenant_object_key(context.organization_id, object_key)
            except ObjectKeyDenied:
                denied = True
                authorized_key = ""
            async with session.begin():
                await set_tenant_context(session, context.organization_id)
                if denied:
                    self._audit(
                        session,
                        organization_id=context.organization_id,
                        actor_user_id=context.user_id,
                        event_type="tenant.storage_read",
                        outcome="denied",
                        request_id=request_id,
                        target_type="object_key",
                        target_id=object_key[:120],
                    )
            if denied:
                raise DomainError(404, "not_found", "Object was not found.")
            return authorized_key

    async def presign_storage_download(
        self, *, context: AuthContext, object_key: str, request_id: str
    ) -> str:
        from recall_radar_api.storage import TenantObjectStorage

        authorized_key = await self.authorize_storage_key(
            context=context, object_key=object_key, request_id=request_id
        )
        download_url = TenantObjectStorage(self._settings).presign_download(authorized_key)
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            self._audit(
                session,
                organization_id=context.organization_id,
                actor_user_id=context.user_id,
                event_type="tenant.storage_download_url",
                outcome="success",
                request_id=request_id,
                target_type="object_key",
                target_id=authorized_key[:120],
            )
        return download_url

    async def audit_events(self, *, context: AuthContext) -> list[AuditEvent]:
        self.require_permission(context, "audit:read")
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            result = await session.scalars(
                select(AuditEvent)
                .where(AuditEvent.organization_id == context.organization_id)
                .order_by(AuditEvent.created_at.desc())
                .limit(100)
            )
            return list(result)

    def require_permission(self, context: AuthContext, permission: str) -> None:
        if not context.allows(permission):
            raise DomainError(
                403, "permission_denied", "You are not allowed to perform this action."
            )

    async def audit_permission_denied(
        self, *, context: AuthContext, permission: str, request_id: str
    ) -> None:
        async with self._session_factory() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            self._audit(
                session,
                organization_id=context.organization_id,
                actor_user_id=context.user_id,
                event_type="authorization.rbac",
                outcome="denied",
                request_id=request_id,
                target_type="permission",
                target_id=permission,
            )

    async def _directory_for_slug(self, organization_slug: str) -> OrganizationDirectory | None:
        async with self._session_factory() as session:
            return await session.scalar(
                select(OrganizationDirectory).where(
                    OrganizationDirectory.slug == organization_slug,
                    OrganizationDirectory.is_active.is_(True),
                )
            )

    async def _identity_for_email(
        self, session: AsyncSession, email: str, *, active_only: bool
    ) -> tuple[OrganizationMembership, User, Role] | None:
        query = (
            select(OrganizationMembership, User, Role)
            .join(User, User.id == OrganizationMembership.user_id)
            .join(Role, Role.id == OrganizationMembership.role_id)
            .where(User.email == email)
        )
        if active_only:
            query = query.where(OrganizationMembership.status == "active", User.is_active.is_(True))
        return (await session.execute(query)).one_or_none()

    async def _identity_for_user(
        self, session: AsyncSession, user_id: UUID, *, active_only: bool
    ) -> tuple[OrganizationMembership, User, Role] | None:
        query = (
            select(OrganizationMembership, User, Role)
            .join(User, User.id == OrganizationMembership.user_id)
            .join(Role, Role.id == OrganizationMembership.role_id)
            .where(User.id == user_id)
        )
        if active_only:
            query = query.where(OrganizationMembership.status == "active", User.is_active.is_(True))
        return (await session.execute(query)).one_or_none()

    async def _membership_for_user(
        self, session: AsyncSession, user_id: UUID
    ) -> OrganizationMembership | None:
        return await session.scalar(
            select(OrganizationMembership).where(OrganizationMembership.user_id == user_id)
        )

    async def _get_role(self, session: AsyncSession, role_key: str) -> Role:
        role = await session.scalar(select(Role).where(Role.key == role_key))
        if role is None:
            raise DomainError(422, "invalid_role", "The selected role is not available.")
        return role

    async def _permissions_for_role(self, session: AsyncSession, role_id: UUID) -> list[str]:
        result = await session.scalars(
            select(Permission.key)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_id)
            .order_by(Permission.key)
        )
        return list(result)

    async def _issue_session(
        self,
        *,
        session: AsyncSession,
        organization_id: UUID,
        user: User,
        membership: OrganizationMembership,
        role: Role,
        permissions: list[str],
        session_id: UUID | None = None,
        family_id: UUID | None = None,
        replacing: RefreshToken | None = None,
    ) -> AuthBundle:
        actual_session_id = session_id or uuid4()
        if session_id is None:
            session.add(
                Session(
                    id=actual_session_id,
                    organization_id=organization_id,
                    user_id=user.id,
                    membership_id=membership.id,
                )
            )
            await session.flush()
        refresh_token = new_opaque_token()
        refresh_token_hash = hash_opaque_token(refresh_token, self._settings)
        refresh_row = RefreshToken(
            id=uuid4(),
            organization_id=organization_id,
            session_id=actual_session_id,
            family_id=family_id or uuid4(),
            token_hash=refresh_token_hash,
            expires_at=utc_now() + timedelta(days=self._settings.jwt_refresh_token_ttl_days),
        )
        session.add(refresh_row)
        await session.flush()
        session.add(
            CredentialTokenIndex(
                token_hash=refresh_token_hash,
                token_type="refresh",
                organization_id=organization_id,
                record_id=refresh_row.id,
                expires_at=refresh_row.expires_at,
            )
        )
        if replacing is not None:
            replacing.replaced_by_id = refresh_row.id
        access_token = create_access_token(
            settings=self._settings,
            user_id=user.id,
            organization_id=organization_id,
            membership_id=membership.id,
            session_id=actual_session_id,
        )
        return AuthBundle(
            response=TokenResponse(
                access_token=access_token,
                expires_in_seconds=self._settings.jwt_access_token_ttl_minutes * 60,
                organization_id=organization_id,
                user=UserSummary(
                    id=user.id,
                    email=user.email,
                    full_name=user.full_name,
                    role=role.key,
                    permissions=permissions,
                ),
            ),
            refresh_token=refresh_token,
        )

    async def _issue_password_token(
        self,
        *,
        session: AsyncSession,
        organization_id: UUID,
        user_id: UUID,
        purpose: str,
    ) -> str:
        token = new_opaque_token()
        token_hash = hash_opaque_token(token, self._settings)
        record = PasswordResetToken(
            id=uuid4(),
            organization_id=organization_id,
            user_id=user_id,
            token_hash=token_hash,
            purpose=purpose,
            expires_at=utc_now()
            + timedelta(minutes=self._settings.password_reset_token_ttl_minutes),
        )
        session.add(record)
        session.add(
            CredentialTokenIndex(
                token_hash=token_hash,
                token_type=purpose,
                organization_id=organization_id,
                record_id=record.id,
                expires_at=record.expires_at,
            )
        )
        return token

    async def _revoke_session(self, session: AsyncSession, session_id: UUID, reason: str) -> None:
        now = utc_now()
        await session.execute(
            update(RefreshToken).where(RefreshToken.session_id == session_id).values(revoked_at=now)
        )
        await session.execute(
            update(Session)
            .where(Session.id == session_id, Session.revoked_at.is_(None))
            .values(revoked_at=now, revocation_reason=reason)
        )

    async def _revoke_user_sessions(
        self, session: AsyncSession, organization_id: UUID, user_id: UUID, reason: str
    ) -> None:
        session_ids = select(Session.id).where(
            Session.organization_id == organization_id,
            Session.user_id == user_id,
            Session.revoked_at.is_(None),
        )
        now = utc_now()
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.session_id.in_(session_ids))
            .values(revoked_at=now)
        )
        await session.execute(
            update(Session)
            .where(
                Session.organization_id == organization_id,
                Session.user_id == user_id,
                Session.revoked_at.is_(None),
            )
            .values(revoked_at=now, revocation_reason=reason)
        )

    def _audit(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        actor_user_id: UUID | None,
        event_type: str,
        outcome: str,
        request_id: str,
        target_type: str | None = None,
        target_id: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> None:
        session.add(
            AuditEvent(
                id=uuid4(),
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                event_type=event_type,
                outcome=outcome,
                target_type=target_type,
                target_id=target_id,
                request_id=request_id,
                metadata_json=metadata or {},
            )
        )

    def _login_rate_key(self, organization_slug: str, email: str) -> str:
        digest = hashlib.sha256(f"{organization_slug.lower()}:{email}".encode()).hexdigest()
        return f"auth:failed-login:{digest}"

    async def _ensure_login_not_limited(self, key: str) -> None:
        try:
            attempts = await self._redis.get(key)
        except Exception as error:
            raise DomainError(
                503, "rate_limit_unavailable", "Authentication is temporarily unavailable."
            ) from error
        if attempts is not None and int(attempts) >= 5:
            raise DomainError(
                429, "login_temporarily_locked", "Too many failed attempts. Try again later."
            )

    async def _register_failed_login(self, key: str) -> None:
        try:
            attempts = await self._redis.incr(key)
            if attempts == 1:
                await self._redis.expire(key, 15 * 60)
        except Exception:
            # Login must not proceed silently if the rate limiter is unavailable;
            # this is reached only after a failed credential check.
            return

    async def _clear_failed_logins(self, key: str) -> None:
        try:
            await self._redis.delete(key)
        except Exception:
            return
