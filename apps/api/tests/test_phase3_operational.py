from __future__ import annotations

import asyncio
import os
from uuid import UUID, uuid4

import httpx
from fastapi.testclient import TestClient
from pydantic import PostgresDsn, RedisDsn
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from recall_radar_api.config import Settings
from recall_radar_api.main import create_app
from recall_radar_api.storage import TenantObjectStorage, build_tenant_object_key
from recall_radar_api.synthetic import _seed_organization


def phase3_settings() -> Settings:
    return Settings(
        app_env="development",
        database_url=PostgresDsn(
            os.environ.get(
                "DATABASE_URL",
                "postgresql+psycopg://recall_radar:change-me-for-local-development@localhost:5433/recall_radar",
            )
        ),
        redis_url=RedisDsn(os.environ.get("REDIS_URL", "redis://localhost:6380/0")),
        jwt_access_token_secret="phase3-integration-test-secret-for-recall-radar",
    )


def signup(client: TestClient, prefix: str) -> dict[str, object]:
    response = client.post(
        "/auth/signup",
        json={
            "organization_name": f"{prefix} Foods",
            "organization_slug": prefix,
            "full_name": f"{prefix} Administrator",
            "email": f"admin-{prefix}@example.test",
            "password": "A secure phase three password",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def authorization(access_token: object) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def test_csv_import_is_validated_idempotent_and_tenant_scoped() -> None:
    suffix = uuid4().hex[:10]
    with TestClient(create_app(phase3_settings())) as client:
        north = signup(client, f"northphase3{suffix}")
        south = signup(client, f"southphase3{suffix}")
        north_headers = authorization(north["access_token"])
        south_headers = authorization(south["access_token"])
        invalid = client.post(
            "/operational/imports/preview",
            headers=north_headers,
            json={
                "resource_type": "locations",
                "idempotency_key": f"invalid-{suffix}",
                "csv_content": "code,name,location_type,city\nCK-01,Central,central_kitchen,Bengaluru\nOUT-01,Outlet,invalid,Mumbai\n",
            },
        )
        assert invalid.status_code == 201, invalid.text
        invalid_job = invalid.json()
        assert invalid_job["valid_rows"] == 1
        assert invalid_job["rows"][1]["errors"] == [
            "location_type must be central_kitchen, warehouse, or outlet"
        ]
        assert (
            client.post(
                f"/operational/imports/{invalid_job['id']}/commit", headers=north_headers
            ).status_code
            == 422
        )
        preview = client.post(
            "/operational/imports/preview",
            headers=north_headers,
            json={
                "resource_type": "locations",
                "idempotency_key": f"valid-{suffix}",
                "csv_content": "code,name,location_type,city\nCK-02,Central Kitchen,central_kitchen,Bengaluru\n",
            },
        )
        assert preview.status_code == 201, preview.text
        job = preview.json()
        replay_preview = client.post(
            "/operational/imports/preview",
            headers=north_headers,
            json={
                "resource_type": "locations",
                "idempotency_key": f"valid-{suffix}",
                "csv_content": "code,name,location_type,city\nCK-02,Central Kitchen,central_kitchen,Bengaluru\n",
            },
        )
        assert replay_preview.json()["id"] == job["id"]
        assert (
            client.post(
                f"/operational/imports/{job['id']}/commit", headers=north_headers
            ).status_code
            == 200
        )
        replay_commit = client.post(
            f"/operational/imports/{job['id']}/commit", headers=north_headers
        )
        assert replay_commit.status_code == 200
        assert replay_commit.json()["status"] == "committed"
        assert (
            client.get("/operational/locations", headers=north_headers).json()[0]["code"] == "CK-02"
        )
        assert (
            client.post(
                f"/operational/imports/{job['id']}/commit", headers=south_headers
            ).status_code
            == 404
        )


def test_synthetic_world_and_gold_truth_are_generated_together() -> None:
    suffix = uuid4().hex[:10]
    settings = phase3_settings()
    with TestClient(create_app(settings)) as client:
        tenant = signup(client, f"synthetic{suffix}")
        organization_id = UUID(str(tenant["organization_id"]))
        engine = create_async_engine(str(settings.database_url), pool_pre_ping=True)
        try:
            asyncio.run(
                _seed_organization(
                    async_sessionmaker[AsyncSession](engine, expire_on_commit=False),
                    organization_id,
                    TenantObjectStorage(settings),
                )
            )
        finally:
            asyncio.run(engine.dispose())
        overview = client.get(
            "/operational/overview", headers=authorization(tenant["access_token"])
        )
        assert overview.status_code == 200, overview.text
        assert overview.json()["counts"] == {
            "locations": 9,
            "suppliers": 6,
            "supplier_products": 8,
            "ingredients": 8,
            "recipes": 7,
            "recipe_versions": 8,
            "menu_items": 7,
            "batches": 9,
            "inventory_events": 18,
            "stock_balances": 18,
            "transfers": 9,
        }
        gold_key = build_tenant_object_key(organization_id, "synthetic/gold-truth.json")
        gold_url = client.get(
            f"/storage/download/{gold_key}", headers=authorization(tenant["access_token"])
        )
        assert gold_url.status_code == 200, gold_url.text
        gold_truth = httpx.get(gold_url.json()["download_url"], timeout=5).json()
        assert gold_truth["correct_facts"]["batch_code"] == "CM-2401-R"
        assert len(gold_truth["affected_locations"]) == 3
        assert len(gold_truth["expected_exclusions"]) == 1
