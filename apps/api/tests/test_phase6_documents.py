from __future__ import annotations

import base64
import os
from uuid import uuid4

import fitz  # type: ignore[import-untyped]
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
        jwt_access_token_secret="phase6-test-secret",
    )


def pdf_bytes() -> bytes:
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Supplier notice\nBatch code: CM-2401-R\nExpiry date: 2026-12-31")
    result = pdf.tobytes()
    pdf.close()
    return result


def test_document_extract_confirm_and_duplicate_protection() -> None:
    suffix = uuid4().hex[:10]
    with TestClient(create_app(settings())) as client:
        signup = client.post(
            "/auth/signup",
            json={
                "organization_name": "Document Foods",
                "organization_slug": f"docs{suffix}",
                "full_name": "Admin",
                "email": f"admin{suffix}@example.test",
                "password": "A secure document password",
            },
        ).json()
        headers = {"Authorization": f"Bearer {signup['access_token']}"}
        incident = client.post(
            "/incidents",
            headers=headers,
            json={"title": "Document recall", "severity": "high", "source_text": "supplier notice"},
        ).json()
        content = pdf_bytes()
        payload = {
            "incident_id": incident["id"],
            "file_name": "notice.pdf",
            "content_type": "application/pdf",
            "content_base64": base64.b64encode(content).decode(),
        }
        uploaded = client.post("/documents", headers=headers, json=payload)
        assert uploaded.status_code == 201, uploaded.text
        document_id = uploaded.json()["id"]
        processed = client.post(f"/documents/{document_id}/process", headers=headers)
        assert processed.status_code == 200, processed.text
        facts = processed.json()["runs"][0]["facts"]
        assert {fact["fact_key"] for fact in facts} == {"batch_code", "expiry_date"}
        confirmed = client.post(
            f"/documents/{document_id}/facts",
            headers=headers,
            json={
                "fact_key": "batch_code",
                "fact_value": "CM-2401-R",
                "note": "Verified against notice",
            },
        )
        assert confirmed.status_code == 200
        assert client.post("/documents", headers=headers, json=payload).status_code == 409
        other = client.post(
            "/auth/signup",
            json={
                "organization_name": "Other Docs",
                "organization_slug": f"other{suffix}",
                "full_name": "Other",
                "email": f"other{suffix}@example.test",
                "password": "A secure other password",
            },
        ).json()
        assert (
            client.get(
                f"/documents/{document_id}",
                headers={"Authorization": f"Bearer {other['access_token']}"},
            ).status_code
            == 404
        )


def test_document_rejects_eicar_marker() -> None:
    suffix = uuid4().hex[:10]
    with TestClient(create_app(settings())) as client:
        signup = client.post(
            "/auth/signup",
            json={
                "organization_name": "Scan Foods",
                "organization_slug": f"scan{suffix}",
                "full_name": "Admin",
                "email": f"scan{suffix}@example.test",
                "password": "A secure scan password",
            },
        ).json()
        headers = {"Authorization": f"Bearer {signup['access_token']}"}
        incident = client.post(
            "/incidents",
            headers=headers,
            json={"title": "Scan recall", "severity": "low", "source_text": "manual"},
        ).json()
        payload = {
            "incident_id": incident["id"],
            "file_name": "scan.png",
            "content_type": "image/png",
            "content_base64": base64.b64encode(b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE").decode(),
        }
        assert client.post("/documents", headers=headers, json=payload).status_code == 422
