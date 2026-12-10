# Phase 6 — Goal Intake and Planning

**Date:** 2026-12-10  
**Status:** PASS for plan-hash gate and `start`; follow-up reapproval needs field validation.

## Delivered

- `python -m supervisor start --text "..." ...`:
  - ingests the goal;
  - approves the goal (explicit user command);
  - runs preflight;
  - builds a plan;
  - registers a draft;
  - stops at the plan approval gate.
- Plan approval stores `plan_hash` in the mission and version entry.
- `intake.gate()` rejects a plan whose bytes changed after approval.
- Follow-up plan extension calls `intake.register_plan` and sets phase `blocked` with `follow-up plan needs human re-approval`.
- New missions set:
  - dedicated DSH home;
  - `watch.enabled=false`;
  - `quality.require_command_check=true`;
  - high-confidence judge veto.

## Tests (real output)

```text
python -m unittest tests.test_phases_6 -v
Ran 2 tests in 0.041s
OK
```

Covered:

- changing `plan.json` after approval invalidates the gate;
- `start` creates and registers a draft plan without executing it.

## Gap

- `start` auto-approves Goal (explicit invocation counts as user intent); Plan still requires separate approval.
- Follow-up reapproval is covered by code path and log but not a full model-driven follow-up integration run.
- No three different goal samples were run in this phase.

## Acceptance

- ✅ one command to draft plan
- ✅ no execution without approved plan
- ✅ plan hash bound to approval
- ✅ follow-up changes plan approval state
- 🟡 three-goal quality sample not run

**Evidence:** `artifacts/phase-tests/phase6.txt`
