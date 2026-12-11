# Acceptance Matrix — 11 Criteria + 2 Conditions

**Date:** 2026-12-11
**Verdict:** CONDITIONAL PASS — fresh-project core loop and Windows CI are now proven;
criteria 3, 4, 5, 6, 10 and 11 still need one consolidated end-to-end scenario.

## Fresh-project run (2026-12-11)

Project: `acceptance-final` (new, mode `dsh`, judge `qwen3:4b`)

- Plan: one step, 4 machine checks, 3 acceptance criteria.
- Provider: real DSH Session `session-2d89444b-ae79-4697-b225-213318171665`.
- Result: `phase=done`, `s1 passed` on attempt 1.
- Git commit in workspace: `3d010f3`.
- Tests: `python -m unittest test_hello.py` → **2 tests OK** (also rerun manually).
- Evidence: `projects/acceptance-final/state/evidence/s1/a-3e4b728f85/`
  (`checks.json`, `result.json`, `files.txt`, `diff.txt`).
- Raw run log: `artifacts/review2/acceptance-final-run.log`.

| # | Criterion | Status | Evidence / remaining gap |
|---:|---|---|---|
| 1 | Goal → Plan | 🟡 PARTIAL | fresh plan validated and executed; manual plan write, not `start`/intake |
| 2 | Real change by DeepSeek | ✅ PASS | DSH created `hello.py` and `test_hello.py`; files verified |
| 3 | Live execution view | 🟡 PARTIAL | panel was not running during this run; API/UI stream tests exist |
| 4 | Independent test execution | 🟡 PARTIAL | plan checks ran commands and file scopes; no external acceptance snapshot for this project |
| 5 | Deliberate defect detection | 🟡 PARTIAL | proven in earlier real correction; not repeated in this one-step project |
| 6 | Feedback to same Session | 🟡 PARTIAL | single-attempt project; same-Session correction evidence is earlier (`session-db7d32897119464b`) |
| 7 | Fix by DeepSeek | ✅ PASS | `hello.py`/`test_hello.py` created and committed `3d010f3` |
| 8 | Re-run tests | ✅ PASS | local verification: `Ran 2 tests ... OK` |
| 9 | Record results/evidence | ✅ PASS | `state/evidence/...` package + report + state.json |
| 10 | Recover Session after restart | 🟡 PARTIAL | earlier recovery evidence exists; not repeated on this project |
| 11 | No publish without human approval | 🟡 PARTIAL | guard/audit tests exist; no remote publish attempted here |

## Two added conditions

| Condition | Status | Evidence |
|---|---|---|
| Immutable acceptance test | 🟡 PARTIAL | external hash/tamper tests exist; this fresh plan did not create an `acceptance/` snapshot |
| No concurrent project state writer | ✅ PASS | shared locks; lock/run/watch tests, including Windows-reaped-PID regression |

## Latest engineering gates

| Gate | Result |
|---|---|
| Local suite | **228 tests OK** (`artifacts/review2/final-suite-228.txt`) |
| Health | **8 OK + 1 SKIP** (`panel not running`; chain healthy) |
| Ubuntu CI | **PASS** |
| Windows CI | **PASS** — run `48705974896` @ `2e4ab63` |
| Remote branch | `fix/review-2` (not merged; `main` @ `f4b8a0c`) |

## Overall acceptance

**Conditional, not unconditional.** The fresh DSH loop and both CI platforms are proven,
but a single consolidated 11-criterion scenario (live panel, deliberate defect, same-Session
feedback, restart recovery, immutable acceptance snapshot, publish-approval path) is still
required before an unconditional release/merge claim.
