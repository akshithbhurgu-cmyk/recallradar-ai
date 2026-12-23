from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import PostgresDsn, RedisDsn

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
        jwt_access_token_secret="phase5-test-secret",
    )


def test_complete_manual_recall_workflow_without_ai() -> None:
    suffix = uuid4().hex[:10]
    with TestClient(create_app(settings())) as client:
        admin = client.post(
            "/auth/signup",
            json={
                "organization_name": "Phase Five Foods",
                "organization_slug": f"phasefive{suffix}",
                "full_name": "Admin",
                "email": f"admin{suffix}@example.test",
                "password": "A secure phase five password",
            },
        ).json()
        admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
        invitation = client.post(
            "/organizations/members/invitations",
            headers=admin_headers,
            json={
                "email": f"outlet{suffix}@example.test",
                "full_name": "Outlet",
                "role_key": "outlet_manager",
            },
        ).json()
        assert (
            client.post(
                "/auth/reset-password",
                json={
                    "token": invitation["invitation_token"],
                    "new_password": "Outlet secure password",
                },
            ).status_code
            == 200
        )
        outlet = client.post(
            "/auth/login",
            json={
                "organization_slug": f"phasefive{suffix}",
                "email": f"outlet{suffix}@example.test",
                "password": "Outlet secure password",
            },
        ).json()
        outlet_headers = {"Authorization": f"Bearer {outlet['access_token']}"}
        incident = client.post(
            "/incidents",
            headers=admin_headers,
            json={
                "title": "Coconut recall",
                "severity": "high",
                "source_text": "Manual supplier recall notice",
            },
        )
        assert incident.status_code == 201, incident.text
        incident_id = incident.json()["id"]
        assert (
            client.post(
                f"/incidents/{incident_id}/facts",
                headers=admin_headers,
                json={
                    "fact_key": "batch_code",
                    "fact_value": "CM-2401-R",
                    "evidence_note": "confirmed manually",
                },
            ).status_code
            == 200
        )
        plan = client.post(
            f"/incidents/{incident_id}/plans",
            headers=admin_headers,
            json={"body": {"containment": "quarantine stock"}},
        )
        assert plan.status_code == 200, plan.text
        version_id = plan.json()["response_plan_version_id"]
        assert (
            client.post(
                f"/incidents/{incident_id}/approvals",
                params={"version_id": version_id},
                headers=admin_headers,
                json={"decision": "approve", "reason": "approved by safety lead"},
            ).json()["state"]
            == "executing"
        )
        assert (
            client.put(
                "/incidents/policy",
                headers=admin_headers,
                json={"escalation_threshold_minutes": [1]},
            ).status_code
            == 200
        )
        task = client.post(
            f"/incidents/{incident_id}/tasks",
            headers=admin_headers,
            json={
                "response_plan_version_id": version_id,
                "assignee_user_id": outlet["user"]["id"],
                "title": "Quarantine stock",
                "due_at": (datetime.now(UTC) - timedelta(minutes=2)).isoformat(),
            },
        )
        assert task.status_code == 200, task.text
        task_id = task.json()["task_id"]
        assert (
            client.post(f"/incidents/{incident_id}/escalations", headers=admin_headers).json()[
                "created"
            ]
            == 1
        )
        partial = client.post(f"/incidents/{incident_id}/reports", headers=admin_headers)
        assert partial.json()["is_final"] is False
        assert (
            client.post(f"/incidents/tasks/{task_id}/acknowledge", headers=outlet_headers).json()[
                "status"
            ]
            == "acknowledged"
        )
        evidence = client.post(
            f"/incidents/tasks/{task_id}/evidence",
            headers=outlet_headers,
            json={"comment": "Stock isolated", "quantity": 12, "content_base64": "cGhvdG8="},
        )
        assert evidence.status_code == 200, evidence.text
        assert (
            client.post(
                f"/incidents/tasks/{task_id}/acknowledge",
                params={"complete": "true"},
                headers=outlet_headers,
            ).json()["status"]
            == "completed"
        )
        assert (
            client.post(f"/incidents/{incident_id}/close", headers=admin_headers).json()["state"]
            == "closed"
        )
        final = client.post(f"/incidents/{incident_id}/reports", headers=admin_headers)
        assert final.json()["is_final"] is True
        events = client.get("/audit-events", headers=admin_headers).json()
        assert {
            "incident.create",
            "incident.plan_approve",
            "incident.task_evidence",
            "incident.close",
        }.issubset({event["event_type"] for event in events})
