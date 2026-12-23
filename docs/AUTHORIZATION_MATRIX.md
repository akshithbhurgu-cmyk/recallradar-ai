# Authorization Matrix

## Phase 3 operational data

This matrix is the conservative implementation of the Phase 2 server-side
permission sets and §5 of `RR_PROJECT_SPEC.md`. It does not grant access by
interface visibility; every action is enforced by the API and PostgreSQL RLS.

| Action | Required permission | Roles that receive it |
| --- | --- | --- |
| Inspect operational data, import status, and locations | `operational_data:read` | Organization administrator; central operations manager; procurement/supply-chain user |
| Preview or commit operational CSV imports | `operational_data:manage` | Organization administrator; central operations manager; procurement/supply-chain user |
| Read another organization’s operational data or imports | Deny | No role |
| Platform support access to tenant operational data | Deny | Platform administrator requires a future audited support workflow |

Auditors and outlet managers have no Phase 3 operational-data permission.
Food-safety managers retain incident and traceability permissions, but no
master-data write permission. This is intentionally conservative.

## Phase 5 incident response

| Action | Required permission |
| --- | --- |
| Create incidents | `incident:create` |
| Confirm facts, attach impact, submit plans, evaluate escalations | `incident:manage` (plus `traceability:read` to attach impact) |
| Approve, edit, reject, or request further investigation | `incident:approve` |
| Assign outlet tasks | `task:manage` |
| Acknowledge/complete an assigned task | `task:complete` |
| Upload task evidence | `evidence:manage` |
| Generate reports | `report:generate` |
| Close a contained incident | `incident:close` |

Task completion and evidence also require a matching server-side task assignment.

## Phase 6 document intelligence

| Action | Required permission |
| --- | --- |
| Upload a recall document, view processing status, retry processing, or confirm/correct extracted facts | `incident:manage` |
| Read or mutate another organization’s document or processing run | Deny |

This uses the existing incident-management permission rather than adding a new
document grant. Document corrections create Phase 5 incident facts and evidence,
so a narrower unrelated permission would be unsafe.

## Phase 7 AI-assisted workflows

| Action | Required permission |
| --- | --- |
| Start or confirm an AI investigation; upload/version an SOP; view a workflow run | `incident:manage` |
| AI traceability tool invocation | `traceability:read`, checked again for the initiating user |
| Approve an AI-produced response-plan draft | `incident:approve` |
| AI create tasks, alter an incident, or close an incident | Deny; AI may only draft and pause for human approval |

Every workflow retains the verified initiating user and organization context.
No model or worker receives an authority broader than the corresponding human.
