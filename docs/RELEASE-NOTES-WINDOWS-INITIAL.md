# Release Notes — Windows Personal Single-User

**Status:** **READY FOR PERSONAL SINGLE-USER LOCAL EVALUATION** based on
same-account local evidence, with the documented limitation that Supervisor
`session check` cannot run test suites that spawn child processes. **Clean
Windows VM/account is NOT RUN / deferred** and is not a gate for this personal
single-user version. **Multi-user and untrusted-code operation are NOT
supported.**

**Production commit:** `6bc8420` (local)
**Evidence:** same-account local smoke and tests after `6bc8420`
**Clean Windows VM/account:** **NOT RUN / deferred**
**CI for the local production commit:** **NOT RUN**

## What this version provides

- Windows-first Supervisor companion for one local user; DSH remains the chat
  and Session writer.
- Read-only Session observer with explicit workspace validation and fail-closed
  mismatch handling.
- Isolated, project-scoped DSH home under
  `%LOCALAPPDATA%\Supervisor\dsh-homes\<project>`.
- Independent checks, deliberate-failure detection, correction proposals for
  the user to send manually in DSH UI.
- Panel visibility for binding, observer state, correction and mismatch
  guidance.
- Clarification-intake fix: a Markdown clarification heading is not treated as
  a goal requirement, so a generated Plan can pass normal validation without
  manual fallback.
- Local release approval gate: missing approval, wrong hash and automatic
  push/merge/deploy are rejected.

## Supported environment

| Component | Baseline |
|---|---|
| Windows | Windows 10/11 x64 |
| Python | 3.10.x |
| DSH | `0.2.2-rc.5` |
| Ollama | 0.40.x with `qwen3:4b` |
| Git | Current Windows Git |

Development machine: Windows 11 Enterprise 10.0.26300, Python 3.10.6,
DSH 0.2.2-rc.5, Ollama 0.40.19.

- **Corrupt/incomplete transcript fails closed:** if the observer recorded a
  transcript/decode error, `session check` now refuses to run and returns an
  actionable observation error instead of a successful check. Unreadable
  workspace/transcript evidence now explicitly says to repair or reopen the
  Session, not just “workspace changed” (`4bca658`, `6bc8420`; regression test
  included).
- **Fixed stale phase after Plan approval:** a project that had been refused by
  `run` before Plan approval kept `phase=blocked` with the old “plan not
  approved” message. The panel now refreshes to `plan_approved` once the Plan is
  approved (`47c4849`, regression test included).
- **CLI check limitation with explicit opt-in:** the check sandbox defaults to
  a single process. A test suite that spawns child processes fails with
  `WinError 1816`; the failure now includes an actionable hint and the project
  config is not changed automatically. With `quality.allow_check_children:
  true` for the trusted local `usage-eval`, all 10 tests pass under
  `session check`; the ordinary `local-eval` project stays default-false and
  passes its 4 tests. Inventory: 27 projects, only `usage-eval` opted in; all
  others default-false. The default remains fail-closed.
- **Child failure/timeout/cleanup result split:** when a child fails or times
  out, the check result is **FAIL** (never a false PASS). The separate process
  cleanup assertion is **PASS**: after timeout the child marker is absent
  (`test_opted_in_timeout_kills_child_job`).
- **Open limitation discovered in `usage-eval`:** DSH showed a transient
  malformed tool-call path and recovered; final transcript and direct tests are
  complete. This is DSH-side, not a Supervisor write.

## Evidence for this version (same-account local)

- Quick smoke: `artifacts/review2/personal-smoke2/run.json`.
  Provision → DSH UI/Workspace → bind/observe → check → controlled defect →
  suggestion → same-Session correction → recheck → panel/DSH restart → resume.
- Real low-risk evaluation: `artifacts/review2/local-eval/run.json`.
  `total.py` + README + unittest session, DSH goal 22.3s, independent check
  0.6s (4 tests), observed workspace selection, panel, restart and recovery.
- Personal notes use: `artifacts/review2/daily-notes/run.json`.
  DSH goal 62.3s produced `notes.py`, `README.md`, `test_notes.py`; independent
  check passed 8 tests in 0.7s; panel and restart preserved the same Session.
  No product bug found; no production change.
- Continued use (same Session): appending a real note to `sample-notes.md`
  was observed as the fourth message; independent check still passed 8 tests.
  Evidence: `artifacts/review2/daily-notes/use-run.json`; no production change.
