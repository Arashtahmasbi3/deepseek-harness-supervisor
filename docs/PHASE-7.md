# Phase 7 — Test Orchestration and Evidence

**Date:** 2026-12-10  
**Status:** PASS for real visual detection and per-attempt evidence; defect-to-Session is not yet integrated.

## Delivered

- `runner._write_evidence()` writes one directory per attempt:

```text
state/evidence/<step>/<attempt>/
  checks.json
  diff.txt
  result.json
  files.txt
```

- TestOrchestrator remains responsible for unit/static/e2e/UI/browser selection.
- Browser probe:
  - Playwright via `_e2e/pw/node_modules/playwright-core`;
  - screenshot, console, page error, failed request, HTTP >=400 capture.
- Visual baseline support:
  - first run creates a baseline;
  - later screenshot hash differs → `visual` fail with expected/actual hash.
- Deliberate visual regression test used a real HTTP page:
  - baseline red box screenshot hash `80992c427fa539a0e19a`;
  - changed blue box screenshot hash `50079792f81d8076eb3a`;
  - result: `visual` status `fail`.

## Real test output

```text
python artifacts/phase-tests/phase7_visual.py

ok: true
first_visual.status: baseline-created
second_visual.status: fail
second_visual.reason: visual regression: screenshot hash differs from baseline
```

## Contract test

`tests.test_phases_3_9` includes per-attempt evidence package creation (8 tests OK).

## Gap

- The visual failure is detected and stored, but it is not yet automatically turned into a Producer revision in the same Session.
- `state/evidence` is written by Runner; TestOrchestrator has its own `test-runs/` evidence tree.
- Browser tests use Edge/Chromium only in this environment.

## Acceptance

- ✅ Playwright independent of DSH
- ✅ real visual regression detected
- ✅ per-attempt evidence files
- 🟡 visual failure → same Session feedback not end-to-end tested

**Evidence:** `artifacts/phase-tests/phase7.txt`, `artifacts/phase-tests/phase7-visual.json`
