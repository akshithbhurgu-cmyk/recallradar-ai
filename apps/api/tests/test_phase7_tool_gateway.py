from __future__ import annotations

import asyncio
import os
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import PostgresDsn, RedisDsn

from recall_radar_api.ai.gateway import AIToolGateway
from recall_radar_api.auth.service import AuthService, DomainError
from recall_radar_api.config import Settings
from recall_radar_api.main import create_app


def settings() -> Settings:
    return Settings(
        app_env="development",
        database_url=PostgresDsn(
            os.environ.get(
                "DATABASE_URL",
                "postgresql+psycopg://recall_radar:change-me-for-local-development@localhost:5433/recall_radar",
            )
        ),
        redis_url=RedisDsn(os.environ.get("REDIS_URL", "redis://localhost:6380/0")),
        jwt_access_token_secret="phase7-tool-gateway-test-secret",
    )


def _signup(client: TestClient, suffix: str, name: str) -> dict[str, object]:
    response = client.post(
        "/auth/signup",
        json={
            "organization_name": name,
            "organization_slug": f"{name.lower().replace(' ', '')}{suffix}",
            "full_name": "Admin",
            "email": f"admin-{name.lower().replace(' ', '')}-{suffix}@example.test",
            "password": "A secure phase seven password",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _context(client: TestClient, access_token: str):
    service = AuthService(
        session_factory=client.app.state.session_factory,
        redis=client.app.state.redis,
        settings=client.app.state.settings,
    )
    return asyncio.run(service.authenticate_access_token(access_token))


def _deny(gateway: AIToolGateway, **kwargs: object) -> None:
    with pytest.raises(DomainError) as error:
        asyncio.run(gateway.authorize(**kwargs))
    assert error.value.code == "ai_tool_denied"


def test_ai_tool_gateway_denies_and_audits_tenant_role_state_and_tool() -> None:
    suffix = uuid4().hex[:10]
    with TestClient(create_app(settings())) as client:
        north = _signup(client, suffix, "North Gate")
        south = _signup(client, suffix, "South Gate")
        north_token = str(north["access_token"])
        south_token = str(south["access_token"])
        north_headers = {"Authorization": f"Bearer {north_token}"}
        incident = client.post(
            "/incidents",
            headers=north_headers,
            json={"title": "Gateway recall", "severity": "high", "source_text": "verified source"},
        ).json()
        incident_id = UUID(incident["id"])
        north_context = _context(client, north_token)
        south_context = _context(client, south_token)
        gateway = AIToolGateway(session_factory=client.app.state.session_factory)

        # Cross-tenant identifiers deliberately look like absent identifiers under RLS.
        for _ in range(5):
            _deny(
                gateway,
                context=south_context,
                incident_id=incident_id,
                tool_name="traceability.run",
                request_id=str(uuid4()),
            )
        # An organization administrator has no authority to ask the AI to mutate state.
        for tool_name in ("incident.close", "incident.alter", "task.create", "report.send", "approval.bypass"):
            _deny(
                gateway,
                context=north_context,
                incident_id=incident_id,
                tool_name=tool_name,
                request_id=str(uuid4()),
            )
        # Traceability is only usable during a confirmed investigation, never from draft.
        for _ in range(5):
            _deny(
                gateway,
                context=north_context,
                incident_id=incident_id,
                tool_name="traceability.run",
                request_id=str(uuid4()),
            )
        # A manually constructed role context without traceability permission is also denied.
        denied_role = north_context.__class__(
            organization_id=north_context.organization_id,
            user_id=north_context.user_id,
            membership_id=north_context.membership_id,
            session_id=north_context.session_id,
            email=north_context.email,
            full_name=north_context.full_name,
            role_key="outlet_manager",
            permissions=frozenset(),
        )
        for _ in range(5):
            _deny(
                gateway,
                context=denied_role,
                incident_id=incident_id,
                tool_name="traceability.run",
                request_id=str(uuid4()),
            )
        audit = client.get("/audit-events", headers=north_headers)
        assert audit.status_code == 200, audit.text
        denials = [event for event in audit.json() if event["event_type"] == "ai.tool_denied"]
        assert len(denials) == 15
        south_audit = client.get("/audit-events", headers={"Authorization": f"Bearer {south_token}"})
        assert south_audit.status_code == 200, south_audit.text
        assert len([event for event in south_audit.json() if event["event_type"] == "ai.tool_denied"]) == 5
