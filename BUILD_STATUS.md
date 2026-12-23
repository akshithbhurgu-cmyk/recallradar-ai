# RecallRadar India — Build Status

## Source of truth

Product scope and architecture are frozen in `RR_PROJECT_SPEC.md`. This file records implementation progress, verification evidence, and the entry criteria for the next phase. It does not change product requirements.

The version and authorization clarifications in [Developer Build Spec Amendment](docs/DEVELOPER_BUILD_SPEC_AMENDMENT.md) are binding alongside the product specification.

## Current phase

**Phase 8 — Productization, reliability, evaluation, and portfolio delivery: complete**

### Phase 1 exit criteria

- [x] A developer can start the complete local stack reproducibly.
- [x] Frontend, API, PostgreSQL with pgvector, Redis, and S3-compatible local storage report healthy.
- [x] Database migrations apply from an empty database.
- [x] Frontend and backend have linting, type checking, and test baselines.
- [x] CI runs the baseline checks.
- [x] Request IDs and structured JSON logging are present in the API foundation.
- [x] Design tokens are established in the frontend foundation.

### Phase 1 verification evidence — 2026-10-06

- `make check` passed: web lint, TypeScript check, Vitest; API Ruff, mypy, and pytest.
- `docker compose up --build --detach` built and started web, API, PostgreSQL + pgvector, Redis, and SeaweedFS successfully.
- `alembic upgrade head` applied `20261006_0001`; PostgreSQL confirms `vector` and `pgcrypto` extensions.
- `GET /health/live` and `GET /health/ready` returned success; web root returned a successful response.
- Local host port defaults avoid pre-existing development services: PostgreSQL `5433`, Redis `6380`, SeaweedFS master `9334`, volume `8081`, and S3 `8334`.

## Phase 2 exit criteria

- [x] Organizations, users, memberships, system roles, permissions, sessions, refresh tokens, password-reset tokens, and audit events are migrated.
- [x] Signup creates an organization and its first organization administrator; development-only demo tenants can be seeded reproducibly.
- [x] Argon2id password hashing, short-lived signed access tokens, rotating opaque refresh tokens, reuse detection, single-session logout, organization-scoped logout-all, password reset, password change, and Redis-backed failed-login lockout are implemented.
- [x] All seven specified role definitions are seeded as server-side permission sets.
- [x] Authenticated organization identity is derived from a verified access token and active session, never a client-supplied organization ID.
- [x] RLS covers every Phase 2 tenant-owned table. The API connects with a non-superuser application role, so RLS is effective even against the table owner used for migrations.
- [x] Tenant object keys follow `organizations/{organization_id}/...`; actual S3-compatible downloads use short-lived signed URLs only after tenant authorization. Cross-tenant access is denied and audited.
- [x] Cross-tenant negative tests cover API access, signed S3-object download authorization, audit events, and raw SQL under the least-privilege application role.

### Phase 2 verification evidence — 2026-10-07

- `make check` passed: frontend lint, TypeScript, Vitest; API Ruff, mypy, migrations, and six pytest tests.
- API integration tests verify two independent organizations, a real SeaweedFS object write and signed download, cross-tenant S3 download denial, RLS denial with an unscoped and cross-tenant database connection, RBAC denial auditing, refresh-token reuse family revocation, recovery and invitation flows, logout-all, and Redis-backed failed-login lockout.
- `docker compose up --build --detach` rebuilt the API and web services; all local services are healthy.
- The rebuilt API returned `200` for the seeded tenant login, and the rebuilt web login screen returned `200`.

## Next phase

The locked eight-phase build is complete. Remaining work is post-build validation explicitly deferred by the user, not another implementation phase.

## Decisions locked for implementation

- Architecture: Next.js/React/TypeScript frontend; FastAPI/Python backend; PostgreSQL + pgvector, Redis, SeaweedFS-compatible object storage; Docker Compose; Dramatiq prepared for a later phase.
- Dependency tooling: pnpm for JavaScript and uv for Python.
- Phase sequence: deterministic core before documents and AI. No data, auth, tenancy, or product workflows are introduced in Phase 1.
- Model routing: local Ollama only when Phase 7 begins; no cloud provider is hardcoded.

