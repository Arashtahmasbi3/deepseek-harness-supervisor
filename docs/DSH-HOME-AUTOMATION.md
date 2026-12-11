# Project-scoped DSH home (Windows)

**Status:** automated provisioning implemented and exercised on Windows.

## Why

The shared `~/.dsh` home let a DSH UI agent write outside the selected
workspace. The supported path is a **project-scoped DSH home** and a DSH UI
process started from the project workspace.

## Commands

```powershell
python -m supervisor dsh-home provision --project <name> --source-home "$env:USERPROFILE\.dsh"
python -m supervisor dsh-home status --project <name> --json
python -m supervisor dsh-home start --project <name> --port 8798 --json
python -m supervisor dsh-home stop --project <name> --json
```

- Home: `%LOCALAPPDATA%\Supervisor\dsh-homes\<project>`
- Credentials: copied only into that home (outside the repository), never into
  project state, logs, or artifacts.
- Workspace manifest contains exactly `projects/<name>/workspace`.
- The web URL token is returned to the CLI/operator but is **redacted** in the
  persistent log.
- Each start uses a fresh log name so an old URL cannot be mistaken for the new
  process URL.
- Start/stop uses `ProcessRegistry`; an external/unowned DSH process is never
  killed.

## Verification

```text
python -m unittest tests.test_dsh_home -v
Ran 4 tests ... OK
```

Coverage:

- credentials stay outside the project;
- workspace manifest is exactly the project workspace;
- provisioning is idempotent;
- a shared/self source home is rejected;
- stop does not touch an unowned process;
- start uses `DSH_HOME` + project workspace cwd.

Real CLI run:

```text
home = C:\Users\Arash\AppData\Local\Supervisor\dsh-homes\observer-dedicated
started = true
url = http://127.0.0.1:8798/?token=...
log line = dsh web: http://127.0.0.1:8798/?token=<redacted>
stop = true
```

## Remaining

The DSH UI workspace must be the project workspace; the CLI provisions and
starts it but does not click the desktop workspace picker. The final clean-VM
acceptance still has to be executed.
