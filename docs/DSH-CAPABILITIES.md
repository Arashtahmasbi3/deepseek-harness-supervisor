# DSH Capabilities — Installed Version

**Installed CLI:** `@deepseek-ai/dsh` **0.2.2-rc.5**  
**SDK protocol package:** `@deepseek-ai/dsh-sdk-protocol` **0.2.2-rc.5**  
**Checked on:** 2026-12-09/10 (Asia/Tehran)  
**Evidence:** `docs/INTEGRATION-AUDIT-2026-12-09.md`, `artifacts/integration-audit/`

Every row is one of:

- **VERIFIED** — executed on the installed version with raw output/evidence.
- **REJECTED** — examined and confirmed absent/unsupported.
- **UNVERIFIED** — documented or plausible, but not executed.

---

## 1. CLI / profiles

| Capability | Status | Evidence |
|---|---|---|
| `dsh --version` = `0.2.2-rc.5` | VERIFIED | `dsh --version` |
| `dsh --profile sdk` serves stdio JSON-RPC | VERIFIED | `dsh --profile sdk --help`; integration probe |
| `dsh --profile headless` one-shot task / `--json` | VERIFIED | existing executor health/tests |
| `dsh --profile web` browser GUI | VERIFIED (help) | `dsh --profile web --help`; `dsh-web-app` README |
| Dedicated `--profile` tree under `DSH_HOME` | VERIFIED | isolated `DSH_HOME` in integration audit |
| Windows support | VERIFIED | all local tests/health |
| Linux support | UNVERIFIED in this environment | CI config only |

---

## 2. Browser

| Capability | Status | Notes |
|---|---|---|
| Browser GUI (`dsh --profile web`) | VERIFIED via help/docs | interactive UI, not a Supervisor control API |
| Desktop/Web right-Sidebar Browser tabs | VERIFIED via installed package docs | client UI; Web profile requires enabling, Desktop enabled |
| Browser automation/control API (Playwright-like) | REJECTED | no CLI/SDK endpoint found; SDK profile is stdio JSON-RPC only |
| Supervisor control through Browser UI | REJECTED as a transport | Supervisor must use SDK/headless, not browser UI |

**Conclusion:** DSH has a browser UI, but no controllable browser mode for the Supervisor.

---

## 3. Session lifecycle

| Capability | Status | Evidence |
|---|---|---|
| Create a Session lazily via `session/query` | VERIFIED | integration audit |
| Keep a Session across turns in one process | VERIFIED | turn 1 and 2 same `sessionId` |
| Resume a persisted Session in a new process | VERIFIED | process B `session/resume`, recalled prior strings |
| Session persistence under isolated `DSH_HOME` | VERIFIED | session files in isolated home |
| Session ID survives timeout/error | UNVERIFIED | not exercised |
| Per-session close RPC | REJECTED | SDK docs: no session-close method |
| Prompt cancel RPC | REJECTED | SDK docs: no prompt/session cancel |
| Session version negotiation | REJECTED | `serverInfo.version` fixed `0.0.1`; CLI version verified separately |

---

## 4. JSON-RPC / events

| Capability | Status | Evidence |
|---|---|---|
| Newline-delimited JSON-RPC over stdio | VERIFIED | raw NDJSON |
| `initialize` → `serverInfo` | VERIFIED | `deepseek-harness-sdk-runtime` `0.0.1` |
| `session/query` receipt | VERIFIED | `messageId` receipts |
| `session/resume` | VERIFIED | process B |
| `session.status` notifications (`running`/`idle`) | VERIFIED | probe status events |
| `session.event` stream (`turn/start`, `assistant/message`, `turn/end`, usage) | VERIFIED | raw NDJSON |
| Server-to-client approval request | UNVERIFIED | not requested; client fail-closed |
| Server-to-client user-question request | UNVERIFIED | not requested; client fail-closed |
| Send second command while first turn running | VERIFIED (queued) | second sent +0.351s after first receipt, while running, before idle |
| Interrupt/cancel in-flight turn | REJECTED | no protocol method; process termination only |
| Concurrent independent Sessions | UNVERIFIED | not exercised in audit |

---

## 5. Permissions / sandbox

| Capability | Status | Evidence |
|---|---|---|
| DSH session reports `permission/preset` | VERIFIED | probe event `workspace-write` |
| DSH session reports `sandbox/mode=workspace-write` | VERIFIED | probe event |
| Actual write outside workspace | UNVERIFIED | not attacked |
| Git push from DSH producer | UNVERIFIED | not attempted; Supervisor blocks publish separately |
| `--permission-mode` / `--approval-policy` on headless | VERIFIED (paid) | `dsh --profile headless --help` / executor |
| Approval requests enabled in SDK | UNVERIFIED | probe used `approvalRequests:false` |
| No approval answerer → fail closed | VERIFIED by code path | adapter rejects/cancels server requests |

---

## 6. Product implications

1. Supervisor should use `dsh --profile sdk` for persistent Producer control.
2. Browser UI is not a control transport; do not redesign around it.
3. Second command is queued; strict steering/interruption is unavailable.
4. Session resume requires same `DSH_HOME`, workspace, compatible profile/preset.
5. Process shutdown is the lifecycle boundary; no per-session close/cancel.
6. Any error/timeout must preserve the session ID; resume validation is mandatory.

---

## 7. Fixtures

Sanitized raw protocol samples committed under:

- `tests/fixtures/dsh/process-a.stdout.ndjson`
- `tests/fixtures/dsh/process-b.stdout.ndjson`

They contain no API keys or user data. The original isolated credentials/session files were removed after the audit.
