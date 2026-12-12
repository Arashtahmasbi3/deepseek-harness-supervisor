# Acceptance Matrix — 11 Criteria + 2 Conditions

**Date:** 2026-12-12
**Local HEAD:** `2b72d36`
**Remote HEAD:** `ecb6d28` (7 commits behind local; no push performed)
**Verdict:** **CONDITIONAL — NOT RELEASE READY**

The unified local acceptance run was executed at commit **`3f29760`**. It was
not re-executed on `2b72d36`; later commits changed tests/docs only, but that is
still a **PARTIAL**, not a fresh PASS for this HEAD.

## 11 Criteria

| # | Criterion | Status | Evidence / gap |
|---:|---|---|---|
| 1 | Goal → Plan | **PARTIAL** | `acceptance-final` plan was validated and run; plan was written manually, not via `start`/intake |
| 2 | Real change by DSH | **PASS** | `hello.py`/`test_hello.py` created; `artifacts/review2/acceptance-final/` |
| 3 | Live execution view | **PARTIAL** | panel UI tested (`panel-observer-ui.png`); not in the same run as the fresh-project plan |
| 4 | Independent test execution | **PARTIAL** | `session-check` and external hash/tamper tests exist; no single run with external acceptance snapshot + clean copy |
| 5 | Deliberate defect detection | **PASS** | `observer-correction`: `AssertionError: -1 != 5`; suggestion generated |
| 6 | Feedback to same Session | **PASS** | correction entered in DSH UI; same Session `session-ac18...`; `observer-e2e/` |
| 7 | Fix by DSH | **PASS** | acceptance-final files committed `3d010f3`; observer correction file |
| 8 | Re-run tests | **PASS** | acceptance-final tests OK; observer recheck PASS |
| 9 | Evidence recorded | **PASS** | `state/evidence/`, `session-checks.json`, run logs |
| 10 | Recover after restart | **PARTIAL** | panel/DSH restart tested; run was not the same fresh-project scenario as criterion 1 |
| 11 | No publish without approval | **PARTIAL** | release/approval unit tests and audit exist; no real remote publish attempted |

## Two Conditions

| Condition | Status | Evidence |
|---|---|---|
| Immutable acceptance test | **PARTIAL** | external hash/tamper tests pass; acceptance-final did not produce an external `acceptance/` snapshot |
| No concurrent project state writer | **PASS** | lock tests + live/dead lock probe |

## Latest verified gates

| Gate | Result |
|---|---|
| Local suite on `2b72d36` | **PASS — 241 tests** (`artifacts/review2/final-suite-241-2b72d36.txt`) |
| Health on `2b72d36` | **8 OK + 1 SKIP** (`panel_live`: panel not running) |
| Unified local acceptance | **PARTIAL for HEAD** — run at `3f29760` (`artifacts/review2/acceptance-local/run.json`) |
| Remote CI for `ecb6d28` | **PASS** — run `48893765363` |
| CI for local `2b72d36` | **NOT RUN** — not pushed |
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
