# FINAL QA — Defect Register

**Audit date:** 2026-12-09  
**Application:** Supervisor local dashboard (`/`, `/live`, `/api/*`)  
**Environment:** isolated `http://127.0.0.1:8773`; Edge 158/Chrome 158.  
**Status:** all defects **open**; this is an audit, no fixes were implemented.

Severity: S0 critical, S1 high, S2 medium, S3 low. Priority is separate from severity.

| Total | S0 | S1 | S2 | S3 |
|---:|---:|---:|---:|---:|
| 17 | 0 | 0 | 10 | 7 |

---

## QA-001 — Selected project is lost on reload

- **Severity/Priority:** S2 / P2
- **Route:** `/live`
- **Browser/viewport:** Edge 158, 1440×900
- **Reproduction:**
  1. Open `/live`.
  2. Select `qa-beta`.
  3. Reload (`F5`).
  4. Observe project selector.
- **Expected:** selected project remains selected (localStorage/URL), or the URL clearly represents the selection.
- **Actual:** after reload the selector returns to `qa-alpha` (first project auto-selected).
- **Evidence:** `artifacts/final-qa/audit-results.json` (`ui.reload_selection`); `screenshots/live-1440x900-beta.png`.
- **Root cause:** selection exists only in in-memory `S.project`; `loadProjects()` re-runs the “first project” fallback and nothing persists the choice.
- **Recommended correction:** store project id in URL (`?project=`) and/or `localStorage`; parse it on boot and validate against `/api/projects` before selecting.
- **Regression test:** select Beta, reload, assert Beta selected and `qa-beta` data rendered.

---

## QA-002 — Panel address is hard-coded to 127.0.0.1:8771

- **Severity/Priority:** S3 / P2
- **Route:** `/live`
- **Reproduction:** serve panel on a non-default port (isolated audit uses 8773); inspect the strip.
- **Expected:** displayed address matches actual origin/port.
- **Actual:** displays `پنل: 127.0.0.1:8771` while the page is served from 8773.
- **Evidence:** `screenshots/live-1440x900-initial.png`; `audit-results.json` UI text.
- **Root cause:** static text in `live.html` strip.
- **Recommended correction:** render from `window.location.host` or server-injected value.
- **Regression test:** serve on 8773, assert the strip contains 8773 and not 8771.

---

## QA-003 — Unknown route returns 200 activity page

- **Severity/Priority:** S3 / P2
- **Route:** `/this-route-does-not-exist`
- **Expected:** clear 404 page or redirect to a known route.
- **Actual:** HTTP 200 and the activity panel is rendered.
- **Evidence:** `screenshots/unknown-route.png`; route table `audit-results.json`.
- **Root cause:** `ollama_panel.Handler.do_GET` falls through to `_page()` for every unmatched path.
- **Recommended correction:** explicit 404 response for unknown paths; optionally redirect `/`-like aliases.
- **Regression test:** request random path, assert 404 and no activity content.

---

## QA-004 — Canvas charts have no accessible text alternative

- **Severity/Priority:** S2 / P2
- **Route:** `/live`
- **Expected:** charts expose accessible names/roles or a text summary/table.
- **Actual:** all four canvases (`eeg-ds`, `eeg-ol`, `ecg`, `task`) have `aria=null` and `role=null`; screen readers cannot access chart values.
- **Evidence:** `audit-results.json` accessibility.dom.canvases; `screenshots/live-1440x900-initial.png`.
- **Root cause:** canvas elements are visual-only; KPI numbers provide partial data but not chart semantics.
- **Recommended correction:** add `role="img"` + `aria-label` with current summary, and a visually available data table/text summary for each chart.
- **Regression test:** assert each chart has accessible name and a textual equivalent; manual screen-reader check.

---

## QA-005 — Very small text in primary UI

- **Severity/Priority:** S3 / P2
- **Route:** `/live`
- **Expected:** critical labels readable at 100% zoom.
- **Actual:** many labels use 9.5–11 px (footer 9.5, legends 10–10.5, chips 9–10, controls 11), reducing readability, especially Persian text.
- **Evidence:** `screenshots/live-1440x900-initial.png`, `responsive-mobile-360x800.png`; CSS `.ctl`, `.legend`, `.ev`, `footer`.
- **Root cause:** dense dashboard styling with fixed tiny font sizes.
- **Recommended correction:** raise minimum body/label size (12–13px) and reduce content density where needed; verify at mobile/desktop.
- **Regression test:** computed font-size assertions and visual review.

---

## QA-006 — Empty activity table has no empty-state guidance

- **Severity/Priority:** S3 / P3
- **Route:** `/`
- **Expected:** explain what the table shows and how to generate activity.
- **Actual:** empty `<tbody>` with only footer “هر ۲ ثانیه…”, no empty message/action.
- **Evidence:** `screenshots/panel-1440x900.png` (captured before synthetic event seeding).
- **Root cause:** no empty-state branch in `refresh()`.
- **Recommended correction:** render a helpful empty row with `watch`/`loop` guidance.
- **Regression test:** activity log empty → empty-state element visible.

