# Read-only DSH Session observer

**Status:** first Windows slice implemented and exercised on a real DSH Web UI
Session.
**Mode:** DSH owns the Session; Supervisor is an explicit observer. No SDK
runtime and no `session/query`/`session/resume` are used by this path.

## What it does

- `session bind` stores an explicit `Session ↔ Project` binding in
  `projects/<name>/state/session-binding.json`.
- The binding records `session_id`, `DSH_HOME`, resolved session directory,
  workspace, profile, timestamp, `mode=observer`, and `read_only=true`.
- `session observe --once` decodes the Session transcript, imports the visible
  user/assistant messages into the project display files, and writes
  `state/session-observer.json`.
- `session observe` polls the transcript; it does not write to the DSH Session.
- `session status --json` exposes binding/observation state to the companion
  panel.
- `projects_api.project_view()` exposes `session_binding` and uses the bound
  Session ID when `state.json` has no `dsh_session`.

## Commands

```powershell
python -m supervisor init --project observer-final --mode dsh
python -m supervisor session bind --project observer-final `
  --session-id session-ac18b951-f90e-4cd5-9e14-dd960bf8e31f `
  --dsh-home "$env:USERPROFILE\.dsh" --profile web
python -m supervisor session observe --project observer-final --once
python -m supervisor session status --project observer-final --json
```

## Real run

| Item | Value |
|---|---|
| DSH UI session | `session-ac18b951-f90e-4cd5-9e14-dd960bf8e31f` |
| DSH home | `C:\Users\Arash\.dsh` |
| Project | `observer-final` |
| Transcript messages observed | `8` |
| Decode frames | `29/29`, 0 failed |
| History | `projects/observer-final/history.md` |
| Binding | `projects/observer-final/state/session-binding.json` |
| Observation | `projects/observer-final/state/session-observer.json` |

Observed content includes `UI-GOAL`, `ATTACH-OK`, and `ATTACH-OK-3`, matching
the DSH UI transcript.

## Correction proposal (observer mode)

```powershell
python -m supervisor session suggest --project observer-correction
```

This reads the failed/blocked step and writes:

- `projects/<name>/state/correction-suggestion.json`
- `projects/<name>/state/correction-suggestion.md`

The payload has `mode=observer`, `read_only=true`, and `write_allowed=false`.
Supervisor does **not** send the message; the user copies it into the DSH UI.

Real failing check used for this slice:

| Item | Value |
|---|---|
| Project | `observer-correction` |
| Step | `s1` |
| Check | `calc tests pass` |
| Actual | `AssertionError: -1 != 5`, exit 1 |
| Suggestion | contains gap + exact failing command |
| DSH write | none |

The panel API now exposes `correction_suggestion`; the panel renders
`Observer` and `Correction` rows from it.

## Independent check + real correction loop

```powershell
python -m supervisor session check --project observer-final
python -m supervisor session suggest --project observer-final
```

`session check` runs the plan checks against the **bound DSH workspace** and
writes `state/session-checks.json`. It does not change the workspace or Session.

Real loop on Windows:

1. `session check` failed: `UI-GOAL present: ui-goal.txt missing`.
2. `session suggest` produced a proposal with the failed check and command.
3. The user sent the correction in the **same DSH UI Session**:
   `Create ui-goal.txt containing exactly UI-GOAL. Do not modify any other files.`
4. `session observe --once` saw the new turn: **12 messages**, 48/48 frames,
   0 failed.
5. `session check` re-ran independently: `pattern 'UI-GOAL' found` → **PASS**.

Evidence:

- `artifacts/review2/observer-e2e/check-before-fail.json`
- `artifacts/review2/observer-e2e/suggestion-before.txt`
- `artifacts/review2/observer-e2e/observer-after.json`
- `artifacts/review2/observer-e2e/history-after.md`
- `artifacts/review2/observer-e2e/check-after-fix.json`
- `artifacts/review2/observer-e2e/dsh-web-correction.png`

## Restart and DSH-off behavior

- Stopped DSH Web UI; `session status` and `session observe --once` still work
  from the persisted transcript (no hang, no error).
- Started the companion panel on `8772`, queried `/api/projects`, stopped it,
  started it again on `8773`: both returned HTTP 200 with the same
  `session-ac18...` binding and 12 messages.
- `session status` exposes `observer_age_s` and `stale` (threshold 600s).

Evidence:

- `artifacts/review2/observer-restart-disconnect.json`
- `artifacts/review2/observer-disconnect-status.json`

## Panel UI verification

The companion panel was opened in Edge for `observer-dedicated`:

- `Observer: yes - observer - read-only - 5 messages`
- `Correction: proposal ready - send it in DSH`
- `Session: session-d5dfcab2-...`
- DeepSeek usage came from the **binding DSH home**, not the project executor
  home (`110.9K` tokens visible).
