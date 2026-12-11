# Baseline Evidence Matrix

**Generated:** 2026-12-11  
**Remote source of truth:** `origin/main` @ `f4b8a0c116c9524dcf505158efe412ca75b6a713`  
**Local review branch:** `fix/review-2` @ current slice commit - **pushed to `origin/fix/review-2`; not merged**  
**Rule:** until `fix/review-2` is reviewed and merged, claims tied to its code are branch evidence, not released `main`.

---

## 1. Commit-bound status

| Layer | Commit | Remote? | Meaning |
|---|---|---|---|
| Released main | `f4b8a0c` | yes (`origin/main`) | baseline used by the external review |
| Review-2 fixes | `4bf071d` | **no** | local branch, verified locally, not remote-visible |
| Earlier QA baseline | `6ef39c2` | history | historical report baseline |

The external assessment is correct: the remote `main` does **not** contain the review-2 fixes.
No document should present `fix/review-2` as released until it is pushed/merged.

---

## 2. Claim → command → evidence

| Claim | Exact command | Evidence | Status |
|---|---|---|---|
| Unit/integration suite | `python -m unittest discover -s tests -v` | `artifacts/review2/final-suite-236.txt` - `Ran 236 tests ... OK` | local branch |
| Focused review-2 regression | `python -m unittest tests.test_review2 -v` | 10 tests OK | local branch only |
| Health chain | `python -m supervisor health --model qwen3:4b` | `artifacts/review2/health-after-ci.txt` - 8 OK + 1 SKIP (panel off) | local environment |
| Real CLI run | `python -m supervisor run --project review2-e2e2` | `artifacts/review2/e2e2-run.txt`; commit `fe10d8d` | local temp project, not committed |
| Real DSH correction | `python artifacts/phase-tests/phase5_real_dsh.py` | `artifacts/phase-tests/phase5-real-dsh.json` — accepted | temporary project |
| Real Session recovery | `python artifacts/phase-tests/phase4_recovery.py` | same Session, prior string recalled | temporary project |
| Integration audit | see `docs/INTEGRATION-AUDIT-2026-12-09.md` | raw NDJSON under `artifacts/integration-audit/` | DSH `0.2.2-rc.5` |
| Web UI final QA | `artifacts/final-qa/audit.js` etc. | `docs/FINAL-QA-AUDIT-REPORT.md` | **Conditional Pass**, not full |
| Release/publish guard | `tests/test_security_release.py` + `tests/test_review2.py` | tests OK | local branch only |
| Windows CI | GitHub Actions matrix | `.github/workflows/ci.yml`; run `48705974896` | **Ubuntu PASS; Windows PASS** |

---

## 3. Evidence quality labels

- **VERIFIED LOCAL:** executed in this workspace on this machine; output retained.
- **VERIFIED REMOTE:** commit visible on `origin` and reviewable.
- **CONFIGURED ONLY:** code/config exists; not executed in the target environment.
- **UNVERIFIED:** no direct evidence; must not be reported as pass.

Current state:

- remote-visible `main`: `f4b8a0c` - still the published base; review branch is `fix/review-2` @ `c7014e9`.
- local/remote review branch: 221 tests and fresh-project acceptance evidence recorded; not merged.
- Windows diagnostic discriminator (`48689326650`):
  - unrelated `diag-sleep` 90s: **PASS**
  - controlled `diag-module` (`tests.test_scheduler`): **PASS**
  - `diagnose` all modules: **FAIL** with child exit `0xC000013A`
  - This narrows the problem to diagnostic harness/module console behavior, not proof of runner cancellation.
- Windows diagnostic discriminator (`48696142306` / `48696624470`):
  - unrelated `diag-sleep` 90s: **PASS**
  - `test_scheduler` alone: **PASS**
  - `test_projects_api` alone: **PASS**
  - `test_phase1` alone: **FAIL — normal `ProjectBusy: owner process is still alive`**
  - Therefore the runner does **not** cancel every command; the remaining Windows failure is a test cleanup/lock-owner issue, not proof of runner cancellation.
  - Raw logs: `artifacts/review2/ci-module-matrix2/`.
- Windows CI: **remote run 48687097683 on `fix/review-2` failed** (Ubuntu
  passed; Windows diagnostic-first received `KeyboardInterrupt`, symptom process
  exit `0xC000013A`). Raw evidence: `artifacts/review2/ci-diagnose-first/`.
- Firefox/WebKit/axe/Lighthouse/approved visual baselines: **UNVERIFIED** (see final QA).

---

## 4. Documentation status

| Document | Status | Action |
|---|---|---|
| `docs/FINAL-QA-AUDIT-REPORT.md` | Conditional Pass; several S2/S3 open | keep as historical/current QA, not release certificate |
| `docs/PHASE-FINAL-REPORT.md` | phase report, now updated with review-2 local note | must be read with branch/commit context |
| `docs/REVIEW-2-FIXES.md` | local branch fixes | not remote-verified |
| `docs/APP-FLOW-AND-APPENDIX.md` / `.docx` | target flow/reference | target, not proof of runtime |
| `docs/ACCEPTANCE.md` | 11 criteria matrix; conditional | not a full acceptance certificate |
| README | high-level product claims | align with matrix; not a test report |

---

## 5. Baseline rule for next work

1. Do not cite `fix/review-2` as released.
2. Any new claim must add a row here with commit, command, environment and raw evidence.
3. Remote `main` remains the public baseline until a reviewed branch is pushed/merged.
4. Reports that conflict with this matrix are treated as historical until re-run on the current checkout.

---

## 6. Next evidence gates

- [ ] Push/review `fix/review-2` (requires owner action; not done).
- [x] Run Windows CI on the supported matrix and record the run URL (`48705267245`, both PASS).
- [~] Fresh-project DSH acceptance passed for a one-step plan; consolidated 11-criterion scenario remains.
- [ ] Crash/restart at post-DSH/pre-commit points, with idempotency evidence.
- [ ] Real DSH + judge + git full path from the **public** commit (not only local temp).
- [ ] Fresh UI evidence for Firefox/WebKit/axe if those remain release requirements.
