# Phase 5 — Real Closed-Loop Correction

**Date:** 2026-12-10  
**Status:** PASS for the real DSH correction path.

## Delivered / proven

A temporary project contained:

```python
def add(a, b):
    return a - b
```

External acceptance:

```text
from calc import add
assert add(2, 3) == 5
```

The failing command was executed before correction. `ClosedLoopCorrector` selected the real `dsh` adapter, sent the structured revision to DSH, verified the repair, and accepted it.

## Real test output

```text
python artifacts/phase-tests/phase5_real_dsh.py

ok: true
elapsed_s: 17.7
accepted: true
escalated: false
reason: all checks passed and diff is within scope
session_id: session-db7d32897119464b
revisions: 1
```

Final file:

```python
def add(a, b):
    return a + b
```

Evidence chain:

- initial command failed with `AssertionError`;
- DSH wrote the corrected `calc.py`;
- verification command passed with exit=0;
- independent reviewer verdict `pass`;
- same revision had session ID `session-db7d32897119464b`.

## Token cap

- `limits.max_total_tokens` was added to the default settings and checked by `Supervisor._over_budget`.
- A full over-budget integration run was not executed.

## Gap

- No dedicated `projects/e2e-correction` checked-in project; the proof uses a temporary project.
- No explicit test that forces token exhaustion.
- Correction used one revision; “two same errors → needs_human” is covered by existing correction tests, not by this real DSH run.

## Acceptance

- ✅ real DSH detected a delivered bug
- ✅ revision sent through the communication layer
- ✅ corrected file verified
- ✅ same session ID recorded
- 🟡 token cap not stress-tested

**Evidence:** `artifacts/phase-tests/phase5.txt`, `artifacts/phase-tests/phase5-real-dsh.json`
