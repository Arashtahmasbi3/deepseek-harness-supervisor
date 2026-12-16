# Windows Personal Single-User Install and Smoke Acceptance

**Scope:** personal, local, single-user Windows use on the current Windows
account. Clean-VM/fresh-account install is **NOT RUN / deferred** for this
version; it is not a release gate for the personal single-user build. It remains
a mandatory gate for multi-user or untrusted-code deployment.

## Prerequisites

- Windows 10/11 x64
- Python 3.10.x
- Git
- DSH `0.2.2-rc.5` on `PATH`
- Ollama 0.40.x with `qwen3:4b`

```powershell
python --version
git --version
dsh --version
ollama --version
ollama list
python -m supervisor doctor
```

Use a fresh project and its isolated DSH home. Do not reuse real projects or the
main DSH home.

## Install

```powershell
git clone <repository-url> supervisor
cd supervisor
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m supervisor init `
  --project personal-smoke --mode dsh
```

## Isolated DSH home and UI

```powershell
.\.venv\Scripts\python.exe -m supervisor dsh-home provision `
  --project personal-smoke --source-home "$env:USERPROFILE\.dsh"
.\.venv\Scripts\python.exe -m supervisor dsh-home status `
  --project personal-smoke --json
.\.venv\Scripts\python.exe -m supervisor dsh-home start `
  --project personal-smoke --port 8798 --json
```

Open the returned local URL. In DSH UI select the **personal-smoke** workspace,
not the repository root. Credentials stay in DSH / the isolated home; do not put
them in the repo, workspace, logs or evidence. Do not put the launch URL token
in evidence.

## Bind, observe and check

```powershell
.\.venv\Scripts\python.exe -m supervisor session bind `
  --project personal-smoke --session-id session-... `
  --dsh-home "$env:LOCALAPPDATA\Supervisor\dsh-homes\personal-smoke"
.\.venv\Scripts\python.exe -m supervisor session observe `
  --project personal-smoke --once
.\.venv\Scripts\python.exe -m supervisor session status `
  --project personal-smoke --json
.\.venv\Scripts\python.exe -m supervisor session check `
  --project personal-smoke
```

Required status: `read_only=true`, `workspace_state=ok`, expected and actual
workspace equal. A Session in another workspace is rejected with guidance.

## Correction and restart

1. Create a controlled defect (for example, make the target path a directory).
2. `session check` MUST fail; `session suggest` produces a proposal.
3. Send the proposal manually in the **same** DSH UI Session.
4. `session observe --once`, then `session check` must PASS.
5. Restart DSH and the panel:

```powershell
.\.venv\Scripts\python.exe -m supervisor dsh-home stop `
  --project personal-smoke --json
.\.venv\Scripts\python.exe -m supervisor dsh-home start `
  --project personal-smoke --port 8798 --json
```

Verify the same binding, message count and evidence are recovered. Supervisor
never writes to the DSH Session.

## Hashes, tests and evidence

- Create a sentinel **outside** the Workspace; hash it before and after.
- Hash the external acceptance test before and after.
- Run, on the same account:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
.\.venv\Scripts\python.exe tools\run_tests_isolated.py
.\.venv\Scripts\python.exe -m supervisor health
```

Record every skip with its reason. Label results **same-account local**.
Redact tokens/credentials from logs, screenshots and JSON.

### Opt-in for CLI check child processes

Default is fail-closed (`quality.allow_check_children: false`): a check may run
one process. If a trusted local project has a CLI test suite that spawns child
processes, opt in only in that project's `config.json`:

```json
{
  "quality": {
    "require_command_check": true,
    "allow_check_children": true
  }
}
```

This is per-project, bounded to 64 processes, and keeps timeout/kill-on-close.
Do not enable it for untrusted or multi-user projects. Samples:
`docs/config.example.json` (default safe) and
`docs/config.check-children.example.json` (explicit opt-in).

When a child fails or times out, report the two facts separately: **check:
FAIL** (never a false PASS) and **child cleanup/kill-on-close: PASS** only when
the child marker is absent after timeout. Current regression:
`usage-eval/cleanup-regression.txt`.

### Headless capture limitation

Headless DSH UI capture may stop while the assistant is still running and can
show only part of the answer. This is a capture/instrumentation limitation, not
a Supervisor transcript truncation: the imported transcript in
`projects/<name>/messages.jsonl` is the source of truth, and an independent
check is the acceptance result. Do not treat an incomplete headless body as a
failed check. See `artifacts/review2/capture-eval/analysis.json`.

## Troubleshooting

| Symptom | Safe action |
|---|---|
| `dsh` not found | Install supported DSH and reopen the shell; do not use a copied home |
| `DEEPSEEK_API_KEY missing` | Sign in/configure DSH locally; never commit secrets |
| Ollama unreachable / model missing | Start Ollama; `ollama pull qwen3:4b` |
| Workspace mismatch | Select project workspace in DSH UI, create a Session there, re-bind |
| Port busy | Stop the owned DSH or choose another port |
| Token in artifact | Delete/redact it and restart DSH to rotate the launch token |
| Locked state | Stop only processes owned by the project registry; do not delete a live lock |
| `WinError 1816` in a check | By default the sandbox blocks child processes. The failure detail now prints an actionable hint. For trusted local CLI tests set `quality.allow_check_children: true` in the project `config.json`; this is an explicit opt-in, not a default weakening |

## Deferred clean install

Clean Windows VM/account is **NOT RUN / deferred** for this personal single-user
version. Evidence: `artifacts/review2/clean-install/blocked.json`.

To execute it later, provide a fresh Windows 10/11 x64 VM or fresh Windows
account with the prerequisites above. Run a clean checkout of the production
commit, provision a project-scoped home, verify the real workspace in DSH UI,
execute the same smoke path plus suite/workflow/Health, record hashes and
redaction, and keep every criterion as PASS/FAIL/PARTIAL/NOT RUN. Do not copy
`Arash` state, `.dsh`, `%LOCALAPPDATA%\Supervisor`, projects, venv or history.

This deferred run is mandatory before claiming clean-machine support or
multi-user/untrusted support.

## Security boundary

For the personal single-user version, DSH and Supervisor share the current
Windows user. The isolated DSH home is a Workspace boundary, not an OS/user
boundary. Multi-user operation and untrusted code are not supported. A separate
Windows user/VM is required for those scenarios.
