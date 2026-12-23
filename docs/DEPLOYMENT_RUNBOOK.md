# RecallRadar Deployment Runbook

## Purpose

This runbook stands up one isolated RecallRadar environment. Production operators must replace every local default, use managed persistent storage, terminate TLS before the services, and connect the configured telemetry exporters.

## Required software

- Docker Desktop or Docker Engine with Compose
- Node.js 25, pnpm 11, Python 3.14, and uv for host-side checks
- At least 12 GB free RAM for the core stack; run OCR and Ollama selectively

## First deployment

1. Copy `.env.example` to `.env`.
2. Replace PostgreSQL, application-role, S3, and JWT secrets with independently generated values.
3. Set the allowed web origin. Configure `SENTRY_DSN` and `OTEL_EXPORTER_OTLP_ENDPOINT` when those services are available.
4. Run `make bootstrap` and `make check`.
5. Run `docker compose up --build --detach`.
6. Run `make migrate` exactly once per release.
7. Check `/health/live`, `/health/ready`, the web root, and API logs.
8. In development only, run `make seed-auth` followed by `make seed-operational`.

## Release verification

- The readiness route reports database and Redis as `ok`.
- A tenant administrator can sign in and open `/command-center`.
- A synthetic incident can confirm a batch and produce an explainable impact snapshot.
- A cross-tenant request returns 403 or 404 and creates an audit event.
- Structured logs contain the request ID. Configured OTLP and Sentry destinations receive a test request and test exception before production traffic.

## Backup and restore

Run `ops/backup-database.sh backups/recall-radar-YYYYMMDD.backup`. Copy the encrypted backup outside the deployment host. Verify it with `ops/verify-restore.sh <path>`; the verification restores into a dedicated temporary database and removes that database after checking core record counts.

## Failure procedures

- **PostgreSQL unavailable:** stop writes, preserve the latest volume, restore the newest verified backup into a clean database, run migrations, then check tenant counts before resuming traffic.
- **Redis unavailable:** authentication lockout and session-sensitive operations fail closed. Restore Redis or update the service endpoint; do not bypass the dependency.
- **Object storage unavailable:** keep incidents available but pause document and evidence uploads. Do not accept bytes that cannot be durably stored.
- **Ollama unavailable:** deterministic workflows remain available. AI workflows stay disabled or show continuity-mode restrictions.
- **OCR unavailable:** route documents to manual correction and retain the source evidence.
- **Telemetry exporter unavailable:** the application continues with structured local error logs; repair export without exposing request bodies or credentials.

## Rollback

Deploy the previous image versions without reversing schema migrations. Restore a database backup only for confirmed data corruption, because restore replaces state after the backup timestamp. Record the incident, operator, backup identifier, validation queries, and recovery time.
