# RecallRadar India — Developer Build Spec Amendment

**Status:** Approved implementation clarification, 2026-10-07

This amendment updates the attached Developer Build Spec where it conflicts with the verified local environment. It is part of the frozen implementation guidance until the canonical build spec is copied into this repository's `docs/` directory.

## Platform baseline

Do **not** downgrade the working foundation merely to match the earlier illustrative versions. Use the following verified local baseline:

| Component | Baseline |
| --- | --- |
| Node.js | 25.x |
| pnpm | 11.19.0 |
| Python | 3.14.x |
| PostgreSQL | 17.11 |
| pgvector | 0.8.7 on PostgreSQL 17 |
| SQLAlchemy | 2.1.3 |
| Alembic | 1.20.0 |
| Psycopg | 3.3.6 |
| Dramatiq, when introduced | 2.2.1 with the Redis extra |

The API project must continue to constrain Python to the 3.14 series, and CI must use the same major/minor version. PostgreSQL and pgvector image references must be pinned to an explicit compatible release before any production deployment; a moving major tag is acceptable only for this local foundation while the exact image digest is recorded by CI.

## Compatibility decision

No hard compatibility ceiling was found that requires a downgrade:

- SQLAlchemy 2.1.3 requires Python 3.11 or later and runs in the verified Python 3.14 environment.
- Alembic 1.20.0 supports Python 3.10 or later, requires SQLAlchemy 2.0 or later, and explicitly includes Python 3.14 support.
- Psycopg 3.3.6 ships a CPython 3.14 binary wheel for the supported local architecture.
- Dramatiq 2.2.1 declares Python 3.14 support. It remains deferred until the worker is introduced; adding it must include the Redis-backed worker integration test in CI.
- pgvector supports PostgreSQL 13 and later. The verified local image runs PostgreSQL 17.11 with pgvector 0.8.7; the baseline migration successfully enables the `vector` extension.

## Health endpoint contract

The API health routes are intentionally:

- `GET /health/live` — process liveness only.
- `GET /health/ready` — database and Redis readiness.

References in the Developer Build Spec to `/health` and `/ready` mean these routes; do not rename or replace them.

## Authorization and tenant-isolation invariant

RBAC and Row-Level Security are complementary controls, never alternative authorization paths:

- **RBAC** defines what an authenticated role may do to an authorized resource.
- **RLS** guarantees that a tenant-owned row cannot cross organization boundaries, including when application authorization has a defect.
- A disagreement between RBAC and RLS is a security defect, not a valid fallback state. It must deny the operation, emit an audit/security event with the request and tenant context, and be corrected.

Phase 2 must document and test this invariant for browser requests, background jobs, object storage paths, and later AI tool calls.

## Local database roles

The PostgreSQL bootstrap account exists only to initialize and migrate the local database. It is a superuser and therefore cannot be the API identity: PostgreSQL superusers bypass RLS even when a table is forced into RLS mode.

The Phase 2 migration creates the non-superuser `recall_radar_app` role and grants it only application table privileges. The API uses that role; Alembic receives a separate `DATABASE_MIGRATION_URL`. This separation is mandatory in every non-local environment, where the equivalent least-privilege role and its secret are provisioned by deployment infrastructure rather than by application code.
