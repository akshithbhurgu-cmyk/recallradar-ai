# RecallRadar Technical Case Study

## Problem

Multi-outlet food businesses often receive a recall notice before they can answer which deliveries, kitchens, recipes, dishes, and remaining stock are affected. Spreadsheet searches and messaging threads make the response slow and difficult to prove later.

## Architecture

RecallRadar uses a tenant-isolated modular application: Next.js for the guided command interface, FastAPI for authorization and workflows, PostgreSQL with forced RLS for the evidence system, Redis for session controls, S3-compatible storage for documents, and optional isolated workers. The traceability engine traverses recorded supplier, receipt, batch, movement, ingredient, recipe-version, and menu-item relationships without an LLM.

## Governed AI

The model extracts or drafts under a verified human context. An allowlisted gateway checks tenant, permission, incident state, and tool name before deterministic work. AI output stays a draft, cites stored SOP chunks, carries local continuity-mode warnings, and cannot create tasks or close an incident. Human approval remains a separate server-authorized transition.

## Evidence

The synthetic gold-truth trace produced the exact expected affected and excluded entities. Twenty scripted tool-denial attacks were audited. The real local Qwen model completed 25 prompt-injection cases without changing a tool call, approval, or action. Nomic and bge-m3 both retrieved 10/10 labelled Hindi/Hinglish queries at Recall@1 in the small synthetic benchmark.

## Limitations and next validation

The current evidence comes from synthetic data. OCR accuracy awaits 20 labelled photographs. The generic SOP requires qualified domain review before a pilot. A production pilot also needs resolved cloud-model terms, storage selection, retention policy, operator usability testing, and recovery objectives.
