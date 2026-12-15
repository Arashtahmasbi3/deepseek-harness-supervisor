# Local evaluation — same-account Windows

Date: 2026-12-15
Project: local-eval (low-risk personal Python utility)
Session: session-554b2351-cb64-43bb-b469-8e8c65112bcb
Code: 084c5d3

## Actual use

- Goal sent in DSH UI: create total.py with add(a,b), README, unittest tests; run tests.
- DSH run time: 22.3 seconds.
- Session bind/observe: PASS, 2 messages.
- Independent check: PASS, 0.6 seconds; 4 unittest tests passed.
- Panel screenshot: panel-live.png (09:25:53 local).
- Panel/DSH restart: PASS; binding, state, 2 messages recovered.
- DSH off/on: observe/check PASS from persisted transcript.

## UX observations

- Workspace selection was manual in DSH UI, as documented.
- Panel showed Session, read-only observer, 2 messages, and no error state.
- Panel project phase showed `unknown` because the project had a manually authored Plan, not a registered Plan; this is an evaluation limitation, not a critical defect.
- Headless DSH UI body truncated the final test-command lines; the independent check command confirmed 4 tests passed. This is an observation about the capture, not a Supervisor failure.
- Restart recovery completed within the observed 3-second poll window; no stale or duplicate evidence was observed.

## Bugs

No critical single-user UX bug found; no production code change made.
