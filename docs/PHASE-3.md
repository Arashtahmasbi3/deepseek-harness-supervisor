# Phase 3 — Persistent DSH Adapter in the Runner

**Date:** 2026-12-10  
**Status:** PASS for the adapter/contract; default mode remains opt-in.

## Delivered

- Added `executor.adapter`:
  - `headless` remains the compatibility default;
  - `persistent` routes `dsh` execution through `agent_exec` / `DSHAdapter`;
  - new missions set `adapter=persistent`.
- Session IDs are persisted to `state/agent-session.txt` as soon as a result arrives.
- Session registry now records:
  - `dsh_home`
  - `profile`
  - workspace
  - session/task/mission ids
- `SessionManager.validate_resume()` rejects workspace/DSH_HOME/profile mismatch.
- `AgentCommunicationLayer.recover()` uses that validation before resuming.
- Real SDK audit (previous turn) proved:
  - two turns on one Session;
  - Session ID captured;
  - process restart + `session/resume` recalls prior exchange.

## Tests (real output)

```text
python -m unittest tests.test_phases_3_9 -v
Ran 8 tests in 0.726s
OK
```

Covered:

- persistent adapter selection;
- state event ledger mirroring;
- session resume mismatch rejection;
- sandbox and control/release/panel contracts (shared phase3–9 file).

## Real evidence

- `docs/INTEGRATION-AUDIT-2026-12-09.md`
- `artifacts/integration-audit/integration-audit.json`
- Integration audit Session: `session-int-audit-36ff39c22c`
- Turn 1 `INITIAL-1`, Turn 2 `FOLLOWUP-2`, resume turn recalled both.

## Gap

- Runner default is still `headless`; persistent mode is selected by new missions/config.
- A Runner-level timeout followed by resume was not exercised; only the raw SDK process restart was.
- `state/events.jsonl` mirroring is transport-level; it is not yet a complete schema-versioned event store.

## Acceptance

- ✅ common adapter interface
- ✅ session ID persisted
- ✅ resume validation
- ✅ real two-turn session
- 🟡 Runner default remains headless
- 🟡 timeout/resume path not yet proven

**Evidence:** `artifacts/phase-tests/phase3.txt`, `artifacts/integration-audit/`
