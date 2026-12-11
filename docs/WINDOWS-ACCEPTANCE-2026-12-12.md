# Windows-first acceptance baseline — 2026-12-12

**Status:** CONDITIONAL — the read-only observer vertical path is proven, but the
DSH-side workspace boundary and a clean-machine install are still open.

## Environment

- Windows, Python 3.10
- DSH `0.2.2-rc.5`
- Ollama `qwen3:4b`
- Branch `fix/review-2`

## Evidence matrix

| Area | Result | Evidence |
|---|---|---|
| Unit/integration suite | **PASS** — 236 tests | `artifacts/review2/final-suite-236.txt` |
| CI Ubuntu | **PASS** | run `48870942530` |
| CI Windows | **PASS** | run `48870942530` |
| Read-only Session binding | **PASS** | `artifacts/review2/observer-dedicated-e2e/session-binding.json` |
| Observe transcript | **PASS** — 5 messages, 21/21 frames | `artifacts/review2/observer-dedicated-e2e/session-observer.json` |
| Independent check | **PASS** | `artifacts/review2/observer-dedicated-e2e/session-checks.json` |
| Correction proposal | **PASS** — `write_allowed=false` | `artifacts/review2/observer-e2e/correction-suggestion.json` |
| User sends correction in same DSH Session | **PASS** | `artifacts/review2/observer-e2e/dsh-web-correction.png` |
| Recheck after turn | **PASS** | `artifacts/review2/observer-e2e/check-after-fix.json` |
| Panel restart / DSH off | **PASS** | `artifacts/review2/observer-restart-disconnect.json` |
| Panel UI shows Observer/Correction | **PASS** | `artifacts/review2/panel-observer-ui.png` |
| Secret scrub for decoder | **PASS** | `tests.test_security_release.test_importer_decode_scrubs_secret_env` |
| Workspace confinement (Supervisor side) | **PASS** | `tests.test_session_binding` |
| Live owner lock protection | **PASS** | `artifacts/review2/lock-recovery-probe.json` |
| Dead owner lock recovery | **PASS** | `artifacts/review2/lock-recovery-probe.json` |
| Timeout check | **PASS** | `tests.test_session_binding.test_bound_check_timeout_is_bounded` |
| Project-scoped DSH home automation | **PASS** — provision/status/start/stop | `docs/DSH-HOME-AUTOMATION.md`, `tests.test_dsh_home` |
| DSH writes outside selected workspace | **MITIGATED / PASS with isolated home** | `artifacts/review2/observer-isolated-e2e/`; shared-home case remains unsafe |
| Clean-machine install | **NOT RUN** | requires a fresh Windows environment |
| Real publish/merge approval path | **PARTIAL** | unit tests only; no remote publish |

## Current decision

Do **not** call this a stable initial release yet. The core loop works and both
CI platforms are green. Project-scoped DSH homes and managed start/stop are now
implemented and tested; the remaining gates are a clean Windows-machine run and
the consolidated 11-criterion acceptance.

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
