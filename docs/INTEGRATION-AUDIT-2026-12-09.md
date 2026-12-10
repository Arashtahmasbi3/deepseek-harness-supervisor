# Integration Audit — DSH ↔ Supervisor

**Date:** 2026-12-09 (Asia/Tehran)  
**Installed DSH:** `0.2.2-rc.5`  
**Audit type:** integration proof only — **no production feature was added**  
**Isolation:** temporary workspace + temporary `DSH_HOME` under `artifacts/integration-audit/`; production `DSH_HOME`, panel, databases and projects were not modified.  
**Evidence:** [`artifacts/integration-audit/integration-audit.json`](../artifacts/integration-audit/integration-audit.json) · [`process-a.stdout.ndjson`](../artifacts/integration-audit/evidence/process-a.stdout.ndjson) · [`process-b.stdout.ndjson`](../artifacts/integration-audit/evidence/process-b.stdout.ndjson)

---

## Questions and answers

| # | Question | Answer | Confidence |
|---|---|---|---|
| 1 | Does DSH have a Browser Mode? | **Browser UI: yes. Controllable browser-automation mode: no.** | High |
| 2 | Can a persistent Session be created? | **Yes** — session survives process restart and `session/resume` restores it. | High |
| 3 | Is bidirectional JSON-RPC active? | **Yes** — requests + streamed `session.event`/`session.status` notifications over stdio. | High |
| 4 | Can events be received and a new command sent while work is running? | **Yes for queueing/streaming** — a second command was accepted while the first turn was running and produced the next turn. Not an interrupt/cancel. | High |
| 5 | Can Supervisor control the same Session without UI? | **Yes** — process A created it; process B resumed it with no UI and recalled the exact prior exchanges. | High |

---

## 1. Browser Mode

### What exists

- `dsh --profile web` is the **browser GUI** (“Serve the DeepSeek Harness browser UI”); `dsh --profile web --help` verified on this installation.
- DSH Desktop/Web has a **right-sidebar Browser** client (`dsh-client-ui-sidebar-browser`): iframe tabs in Web, Electron `<webview>` in Desktop. It is a UI browsing surface, disabled by default in Web profiles and enabled on Desktop.
- `dsh --profile sdk` is **stdio JSON-RPC only** — no browser automation transport.

### What does not exist

There is **no documented browser-automation/browser-driver mode** exposed by this installed SDK or CLI that Supervisor can drive like Playwright. The Browser sidebar is a client UI; it is not an API for opening pages, clicking, screenshots, or controlling an agent browser.

### Consequence for Supervisor

Supervisor does **not** need Browser Mode for Producer control. The proven control path is the SDK stdio JSON-RPC. If the requirement is “DSH opens its browser UI,” that exists separately but was not required for this proof.

---

## 2. Persistent Session

### Test

1. Spawn process A: `dsh --profile sdk`, isolated `DSH_HOME`/workspace.
2. `initialize` → `session/query` with session id `session-int-audit-36ff39c22c`.
3. Two turns completed.
4. `shutdown` process A.
5. Spawn process B with the **same** `DSH_HOME` and workspace.
6. `initialize` → `session/resume` for the same id.
7. Query: “what are the exact two strings I asked earlier?”
8. Response: `The two exact strings were: 1. INITIAL-1 2. FOLLOWUP-2`.

### Result

```text
session_id = session-int-audit-36ff39c22c
process A → turn 1 INITIAL-1, turn 2 FOLLOWUP-2
process B → session/resume {} → turn 3 recalled both strings
```

This proves **persistence and resume across process restart**, without UI.

### Constraints

- Resume requires the same `DSH_HOME`, workspace and compatible profile/preset.
- The SDK has **no per-session close and no prompt cancel**; ending a process is the lifecycle boundary.
- A missing, incompatible, or busy session is rejected rather than replaced.

---

## 3. Bidirectional JSON-RPC

Observed wire behavior:

```json
{"jsonrpc":"2.0","id":1,"result":{"serverInfo":{
  "name":"deepseek-harness-sdk-runtime","version":"0.0.1"}}}
```

Client → server requests used:

- `initialize`
- `session/query`
- `session/resume`
- `shutdown`