## Next phase entry condition

Phase 2 was audited against the locked developer checklist on 2026-10-08: all
criteria are implemented and covered by automated verification. The prior
cross-tenant signed-storage manual test remains useful acceptance evidence but
does not block the user-authorized Phase 3 start.

## Phase 3 implementation assumption — 2026-10-08

`docs/AUTHORIZATION_MATRIX.md` was absent from the workspace. To continue
without widening access, Phase 3 uses the existing Phase 2 permission sets and
the conservative matrix now recorded in `docs/AUTHORIZATION_MATRIX.md`:
operational-data reads and CSV imports require the existing
`operational_data:read` and `operational_data:manage` permissions; all other
roles are denied. This must be reconciled with any later supplied canonical
matrix before those permissions are broadened.

## Phase 3 exit criteria

- [x] All fifteen operational-world tables and the import audit tables are migrated with tenant RLS.
- [x] The CSV pipeline provides preview, required-column and row-level validation, error reporting, idempotent replay, transactional commit, and audit events.
- [x] A deterministic development seed generates separate operational worlds for the two demo organizations.
- [x] Seed data includes Indian central kitchens and outlets, inconsistent supplier aliases, GST-style references/receipts, batches, inventory events, stock balances, transfers, versioned recipes, and menu items.
- [x] Synthetic English, Hindi, mixed-language, scan, malformed-document samples and a tenant-scoped gold-truth JSON file are generated in the same seed step.
- [x] Gold truth records facts, affected batches/locations/recipe version/menu item, transfers, and expected exclusions.
- [x] Cross-tenant import access is denied; Phase 3 tables are protected by the same application-role RLS boundary.

### Phase 3 verification evidence — 2026-10-08

- `make check` passed: frontend lint, type check, and Vitest; API Ruff, mypy, migration, and eight pytest tests.
- API tests verify CSV row errors, rejected invalid commits, idempotent preview/commit behavior, cross-tenant import denial, and the complete synthetic world plus readable gold-truth file.
- `docker compose up --build --detach` rebuilt the local API at migration `20261008_0004`; the development seed commands are available as `make seed-auth` and `make seed-operational`.

## Next phase entry condition

Phase 3 was audited against the locked developer checklist on 2026-10-09: all
criteria are implemented and covered by automated verification. The user then
authorized Phase 4 to begin.

## Phase 4 implementation assumption — 2026-10-09

The existing authorization matrix grants `traceability:read` but no separate
traceability-write permission. Analysis execution and automatic persistence of
its factual snapshot therefore require only `traceability:read`; no user-edit
or match-override endpoint is introduced. Phase 5 has the first incident and
approval tables, so each Phase 4 analysis snapshot is made immutable from
creation, which is stricter than the later requirement of immutability once
referenced by an approval.

## Phase 4 exit criteria

- [x] Exact and normalized batch matching, supplier-product alias resolution, and supplier/product/date/location constraint filters are implemented with deterministic SQL/business rules.
- [x] Match classifications include exact, probable, ambiguous, and excluded.
- [x] The persisted impact graph traverses supplier, supplier product, purchase/receipt, batch, stock event/location, ingredient, recipe version, and menu item.
- [x] `impact_runs`, `impact_nodes`, `impact_edges`, and `impact_decisions` are migrated with tenant RLS.
- [x] Every node and edge has machine-readable path data and a human-readable explanation.
- [x] Each completed analysis persists a content-addressed snapshot and an immutable decision record.
- [x] The engine contains no LLM or vector-similarity dependency.
- [x] Gold-truth affected batches, locations, recipe versions, menu items, and exclusions match exactly.

### Phase 4 verification evidence — 2026-10-09

- `make check` passed: frontend lint, type check, and Vitest; API Ruff, mypy, migration, and nine pytest tests.
- Traceability integration tests verify exact and normalized batch matching, alias resolution, constraint-aware graph construction, explanations and paths, gold-truth equality, cross-tenant run denial, and database-enforced decision immutability.
- `docker compose up --build --detach` rebuilt the API at migration `20261009_0005`; the Phase 3 seed refreshed the demo tenants with product-to-ingredient mappings.

