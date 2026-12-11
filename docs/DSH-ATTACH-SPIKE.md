# DSH Session attach spike — Windows

**Date:** 2026-12-11
**DSH:** `0.2.2-rc.5`
**Platform:** Windows, Edge/Playwright
**Purpose:** prove whether Supervisor/SDK can share the Session visible in the
normal DSH Web UI, before adding product features.

## Setup

- DSH UI Session from the earlier experiment:
  `session-ac18b951-f90e-4cd5-9e14-dd960bf8e31f`
- DSH home: `C:\Users\Arash\.dsh`
- Workspace: `C:\Users\Arash\Desktop\ollama otumasion`
- Supervisor SDK client: `DSHAdapter` with `--profile sdk` and the same
  `DSH_HOME`/workspace.
- Probe: `tools/dsh_attach_probe.py`

## Results

### 1. SDK resume + message while the UI was closed

```text
resume -> ok=true
send   -> ok=true, final=ATTACH-OK-3, usage total=11892
```

After restarting `dsh web`, the message and answer **were visible in the same UI
Session**. This proves Session identity/storage is shared and durable.

### 2. SDK send while the UI was open

```text
session/resume -> AdapterError:
  session "...ac18..." is already owned by an active write handle
session/query  -> AdapterError:
  session "...ac18..." already exists
```

The UI and SDK cannot both hold an active write handle for this Session.

### 3. UI after SDK resume

Screenshot `dsh-web-final.png` shows the same Session with:

- the original UI goal and `UI-GOAL` result;
- `ATTACH-OK` from the first SDK attach;
- `ATTACH-OK-3` from the resumed SDK attach.

### 4. UI opened while SDK holds the Session

- The UI could open the same Session and read all previous turns.
- The UI message `Reply with exactly UI-TO-SDK...` remained in the composer
  after 8s; **no assistant turn appeared**, while the SDK write handle was held.
- After the SDK released the Session, normal UI writes work again (proven by
  `ATTACH-OK-3`).

This is asymmetric but still a single-writer constraint: UI can view while SDK
owns the Session, but it does not get a normal write turn.

## Decision gate

**Concurrent two-way ownership is not supported by this runtime.** A design in
which Supervisor and the normal DSH UI both send messages to the same live
Session at the same time is unsafe/false.

Two viable product boundaries:

**A. Supervisor owns the Session.** It starts/resumes the Session and runs
checks/corrections. The DSH UI must reconnect as the visible client to that same
Session; Supervisor exposes the Session ID and panel status. This is the preferred
vertical path if DSH UI can attach to a Session already owned by an SDK runtime.

**B. DSH UI owns the Session.** Supervisor is a read-only companion: it observes
state/events, runs independent tests, and presents suggested corrections. It
does not write into the Session while the UI owns it.

Until A is proven (or B is accepted explicitly), the product must **not** claim
that Supervisor is a live companion on the same Session.

## Evidence

- `artifacts/review2/dsh-attach-probe.json`
- `artifacts/review2/dsh-attach-resume.json`
- `artifacts/review2/dsh-attach-after-ui-stop.json`
- `artifacts/review2/dsh-attach-concurrency.json`
- `artifacts/review2/dsh-attach-hold.json`
- `artifacts/review2/dsh-web-final.png`
- `artifacts/review2/dsh-web-while-sdk-send.png`
- `tools/dsh_attach_probe.py`

## Next step

Test whether `dsh web` can open an **existing** Session while an SDK runtime owns
it (option A). If it cannot, implement option B (read-only observer/suggestions)
or add a DSH-supported attach mechanism. Do not build concurrent writers.
