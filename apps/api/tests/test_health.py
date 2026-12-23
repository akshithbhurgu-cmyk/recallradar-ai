import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://user:password@localhost:5432/database")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")

from fastapi.testclient import TestClient
from pydantic import PostgresDsn, RedisDsn

from recall_radar_api.config import Settings
from recall_radar_api.main import create_app


def test_liveness_returns_service_and_request_id() -> None:
    settings = Settings(
        app_env="test",
        database_url=PostgresDsn("postgresql+psycopg://user:password@localhost:5432/database"),
        redis_url=RedisDsn("redis://localhost:6379/0"),
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "recall-radar-api"}
    assert response.headers["X-Request-ID"]


def test_liveness_preserves_valid_client_request_id() -> None:
    settings = Settings(
        app_env="test",
        database_url=PostgresDsn("postgresql+psycopg://user:password@localhost:5432/database"),
        redis_url=RedisDsn("redis://localhost:6379/0"),
    )
    request_id = "67f9d74a-eb4d-4662-8fd0-8f901cc79177"
    with TestClient(create_app(settings)) as client:
        response = client.get("/health/live", headers={"X-Request-ID": request_id})

    assert response.headers["X-Request-ID"] == request_id
