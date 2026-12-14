# Windows-first acceptance baseline — 2026-12-12

**Status:** CONDITIONAL — local vertical run passed at `de0cf43`; current HEAD `cb2f626` differs only in tests/docs/evidence; clean-machine install and remote CI remain NOT RUN.

## Environment

- Windows, Python 3.10
- DSH `0.2.2-rc.5`
- Ollama `qwen3:4b`
- Branch `fix/review-2`

## Evidence matrix

| Area | Result | Evidence |
|---|---|---|
| Unit/integration suite | **PASS** — 242 tests | `artifacts/review2/acceptance-head/suite-final-242.txt` |
| CI Ubuntu | **PASS for remote `ecb6d28`** | run `48893765363` |
| CI Windows | **PASS for remote `ecb6d28`** | run `48893765363` |
| Read-only Session binding | **PASS** | `artifacts/review2/observer-dedicated-e2e/session-binding.json` |
| Observe transcript | **PASS** — 5 messages, 21/21 frames | `artifacts/review2/observer-dedicated-e2e/session-observer.json` |
| Independent check | **PASS** | `artifacts/review2/observer-dedicated-e2e/session-checks.json` |
| Correction proposal | **PASS** — `write_allowed=false` | `artifacts/review2/observer-e2e/correction-suggestion.json` |
| User sends correction in same DSH Session | **PASS** | `artifacts/review2/observer-e2e/dsh-web-correction.png` |
| Recheck after turn | **PASS** | `artifacts/review2/observer-e2e/check-after-fix.json` |
| Panel restart / DSH off | **PASS** | `artifacts/review2/observer-restart-disconnect.json`, `panel-restart-local.json` |
| Panel UI shows Observer/Correction | **PASS** | `artifacts/review2/panel-observer-ui.png` |
| Secret scrub for decoder | **PASS** | `tests.test_security_release.test_importer_decode_scrubs_secret_env` |
| Workspace confinement (Supervisor side) | **PASS** | `tests.test_session_binding` |
| Live owner lock protection | **PASS** | `artifacts/review2/lock-recovery-probe.json` |
| Dead owner lock recovery | **PASS** | `artifacts/review2/lock-recovery-probe.json` |
| Timeout check | **PASS** | `tests.test_session_binding.test_bound_check_timeout_is_bounded` |
| Workspace mismatch rejection (real) | **PASS** | `artifacts/review2/workspace-mismatch-real.txt` |
| Panel mismatch notice + recovery | **PASS** | `artifacts/review2/panel-mismatch-ui-result.json`, screenshots |
| Project-scoped DSH home automation | **PASS** — provision/status/start/stop | `docs/DSH-HOME-AUTOMATION.md`, `tests.test_dsh_home` |
| DSH writes outside selected workspace | **MITIGATED / PASS with isolated home** | `artifacts/review2/observer-isolated-e2e/`; shared-home case remains unsafe |
| Goal → Plan product path | **PASS (local)** | `artifacts/review2/goal-gate/` |
| Release approval gate (local) | **PASS (local)** | `artifacts/review2/acceptance-head/release-approval-test.txt`, `tests.test_security_release` |
| Unified local acceptance (`acceptance-head`) | **PASS (local) at current HEAD `de0cf43`** | `artifacts/review2/acceptance-head/run.json` |
| Earlier acceptance-local run | **PARTIAL / historical** — run at `3f29760` | `artifacts/review2/acceptance-local/run.json` |
| CI for local `de0cf43` | **NOT RUN** | not pushed |
| Clean-machine install | **NOT RUN** | no fresh VM/account available; see `docs/WINDOWS-INSTALL-AND-ACCEPTANCE.md` |
| Same Windows user/VM isolation | **LIMITATION** | DSH and Supervisor share the current Windows user; Home isolation is not a user/VM boundary |
| Real publish/merge approval path | **PARTIAL** | unit tests only; no remote publish |

## Unified local acceptance run

Project `acceptance-head`, isolated DSH home:

- **Run head:** `de0cf43` (current local HEAD)
- Session: `session-a90be8da-ab91-4585-b37d-42ae01c2ad01`
- Workspace: `projects/acceptance-head/workspace`
- Initial independent check: PASS
- External sealed acceptance: PASS; test file hash unchanged
- Deliberate failure: `acceptance-head.txt missing` — FAIL
- User correction in same DSH Session: PASS
- Recheck + external acceptance after fix: PASS
- Mismatch Session: `session-df8323d3-15b3-4978-9caf-023d86b05de4` in `mismatch-workspace`; bind rejected with expected/actual + guidance
- Panel mismatch/recovery: PASS
- DSH off/on: observe/check PASS
- Panel restart: binding/state/5 messages preserved
- Sentinel outside workspace: SHA-256 unchanged
- Release approval test (local): PASS; no remote publish

Raw summary: `artifacts/review2/acceptance-head/run.json`

## Current decision

Do **not** call this a stable initial release yet. The local vertical run passed
at `de0cf43`, but clean-machine install and remote CI for this exact HEAD remain
NOT RUN. DSH/Supervisor still share one Windows user; the isolated home improves
the workspace boundary but is not equivalent to a separate user/VM boundary.

## Commands used

```text
python -m unittest discover -s tests
python -m supervisor health
python tools/lock_recovery_probe.py
python -m supervisor session bind ...
python -m supervisor session observe --once
python -m supervisor session check ...
python -m supervisor session suggest ...
```
