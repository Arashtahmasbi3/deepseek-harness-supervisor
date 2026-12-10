# Review 2 — Fixes and Evidence

**Branch:** `fix/review-2`  
**Base:** `f4b8a0c`  
**Date:** 2026-12-10  
**Test count:** 220 tests OK, 0 failures, 0 skips  
**Real CLI E2E:** `python -m supervisor run` passed with real DSH + judge + git, commit `fe10d8d`.

| # | Finding | Fix | Evidence |
|---:|---|---|---|
| 1 | Check failure feedback lost in `_finish_attempt` | fallback to `record.reason/gaps` and failed-check details; loop reason fallback | `tests/test_review2.py::test_finish_attempt_keeps_check_gaps_without_verdict` |
| 2 | Corrector recreated state / finished early / bypassed commit | uses the Runner Store; acceptance checks; only phase `done` when all steps passed; commit callback from Runner | `test_corrector_uses_same_store_and_does_not_finish_early` |
| 3 | Producer could rewrite workspace test | sealed external tests in `acceptance/tests/<step>/`; hash-sealed; run on clean copy | `test_external_acceptance_ignores_workspace_test` (includes tamper) |
| 4 | Persistent adapter created a new Session per attempt | saved `agent-session.txt` passed to adapter; existing Session uses `session/resume`; `dsh_command` honored | `test_persistent_adapter_reuses_saved_session`; real run saved one session |
| 5 | API key reached check environment | removed from `SAFE_ENV`; `allow_secret=True` only for DSH transport | `test_check_env_has_no_api_key`; `test_secret_scrub_and_path_guard` |
| 6 | Shell injection / `git -C . push` bypass | argv execution, quote-aware shell-meta scan, git option-value skip, Job Object process limit 1 | `test_git_option_and_shell_are_rejected`; sandbox tests |
| 7 | `release --commit` without tests | `quality_gate(step=None/disabled)` refuses; CLI requires `--step`; `--approve-hash` calls `publish_check` | `test_release_requires_step_and_tests`; CLI help |
| 8 | READY signal never consumed/created | `mark-ready` command; watch consumes signal after a completed review; keeps it on unreviewed | `test_mark_ready_command_creates_signal`; `test_ready_signal_is_consumed_after_tick` |
| 9 | Safe defaults off for old projects | defaults now `require_command_check=true`, `judge_high_confidence_veto=true` | `test_quality_defaults_are_safe`; full suite |
| 10 | Test depended on installed `dsh` | test patches `resolve_dsh` | `tests/test_phase1.py::test_unknown_session_event_is_typed` |

## Real end-to-end run

Command:

```text
python -m supervisor run --project review2-e2e2
```

Result:

```text
[supervisor] project=review2-e2e2 executor=dsh judge=qwen3:4b steps=1
phase=تمام شد  همه مراحل تأیید شدند
  fix-add قبول  verdict=pass commit=fe10d8d
```

Evidence:

- `artifacts/review2/e2e2-result.json`
- `artifacts/review2/e2e2-report.md`
- `artifacts/review2-e2e2-run.txt`

The project started with the broken `add(a,b): return a-b`, DSH repaired it, independent check and qwen3:4b judge passed, and the Supervisor committed the result.

## User-facing verification after checklist stages

- Interrupted-step recovery through the real CLI:
  - `python -m supervisor run --project review2-interrupted`
  - result `phase=done`, `recover-step passed`.
  - evidence: `artifacts/review2/interrupted-recovery-result.json`, `interrupted-recovery-run.txt`.
- Real queue count through the panel API:
  - `GET /api/projects` → 200; `control.queue_pending=2` while the DB had 2 pending/sent rows.
  - evidence: `artifacts/review2/panel-queue-user-test.json`.
- Two real steps in one DSH Session:
  - `python -m supervisor run --project review2-two` → both passed;
  - `dsh_session=session-f7c669442e1f42ed`; step b `session_continued=true`.
  - evidence: `artifacts/review2/two-step-session-result.json`.
- Local Windows CI-equivalent validation:
  - full suite 219 OK;
  - `python -m supervisor validate --project demo` and `market-x8` both exit 0.
  - evidence: `artifacts/review2/ci-local-demo.txt`, `ci-local-market.txt`.
- Token-cap user test:
  - seeded `total_tokens=5`, cap `1`;
  - `python -m supervisor run --project review2-token` stopped before execution with `phase=error`, `producer_attempts=0`.
  - evidence: `artifacts/review2/token-cap-result.json`.
- Visual failure mapping:
  - the real Playwright failure (`expected 80992...`, `actual 50079...`) is converted to a high-severity `visual` correction issue with hash/reason.
  - evidence: `artifacts/review2/visual-failure-feedback.json`.
  - Real closed loop: Playwright visual fail → correction prompt with hash → fake Producer restores CSS → Playwright passes → accepted.
  - evidence: `artifacts/review2/visual-closed-loop.json`; session `session-2ba29af48c454a2d`.

- Publish approval user test:
  - real CLI `release --approve-hash` returned `ok=true`, `pushed=false`;
  - invalid hash exited 2; audit recorded user/time/commit.
  - evidence: `artifacts/review2/release-approval-user-test.txt`, `release-approval-audit.jsonl`.

- Browser UI panel test:
  - real Edge loaded `/live?token=read-ui`;
  - project card showed `2 در صف` with no console errors;
  - evidence: `artifacts/review2/panel-ui-user-test.json`, `panel-ui-queue.png`.

## Remaining gaps

- Final 11-criterion fresh-project acceptance command and three consecutive Windows runs.
- Windows GitHub Actions not executed here.
- Visual correction closed loop used a controlled fake Producer, not a real DSH Session.
- Full Docker/container escape test.
- Firefox/WebKit/axe/approved visual baselines.
- Existing projects without `dsh_home` may still use shared home.

**This is a fix report, not a blanket production acceptance.**