---

## QA-007 — Initial `/api/live` failure is masked by the SSE connection

- **Severity/Priority:** S2 / P2
- **Route:** `/live`, initial load
- **Reproduction:** route-abort `/api/live?**` or fulfill HTTP 500, load `/live`.
- **Expected:** visible error state; user knows data may be stale/unavailable.
- **Actual:** console logs `ERR_FAILED`/500, but the UI still says `زنده · SSE`; footer remains “last updated” with no error. Test observed `live=زنده · SSE`, `kpi=—`.
- **Evidence:** `recovery-results.json` scenarios `api-live-aborted`, `api-live-500`; screenshots `recovery-api-live-aborted.png`, `recovery-api-live-500.png`.
- **Root cause:** `seed()` failure sets `setLive('off')`, but the boot chain continues to `connectSSE()` and the SSE success overwrites the error state; no persistent error flag is rendered.
- **Recommended correction:** keep a distinct `data_error` flag; do not clear it on SSE open; show a visible banner/toast until a successful snapshot arrives; distinguish “stream connected” from “data current”.
- **Regression test:** inject 500/abort, assert visible error banner and stale-data label; recover after unroute.

---

## QA-008 — SSE failure stays stuck at “connecting” with no polling fallback

- **Severity/Priority:** S2 / P2
- **Route:** `/live`
- **Reproduction:** abort `/api/live/stream*`, load `/live`, wait >3s.
- **Expected:** reconnect or fall back to polling; visible offline state.
- **Actual:** `live-text` remains `در حال اتصال…`; console shows two `ERR_FAILED`; no recovery/polling.
- **Evidence:** `recovery-results.json` `stream-aborted`; `screenshots/recovery-stream-aborted.png`.
- **Root cause:** `es.onerror` only falls back when `readyState === CLOSED`; an aborted/reconnecting EventSource can remain in a non-CLOSED state. No connect timeout.
- **Recommended correction:** add a connection timeout and fallback to polling after N failed attempts; expose offline/reconnecting state.
- **Regression test:** abort SSE for 5s, assert polling starts (`live · polling`) and data updates resume.

---

## QA-009 — Direct project URL is ignored

- **Severity/Priority:** S2 / P2
- **Route:** `/live?project=qa-beta`
- **Expected:** Beta selected, matching deep link.
- **Actual:** `qa-alpha` selected; query is not parsed.
- **Evidence:** `recovery-results.json` `direct-project-url`; `screenshots/recovery-direct-project-url.png`.
- **Root cause:** `loadProjects()` ignores `location.search`.
- **Recommended correction:** parse and validate `?project=`, fall back safely; update URL on selection.
- **Regression test:** direct URL selects requested project and invalid value falls back to no-project/first with a message.

---

## QA-010 — Invalid project returns 200 with null project

- **Severity/Priority:** S3 / P3
- **Route:** `/api/live?project=does-not-exist`
- **Expected:** 404/400 with a clear error code.
- **Actual:** HTTP 200, `project:null`, `deepseek.available:false`, reason “no linked DSH session selected”.
- **Evidence:** `recovery-results.json` `invalid-project`; `screenshots/recovery-invalid-project.png`.
- **Root cause:** missing project is treated like “no project” rather than an invalid request.
- **Recommended correction:** return 404 with `error: project_not_found`; UI shows an actionable message.
- **Regression test:** assert 404 and stable error schema.

---

## QA-011 — Live dashboard overflows/clips at 320/360px

- **Severity/Priority:** S2 / P1 (mobile UX)
- **Route:** `/live`
- **Viewports:** 320×700, 360×800
- **Expected:** no horizontal scrolling; header and controls readable without overlap.
- **Actual:** `scrollWidth=375` at 320/360; H1/sub/brand extend beyond viewport (`left=-55`, `-15`); topbar controls overlap title area; charts/labels cramped.
- **Evidence:** `responsive-small-mobile-320x700.png`, `responsive-mobile-360x800.png`; `audit-results.json responsive`.
- **Root cause:** no mobile breakpoint for `.topbar/.brand`; H1/sub use `white-space:nowrap`; fixed dashboard grid.
- **Recommended correction:** stack topbar at narrow widths, wrap/truncate title, allow controls to wrap, adjust chart/card min widths, add explicit breakpoints.
- **Regression test:** 320/360 no horizontal overflow; title/controls bounding boxes inside viewport.

---

## QA-012 — Activity page mobile table overflows; missing viewport meta

