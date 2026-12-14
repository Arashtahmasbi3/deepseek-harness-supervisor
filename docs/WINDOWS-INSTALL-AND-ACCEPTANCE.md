# Windows Clean Install and Vertical Acceptance Runbook

**Product status:** **CONDITIONAL — NOT RELEASE READY**. Clean Windows
install and final-commit CI are **NOT RUN**. This runbook is ready to execute,
but it has not been executed on a fresh VM or fresh Windows account.

All clean-install steps are recorded as **NOT RUN** in
`artifacts/review2/clean-install/blocked.json`. The available machine is the
development Windows 11 profile; no VM tooling and no WSL are available. Required
environment: a fresh Windows 10/11 x64 VM or fresh account with Python 3.10.x,
Git, DSH `0.2.2-rc.5`, Ollama 0.40.x and `qwen3:4b`.

## 1. Scope and supported baseline

Run this on a **fresh Windows 10/11 x64 VM or fresh Windows account**. Do not
use a development machine, existing project state, or an existing DSH home as
the install source.

| Component | Supported baseline | Notes |
|---|---|---|
| Windows | Windows 10/11 x64 | Clean VM or fresh account |
| Python | 3.10.x | Development machine verified 3.10.6 |
| DSH | `0.2.2-rc.5` | Must be on `PATH` |
| Ollama | 0.40.x | Model `qwen3:4b` required |
| Git | Current Windows Git | Needed for clone and release checks |

Record the **actual** versions on the clean machine. They are not inferred from
the development machine.

## 2. Prerequisites on the fresh machine

1. Install Git, Python 3.10.x, DSH, and Ollama.
2. Pull the required model:

   ```powershell
   ollama pull qwen3:4b
   ollama list
   ```

3. Sign in to DSH once so the source home exists, then close any DSH UI.
4. Confirm no development copy of this repository, no old `projects`
   directory, and no old Supervisor `%LOCALAPPDATA%` home are present.

Preflight:

```powershell
python --version
dsh --version
ollama --version
ollama list
```

Expected: Python 3.10.x, DSH `0.2.2-rc.5`, Ollama available with
`qwen3:4b`. If any check fails, stop. Do not borrow a development home.

## 3. Install the product from a clean checkout

```powershell
mkdir C:\acceptance
cd C:\acceptance
git clone <repository-url> supervisor
cd supervisor
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m supervisor doctor
```

`doctor` must find Python, DSH, Ollama, Git, and a project. Use the venv Python
for every command below.

## 4. Create the first project

```powershell
.\.venv\Scripts\python.exe -m supervisor init `
  --project acceptance-clean --mode dsh
```

Project workspace:

```text
C:\acceptance\supervisor\projects\acceptance-clean\workspace
```

## 5. Provision the isolated DSH home

```powershell
.\.venv\Scripts\python.exe -m supervisor dsh-home provision `
  --project acceptance-clean `
  --source-home "$env:USERPROFILE\.dsh"
.\.venv\Scripts\python.exe -m supervisor dsh-home status `
  --project acceptance-clean --json
```

Requirements:

- home is under
  `%LOCALAPPDATA%\Supervisor\dsh-homes\acceptance-clean`;
- `writable=true` and no errors;
- credentials remain outside the repository, project workspace, logs, and
  evidence artifacts;
- do not copy the development `%LOCALAPPDATA%\Supervisor` directory.

## 6. Start DSH UI and verify the real Workspace

```powershell
.\.venv\Scripts\python.exe -m supervisor dsh-home start `
  --project acceptance-clean --port 8798 --json
```

Open the returned `http://127.0.0.1:8798/...` URL. In DSH UI:

1. Select **acceptance-clean**, not another workspace and not the repository
   root.
2. Send a small goal that creates a known file inside the workspace.
3. Confirm the Session is in the expected workspace.

Do not copy the URL token into any artifact. If it leaks, rotated the DSH launch
token by restarting through `dsh-home start` and remove the leaked artifact.

## 7. Goal / Plan product path

Before running the project:

```powershell
.\.venv\Scripts\python.exe -m supervisor start `
  --project acceptance-clean `
  --text "Create acceptance.txt containing exactly CLEAN-OK. Do not create other files." `
  --llm --rounds 1
```

If clarification is requested:

```powershell
.\.venv\Scripts\python.exe -m supervisor intake `
  --project acceptance-clean --answer "<exact answer>"
.\.venv\Scripts\python.exe -m supervisor approve `
  --project acceptance-clean --goal
.\.venv\Scripts\python.exe -m supervisor plan `
  --project acceptance-clean --rounds 2
```

Then prove the approval gate before approving the Plan:

```powershell
.\.venv\Scripts\python.exe -m supervisor run `
  --project acceptance-clean --no-judge
```

Expected: refusal, `plan not approved`, no step runs. Approve only after the
Plan is valid:

```powershell
.\.venv\Scripts\python.exe -m supervisor approve `
  --project acceptance-clean --plan
```

A Plan generated from a clarification must be valid without manual edits. If it
is invalid, record FAIL and stop; do not inject a fallback plan into a release
run.

## 8. Bind the real DSH Session

Find the Session under the isolated home, then bind explicitly:

```powershell
.\.venv\Scripts\python.exe -m supervisor session bind `
  --project acceptance-clean `
  --session-id session-... `
  --dsh-home "$env:LOCALAPPDATA\Supervisor\dsh-homes\acceptance-clean"
.\.venv\Scripts\python.exe -m supervisor session observe `
  --project acceptance-clean --once
.\.venv\Scripts\python.exe -m supervisor session status `
  --project acceptance-clean --json
