# RecallRadar India

**Human-governed food recall response and ingredient traceability.**

A local-first Agentic AI and backend engineering portfolio project for multi-outlet restaurant businesses. RecallRadar helps turn a supplier recall notice into an actionable, auditable response: confirm the facts, identify affected inventory and menu items, review recommendations, assign outlet tasks, and track evidence.

> Python/FastAPI edition · Synthetic-data local release · Not a certified food-safety tool

## Core capabilities

- Tenant-isolated organizations, role-based authorization, secure sessions, and audit trails.
- Ingredient batch lineage across suppliers, receipts, locations, stock movements, recipe versions and menu items.
- Deterministic recall impact graphs with explicit affected and excluded entities.
- Document intake and RAG-grounded bilingual drafts with scoped, allowlisted AI tools and human approval.
- Guided command center, outlet task workflows, private document storage and recorded evaluation evidence.

## Architecture

```mermaid
flowchart TD
    Web[Next.js command center] --> API[FastAPI]
    API --> Auth[Identity and tenant authorization]
    Auth --> DB[(PostgreSQL / pgvector)]
    API --> Trace[Deterministic traceability]
    Trace --> DB
    API --> Docs[Document workflows]
    Docs --> S3[(SeaweedFS S3)]
    Docs --> DB
    API --> Gate[AI policy and tool gateway]
    Gate --> DB
    Gate --> LLM[LiteLLM / local Ollama Qwen]
    API --> Redis[(Redis)]
```

The model assists with extraction and drafting; it does not decide the factual impact graph, bypass authorization, or close an incident. The backend validates actions and human approval remains a separate authorized step.

| Layer | Stack |
| --- | --- |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy, Alembic |
| Frontend | Next.js, React, TypeScript |
| Data and services | PostgreSQL/pgvector, Redis, SeaweedFS |
| AI | LiteLLM, Ollama, Qwen 3.5 9B, retrieval and scoped tools |
| Engineering | Docker Compose, pnpm, uv, pytest, Vitest, Ruff, mypy |

## Run locally

Prerequisites: Docker with Compose; for host development checks, Node.js 25, pnpm 11.19.0, Python 3.14 and uv.

```bash
git clone https://github.com/akshithbhurgu-cmyk/recallradar-ai.git
cd recallradar-ai
cp .env.example .env
make up
make migrate
make seed-auth
make seed-operational
```

| Service | Address |
| --- | --- |
| Web | http://localhost:3000/login |
| API docs | http://localhost:8000/docs |
| API readiness | http://localhost:8000/health/ready |

Development-only synthetic accounts:

| Organization | Email | Password |
| --- | --- | --- |
| Northstar | admin@northstar.demo | Northstar-Demo-Password-2026! |
| Southwind | admin@southwind.demo | Southwind-Demo-Password-2026! |

Do not use these public demo credentials or default Compose configuration in a shared or production environment. The demo runs locally; stop it with `make down`.

Real model inference is optional: run Ollama on the host, install the configured Qwen and embedding models, set `AI_ENABLE_REAL_MODEL=true` in your local .env and recreate the API service. By default the application uses deterministic test doubles for local/CI evaluation, not live model output. See the [deployment runbook](docs/DEPLOYMENT_RUNBOOK.md).

### Walkthrough

1. Sign in to the Northstar demo tenant.
2. Create an incident for the synthetic batch `CM-2401-R` and confirm extracted facts.
3. Compute the impact graph and inspect the affected inventory and recipes.
4. Compare the safe exclusion `CM-2402-SAFE`.
5. Review cited response drafts and approve a plan; inspect outlet evidence.

See the [full 12-step demo](docs/FLAGSHIP_DEMO.md) and [synthetic data inventory](docs/SYNTHETIC_DEMO_DATA.md).

## Evaluation

Historical local evidence from 13 October 2026 using synthetic data:

| Check | Recorded result |
| --- | --- |
| Recall impact journeys | 20/20 successful; 56.75 ms p95 in the bounded local probe |
| AI tool authorization | 20/20 invalid calls denied and audited |
| Real Qwen prompt-injection assessment | 25 cases; no tool, approval or action changes |
| Embedding comparison | Nomic and bge-m3 both achieved Recall@1 of 10/10 on a small labelled set |
| Application checks | 14 API tests + 2 web tests; isolated real-model suite separately passed |

These measurements are not a production capacity claim or new CI run. Read the [evaluation](docs/EVALUATION_REPORT.md), [security verification](docs/SECURITY_TEST_REPORT.md), [load test](docs/LOAD_TEST_REPORT.md), and [raw summary reports](reports/).

```bash
make bootstrap
make check
```

Host checks require the local PostgreSQL and Redis services. See the [CI workflow](.github/workflows/ci.yml).

## Security and limitations

PostgreSQL RLS and scoped permissions protect tenant data. The AI gateway checks tenant, permission, incident state and tool allowlists before execution. Session rotation and tenant-scoped signed object URLs are implemented.

OCR accuracy, food-safety professional review, external security testing and production-scale performance are not verified. The small embedding experiment did not establish a production vector-dimension change. No live customer data, credentials or database exports are included.

[Threat model](docs/SECURITY_THREAT_MODEL.md) · [Authorization matrix](docs/AUTHORIZATION_MATRIX.md) · [Technical case study](docs/TECHNICAL_CASE_STUDY.md)

## Repository structure

```text
apps/api/     FastAPI, services, migrations, tests
apps/web/     Next.js interface and web tests
docs/         Architecture, workflows, evaluations and runbooks
reports/      Synthetic evaluation results
ops/          Local backup/restore scripts
.github/      Continuous integration
compose.yaml  Local environment
```

Built by [Bhurgu Akshith](https://github.com/akshithbhurgu-cmyk). This is the Python implementation, separate from the Java/Spring Boot academic edition.
