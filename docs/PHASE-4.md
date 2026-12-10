# Phase 4 — Events, Queue and Recovery

**Date:** 2026-12-10  
**Status:** PASS for live event capture and real Session recovery; supervisor-kill is simulated by process restart.

## Delivered

- `executor.agent_exec()` mirrors adapter events into `state/events.jsonl`.
- Existing durable queue (`agent_queue.py`) still provides queued/sent/acknowledged states and idempotency.
- Session registry validation before resume.
- Existing scheduler marks stale `running` tasks as interrupted/retry.
- Existing owned-process emergency stop remains.
- Real recovery proof:
  1. Supervisor layer creates Session and sends `RECOVERY-A`.
  2. Layer/DSH process is closed.
  3. New Supervisor layer loads the registry and calls `recover`.
  4. Same Session resumes.
  5. Second message asks for the prior string.
  6. DSH returns `The exact string was RECOVERY-A.`

## Real test output

```text
python artifacts/phase-tests/phase4_recovery.py

ok: true
session_id: session-3c5fe95f4ccd4683
first_final: RECOVERY-A
recover.ok: true
recover.resumed: true
second_final: The exact string was `RECOVERY-A`.
second_session_id: session-3c5fe95f4ccd4683
```

## Contract tests

`tests.test_phases_3_9` (8 tests, OK) covers event mirroring and resume mismatch.

## Gap

- “Kill the Supervisor mid-turn” is represented by closing the Supervisor layer + DSH process; a real OS kill of the parent Python process was not used.
- Event ledger is JSONL with transport event types, not yet a fully versioned domain schema.
- Queue delivery exactly-once is covered by existing tests; no new stress test was added in this phase.

## Acceptance

- ✅ events recorded during execution
- ✅ second command accepted while running (Integration Audit)
- ✅ real same-Session recovery after process restart
- ✅ resume validation
- 🟡 OS-level kill test not executed

**Evidence:** `artifacts/phase-tests/phase4.txt`, `artifacts/integration-audit/`