- Screenshot: `artifacts/review2/panel-observer-ui.png`
- Result: `artifacts/review2/panel-observer-ui.json`

## Isolated DSH home (recommended for the product)

The shared `~/.dsh` home still allowed DSH to touch files outside the selected
workspace. A **project-scoped DSH home** with the DSH UI started from the project
workspace closed that gap in the Windows test:

1. Create a separate DSH home (outside the repo), copy only the required profile
   and credentials, and set its workspace to the project workspace.
2. Start:

   ```powershell
   $env:DSH_HOME = "<isolated-home>"
   dsh web --host 127.0.0.1 --port 8794 --no-open
   ```

   with cwd = `projects/<name>/workspace`.
3. Send a goal in that UI.

Result:

- Workspace UI: only `observer-dedicated`
- Session: `session-6eefbfba-ea92-48c9-b2a9-98c9a4f81615`
- `isolated.txt` created only in the project workspace
- sentinel file outside the workspace: **SHA-256 unchanged**
  (`CDD17DC9...090AAB`)
- Supervisor check: `ISOLATED-OK` PASS

Evidence: `artifacts/review2/observer-isolated-e2e/`.

The isolated home used for the test was removed afterwards; credentials were not
copied into the repository or evidence.

## Panel mismatch recovery

A deliberate workspace mismatch was shown in the companion panel:

- warning: `Session binding needs attention`
- expected and actual workspace paths
- guidance to select the project workspace and re-bind
- no successful observe/check recorded

After re-binding with the correct workspace, the notice cleared and
`observe`/`check` passed again.

Evidence:

- `artifacts/review2/panel-workspace-mismatch.png`
- `artifacts/review2/panel-workspace-recovered.png`
- `artifacts/review2/panel-mismatch-ui-result.json`

## Safety properties

- No DSH SDK process is started by `session bind` or `session observe`.
- The observer never sends a message to the Session.
- The binding is rejected if the session ID is invalid, the session directory
  is missing, or the workspace is missing.
- The Session transcript format is private to DSH; a DSH update may break
  decoding. Errors are written to `session-observer.json` instead of silently
  showing an empty history.

## Tests

```text
python -m unittest tests.test_session_binding -v
Ran 15 tests ... OK
```

Coverage:

- explicit read-only binding;
- rejection of missing/invalid session;
- observe path calls transcript/import functions and never the DSH adapter;
- panel view uses the binding when runner state has no session.

## Dedicated-workspace check

A dedicated DSH workspace was selected explicitly (its entry was added to DSH
workspace storage for the test; the storage was restored afterwards):

| Item | Value |
|---|---|
| Workspace | `projects/observer-dedicated/workspace` |
| Session | `session-d5dfcab2-cb60-4353-90ed-14935f26cd13` |
| Binding workspace source | `session` |
| First check | `dedicated marker` — PASS |
| Correction loop | file removed → FAIL → suggestion → UI correction → 5 messages → PASS |

Evidence:

- `artifacts/review2/observer-dedicated-e2e/`
- `artifacts/review2/observer-dedicated-e2e/dsh-dedicated-correction.png`

**Safety observation:** the DSH UI agent still reported editing a binary outside
the selected dedicated workspace (`../../../artifacts/review2/dsh-dedicated.png`).
The Supervisor observed only the bound dedicated workspace and did not write to
DSH, but the DSH-side sandbox/workspace-root behavior needs a product-boundary
decision. Do not treat the dedicated folder alone as a guarantee that DSH cannot
touch sibling Supervisor files.

## Workspace confinement

`session bind` and `load()` now require the bound workspace to be **inside the
Supervisor project directory**. This prevents accidentally binding the repository
root or another unrelated workspace. A legacy binding pointing outside the
project is reported as an error instead of being used.

```text
Session workspace must be:
projects/<project>/...
```

The DSH UI must select that project workspace explicitly. Process cwd or a
one-off `dsh web` launch is not sufficient.

## Known workspace boundary

`dsh web` was started with cwd set to
`projects/observer-dedicated/workspace`, but its Web UI still selected the
existing `ollama otumasion` workspace and wrote `dedicated.txt` at the repository
root. Setting process cwd is therefore **not** sufficient to isolate the DSH UI
workspace. The workspace must be selected explicitly in the DSH UI (or a separate
DSH profile/home must be provisioned) before the final acceptance run.

## Remaining gaps for this slice

- Live browser push: the panel currently sees the observer metadata through the
  project API; SSE/websocket live refresh still needs an explicit test.
- Session discovery is by explicit ID; no guessing from the newest session.
- The private DSH zstd format requires a fixture/integration test on each DSH
  upgrade.
- Correction suggestions are not yet rendered from observer gaps; the next slice
  should add a deterministic "suggested message" artifact without writing it to
  DSH.
