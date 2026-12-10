# State Machine — Run / Correction / Retry

**Scope:** per-project execution state in `supervisor/state.py`, `runner.py`, `loop.py`, `correction.py`.  
**Commit:** local `fix/review-2`; not remote-verified.

## States

| State | Meaning | Can transition to |
|---|---|---|
| `pending` | not started or reset | `running`, `blocked` |
| `running` | producer owns the step | `passed`, `failed`, `blocked`, `unreviewed` |
| `unreviewed` | judge/evidence unavailable | `running` (retry same fingerprint), `blocked` |
| `failed` | check or review failed | `running` (retry), `blocked` (limit), `running` (correction) |
| `passed` | machine checks + review/judge accepted + commit done | terminal for step |
| `blocked` | human decision / limit / commit failure | human reset/retry only |

Project phase: `running` → `done` only when every step is `passed`; otherwise `blocked`/`error`/`running`.

## Transition table

| From | Trigger | To | Evidence |
|---|---|---|---|
| pending | `run` starts attempt | running | `transitions[]`, `attempts_history[]` |
| running | checks fail | failed | `record.reason/gaps` from checks |
| running | checks pass + judge pass + commit | passed | commit hash, verdict |
| running | judge unavailable | unreviewed | `blocked_by=judge_unavailable` |
| running | judge high-confidence reject | blocked | `needs_human` reason |
| failed | next attempt | running | `producer_attempts` increments |
| failed | attempt limit | blocked | `blocked_reason` |
| failed | correction accepted | passed | same Store, judge+commit callback |
| blocked | human/reset | pending | explicit command |
| any | crash after DSH before commit | recover/review | no implicit pass; stored evidence |

## Invariants

1. A step is never `passed` without at least one machine check (unless the project is explicitly legacy/exempt).
2. A high-confidence judge rejection cannot become `passed`.
3. A failed check cannot be hidden by an empty verdict; check evidence is copied to `gaps`.
4. `phase=done` only when all steps are `passed`.
5. Acceptance/test definitions outside workspace are hash-sealed.
6. A resume must use the same workspace/DSH_HOME/profile; otherwise rejected.
7. A lost `/api`/judge is not success.

## Crash points to test

- [x] check fails → next attempt receives gaps (`test_review2`)
- [x] judge high-confidence fail → needs human (`test_review2`/gate tests)
- [x] correction accepted → same Store, phase not prematurely done (`test_review2`)
- [x] external test tamper → rejected (`test_review2`)
- [x] restart Session → same Session resume (`phase4_recovery`)
- [x] interrupted `running` with stored checks → unreviewed/re-review (`test_review2`)
- [x] interrupted `running` without record → failed/retry (`test_review2`)
- [ ] crash after DSH result, before state/commit (end-to-end)
- [ ] crash after checks pass, before commit (end-to-end)
- [ ] retry after restart with duplicate command
- [ ] queue exactly-once under forced kill
- [ ] project phase after correction with remaining pending steps in a real run

## Known gaps

- `Store.transition` currently records transitions but does not reject every illegal from→to pair; the Runner controls callers.
- Full crash-injection at post-DSH/pre-commit is not yet exercised.
- The final fresh-project 11-criterion acceptance is still a gap.