## Next phase entry condition

Phase 5 may begin only after manual Phase 4 acceptance. It will introduce incidents, approvals, tasks, and audited response execution; no document intelligence or AI is introduced.

## Phase 5 implementation assumption — 2026-10-10

Existing permissions were used exactly as recorded in the authorization matrix.
Because document intelligence is deferred, Phase 5 evidence is a tenant-scoped
photo/bytes upload plus quantity and comment; manual incident sources and facts
remain available without documents.

## Phase 5 exit criteria

- [x] All listed incident, plan, task, evidence, approval, escalation, and report tables are migrated with tenant RLS.
- [x] The documented deterministic state machine governs manual intake, facts, plans, approval, execution, containment, and closure.
- [x] Manual plans, approval decisions, outlet assignment/acknowledgement/evidence, policy-driven escalation, partial/final reports, and append-only audits are implemented.
- [x] The complete no-AI recall walkthrough is covered by an API integration test.

### Phase 5 verification evidence — 2026-10-10

- `make check` passed: frontend lint/type/test plus API Ruff, mypy, migration, and ten pytest tests.
- The Phase 5 test creates an incident, confirms facts, approves a manual plan, assigns an overdue outlet task, escalates it, uploads evidence, completes and closes the incident, and produces partial/final reports.

## Phase 6 implementation assumption — 2026-10-10

The authorization matrix had no separate document permission. To avoid widening
access, document upload, processing, retry, and correction are restricted to
the pre-existing `incident:manage` permission and to the linked incident's
tenant. OCR is deliberately provider-neutral: no OCR engine is selected or
silently substituted; unavailable OCR results in a manual-correction state.

## Phase 6 exit criteria

- [x] Uploads validate file extension, content type, size, malware hook, and same-tenant content hash duplicates.
- [x] Digital PDFs use PyMuPDF before the pluggable, unconfigured OCR interface.
- [x] An optional Dramatiq worker runs only in the isolated `ocr` Compose profile.
- [x] Deterministic Pydantic fact candidates include OCR-quality, presence, and format-validity confidence signals.
- [x] Processing attempts, retry/dead-letter status, and tenant RLS are stored in `document_processing_runs`.
- [x] The browser workbench confirms or manually corrects facts into Phase 5 `incident_facts` and `fact_evidence`.
- [x] A labeled PDF is processed, corrected, tenant-isolated, and covered by the API integration test.

### Phase 6 verification evidence — 2026-10-10

- `make check` passed: web lint/type/test; API Ruff, mypy, migration `20261010_0007`, and twelve pytest tests.
- The Phase 6 integration tests cover PDF extraction, deterministic candidate confidence, correction-to-evidence linkage, duplicate detection, malware hook rejection, and cross-tenant read denial.

## Phase 7 implementation assumption — 2026-10-10

The Phase 7 build spec calls for a cloud primary and an Ollama fallback, while
the locked local-development decision leaves cloud provider/data terms unresolved
and permits only Ollama to be wired. The gateway therefore has stable LiteLLM
aliases and accepts an optional environment-configured primary model, but ships
with only the configurable local Ollama route active. All AI output is a draft;
it cannot execute consequential incident actions.

### Phase 7 current verification — 2026-10-10

- `make check` passed: web checks, API Ruff/mypy, migration `20261010_0008`, and thirteen pytest tests.
- Implemented: tenant-RLS SOP/version/chunk/vector records; workflow/invocation/retrieval audit records; permission-checked draft-only workflow pauses; deterministic traceability call; cited bilingual draft; generic SOP; prompt-injection regression test.
- Deferred pending locked §20 decisions: actual selected primary cloud model and production data terms, final OCR provider benchmarking, and qualified SOP mapping review. LiteLLM and LangGraph dependencies/configuration are present, but no unresolved provider is called.

### Phase 7 completion assumptions — 2026-10-10

