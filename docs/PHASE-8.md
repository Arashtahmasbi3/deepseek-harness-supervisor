# Phase 8 — Sandbox, Security and Git Gate

**Date:** 2026-12-10  
**Status:** PASS for implemented controls; no full adversarial container/network attack was run.

## Delivered

- Docker sandbox now fails closed when requested but unavailable:

```text
backend=docker + no docker binary
→ returncode -127
→ "refusing to weaken isolation"
```

- Explicit opt-in fallback remains via `SUPERVISOR_SANDBOX_ALLOW_FALLBACK=1`.
- Existing allowlist + secret scrub + dead-proxy + Job Object controls retained.
- Git release gate:
  - commit requires quality gate;
  - direct main/master commit refused;
  - push/merge/deploy are human-only and raise;
  - new `publish_check(commit, approved, approved_commit)` requires the exact commit hash and never pushes.
- Worker/subprocess limits and security tests remain.

## Tests (real output)

```text
python -m unittest tests.test_security_release tests.test_phases_3_9 -v
Ran 14 tests in 2.845s
OK
```

Covered include:

- command allowlist;
- secret-environment scrubbing;
- workspace path escape checks;
- docker-missing fail-closed;
- release branch/commit/quality gate;
- rollback approval;
- publish hash mismatch.

## Gap

- Full Docker/container escape and real network egress attack were not executed.
- `publish_check` is a guard, not a push implementation; a human still runs the push.
- Job Object process limit behavior on all child-process cases is not exhaustively tested.

## Acceptance

- ✅ checks run with scrubbed environment
- ✅ missing Docker does not silently weaken isolation
- ✅ commit requires quality evidence
- ✅ publish requires exact human-approved hash
- 🟡 no full adversarial sandbox escape test

**Evidence:** `artifacts/phase-tests/phase8.txt`
