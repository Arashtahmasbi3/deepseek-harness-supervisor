# Phase 1 — State and Process Safety

**Date:** 2026-12-10  
**Status:** PASS with a documented legacy compatibility gap.

## Delivered

- `watch.enabled` is now explicit; default is **false**.
- `watch` only ticks a project after:
  - explicit `watch.enabled=true`, and
  - an explicit ready signal (`state/READY-FOR-REVIEW` or `ready_for_review: true`), unless `require_ready=false`.
- Unstarted projects no longer consume attempts just because files changed.
- New projects (`intake` and `init`) receive a dedicated `logs/dsh-home/<project>` path.
- Existing shared file locks and owned-process boot behavior were retained.
- `watch` skips a `running` step (owned by `run`).

## Tests (real output)

```text
python -m unittest tests.test_watch tests.test_phase1 -v
Ran 35 tests in 2.780s
OK
```

Covered behavior includes:

- disabled watch does not tick;
- missing ready signal does not tick;
- ready signal allows observation;
- running step is not audited by watch;
- fingerprint/settle behavior;
- shared lock prevents `run` + `watch` state corruption;
- stale lock recovery;
- boot does not kill unowned hosts.

## Files changed

- `supervisor/settings.py` — `watch` defaults.
- `supervisor/watch.py` — enabled/ready gate.
- `supervisor/intake.py` — new project dedicated DSH home + watch default.
- `supervisor/__main__.py` — `init` writes watch/dedicated home.
- `tests/test_watch.py`, `tests/test_phase1.py`.

## Gap

- Existing project configs with `dsh_home=""` still use the host/shared DSH home for compatibility. Migrating them requires resolving their existing sessions; this was not done silently.
- `watch.enabled` defaults false; operators must explicitly enable it.

## Acceptance

- ✅ no unstarted project attempt on file change
- ✅ shared project lock
- ✅ boot only owned processes
- 🟡 dedicated home for new projects only
- ✅ real lock/parallel tests

**Evidence:** `artifacts/phase-tests/phase1.txt`
