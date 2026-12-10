# FINAL QA — Coverage and Models

**Audit date:** 2026-12-09  
**Scope:** local Supervisor dashboard and its HTTP API; CLI unit/integration suite executed separately.

---

## 1. Coverage summary

| Area | Scope exercised | Result |
|---|---|---|
| Unit/integration tests | 183 unittest tests | 183 passed, 0 failed, 0 skipped (runner output) |
| Health E2E | DSH → check → Ollama → panel | 9/9 checks OK |
| Routes | 13 route/API cases | 11 × 200, 1 × 404, 1 invalid 200 |
| Browser E2E | 1 Chromium suite (Edge) + Chrome cross-check | Executed; 0 normal console/page errors |
| MBT states | 10 modeled states | 9 observed |
| MBT valid transitions | 8 modeled | 7 exercised |
| MBT invalid/failure transitions | 4 | exercised |
| Transition-pair coverage | — | NOT MEASURED |
| Responsive | 8 mandated live viewports + 3 activity viewports | 7 layout pass, 4 layout fail |
| Cross-browser | Edge + Chrome (both Chromium) | 2 executed; Firefox/WebKit BLOCKED |
| Accessibility automated | axe-core | BLOCKED |
| Accessibility custom | DOM/roles/focus/contrast/touch | 6 pass, 4 fail; screen reader BLOCKED |
| Visual regression | 26 screenshots | no approved baseline; regression NOT RUN |
| Performance | custom PerformanceObserver + navigation/resource timing | executed; CLS fail |
| Negative/recovery | 8 scenarios | 4 fail, 3 pass, 1 N/A |

---

## 2. MBT model — dashboard state machine

```mermaid
stateDiagram-v2
    [*] --> Loading
    Loading --> ProjectAlpha: auto-select first project
    Loading --> ProjectBeta: auto-select busy/session (none in fixture)
    ProjectAlpha --> ProjectBeta: change select
    ProjectBeta --> NoProject: select empty
    NoProject --> ProjectAlpha: select alpha
    ProjectAlpha --> Paused: click pause
    Paused --> ProjectAlpha: click resume
    ProjectAlpha --> Range300: change range
    ProjectBeta --> Reloaded: browser reload
    Reloaded --> ProjectAlpha: reset to first project (defect QA-001)
    ProjectAlpha --> ApiFailure: initial /api/live abort/500
    ApiFailure --> ProjectAlpha: SSE masks failure (defect QA-007)
    ProjectAlpha --> StreamFailure: abort /api/live/stream
    StreamFailure --> Connecting: no polling fallback (defect QA-008)
    ProjectAlpha --> UnknownRoute: navigate unknown path
    UnknownRoute --> PanelFallback: HTTP 200 (defect QA-003)
```

### Guard/precondition model

- `ProjectSelected` guard: `select.value` exists in `/api/projects`.
- `Paused` guard: `S.paused === false`; pause toggles to true.
- `Range` guard: value in `{60,300,900,3600,21600,86400}`.
- No backend mutations are exposed by UI: selecting/pausing/range/export only change local state and issue GETs.
- Terminal: `ProjectAlpha` done, `ProjectBeta` blocked (terminal for UI; no recovery action available).
- Invalid transitions: unknown route and invalid project query are not rejected by server (200), so UI’s nominal state model does not protect them.

---

## 3. Transition execution evidence

| Transition | How | Result |
|---|---|---|
| Loading → Alpha | cold load auto-selection | PASS (`qa-alpha`) |
| Alpha → Beta | selectOption | PASS |
| Beta → None | selectOption `""` | PASS |
| None → Alpha | selectOption | PASS |
| Alpha → Paused | click pause | PASS; `متوقف` |
| Paused → Alpha | click resume | PASS; `زنده · SSE` |
| Alpha → Range300 | select range | PASS; request `seconds=300` observed |
| Beta → Reloaded | page.reload | FAIL: resets to Alpha |
| Alpha → ApiFailure | route abort/500 | FAIL: masked by SSE |
| Alpha → StreamFailure | route abort SSE | FAIL: stuck connecting |
| Unknown route | page.goto | FAIL: 200 fallback |
| Invalid project API | GET | FAIL: 200 + null |

