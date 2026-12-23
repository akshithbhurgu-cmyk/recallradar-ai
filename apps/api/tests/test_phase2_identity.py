from __future__ import annotations

import os
from uuid import UUID, uuid4

import httpx
from fastapi.testclient import TestClient
from pydantic import PostgresDsn, RedisDsn
from sqlalchemy import create_engine, text

from recall_radar_api.config import Settings
from recall_radar_api.main import create_app
from recall_radar_api.storage import TenantObjectStorage, build_tenant_object_key


def phase2_settings() -> Settings:
    return Settings(
        app_env="development",
        database_url=PostgresDsn(
            os.environ.get(
                "DATABASE_URL",
                "postgresql+psycopg://recall_radar:change-me-for-local-development@localhost:5433/recall_radar",
            )
        ),
        redis_url=RedisDsn(os.environ.get("REDIS_URL", "redis://localhost:6380/0")),
        jwt_access_token_secret="phase2-integration-test-secret-for-recall-radar",
    )


def signup(client: TestClient, *, prefix: str) -> dict[str, object]:
    response = client.post(
        "/auth/signup",
        json={
            "organization_name": f"{prefix} Foods",
            "organization_slug": prefix.lower(),
            "full_name": f"{prefix} Administrator",
            "email": f"admin-{prefix.lower()}@example.test",
            "password": "A secure phase two password",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def authorization(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def test_two_organizations_are_isolated_by_api_storage_and_rls() -> None:
    suffix = uuid4().hex[:10]
    settings = phase2_settings()
    with TestClient(create_app(settings)) as client:
        north = signup(client, prefix=f"north-{suffix}")
        south = signup(client, prefix=f"south-{suffix}")

        north_token = str(north["access_token"])
        north_org_id = str(north["organization_id"])
        south_org_id = str(south["organization_id"])
        north_object_key = build_tenant_object_key(UUID(north_org_id), "phase2/north.txt")
        south_object_key = build_tenant_object_key(UUID(south_org_id), "phase2/south.txt")
        storage = TenantObjectStorage(settings)
        storage.put_bytes(north_object_key, b"north tenant only", "text/plain")
        storage.put_bytes(south_object_key, b"south tenant only", "text/plain")

        own_response = client.get(
            f"/organizations/{north_org_id}", headers=authorization(north_token)
        )
        assert own_response.status_code == 200
        assert own_response.json()["id"] == north_org_id

        cross_response = client.get(
            f"/organizations/{south_org_id}", headers=authorization(north_token)
        )
        assert cross_response.status_code == 404

        cross_storage = client.post(
            "/storage/access-check",
            headers=authorization(north_token),
            json={"object_key": f"organizations/{south_org_id}/incidents/notice.pdf"},
        )
        assert cross_storage.status_code == 404

        own_download = client.get(
            f"/storage/download/{north_object_key}", headers=authorization(north_token)
        )
        assert own_download.status_code == 200, own_download.text
        signed_response = httpx.get(own_download.json()["download_url"], timeout=5)
        assert signed_response.status_code == 200
        assert signed_response.content == b"north tenant only"

        cross_download = client.get(
            f"/storage/download/{south_object_key}", headers=authorization(north_token)
        )
        assert cross_download.status_code == 404

        audit_response = client.get("/audit-events", headers=authorization(north_token))
        assert audit_response.status_code == 200
        event_types = {event["event_type"] for event in audit_response.json()}
        assert "tenant.organization_read" in event_types
        assert "tenant.storage_read" in event_types
        assert "tenant.storage_download_url" in event_types

    # FORCE RLS must deny unscoped and cross-tenant raw SQL, not just API calls.
    engine = create_engine(str(settings.database_url))
    try:
        with engine.begin() as connection:
            unscoped = connection.execute(text("SELECT count(*) FROM organizations")).scalar_one()
            assert unscoped == 0
            connection.execute(
                text("SELECT set_config('app.organization_id', :organization_id, true)"),
                {"organization_id": north_org_id},
            )
            visible = connection.execute(text("SELECT id::text FROM organizations")).scalars().all()
            assert visible == [north_org_id]
            role_keys = set(connection.execute(text("SELECT key FROM roles")).scalars().all())
            assert role_keys == {
                "platform_administrator",
                "organization_administrator",
                "food_safety_manager",
                "central_operations_manager",
                "procurement_supply_chain_user",
                "outlet_manager",
                "auditor_viewer",
            }
    finally:
        engine.dispose()


def test_refresh_reuse_revokes_the_entire_session_family() -> None:
    suffix = uuid4().hex[:10]
    with TestClient(create_app(phase2_settings())) as client:
        login = signup(client, prefix=f"refresh-{suffix}")
        original_refresh = client.cookies.get("refresh_token")
        assert original_refresh

        refreshed = client.post("/auth/refresh")
        assert refreshed.status_code == 200, refreshed.text
        new_access_token = refreshed.json()["access_token"]

        replay = client.post("/auth/refresh", cookies={"refresh_token": original_refresh})
        assert replay.status_code == 401

        invalidated_access = client.get("/auth/me", headers=authorization(new_access_token))
        assert invalidated_access.status_code == 401
        assert login["access_token"] != new_access_token


def test_password_reset_and_rbac_denial_are_audited() -> None:
    suffix = uuid4().hex[:10]
    password = "A secure phase two password"
    new_password = "A replacement phase two password"
    with TestClient(create_app(phase2_settings())) as client:
        admin = signup(client, prefix=f"invite-{suffix}")
        admin_headers = authorization(str(admin["access_token"]))

        forgot = client.post(
            "/auth/forgot-password",
            json={
                "organization_slug": f"invite-{suffix}",
                "email": f"admin-invite-{suffix}@example.test",
            },
        )
        assert forgot.status_code == 200
        reset_token = forgot.json()["reset_token"]
        assert reset_token

        reset = client.post(
            "/auth/reset-password",
            json={"token": reset_token, "new_password": new_password},
        )
        assert reset.status_code == 200

        old_login = client.post(
            "/auth/login",
            json={
                "organization_slug": f"invite-{suffix}",
                "email": f"admin-invite-{suffix}@example.test",
                "password": password,
            },
        )
        assert old_login.status_code == 401

        new_login = client.post(
            "/auth/login",
            json={
                "organization_slug": f"invite-{suffix}",
                "email": f"admin-invite-{suffix}@example.test",
                "password": new_password,
            },
        )
        assert new_login.status_code == 200

        invitation = client.post(
            "/organizations/members/invitations",
            headers=authorization(str(new_login.json()["access_token"])),
            json={
                "email": f"outlet-{suffix}@example.test",
                "full_name": "Outlet Manager",
                "role_key": "outlet_manager",
            },
        )
        assert invitation.status_code == 200, invitation.text
        invitation_token = invitation.json()["invitation_token"]
        assert invitation_token

        accepted = client.post(
            "/auth/reset-password",
            json={"token": invitation_token, "new_password": "Outlet manager password"},
        )
        assert accepted.status_code == 200
        outlet_login = client.post(
            "/auth/login",
            json={
                "organization_slug": f"invite-{suffix}",
                "email": f"outlet-{suffix}@example.test",
                "password": "Outlet manager password",
            },
        )
        assert outlet_login.status_code == 200
        denied = client.get(
            "/audit-events", headers=authorization(outlet_login.json()["access_token"])
        )
        assert denied.status_code == 403

        audited = client.get("/audit-events", headers=admin_headers)
        assert audited.status_code == 401  # Password reset revokes the previous admin session.
        audited = client.get(
            "/audit-events", headers=authorization(str(new_login.json()["access_token"]))
        )
        assert audited.status_code == 200
        assert "authorization.rbac" in {event["event_type"] for event in audited.json()}


def test_failed_login_is_rate_limited_and_logout_all_revokes_sessions() -> None:
    suffix = uuid4().hex[:10]
    password = "A secure phase two password"
    with TestClient(create_app(phase2_settings())) as client:
        first_session = signup(client, prefix=f"sessions-{suffix}")
        second_session = client.post(
            "/auth/login",
            json={
                "organization_slug": f"sessions-{suffix}",
                "email": f"admin-sessions-{suffix}@example.test",
                "password": password,
            },
        )
        assert second_session.status_code == 200
        second_access_token = second_session.json()["access_token"]

        sign_out = client.post("/auth/logout-all", headers=authorization(second_access_token))
        assert sign_out.status_code == 200
        assert (
            client.get(
                "/auth/me", headers=authorization(str(first_session["access_token"]))
            ).status_code
            == 401
        )
        assert client.get("/auth/me", headers=authorization(second_access_token)).status_code == 401

        for _ in range(5):
            rejected = client.post(
                "/auth/login",
                json={
                    "organization_slug": f"sessions-{suffix}",
                    "email": f"admin-sessions-{suffix}@example.test",
                    "password": "not the correct password",
                },
            )
            assert rejected.status_code == 401
        locked = client.post(
            "/auth/login",
            json={
                "organization_slug": f"sessions-{suffix}",
                "email": f"admin-sessions-{suffix}@example.test",
                "password": password,
            },
        )
        assert locked.status_code == 429
