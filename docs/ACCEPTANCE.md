# Acceptance Matrix — 11 Criteria + 2 Conditions

**Date:** 2026-12-12
**Local HEAD:** `cb2f626` (vertical run code at `de0cf43`; only tests/docs/evidence changed afterward)
**Remote HEAD:** `ecb6d28` (11 commits behind local; no push performed)
**Verdict:** **CONDITIONAL — local vertical run PASS at `de0cf43`; clean Windows VM and remote CI NOT RUN**

## 11 Criteria

| # | Criterion | Status | Evidence / gap |
|---:|---|---|---|
| 1 | Goal → Plan | **PASS (local, with clarification)** | `goal-gate`: `start` generated plan, clarification answered, goal/plan approved; run before plan approval refused; `artifacts/review2/goal-gate/` |
| 2 | Real change by DSH | **PASS** | `acceptance-head.txt` created by real DSH; `artifacts/review2/acceptance-head/` |
| 3 | Live execution view | **PASS (local)** | DSH UI and panel screenshots in `acceptance-head/` |
| 4 | Independent test execution | **PASS (local)** | external sealed test hash unchanged; `external.json` |
| 5 | Deliberate defect detection | **PASS** | missing file check FAIL; `check-fail.txt` |
| 6 | Feedback to same Session | **PASS** | correction entered in same DSH Session; `history.md` |
| 7 | Fix by DSH | **PASS** | correction recreated `acceptance-head.txt` |
| 8 | Re-run tests | **PASS** | independent check and external acceptance PASS after fix |
| 9 | Evidence recorded | **PASS** | session/binding/checks/external/sentinel artifacts |
| 10 | Recover after restart | **PASS (local)** | panel restart, DSH off/on, 5 messages recovered |
| 11 | No publish without approval | **PASS (local)** | no-approval rejected; exact hash accepted; wrong hash rejected; push/merge/deploy forbidden; no remote publish |

## Two Conditions

| Condition | Status | Evidence |
|---|---|---|
| Immutable acceptance test | **PASS (local)** | external test SHA-256 unchanged before/after; `external.json` |
| No concurrent project state writer | **PASS** | lock tests + live/dead lock probe |

## Latest verified gates

| Gate | Result |
|---|---|
| Local suite on `de0cf43` | **PASS — 242 tests** (`artifacts/review2/acceptance-head/suite-final-242.txt`) |
| Health on `de0cf43` | **8 OK + 1 SKIP** (`panel_live`: panel not running; `acceptance-head/health-final-242.txt`) |
| Unified local acceptance (`acceptance-head`) | **PASS (local) at `de0cf43`** (`acceptance-head/run.json`) |
| Remote CI for `ecb6d28` | **PASS** — run `48893765363` |
| CI for local `de0cf43` | **NOT RUN** — not pushed |
| Clean Windows VM/account | **NOT RUN** |

## Evidence integrity

- `acceptance-local/run.json`: run head `3f29760`; current HEAD `2b72d36`.
- `check_before_hash == check_after_hash` = `CDA1BE17...7148F`.
- Sentinel SHA-256 before/after = `2B6D26DF...FDB`; unchanged.
- `session-error.json` contains expected/actual workspace and guidance; no token.
- DSH launch logs have `token=<redacted>`; no credential copied into project,
  workspace, log or artifact.

## Release decision

Do **not** merge or call a stable initial release until:

1. the vertical run is repeated on the exact release HEAD;
2. a clean Windows VM/account install is executed;
3. acceptance criteria 1, 3, 4, 10 and 11 are closed or explicitly accepted as
   separate release gates;
4. CI is executed for the exact release HEAD (local-only commits have no remote
   CI).
