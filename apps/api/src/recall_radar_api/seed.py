"""Development-only Phase 2 seed identities for manual tenancy checks."""

from __future__ import annotations

import asyncio

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from recall_radar_api.auth.service import AuthService, DomainError
from recall_radar_api.config import get_settings
from recall_radar_api.storage import TenantObjectStorage, build_tenant_object_key

DEMO_ORGANIZATIONS = (
    {
        "organization_name": "Northstar Kitchens",
        "organization_slug": "northstar-demo",
        "full_name": "Northstar Administrator",
        "email": "admin@northstar.demo",
        "password": "Northstar-Demo-Password-2026!",
    },
    {
        "organization_name": "Southwind Foods",
        "organization_slug": "southwind-demo",
        "full_name": "Southwind Administrator",
        "email": "admin@southwind.demo",
        "password": "Southwind-Demo-Password-2026!",
    },
)


async def seed() -> None:
    settings = get_settings()
    if settings.app_env != "development":
        raise RuntimeError("Phase 2 demo identities can only be seeded in development.")

    engine = create_async_engine(str(settings.database_url), pool_pre_ping=True)
    redis = Redis.from_url(str(settings.redis_url), decode_responses=True)
    service = AuthService(
        session_factory=async_sessionmaker(engine, expire_on_commit=False),
        redis=redis,
        settings=settings,
    )
    storage = TenantObjectStorage(settings)
    try:
        for organization in DEMO_ORGANIZATIONS:
            try:
                bundle = await service.signup(**organization, request_id="phase2-development-seed")
                organization_id = bundle.response.organization_id
                print(f"Seeded {organization['organization_slug']} ({organization['email']}).")
            except DomainError as error:
                if error.code == "organization_exists":
                    directory = await service._directory_for_slug(organization["organization_slug"])
                    if directory is None:
                        raise RuntimeError(
                            "Existing demo organization could not be resolved."
                        ) from error
                    organization_id = directory.organization_id
                    print(f"Skipped existing {organization['organization_slug']}.")
                else:
                    raise
            storage.put_bytes(
                build_tenant_object_key(organization_id, "phase2/isolation-check.txt"),
                f"Storage access is limited to {organization['organization_slug']}.\n".encode(),
                "text/plain",
            )
    finally:
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
