# Phase 8 Load Verification

Run on 2026-10-13 against the rebuilt local Compose deployment using a dedicated tenant.

- Journey: authenticated incident create → confirmed batch fact → deterministic impact trace
- Scenarios: 20
- Concurrency: 4
- Successful: 20
- Failed: 0
- Median: 35.24 ms
- P95: 56.75 ms
- Maximum: 56.75 ms

Machine-readable evidence: `reports/phase8-load.json`. This bounded local probe is deployment evidence, not a production capacity claim.
