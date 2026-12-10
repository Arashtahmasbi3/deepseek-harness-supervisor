# Phase 2 — Quality Gate and Independent Acceptance

**Date:** 2026-12-10  
**Status:** PASS for new missions; legacy configs keep opt-in behavior.

## Delivered

- New `supervisor/acceptance.py`:
  - acceptance snapshots live under `projects/<name>/acceptance/`;
  - each step has `acceptance`, `checks`, `command`, `file_scope`, and a SHA-256 hash;
  - an index records the accepted hash;
  - a modified acceptance file returns a hard `acceptance-integrity` failure;
  - runner/loop execute external acceptance checks, not only in-workspace plan checks.
- `planner.write_plan()` synchronizes the external acceptance snapshot.
- `plan.validate` rejects a code/file step without a `command` check when `quality.require_command_check=true`.
- New goals/`init` projects set this gate to true; legacy projects remain compatible.
- `gate.needs_human()`:
  - high-confidence judge rejection (`>= judge_veto_confidence`, default 0.8)
  - becomes a blocked/needs-human decision instead of an automatic retry or pass;
  - integrated in runner and loop.
- Added fixture/tests for external hash integrity, command-check requirement, and judge veto.

## Tests (real output)

```text
python -m unittest tests.test_acceptance -v
Ran 5 tests in 0.136s
OK
```

Tested:

- external checks are read from `acceptance/`;
- a modified check set produces `hash mismatch`;
- code step without a command check is rejected;
- legacy quality config remains valid;
- high-confidence negative judge → human;
- low-confidence/disabled veto → no human escalation.

## Files changed

- `supervisor/acceptance.py` (new)
- `supervisor/planner.py`
- `supervisor/plan.py`
- `supervisor/runner.py`
- `supervisor/loop.py`
- `supervisor/gate.py`
- `supervisor/settings.py`
- `supervisor/intake.py`
- `supervisor/__main__.py`
- `tests/test_acceptance.py`

## Gap

- Legacy projects without `quality.require_command_check=true` are not forcibly migrated.
- The `add` bug fixture is proven at the acceptance/unit level; a dedicated fresh `e2e-correction` project is not part of this phase.
- The veto threshold is configured, not calibrated against a large qwen3:4b sample.

## Acceptance

- ✅ acceptance outside workspace
- ✅ hash tamper detection
- ✅ command-check gate for new projects
- ✅ judge rejection → needs human
- 🟡 legacy compatibility exceptions documented

**Evidence:** `artifacts/phase-tests/phase2.txt`
