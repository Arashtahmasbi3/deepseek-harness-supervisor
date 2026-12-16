# State transitions — personal single-user Windows

Scope: same-account local only. Clean Windows and CI remote are **NOT RUN /
deferred**.

## Mission / Plan / Run

| State | Event | Next | Restart / evidence |
|---|---|---|---|
| Goal needs clarification | `intake --answer` | new goal version; approvals reset | `tests.test_intake.test_answer_creates_new_goal_version_and_resets_approval` |
| Goal draft | `approve --goal` | goal approved | approval persists in mission; run still gated by Plan |
| Plan draft | `approve --plan` | Plan approved | panel shows `plan_approved`; `phase-eval/panel-phase.json` |
| Plan approved | `run --no-judge` before approval | refused `blocked` / exit 2 | `round2-run-before-approval.txt` |
| Plan approved | `run` after approval | `running` | `phase-run/transitions.json` |
| Running | all steps pass | `done` | `phase-run` 9/9 PASS |
| Running | step fails/checks fail | step `failed`/`blocked`, phase `blocked` | `failure-eval`; no commit for failed step |
| Plan changes after approval | plan-hash gate | approval invalidated / run refused | `tests.test_phases_6.test_plan_change_invalidates_approval` |

## Failure / retry / recovery

| Pre-state | Event | Post-state | Evidence |
|---|---|---|---|
| Step blocked | panel/Supervisor restart | same failure preserved; phase not `done` | `failure-eval/state`, `failure-run.txt` |
| Step blocked, no commit | `supervisor retry` | `pending` | `failure-retry.txt` |
| Pending + recovery artifact present | `run` | `passed` with one commit | `failure-recovery-run2.txt` |
| Passed | `run` again | same commit; no duplicate | `failure-rerun.txt`, `git log` |

## Stale panel phase

A historical state could be `blocked` with “plan not approved” after the Plan
was subsequently approved. The display now refreshes that state to
`plan_approved` / “Plan approved; run has not started” without mutating runner
state. Regression: `tests.test_projects_api.TestProjectViews.test_stale_blocked_state_is_refreshed_after_plan_approval`.

## Invalid transitions

`state.ALLOWED_TRANSITIONS` rejects illegal step transitions such as
`passed -> running`; `tests.test_review2` verifies the rejection. No failed
transition becomes a success state.

## Corrupt transcript

If observation recorded a transcript/decode error, `check_bound_session` refuses
to run checks instead of returning a successful check. Regression:
`tests.test_session_binding.TestSessionBinding.test_corrupt_transcript_blocks_check_success`.
