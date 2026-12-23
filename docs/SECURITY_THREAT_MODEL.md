# Security and Threat Model

## Assets and trust boundaries

RecallRadar protects tenant operational data, recall evidence, credentials, approvals, reports, model inputs, and audit history. Browser, API, PostgreSQL/RLS, Redis, object storage, workers, and the local model runtime are separate trust boundaries. The verified session supplies organization, user, role, and membership context; clients never select an organization ID for authorization.

## Principal threats and controls

| Threat | Control | Verification |
| --- | --- | --- |
| Cross-tenant API or SQL access | Tenant-scoped queries plus forced PostgreSQL RLS | API, raw SQL, storage, and AI-tool negative tests |
| Stolen or replayed refresh token | Opaque hashed rotating tokens; reuse revokes the family | Refresh replay integration test |
| Password-reset reuse | Single-use hashed token with expiry | Identity integration test |
| Role bypass | Server permission sets on every protected route | RBAC denials and audit events |
| Prompt injection | Documents treated as data; model receives no executable authority; allowlisted tool gateway | 25-case real-model suite and 20 tool-denial variants |
| Malicious or duplicate upload | Extension/type/size checks, content hashing, malware scanning hook | EICAR marker and duplicate tests |
| AI high-risk execution | Draft-only output and mandatory human approval | Workflow state and trust-label tests |
| Lost database | Versioned backups and isolated restore exercise | Phase 8 restore evidence |
| Unobserved failure | Request IDs, structured errors, optional Sentry, OpenTelemetry | Health checks and deployment smoke test |

## Residual risks

The system cannot trace absent operational records. Local-model quality may differ from a future cloud primary. OCR performance remains unverified until the labelled photo benchmark. Production retention periods, notification channels, storage provider, cloud model terms, and domain-reviewed SOP mappings remain deployment decisions.
