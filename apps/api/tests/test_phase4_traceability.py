from __future__ import annotations

import asyncio
import os
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import PostgresDsn, RedisDsn
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from recall_radar_api.config import Settings
from recall_radar_api.main import create_app
from recall_radar_api.storage import TenantObjectStorage, build_tenant_object_key
from recall_radar_api.synthetic import _seed_organization


def phase4_settings() -> Settings:
    return Settings(
        app_env="development",
        database_url=PostgresDsn(
            os.environ.get(
                "DATABASE_URL",
                "postgresql+psycopg://recall_radar:change-me-for-local-development@localhost:5433/recall_radar",
            )
        ),
        redis_url=RedisDsn(os.environ.get("REDIS_URL", "redis://localhost:6380/0")),
        jwt_access_token_secret="phase4-integration-test-secret-for-recall-radar",
    )


def signup(client: TestClient, prefix: str) -> dict[str, object]:
    response = client.post(
        "/auth/signup",
        json={
            "organization_name": f"{prefix} Foods",
            "organization_slug": prefix,
            "full_name": f"{prefix} Administrator",
            "email": f"admin-{prefix}@example.test",
            "password": "A secure phase four password",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def headers(token: object) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_gold_truth_traceability_is_exact_explainable_and_immutable() -> None:
    suffix = uuid4().hex[:10]
    settings = phase4_settings()
    with TestClient(create_app(settings)) as client:
        north = signup(client, f"trace{suffix}")
        south = signup(client, f"other{suffix}")
        organization_id = UUID(str(north["organization_id"]))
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
        exact = client.post(
            "/traceability/runs",
            headers=headers(north["access_token"]),
            json={"batch_identifier": "CM-2401-R", "product": "CocoNut Milc"},
        )
        assert exact.status_code == 201, exact.text
        graph = exact.json()
        nodes = graph["nodes"]
        gold_url = client.get(
            f"/storage/download/{build_tenant_object_key(organization_id, 'synthetic/gold-truth.json')}",
            headers=headers(north["access_token"]),
        )
        assert gold_url.status_code == 200, gold_url.text
        gold_truth = httpx.get(gold_url.json()["download_url"], timeout=5).json()
        assert {node["node_type"] for node in nodes} >= {
            "supplier",
            "supplier_product",
            "purchase_reference",
            "goods_receipt",
            "batch",
            "inventory_event",
            "location",
            "ingredient",
            "recipe",
            "recipe_version",
            "menu_item",
        }
        assert any(
            node["label"] == "CM-2401-R" and node["classification"] == "exact" for node in nodes
        )
        assert any(
            node["label"] == "CM-2402-SAFE" and node["classification"] == "excluded"
            for node in nodes
        )
        exact_entities = {
            node["entity_id"] for node in nodes if node["classification"] != "excluded"
        }
        assert set(gold_truth["affected_batches"]).issubset(exact_entities)
        assert set(gold_truth["affected_locations"]).issubset(exact_entities)
        assert set(gold_truth["affected_recipe_versions"]).issubset(exact_entities)
        assert set(gold_truth["affected_menu_items"]).issubset(exact_entities)
        excluded_entities = {
            node["entity_id"] for node in nodes if node["classification"] == "excluded"
        }
        assert set(gold_truth["expected_exclusions"]).issubset(excluded_entities)
        assert all(node["explanation"] and node["path"] for node in nodes)
        assert graph["edges"]
        replay = client.get(
            f"/traceability/runs/{graph['id']}", headers=headers(north["access_token"])
        )
        assert replay.status_code == 200
        assert replay.json()["snapshot_sha256"] == graph["snapshot_sha256"]
        assert (
            client.get(
                f"/traceability/runs/{graph['id']}", headers=headers(south["access_token"])
            ).status_code
            == 404
        )
        normalized = client.post(
            "/traceability/runs",
            headers=headers(north["access_token"]),
            json={"batch_identifier": "cm 2401 r", "product": "Coconut Milk"},
        )
        assert normalized.status_code == 201, normalized.text
        assert any(
            node["label"] == "CM-2401-R" and node["classification"] == "probable"
            for node in normalized.json()["nodes"]
        )

    sync_engine = create_engine(str(settings.database_url))
    try:
        with sync_engine.connect() as connection:
            transaction = connection.begin()
            connection.execute(
                text("SELECT set_config('app.organization_id', :organization_id, true)"),
                {"organization_id": str(organization_id)},
            )
            decision_id = connection.execute(
                text("SELECT id FROM impact_decisions ORDER BY created_at DESC LIMIT 1")
            ).scalar_one()
            with pytest.raises(DBAPIError):
                connection.execute(
                    text("UPDATE impact_decisions SET rationale = 'mutated' WHERE id = :id"),
                    {"id": decision_id},
                )
            transaction.rollback()
    finally:
        sync_engine.dispose()
