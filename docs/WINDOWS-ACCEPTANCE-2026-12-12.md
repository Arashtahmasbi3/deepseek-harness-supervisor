# Windows-first acceptance baseline — 2026-12-12

**Status:** CONDITIONAL — NOT RELEASE READY. Unified run was at 3f29760, not at current 2b72d36; clean-machine install is still open.

## Environment

- Windows, Python 3.10
- DSH `0.2.2-rc.5`
- Ollama `qwen3:4b`
- Branch `fix/review-2`

## Evidence matrix

| Area | Result | Evidence |
|---|---|---|
| Unit/integration suite | **PASS** — 241 tests | `artifacts/review2/final-suite-241-2b72d36.txt` |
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
| Unified local acceptance (`acceptance-local`) | **PARTIAL for HEAD** — run at `3f29760` | `artifacts/review2/acceptance-local/run.json` |
| CI for local `2b72d36` | **NOT RUN** | not pushed |
| Clean-machine install | **NOT RUN** | no fresh VM/account available; see `docs/WINDOWS-INSTALL-AND-ACCEPTANCE.md` |
| Same Windows user/VM isolation | **LIMITATION** | DSH and Supervisor share the current Windows user; Home isolation is not a user/VM boundary |
| Real publish/merge approval path | **PARTIAL** | unit tests only; no remote publish |

## Unified local acceptance run

Project `acceptance-local`, isolated DSH home:

- **Run head:** `3f29760` (not current HEAD `2b72d36`)
- Current HEAD suite: 241 tests PASS; current HEAD has not repeated the vertical run.
- Session: `session-f03487f8-dd8c-4a38-9a00-ad7798fbe810`
- Workspace: `projects/acceptance-local/workspace`
- Check: `acceptance marker` — PASS
- Mismatch Session (new workspace in DSH UI):
  `session-6e3c0919-2412-4f26-8193-5fabf4fda83d`
- Mismatch bind: rejected with expected/actual paths and guidance
- Panel mismatch/recovery: PASS; screenshots and JSON in
  `artifacts/review2/acceptance-local/`
- DSH off/on: observe/check still PASS from persisted transcript
- Panel restart: binding/state/messages preserved
- Sentinel outside workspace: SHA-256 unchanged
- Previous check evidence copy: SHA-256 unchanged

Raw summary: `artifacts/review2/acceptance-local/run.json`

## Current decision

Do **not** call this a stable initial release yet. Home provisioning, workspace
validation, the local vertical path, and the remote CI at `ecb6d28` are proven.
The current local HEAD `2b72d36` has no remote CI and has not repeated the
vertical run. A fresh Windows VM/account run is still **NOT RUN**, and
DSH/Supervisor still share one Windows user; the isolated home improves the
workspace boundary but is not equivalent to a separate user/VM boundary.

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
