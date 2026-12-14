# Acceptance Matrix — 11 Criteria + 2 Conditions

**Date:** 2026-12-12
**Local HEAD:** `4f62727` (vertical run code)
**Remote HEAD:** `ecb6d28` (12 commits behind local; no push performed)
**Verdict:** **CONDITIONAL — local vertical run PASS at `4f62727`; clean Windows VM and remote CI NOT RUN**

## 11 Criteria

| # | Criterion | Status | Evidence / gap |
|---:|---|---|---|
| 1 | Goal → Plan | **PASS (local, with clarification)** | `goal-4f` in detached checkout of `4f62727`: start, clarification, goal/plan approval, run refused before plan approval, run started after; `artifacts/review2/goal-4f/` |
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
| Local suite on `4f62727` | **PASS — 242 tests** (`artifacts/review2/acceptance-final-2/suite.txt`) |
| Health on `4f62727` | **8 OK + 1 SKIP** (`panel_live`: panel not running; `acceptance-final-2/health.txt`) |
| Unified local acceptance (`acceptance-final-2`) | **PASS (local) at `4f62727`** (`acceptance-final-2/run.json`) |
| Remote CI for `ecb6d28` | **PASS** — run `48893765363` |
| CI for local `4f62727` | **NOT RUN** — not pushed |
| Clean Windows VM/account | **NOT RUN** |

## Evidence integrity

- `acceptance-final-2/run.json`: code head `4f62727`; sentinel before/after
  `4C7CE28...2919` both captured and unchanged.
- `acceptance-4f/run.json`: earlier run; sentinel before/after **NOT RUN**.
- `acceptance-head/run.json`: historical run at `3f29760`; check hash unchanged.
- `acceptance-local/run.json`: historical run at `3f29760`.
- `session-error.json` contains expected/actual workspace and guidance; no token.
- DSH launch logs have `token=<redacted>`; no credential copied into project,
  workspace, log or artifact.

## Release decision

Do **not** merge or call a stable initial release until:

1. a clean Windows VM/account install is executed;
2. CI is executed for the exact release HEAD (local-only commits have no remote
   CI);
3. DSH and Supervisor isolation is raised above the current shared Windows user
   if that boundary is required for release;
4. the full-run sentinel before/after is captured (current `acceptance-4f` has
   only the post-run hash);
5. criteria 1 and 11 have their documented local clarification caveats accepted
   by the release owner.
