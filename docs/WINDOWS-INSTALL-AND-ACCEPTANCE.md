# Windows install and vertical acceptance

**Status:** runbook ready; clean Windows VM/account **NOT RUN** in this
environment. The available machine is the development Windows 11 user; WSL is
not installed and no VM tooling/account is available. This is not clean-install
evidence. See `artifacts/review2/clean-install/attempt.json`.

## Prerequisites

- Windows 10/11
- Python 3.10 (verified 3.10.6)
- DSH `0.2.2-rc.5` on PATH
- Ollama with `qwen3:4b`
- Git

Check:

```powershell
python --version
dsh --version
python -m supervisor doctor
```

`doctor` must show Python, DSH, Ollama, Git and a project. If DSH/Ollama/model is
missing, stop and fix the prerequisite; do not continue with a pre-existing
development home.

## Install

```powershell
git clone <repo>
cd <repo>
python -m pip install -r requirements.txt
python -m supervisor init --project acceptance-clean --mode dsh
```

## Isolated DSH home

Use the product command, not a copied development home:

```powershell
python -m supervisor dsh-home provision `
  --project acceptance-clean `
  --source-home "$env:USERPROFILE\.dsh"
python -m supervisor dsh-home status --project acceptance-clean --json
```

The home must be under
`%LOCALAPPDATA%\Supervisor\dsh-homes\acceptance-clean`; credentials must not be
inside the repository or any evidence artifact.

## Start DSH UI

```powershell
python -m supervisor dsh-home start --project acceptance-clean --port 8798 --json
```

Open the returned localhost URL. In the DSH UI:

1. Select the `acceptance-clean` workspace.
2. Send a small goal that creates a known file in that workspace.
3. Copy the Session ID from the session URL/store.

The Supervisor start/stop code owns this process; an unrelated DSH UI must not
be killed.

## Bind / observe / check

```powershell
python -m supervisor session bind `
  --project acceptance-clean `
  --session-id session-... `
  --dsh-home "$env:LOCALAPPDATA\Supervisor\dsh-homes\acceptance-clean"
python -m supervisor session observe --project acceptance-clean --once
python -m supervisor session check --project acceptance-clean
```

Expected: binding workspace equals the project workspace and Session cwd. A
Session created in another workspace must be **rejected**.

## Correction loop

1. Remove the expected file or create a deliberate failing check.
2. `session check` reports FAIL and `session suggest` writes a proposal.
3. Send that proposal manually in the same DSH UI Session.
4. `session observe --once` sees the new turn.
5. `session check` must PASS independently.

The Supervisor must never write to the DSH Session.

## Restart / cleanup

```powershell
python -m supervisor dsh-home stop --project acceptance-clean --json
python -m supervisor dsh-home start --project acceptance-clean --port 8798 --json
```

Verify the same Session is recovered, panel state/binding is intact, and no
unowned process is killed.

## Evidence to retain

- `doctor` output
- DSH home status (paths only; no credentials)
- Session binding/observer/check JSON
- correction proposal and recheck
- sentinel hash before/after (outside workspace)
- suite and health output
- commit hash and CI run

## Clean-machine gate

If this runbook has not been executed on a fresh VM or fresh Windows account, the
release status remains **NOT RUN**, not PASS. The current development run also has
both processes under the same Windows user; the isolated DSH home improves
workspace boundary but is not equivalent to a separate user/VM boundary.
