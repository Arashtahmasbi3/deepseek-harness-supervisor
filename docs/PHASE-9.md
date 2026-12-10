# Phase 9 — Dashboard, Telemetry and Human Approval

**Date:** 2026-12-10  
**Status:** PASS for control API + panel display; UI approval button added but not browser-automated.

## Delivered

- `projects_api.project_view()` now exposes:

```json
"control": {
  "events": 2,
  "evidence_attempts": 1,
  "needs_human": true
}
```

- `live.html` project card displays event/evidence counts and `نیازمند انسان`.
- `live.html` now has an `تأیید پلن` button that prompts for the panel token and calls `POST /api/approve`.
- Panel backend `POST /api/approve`:
  - requires `X-Panel-Token` equal to `SUPERVISOR_PANEL_TOKEN`;
  - Host must be loopback;
  - Origin, if present, must be loopback;
  - `kind=goal` or `kind=plan` calls the intake approval;
  - unknown project returns 400;
  - no push/merge/deploy.
- All endpoints remain local-only; no CORS wildcard was added.

## Real HTTP test output

```text
python artifacts/phase-tests/phase9_panel.py

ok: true
GET /api/projects                         200
POST /api/approve without token          401
POST /api/approve bad Origin             401
POST /api/approve missing project        400
POST /api/approve unknown project        400
```

## Contract test

`tests.test_phases_3_9` includes project control fields and unauthenticated panel POST → 401 (8 tests OK).

## Gap

- The dashboard displays control counts and has an approval button, but the button was not exercised in a real browser in this phase.
- Queue pending count is exposed as `0`; real per-project queue query is not yet wired.
- CORS proxy review was not performed in this phase.
- No proof that panel numbers exactly equal every ledger field; only events/evidence/needs-human fields are derived.

## Acceptance

- ✅ events/evidence/needs-human visible
- ✅ token/Origin/Host enforcement at API
- ✅ approval endpoint exists and UI button calls it
- 🟡 browser button flow not automated
- 🟡 queue count/full ledger equality not proven

**Evidence:** `artifacts/phase-tests/phase9.txt`, `artifacts/phase-tests/phase9-panel.json`
