# Phase 0 — Baseline and DSH Capability Audit

**Date:** 2026-12-10  
**Status:** PASS (with one unexecuted CI platform)  
**Goal:** establish a trustworthy baseline and document only verified DSH capabilities.

## Delivered

- Added `windows-latest` + `ubuntu-latest` CI matrix in `.github/workflows/ci.yml`.
- Added `docs/DSH-CAPABILITIES.md` with VERIFIED / REJECTED / UNVERIFIED rows.
- Added sanitized raw SDK fixtures:
  - `tests/fixtures/dsh/process-a.stdout.ndjson`
  - `tests/fixtures/dsh/process-b.stdout.ndjson`
- Added fixture regression tests for protocol shape and secret hygiene.
- Used the existing `docs/INTEGRATION-AUDIT-2026-12-09.md` as raw protocol evidence.

## Tests (real output)

```text
python -m unittest tests.test_dsh_capabilities -v
Ran 2 tests in 0.004s
OK
```

Fixture checks verify:

- `initialize` returns `serverInfo`;
- `session.status` exists;
- `session.event` exists;
- at least two `assistant/message` events exist;
- no `api_key`, `bearer`, or `sk-...` token pattern is present.

## Verified facts

- CLI `0.2.2-rc.5`; SDK server `deepseek-harness-sdk-runtime` `0.0.1`.
- `dsh --profile sdk` = newline-delimited JSON-RPC over stdio.
- `dsh --profile web` = browser GUI, not a Supervisor automation transport.
- No browser-automation mode in the SDK.
- Session create/resume, live events and queued mid-turn command proved in the integration audit.

## Not proven / gap

- The new Windows CI job was configured but not executed on GitHub Actions in this local environment.
- `dsh --profile web` browser UI was inspected via `--help` and package docs, not driven end-to-end.
- No claim about remote network/load behavior.

## Evidence

- `artifacts/phase-tests/phase0.txt`
- `artifacts/integration-audit/integration-audit.json`
- `docs/DSH-CAPABILITIES.md`
- `docs/INTEGRATION-AUDIT-2026-12-09.md`