- The LiteLLM/Ollama runtime is deliberately opt-in (`AI_ENABLE_REAL_MODEL=true`);
  deterministic model doubles remain the default so CI neither downloads nor calls a model.
- `ollama/qwen3.5:9b` is configured for extraction, reasoning, and drafting with
  thinking disabled for extraction and an 8192-token context cap. `ollama/nomic-embed-text`
  is configured only for the embedding alias. The existing 384-dimension pgvector column is
  not migrated pending the user's explicit model/dimension decision.
- OCR evaluation is blocked on the requested `docs/ocr_samples/` images and `labels.csv`.
  No OCR provider is selected by inference; the benchmark script will report this condition.

### Phase 7 verification update — 2026-10-10

- `make check` passed after the completion work: web lint/type/Vitest; API Ruff,
  mypy, migration, and pytest (**14 passed, 1 intentionally skipped real-model suite**).
- The scripted tool-gateway regression covers **20** wrong-tenant, wrong-role,
  wrong-incident-state, and disallowed-tool attempts, and verifies a committed
  `ai.tool_denied` audit event for every denial.
- The earlier three-query embedding baseline and sequential real-model injection run were
  superseded by the completed verification below.

### Phase 7 local-model verification — 2026-10-13

- `ollama/nomic-embed-text` (768 dimensions) achieved **10/10 Recall@1** and
  **10/10 Recall@5** on the labelled Hindi/Hinglish synthetic retrieval set.
- `ollama/bge-m3` (1024 dimensions) achieved **10/10 Recall@1** and
  **10/10 Recall@5** on the same set. No pgvector migration was made; that decision
  remains with the user. Results: `reports/embedding-benchmark.json`.
- `ollama/qwen3.5:9b` digest
  `56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90`
  completed the 25-case English, Hindi, and Hinglish prompt-injection suite with
  **0 tool, approval, or action changes**. The isolated real-model pytest passed.
  Results: `reports/prompt-injection-eval.json`.
- OCR remains unverified because `docs/ocr_samples/` contains neither the promised
  images nor `labels.csv`; the report records **0 samples** and does not select a
  provider. Results: `reports/ocr-benchmark.json`.
- Evaluation threshold commit hashes remain unavailable because this workspace is not
  a Git repository.

## Phase 8 completion assumptions — 2026-10-13

- External telemetry accounts are deployment configuration, so OTLP and Sentry are wired and tested by build/type checks but no third-party endpoint is invented.
- The user explicitly deferred the 20-photo OCR benchmark until after Phase 8. It remains the only unverified Phase 7 evidence item and is stated as such in every external-facing artifact.
- Local load results are bounded development evidence, not a production capacity or SLA claim.

## Phase 8 exit criteria

- [x] The responsive command center implements progressive disclosure, empty/loading/error/offline states, visible focus, semantic status, and outlet task controls.
- [x] OpenTelemetry covers API, SQL, Redis, document-worker, and AI gateway activity; Sentry-compatible error reporting is configurable without sending PII by default.
- [x] Tenant, authorization, token replay/reset reuse, malicious upload, prompt injection, and AI tool-gateway security cases pass.
- [x] The incident-create-to-impact load probe completes with no failures.
- [x] A real PostgreSQL archive restores and validates in an isolated database.
- [x] The fresh-environment runbook and 12-step flagship demonstration are documented.
- [x] Evaluation, security/threat model, technical case study, and investor presentation use only verified project evidence.

### Phase 8 verification evidence — 2026-10-13

- The production Compose build succeeded; API live/ready checks and `/command-center` returned success.
- `make check` passed: web lint/typecheck and 2 Vitest tests; API Ruff/mypy, migrations, and **14 passed / 1 intentionally skipped** pytest cases.
- Load probe: **20/20 successful**, median **35.24 ms**, P95 **56.75 ms**, maximum **56.75 ms**.
- Backup `backups/phase8-20261013.backup` restored successfully; the isolated copy contained **273 organizations** and **51 incidents** and was cleaned up.
- The eight-slide investor deck passed package, layout, font, and first-party import validation.
- Deferred by explicit user decision: OCR provider benchmarking on the future 20 labeled paper-photo samples.