Transition-pair coverage (e.g. Alpha→Beta→None) was not exhaustively generated; only representative pairs above were executed. No claim of exhaustive coverage.

---

## 4. E2E interaction evidence

- 3 navigation journeys: panel→live, Back, Forward — all pass.
- 3 project states: alpha (done), beta (blocked), no project — all render; no session values are fabricated.
- Pause/resume, range change, JSON/CSV downloads — all executed; downloads 7,628/1,030 bytes.
- Reload selection — fail (QA-001).
- Deep link — fail (QA-009).
- Two tabs with different projects — backend state unchanged; selections independent — pass.
- Backend/UI consistency: `/api/projects` state tokens unchanged before/after; UI alpha 77.1K and beta 10.6K match API fixture.

---

## 5. Visual coverage

| Page/state | Desktop 1440 | Mobile 390 | Small 320 | Other |
|---|---|---|---|---|
| `/` empty state | ✅ | — | — | activity event desktop/mobile/320 |
| `/live` initial | ✅ | ✅ | ✅ | 360/430/768/1280/1920 |
| `qa-alpha` | ✅ | — | — | — |
| `qa-beta` | ✅ | — | — | — |
| no project | ✅ | — | — | — |
| paused | ✅ | — | — | — |
| unknown route | ✅ | — | — | — |
| recovery scenarios | ✅ 7 screenshots | — | — | — |
| Chrome cross-check | ✅ | — | — | — |

All screenshots are candidate baselines; none approved.

---

## 6. Accessibility coverage

- Automated axe-core: **not executed** (not installed) — no claim of automated WCAG compliance.
- Manual/custom DOM checks: `lang`, `dir`, headings, labels, duplicate IDs, accessible names, canvas roles, focus outlines, target sizes, color contrast.
- Screen reader: not available — **BLOCKED**.
- Keyboard-only: Tab + Enter executed; function works, visible focus does not.
- WCAG 2.2 AA: cannot certify; 17 contrast failures and missing chart alternatives are known non-conformances.

---

## 7. Performance coverage

- Local isolated server only; no production/network latency tests, no load tests (no destructive load run).
- Measured LCP 148ms, DOMContentLoaded 104ms, load 134.5ms, API `/api/live` 9.7ms, 6 resources/77KB, CLS 0.2186.
- Lighthouse unavailable; no field data/RUM.
- CLS source: one large layout shift at ~233ms, MAIN/cards resize after data load.

---

## 8. Environment/coverage gaps

| Gap | Status | Impact |
|---|---|---|
| Firefox | BLOCKED | No Gecko compatibility claim |
| WebKit/Safari | BLOCKED | No WebKit compatibility claim |
| axe-core | BLOCKED | No automated WCAG pass claim |
| Lighthouse | BLOCKED | No standardized performance score |
| Approved visual baselines | ABSENT | No true visual regression verdict |
| Screen reader | BLOCKED | No assistive-tech verification |
| Video recording | BLOCKED | No recordings; screenshots/trace only |
| Production traffic/load | NOT RUN | Capacity/performance under load unknown |
| Mobile device hardware | NOT RUN | Responsive emulation only, not real touch hardware |

---

## 9. Unit/integration suite composition

The 183 tests include Phase 1–9 suites:
- locks/process ownership/boot/state/session recovery/watch/plan
- usage/DSH session aggregation, rebuild/migration
- projects API/dashboard binding
- scheduler queue/priority/dependency/restart
- intake/goal approval/plan quality gate
- agent protocol/queue/session/DSH adapter (with mocked transport)
- correction loop/issue/revision/review (real failing unittest fixture)
- test orchestrator/profiles/browser baseline (Playwright optional)
- security allowlist/sandbox/release
- multi-agent reviewers/budget/performance/prompts

Browser E2E is separate from unittest; passing unit tests is not treated as E2E evidence.