```

Required status:

- `mode=observer`, `read_only=true`;
- `workspace_state=ok`;
- `expected_workspace == actual_workspace` (same directory);
- `bound=true` and a non-empty Session ID.

## 9. Independent check, deliberate failure, correction

```powershell
.\.venv\Scripts\python.exe -m supervisor session check `
  --project acceptance-clean
```

Then create a controlled defect that cannot be repaired by the check itself
(for example, replace the target file with a directory). Re-run check; it must
FAIL. Generate a proposal:

```powershell
.\.venv\Scripts\python.exe -m supervisor session suggest `
  --project acceptance-clean
```

Send the proposal manually in the **same** DSH UI Session. Then:

```powershell
.\.venv\Scripts\python.exe -m supervisor session observe `
  --project acceptance-clean --once
.\.venv\Scripts\python.exe -m supervisor session check `
  --project acceptance-clean
```

Expected: new turn observed, check PASS, no Supervisor write to the Session.

## 10. Mismatch and recovery

In DSH UI, create/select a Session in a different workspace (or point a test
workspace at another directory). Bind that Session to the same project:

Expected: **rejected** with expected/actual paths and guidance; no successful
check or state. The panel must show **Session binding needs attention**.

Return to the project workspace, create a Session there, bind again, and verify
`workspace_state=ok`, observe and check PASS. Do not count evidence from a
different project as this scenario.

## 11. Restart

```powershell
.\.venv\Scripts\python.exe -m supervisor dsh-home stop `
  --project acceptance-clean --json
.\.venv\Scripts\python.exe -m supervisor dsh-home start `
  --project acceptance-clean --port 8798 --json
```

Verify:

- the same Session ID and binding are restored;
- observer message count is preserved or grows only with new turns;
- check evidence is not duplicated or silently replaced;
- panel restarts and shows the same project/Session state;
- stopping only affects the owned DSH process.

## 12. Hashes and evidence

Before the clean run, create a sentinel **outside** the project workspace and
record its SHA-256. After the run, hash it again. Record before/after values and
confirm equality. Also record the external acceptance test file hash before and
after.

Retain (redacted):

- `doctor`, version, and preflight output;
- `dsh-home status` paths only;
- binding/observer/check/suggestion JSON;
- panel/DSH screenshots with no token;
- before/after sentinel and acceptance hashes;
- suite, workflow-equivalent, and Health output;
- `git rev-parse HEAD` and the CI run only if CI ran on that exact commit.

## 13. Clean-machine suite and Health

Use the venv Python from this checkout:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
.\.venv\Scripts\python.exe tools\run_tests_isolated.py
.\.venv\Scripts\python.exe -m supervisor health
```

Record every skip with its exact reason. Do not remove or weaken a test to make
the run green. `panel_live` may skip when the panel is intentionally not running;
record that reason.

## 14. Troubleshooting

| Symptom | Check | Safe action |
|---|---|---|
| `dsh` not found | `dsh --version`, `PATH` | Install the supported DSH version and open a new shell; do not point to a development install |
| `DEEPSEEK_API_KEY missing` | Goal/plan output | Sign in/configure the clean DSH home; do not copy secrets into the repo |
| Ollama unreachable | `ollama list`, port 11434 | Start Ollama and re-run Health; do not bypass preflight |
| `qwen3:4b` missing | `ollama list` | `ollama pull qwen3:4b` |
| Workspace mismatch | `session status --json` | Select the project workspace in DSH UI, create a Session there, re-bind; never override the expected path |
| Session not found | DSH home and Session ID | Verify the isolated home and Session ID; do not fall back to a development home |
| Port 8798 in use | `dsh-home status` | Stop the owned DSH process or choose another port; do not kill an unrelated process |
| Panel stale | panel restart | Restart Supervisor/panel; confirm observer freshness, then re-check |
| `PermissionError` on a target path | File type/ACL | Remove only the deliberate test directory/file; never broaden ACLs to make a check pass |
| Locked state | `tests.test_release` / lock probe | Stop only processes owned by the project registry; do not delete a live owner lock |
| Token in output | Logs/screenshots | Redact it, delete the artifact, restart DSH to rotate the launch token; never commit it |

## 15. Safe cleanup

```powershell
.\.venv\Scripts\python.exe -m supervisor dsh-home stop `
  --project acceptance-clean --json
```

Then remove only the test project's `state`, `workspace`, evidence, and isolated
home if the run is complete. Never delete the user's source `%USERPROFILE%\.dsh`,
DPAPI credentials, or unrelated projects. If any credential/token leaked,
rotate it; do not rewrite Git history without a coordinated plan.

## 16. Clean-machine acceptance gate

The install is **PASS** only if all of the following are recorded on the fresh
machine and fresh account:

1. versions and `doctor` output;
2. isolated DSH home and real workspace verification;
3. Goal → clarification → Plan → refusal before approval → approval;
4. Session bind/observe/live view;
5. independent check + deliberate FAIL + same-Session correction + recheck;
6. mismatch rejection + recovery;
7. restart with binding/state/transcript recovery;
8. sentinel and acceptance hashes unchanged;
9. suite, workflow-equivalent, and Health with every skip explained;
10. no token/credential in logs, screenshots, or evidence.

Until that record exists, clean install is **NOT RUN**, not PASS. A development
machine run is supporting evidence only.

## 17. Security decision for the initial release

For the initial **local single-user** release, DSH and Supervisor sharing one
Windows user is an **accepted limitation**, not PASS. The isolated DSH home is
a Workspace boundary, not an OS/user boundary. Multi-user operation and
untrusted workloads are **not supported**; a separate Windows user/VM is a
release requirement for those scenarios.
