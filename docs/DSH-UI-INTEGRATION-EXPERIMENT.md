# DSH UI ↔ Supervisor — Windows integration experiment

**Date:** 2026-12-11
**Platform:** Windows, DSH `0.2.2-rc.5`, local Ollama `qwen3:4b`
**Scope:** short vertical-path experiment; no production UI changes.

## What was run

1. Started the normal DSH web UI:

   ```text
   dsh web --host 127.0.0.1 --port 8788 --no-open
   ```

2. Opened it in Microsoft Edge via `playwright-core` and sent a real goal in the
   `ollama otumasion` workspace:

   > Create ui-goal.txt containing exactly UI-GOAL. Do not modify any other file.

3. DSH executed the goal in its own UI session and created `ui-goal.txt` with
   content `UI-GOAL`.

4. Started the Supervisor panel beside it:

   ```text
   python -m supervisor panel --port 8771
   ```

5. Compared the DSH UI session with the Supervisor project/session.

## Result

| Item | Value |
|---|---|
| DSH UI session | `session-ac18b951-f90e-4cd5-9e14-dd960bf8e31f` |
| DSH UI result | `ui-goal.txt` = `UI-GOAL` |
| Supervisor project | `acceptance-final` |
| Supervisor state | `done`, commit `3d010f3` |
| Supervisor session | `session-2d89444b-ae79-4697-b225-213318171665` |
| Same UI? | **No** — DSH Web UI on `:8788`, Supervisor panel on `:8771` |
| Same Session? | **No** |

`supervisor import-chat` was tested as a bridge:

```text
[import] session=session-ac18b951-... -> project=acceptance-final
[import] messages: 4
```

That is a **one-way chat import**, not a live producer session. It updates
`chat.json` for display, but Supervisor does not control or continue the DSH UI
session.

## Verdict

The user is still forced to switch between:

- the normal DSH UI for the goal/conversation;
- the Supervisor panel for status/evidence;
- the Supervisor project/Session for execution and correction.

Therefore the required vertical experience is **not yet integrated**. The core
loop itself works (real DSH, checks, judge, commit), but it runs in a separate
Session from the one the user sees in the DSH UI.

## Evidence

- `artifacts/review2/dsh-ui-experiment.json`
- `artifacts/review2/dsh-web-initial.png`
- `artifacts/review2/dsh-web-goal.png`
- `artifacts/review2/dsh_ui_goal.js`
- `artifacts/review2/dsh-web-start.log`
- `projects/acceptance-final/chat.json` (imported UI chat metadata)

## Follow-up: SDK attach spike

See [DSH-ATTACH-SPIKE.md](DSH-ATTACH-SPIKE.md). SDK can resume the UI Session
when the UI is not holding it, and SDK messages become visible in the UI. While
the UI is open, `session/resume` is rejected as "already owned by an active write
handle"; while SDK owns it, the UI can read but its send did not complete. DSH
therefore has a **single active write owner** for this Session.

## Next product scope

Implement one shared vertical path:

1. A documented way to bind a DSH Web UI Session to a Supervisor project, or
2. Run the Supervisor as a companion that observes the **same** DSH Session and
   sends corrections into it.

The panel remains a companion view (status, evidence, errors, controls), not a
replacement chat UI. Acceptance for the next round is one real Windows run where
the user gives the goal in the DSH UI, sees supervision/tests/gaps live, receives
the correction in the same Session, and resumes after a restart.