Server → client notifications observed:

- `session.event` (`permission/preset`, `sandbox/mode`, `agent/inbox/spliced`, `turn/start`, `step/start`, `assistant/message`, `turn/end`, …)
- `session.status` (`running` / `idle`)

Optional server→client **requests** (`approval/request`, `user-question/ask`) are supported only when the client advertises/answers them. The probe kept `approvalRequests:false`; server requests, if any, are answered fail-closed.

---

## 4. Events During Work + New Command

### Timeline from the actual run

| Event | Time (epoch s) | Relative |
|---|---:|---|
| First `session/query` receipt | 1796826781.2259 | t=0 |
| `session.status=running` received | 1796826781.2154 | ~10 ms before receipt handling |
| **Second `session/query` sent** | **1796826781.5773** | **+0.351 s** |
| `session.status=idle` | 1796826786.6253 | +5.399 s |
| Assistant turn 1 | seq 17 | `INITIAL-1` |
| Assistant turn 2 | seq 25 | `FOLLOWUP-2` |

The second query was sent **while the first turn was running** and before the idle status. It received a normal `{kind:"prompt", messageId}` receipt. The second message was processed as **turn 2** after turn 1; both assistant messages streamed back on the same session.

### What this proves

- Supervisor can **receive live events** while work is active.
- Supervisor can **send another command** while work is active; SDK queues it.
- Same `session_id`, sequential turns, no UI.

### What this does not prove

- It is **not** an interrupt/cancel of the in-flight turn.
- There is no per-prompt result or prompt-cancel RPC; the second command runs after the first turn.
- If strict mid-turn steering/interruption is required, the SDK's documented limitation applies; process-level cancellation is the only existing stop.

---

## 5. Supervisor Control Without UI

- Process A: `initialize` → query → query → events → shutdown.
- Process B: `initialize` → `session/resume` → query → recalled prior strings.
- No browser window, panel or GUI was used.
- Supervisor-side evidence is `process-a.stdout.ndjson` and `process-b.stdout.ndjson`.

**Conclusion:** the Supervisor can own the same Session over stdio JSON-RPC and resume it after a process restart.

---

## 6. Environment and Safety

- DSH CLI: `C:\Users\Arash\AppData\Local\Programs\DeepSeek Harness\resources\runtime\cli\bin\dsh.CMD`
- Version: `0.2.2-rc.5`
- Isolated workspace: `artifacts/integration-audit/isolated/workspace`
- Isolated `DSH_HOME`: `artifacts/integration-audit/isolated/dsh-home`
- Provider/model: `deepseek-official` / `deepseek-flash`
- No production session, panel, DB, project state, or user data touched.
- Credentials were read from the local `.env` only to authorize the model; no key is included in the evidence or report.
- Temporary isolated DSH session/credential files were removed after the audit; raw protocol logs remain.

---

## 7. Limitations

1. **No browser automation API** in the installed SDK; only browser UI/sidebar.
2. **No prompt/session cancel or per-prompt result** in the SDK protocol; second command is queued, not an interrupt.
3. Resume requires matching `DSH_HOME`, workspace and preset/profile.
4. Protocol version is not negotiated (`serverInfo.version` is `0.0.1`); compatibility is verified for `0.2.2-rc.5`.
5. This audit proves transport/session/control only; it does not re-validate the full Supervisor business loop or UI.
6. Browser UI itself was not exercised for this proof; its CLI/profile and package docs were inspected; no browser automation claim is made.

---

## 8. Recommendation

The foundation is real:

```text
Supervisor → stdio JSON-RPC → DSH SDK Session
           ← events/status/result ←
           → session/resume after process restart
```

Use the existing `agent_adapters.DSHAdapter` / `AgentCommunicationLayer` path for Producer control. Do **not** redesign around Browser Mode; it is not the control transport. Keep the documented SDK limitations visible:

- cancel = process termination;
- follow-up messages are queued;
- session resume must use the same home/workspace;
- no per-prompt result.

**No production feature was implemented in this step.** The next engineering step, if approved, is to connect the already-proven adapter path to the Supervisor runner and run a real task through it.