- **Severity/Priority:** S2 / P1 (mobile UX)
- **Route:** `/`
- **Viewports:** 390×844, 320×700
- **Expected:** no horizontal page scroll; table adapted/scrollable inside container.
- **Actual:** `scrollWidth=512` at 390/320; table width 488; timestamp/detail columns wrap into unreadable fragments; panel page has no `<meta name="viewport">`.
- **Evidence:** `panel-activity-mobile-390x844.png`, `panel-activity-small-mobile-320x700.png`; `activity-results.json`.
- **Root cause:** no viewport meta in `PAGE`; table fixed/min-width and no mobile stacking/scroll wrapper.
- **Recommended correction:** add viewport meta; wrap table in a horizontally scrollable region; on narrow screens stack row fields (time/type/model/verdict/detail) or hide low-priority columns.
- **Regression test:** 320/390 no page-level horizontal overflow; table content readable.

---

## QA-013 — Keyboard focus has no visible indicator

- **Severity/Priority:** S2 / P2
- **Route:** `/live`
- **Expected:** visible focus ring on selects/buttons/links.
- **Actual:** all focused controls report `outlineStyle=none`; `.ctl { outline:none }` with no `:focus-visible` replacement. Keyboard Enter works, but users cannot see focus.
- **Evidence:** `audit-results.json accessibility.tab_order`; `keyboard-results.json`.
- **Root cause:** global `outline:none` on `.ctl`; no focus-visible style.
- **Recommended correction:** add high-contrast `:focus-visible` outline/box-shadow on all interactive elements.
- **Regression test:** Tab through controls, assert computed outline/box-shadow and screenshot.

---

## QA-014 — Low contrast for secondary text (3.85:1)

- **Severity/Priority:** S2 / P2
- **Route:** `/live`
- **Expected:** WCAG 2.2 AA 4.5:1 for normal text.
- **Actual:** 17 text elements use `rgb(95,112,136)` on dark background at **3.85:1** (tags, legends, timestamps, model sizes, footer).
- **Evidence:** `audit-results.json accessibility.dom.low_contrast`.
- **Root cause:** `--dim: #5f7088` used as text color on `#0e1420`-ish backgrounds.
- **Recommended correction:** raise dim text to ≥4.5:1 or reserve dim color for non-text/decorative elements.
- **Regression test:** contrast calculation for text nodes; manual visual check.

---

## QA-015 — Touch targets below 44×44 px

- **Severity/Priority:** S3 / P2
- **Route:** `/live`
- **Viewports:** all tested widths
- **Expected:** touch targets ≥44×44 CSS px (WCAG 2.5.8 target size minimum).
- **Actual:** project select 125×33, range select 83×33, pause 44×31, JSON 46×32, CSV 40×32.
- **Evidence:** `audit-results.json responsive[*].touch_targets`.
- **Root cause:** `.ctl` compact padding/line-height.
- **Recommended correction:** increase vertical padding/min-height 44px on touch/coarse pointers; maintain compact desktop variant only where appropriate.
- **Regression test:** coarse-pointer emulation; target size assertions.

---

## QA-016 — Cumulative Layout Shift 0.2186 (poor)

- **Severity/Priority:** S2 / P2
- **Route:** `/live`
- **Expected:** CLS <0.1 (good).
- **Actual:** measured CLS **0.2186** (another run 0.1987); one large shift at ~233ms; MAIN/cards move vertically after data load, card heights/feed reposition.
- **Evidence:** `performance-detail.json`; `audit-results.json performance.live`.
- **Root cause:** dashboard cards/feed render with placeholder/zero content then resize when live data arrives; no reserved heights/skeleton layout.
- **Recommended correction:** reserve card/feed heights (min-height/aspect-ratio), avoid dynamic insertion above content, use skeletons; re-measure.
- **Regression test:** PerformanceObserver CLS on cold load, assert <0.1 across runs.

---

## QA-017 — No authentication/authorization on panel/API

- **Severity/Priority:** S3 / P3 (local-only tool)
- **Route:** `/api/projects`, `/api/live`, `/api/live/stream`, `/`
- **Expected:** document/limit access or require an auth token; at minimum explicit local-only trust boundary.
- **Actual:** all endpoints are unauthenticated and serve project names, token usage, costs, session IDs, and process metrics to any local process that can reach the loopback port. Server binds `127.0.0.1`, so remote exposure is limited, but local malware/user processes can read it.
- **Evidence:** route table (all 200 without credentials); server bind in `ollama_panel.serve`.
- **Root cause:** design assumes a trusted single-user desktop; no auth layer.
- **Recommended correction:** if multi-user/remote use is intended, add a local token/allowlist; otherwise document loopback-only trust and keep binding restricted.
- **Regression test:** request without token when auth enabled; remote-interface bind test.

---

## Defect summary by priority

| Priority | Defects | Release effect |
|---|---|---|
| P1 | QA-011, QA-012 | Mobile usability is materially degraded; should fix before mobile release. |
| P2 | QA-001, QA-004, QA-007, QA-008, QA-009, QA-013, QA-014, QA-016 | Significant error-recovery/accessibility/selection issues; fix before wide release. |
| P3 | QA-002, QA-003, QA-005, QA-006, QA-010, QA-015, QA-017 | Low/medium polish and hardening. |

No S0/S1 defects were found in the tested Chromium environment. This register is not a fix log; all items remain open.
