# RecallRadar API

Phase 2 provides tenant-aware identity, Argon2id password hashing, JWT access sessions, rotating opaque refresh tokens, recovery flows, RBAC, PostgreSQL RLS, S3-compatible signed downloads scoped to complete tenant object keys, and append-only audit events. The API connects as a non-superuser application database role; Alembic uses the separate migration connection configured through `DATABASE_MIGRATION_URL`.

Phase 3 adds the RLS-protected operational world, authorized CSV import preview/validation/idempotent commit workflow, deterministic development seed, and a matching per-tenant gold-truth JSON export. Traceability traversal remains intentionally deferred to Phase 4.

Phase 4 adds deterministic exact/normalized batch matching, supplier-product
alias resolution, constraint filtering, and immutable persisted impact graph
snapshots. The implementation intentionally has no LLM or vector dependency.
