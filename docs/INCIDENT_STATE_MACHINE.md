# Deterministic Incident State Machine

`draft → investigating → plan_pending_approval → executing → contained → closed`

- Confirming at least one manual fact moves `draft` to `investigating`.
- Submitting a manual response plan moves `investigating` to `plan_pending_approval`.
- An approval moves it to `executing`; reject, edit, or further-investigation returns it to `investigating`.
- Once every task is completed, it moves to `contained`.
- Only an `incident:close` actor may move `contained` to `closed`.

Every other transition is rejected and audited. A report is partial before
closure and final only after `closed`.