- Further real use (same Session): appended “Call dentist tomorrow” and listed
  both notes (`Buy milk`, `Call dentist tomorrow`); 6 messages observed, check
  still passed 8 tests. Evidence: `artifacts/review2/daily-notes/use-run2.json`;
  no production change.
- Further real use (same Session): updated README Usage with add_note/list_notes
  examples; 8 messages observed, source files unchanged, check passed 8 tests.
  Evidence: `artifacts/review2/daily-notes/use-run3.json`; no production change.
- Further real use (same Session): added `delete_note` with 6 new tests and
  README documentation; 10 messages observed, check passed 14 tests.
  Evidence: `artifacts/review2/daily-notes/use-run4.json`; no production change.
- Edge-case use (same Session): completed `delete_note` contract tests
  (missing/empty file, duplicates, idempotence, preserve order/content) and
  added current-working-directory confinement; 20 tests passed, including
  rejected outside paths. Supervisor production code unchanged.
  Evidence: `artifacts/review2/daily-notes/use-run5.json`.
- Real edge sequence (same Session): `add_note`/`list_notes`/`delete_note` on
  `edge-notes.md`; first duplicate removed, missing returns False, second delete
  False, outside path rejected, final note `Beta`; check passed 20 tests.
  Evidence: `artifacts/review2/daily-notes/use-run6.json`; no production change.
- Manual add/list/delete check (same Session): `manual-check.md` contained
  `manual-check-2026` after add, became empty after delete; panel showed bound
  Session with no error; independent check passed 20 tests.
  Evidence: `artifacts/review2/daily-notes/use-run7.json`; no production change.
- Shopping-list use (same Session): added Milk/Bread/Milk, removed first Milk,
  missing Eggs returned false; final notes `Bread`, `Milk`; panel error-free,
  check passed 20 tests. Evidence: `artifacts/review2/daily-notes/use-run8.json`;
  no production change.
- Journal add/edit use (same Session): added `Started reading a book` and
  `Plan walk`, replaced `Plan walk` with `Walked 30 minutes`; panel showed
  bound Session with no errors; check passed 20 tests.
  Evidence: `artifacts/review2/daily-notes/use-run9.json`; no production change.
- Journal continuation (same Session): added `Finished chapter one`, added and
  removed `Buy tea`; final journal has three notes; panel error-free, check
  passed 20 tests. Evidence: `artifacts/review2/daily-notes/use-run10.json`; no
  production change.
- Reading-list use (same Session): added `Atomic Habits` and `Deep Work`,
  removed `Deep Work`; final list `Atomic Habits`; panel error-free, check
  passed 20 tests. Evidence: `artifacts/review2/daily-notes/use-run11.json`; no
  production change.
  No critical single-user bug found; no production change.
- Sentinel hash unchanged before/after: `5C9271AD...789B`.
- External acceptance test hash unchanged before/after.
- Suite: 256 tests PASS.
- Workflow-equivalent: 26 isolated modules PASS.
- Health: 8 OK + 1 SKIP (`panel_live`: panel not running).
- Panel phase for a valid approved Plan is now explicit (`plan_approved` /
  “run has not started”); manual unregistered Plan is explicitly `not_started`.
  Transition verified: `plan_approved` → `running` → `done` (9/9 steps).
- Headless evidence capture can be truncated while a turn is still running; the
  DSH transcript and Supervisor importer remain complete. This is a capture
  limitation, not a Supervisor/transcript truncation.
- No token/credential in the recorded smoke evidence.

## Deferred: clean Windows VM/account

**NOT RUN / deferred**, not PASS. The personal single-user release is evaluated
on the current Windows account. Clean-machine execution remains required when a
fresh VM/account is available and is a mandatory gate for multi-user or
untrusted deployment. The runbook records the exact environment needed and the
clean-install checklist. Existing evidence from this account is not relabeled
as clean-machine evidence.

## Limitations

- **Local single-user only.** DSH and Supervisor run under the same Windows
  user.
- The isolated DSH home is a **Workspace boundary**, not an OS/user or VM
  boundary.
- **Multi-user operation and untrusted code are not supported.** A separate
  Windows user/VM is a release gate for the next multi-user version.
- Workspace selection in DSH UI remains manual.
- CI for the local commit is **NOT RUN**; local suite/workflow/Health are not
  remote CI.
- Clean-machine suite/Health are **NOT RUN**.

## Release decision

**Personal single-user Windows version: READY for local evaluation/use on
same-account evidence.** This is not a claim of clean-machine, CI-verified,
multi-user or untrusted-code readiness. No push, merge, publish or deploy was
performed; those require separate explicit permission.
