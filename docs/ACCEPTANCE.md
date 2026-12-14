# Acceptance Matrix — 11 Criteria + 2 Conditions

**Date:** 2026-12-12
**Local HEAD:** `4f62727` (vertical run code)
**Remote HEAD:** `ecb6d28` (12 commits behind local; no push performed)
**Verdict:** **CONDITIONAL — local vertical run PASS at `4f62727`; clean Windows VM and remote CI NOT RUN**

## 11 Criteria

| # | Criterion | Status | Evidence / gap |
|---:|---|---|---|
| 1 | Goal → Plan | **PARTIAL** | `unified-run`: start/intake and clarification OK, but generated plan was invalid (`uncovered requirement`); a manual plan had to be registered. Evidence `artifacts/review2/unified-run/` |
| 2 | Real change by DSH | **PASS** | `unified.txt` created by real DSH in `unified-run` |
| 3 | Live execution view | **PASS (local)** | timestamped screenshot `unified-run/panel-live-20261214T0656.png`; session `session-5f72...` |
| 4 | Independent test execution | **PASS (local)** | external sealed test hash unchanged; `unified-run/external.json` |
| 5 | Deliberate defect detection | **PASS** | missing-file check FAIL; `unified-run/check-fail.txt` |
| 6 | Feedback to same Session | **PASS** | correction entered in same DSH Session; `unified-run/history.md` |
| 7 | Fix by DSH | **PASS** | correction recreated `unified.txt` |
| 8 | Re-run tests | **PASS** | independent check and external acceptance PASS after fix |
| 9 | Evidence recorded | **PASS** | session/binding/checks/external artifacts |
| 10 | Recover after restart | **PASS (local)** | panel restart, 4 messages recovered |
| 11 | No publish without approval | **PASS (local)** | no-approval rejected; exact hash accepted; wrong hash rejected; push/merge/deploy forbidden; no remote publish |

## Two Conditions

| Condition | Status | Evidence |
|---|---|---|
| Immutable acceptance test | **PASS (local)** | external test SHA-256 unchanged before/after; `external.json` |
| No concurrent project state writer | **PASS** | lock tests + live/dead lock probe |

## Latest verified gates

| Gate | Result |
|---|---|
| Unified Goal→Plan + Session + Live view (`unified-run`) | **PARTIAL** — Goal/Plan generation invalid; manual plan fallback; Session/live/check/restart PASS (`unified-run/run.json`) |
| Sentinel in `unified-run` | **NOT RUN** — no before hash; do not attribute final-2 sentinel |
| Mismatch in `unified-run` | **NOT RUN** — separate 4f evidence not merged |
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
