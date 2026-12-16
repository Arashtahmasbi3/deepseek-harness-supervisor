# Acceptance Matrix — 11 Criteria + 2 Conditions

**Date:** 2026-12-12
**Local HEAD:** `6bc8420` (production fix; evidence commit follows)
**Remote HEAD:** `ecb6d28` (no push performed)
**Verdict:** **PERSONAL SINGLE-USER — PASS (same-account local); clean Windows VM/account NOT RUN / deferred; CI commit NOT RUN**

## 11 Criteria

| # | Criterion | Status | Evidence / gap |
|---:|---|---|---|
| 1 | Goal → Plan | **PASS (local)** | `unified-fixed`: clarification heading fix; planner generated valid plan; run refused before plan approval; approved and bound to Session; `artifacts/review2/unified-fixed/` |
| 2 | Real change by DSH | **PASS** | `unified.txt` created by real DSH in `unified-fixed` |
| 3 | Live execution view | **PASS (local)** | timestamped screenshot `unified-fixed/panel-live-20261214T0842.png`; session `session-b02e...` |
| 4 | Independent test execution | **PASS (local)** | external sealed test hash unchanged; `unified-fixed/external.json` |
| 5 | Deliberate defect detection | **PASS** | directory-collision check FAIL; `unified-fixed/check-fail.txt` |
| 6 | Feedback to same Session | **PASS** | correction entered in same DSH Session; `unified-fixed/history.md` |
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
| Clean Windows VM/account | **NOT RUN / deferred** — not a gate for personal single-user; `artifacts/review2/clean-install/blocked.json` |
| Local suite on `6bc8420` | **PASS — 256 tests (same-account local)** (`artifacts/review2/hardening-round/suite-verbose-final.txt`) |
| Health on `6bc8420` | **8 OK + 1 SKIP (same-account local)** (`panel_live`: panel not running; `hardening-round/health-final.txt`) |
| Unified Goal→Plan + Session + Live view (`unified-fixed`) | **PASS (local) at `084c5d3`** (`unified-fixed/run.json`) |
| Remote CI for `ecb6d28` | **PASS** — run `48893765363` |
| CI for local `6406587` | **NOT RUN** — not pushed |
| Local development suite (`084c5d3`) | **PASS — supporting evidence only**; `artifacts/review2/release-readiness/suite-local.txt` |
| Local development Health (`084c5d3`) | **8 OK + 1 SKIP**; `release-readiness/health-local.txt` |
| Quick smoke (`personal-smoke2`) | **PASS (same-account local)** — provision→bind→check→defect→correction→recheck→restart (`personal-smoke2/run.json`) |
| Phase display and transition (`phase-run`) | **PASS (same-account local)** — `plan_approved` → `running` → `done` (9/9); manual `not_started` (`phase-run/transitions.json`) |
| Phase display for approved Plan (`phase-eval`) | **PASS (same-account local)** — `plan_approved` + “run has not started”; manual plan `not_started` (`phase-eval/panel-phase.json`) |
| Headless capture observation | **LIMITATION** — captured body is mid-run; DSH transcript/Supervisor are complete (`capture-eval/analysis.json`) |
| Hardening round (`round-eval2`) | **PASS (same-account local)** — Goal→Plan→refusal→approval→Session→live→check→defect→correction→mismatch→restart; stale blocked phase fixed; corrupt transcript guidance fixed (`hardening-round/run.json`) |
| Usage evaluation (`usage-eval`) | **PASS (same-account local, explicit opt-in)** — default exit 2 with actionable hint and unchanged config; opt-in 10 tests PASS; `local-eval` default 4 tests PASS (`usage-eval/optin-inventory.json`) |
| Child failure/timeout/cleanup | **check: FAIL; child cleanup/kill-on-close: PASS** — failure/timeout never PASS; timeout marker absent (`usage-eval/cleanup-regression.txt`) |
| Real low-risk evaluation (`local-eval`) | **PASS (same-account local)** — low-risk utility, check, panel, restart, recovery (`local-eval/run.json`) |
| Release notes | `docs/RELEASE-NOTES-WINDOWS-INITIAL.md` |
| Clean-install runbook | `docs/WINDOWS-INSTALL-AND-ACCEPTANCE.md` |
| Windows user/VM isolation | **ACCEPTED LIMITATION** for initial single-user local release; not a PASS and not sufficient for multi-user/untrusted use |

## Evidence integrity

- `unified-fixed/run.json`: code head `084c5d3`; sentinel before/after
  `ACD3EA36...39E9`; mismatch/recovery and live view in the same run.
- `unified-run/run.json`: failed-plan evidence; kept separate; no fallback
  is counted as a pass.
- `acceptance-final-2/run.json`: historical local run at `4f62727`.
- `session-error.json` contains expected/actual workspace and guidance; no token.
- DSH launch logs have `token=<redacted>`; no credential copied into project,
  workspace, log or artifact.

## Release decision

**Personal single-user Windows version: READY for local evaluation/use** on
same-account local evidence (smoke + 256 tests + workflow-equivalent + Health).

Deferred or unsupported for this version:

1. Clean Windows VM/account: **NOT RUN / deferred**; not a gate for personal
   single-user, but mandatory before clean-machine or multi-user claims.
2. CI for the local commit: **NOT RUN**; not remote CI. Run only after push or
   workflow permission.
3. Multi-user and untrusted code: **NOT SUPPORTED**; separate Windows user/VM
   is a hard gate for the next version.
4. The release owner must keep the single-Windows-user limitation explicit in
   all communication.
