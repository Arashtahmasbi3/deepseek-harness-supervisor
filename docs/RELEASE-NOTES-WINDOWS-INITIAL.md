# Release Notes — Windows Initial (Draft)

**Status:** **CONDITIONAL — NOT RELEASE READY**. Do not publish, merge or call
this a stable initial release until the clean Windows run and final-commit CI are
recorded.

**Production commit:** `084c5d3` (local)
**Evidence HEAD at drafting:** `ccd06af` (docs/evidence only after production)
**Clean Windows VM/account:** **NOT RUN**
**CI for the local production commit:** **NOT RUN**

## What this version provides

- Windows-first Supervisor companion that observes a DSH Session **read-only**.
- Explicit Session binding with workspace validation; a Session from another
  workspace is rejected.
- Isolated, project-scoped DSH home under
  `%LOCALAPPDATA%\Supervisor\dsh-homes\<project>`.
- Independent plan checks, deliberate-failure detection, and correction
  proposals for the user to send manually in DSH UI.
- Panel visibility for binding, observer state, correction and workspace
  mismatch guidance.
- Clarification intake fix: a Markdown clarification heading is no longer
  treated as a goal requirement, so a generated Plan can pass the normal
  coverage gate without manual edits.
- Local release approval gate: no approval, wrong hash, and automatic
  push/merge/deploy are rejected.

## Supported baseline (to verify on the clean machine)

| Component | Baseline |
|---|---|
| Windows | Windows 10/11 x64 |
| Python | 3.10.x |
| DSH | `0.2.2-rc.5` |
| Ollama | 0.40.x with `qwen3:4b` |
| Git | Current Windows Git |

The development machine is Windows 11 Enterprise 10.0.26300, Python 3.10.6,
DSH 0.2.2-rc.5, Ollama 0.40.19. These are **not** clean-install evidence.

## Limitations

- **Local single-user only.** DSH and Supervisor run under the same Windows
  user.
- The isolated DSH home is a **Workspace boundary**, not an OS/user or VM
  security boundary.
- **Multi-user operation and untrusted workloads are not supported.** A
  separate Windows user or VM is required for those scenarios.
- Workspace selection in DSH UI is still a manual product step.
- Clean Windows acceptance and CI for the final local commit have **not** run.
- A local suite/Health pass is supporting evidence only, not a substitute for
  the clean-machine gate.

## Local evidence already recorded (development machine)

- Unified Goal→Plan + Session + live view + check + correction + mismatch +
  restart: `artifacts/review2/unified-fixed/run.json`.
- Sentinel before/after: equal.
- Local suite: 243 tests PASS.
- Local workflow-equivalent: 26 modules PASS.
- Local Health: 8 OK + 1 SKIP (`panel_live`: panel not running).
- Production fix: `084c5d3`; regression test included.
- Clean-install attempt reason: `artifacts/review2/clean-install/blocked.json` (all steps NOT RUN).

## Release decision

**CONDITIONAL — NOT RELEASE READY.**

Remaining mandatory gates:

1. Execute `docs/WINDOWS-INSTALL-AND-ACCEPTANCE.md` on a fresh Windows
   VM/account and record the full acceptance.
2. Run suite, workflow-equivalent and Health on that clean machine.
3. Run CI on the exact final commit and record the run.
4. Explicitly accept the local single-user isolation limitation in the release
   communication; do not describe it as a security boundary.
5. No push, merge, publish or deploy until the owner approves those actions.
