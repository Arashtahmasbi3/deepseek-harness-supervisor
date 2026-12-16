# Windows-first acceptance baseline — 2026-12-12

**Status:** **PERSONAL SINGLE-USER — PASS (same-account local)** based on smoke
and tests at `4bca658`. Clean Windows VM/account is **NOT RUN / deferred** and is
not a gate for this personal single-user version; it remains mandatory for
multi-user/untrusted deployment. CI for the local commit is **NOT RUN**.
Runbook: `docs/WINDOWS-INSTALL-AND-ACCEPTANCE.md`. Release notes:
`docs/RELEASE-NOTES-WINDOWS-INITIAL.md`.

## Environment

- Windows, Python 3.10
- DSH `0.2.2-rc.5`
- Ollama `qwen3:4b`
- Branch `fix/review-2`

## Evidence matrix

| Area | Result | Evidence |
|---|---|---|
| Unit/integration suite | **PASS** — 256 tests (same-account local) | `artifacts/review2/hardening-round/suite-verbose-after2.txt` |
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
| Unified local acceptance (`acceptance-4f`) | **PASS (local) at `4f62727`** | `artifacts/review2/acceptance-4f/run.json` |
| Goal→Plan + Session + live view (`unified-fixed`) | **PASS (local)** | `artifacts/review2/unified-fixed/run.json` |
| Earlier acceptance-local run | **PARTIAL / historical** — run at `3f29760` | `artifacts/review2/acceptance-local/run.json` |
| CI for local `084c5d3` | **NOT RUN** | not pushed |
| Clean-machine install | **NOT RUN** — all clean-install steps NOT RUN; no fresh VM/account (`artifacts/review2/clean-install/blocked.json`) |
| Same Windows user/VM isolation | **LIMITATION** | DSH and Supervisor share the current Windows user; Home isolation is not a user/VM boundary |
| Real publish/merge approval path | **PARTIAL** | unit tests only; no remote publish |

## Unified local acceptance run

Project `unified-fixed`, isolated DSH home, code HEAD `084c5d3`:

- Session: `session-b02efa51-2200-4b35-b31b-6dfb39fab8ca`
- Goal → Plan: clarification fixed; generated plan valid; run refused before approval, then approved
- Live view: timestamped panel screenshot (`panel-live-20261214T0842.png`)
- Independent check: PASS; deliberate directory-collision defect: FAIL
- Correction in same DSH Session: PASS; recheck: PASS
- Mismatch Session: `session-4e34a5bf-60aa-4bd3-9082-84c8159c708d`; bind rejected
- Panel mismatch/recovery: PASS
- Panel restart: PASS — 4 messages/state recovered
- External acceptance test hash: before == after
- Sentinel before/after: `ACD3EA36...39E9`; unchanged

Raw summary: `artifacts/review2/unified-fixed/run.json`

## Current decision

**Personal single-user Windows version: READY for local evaluation/use** based
on same-account local evidence. Clean Windows VM/account is **NOT RUN /
deferred** and is not a gate for this version; it is a mandatory gate for
multi-user or untrusted deployment. CI for the local commit is **NOT RUN**.

**Windows user/VM isolation:** for the initial single-user local release this is
an **accepted limitation**, not a PASS: DSH and Supervisor still share one
Windows user, so the isolated home is a workspace boundary, not a security
boundary. A separate Windows user/VM remains a hard requirement for multi-user
or untrusted deployment. Clean-install evidence: `artifacts/review2/clean-install/blocked.json`.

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
