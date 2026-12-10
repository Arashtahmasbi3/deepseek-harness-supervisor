# FINAL QA — Test Matrix

**Audit date:** 2026-12-09  
**Application under test:** Supervisor local web dashboard (`/`, `/live`) + API  
**Isolated URL:** `http://127.0.0.1:8773`  
**Production panel `8771` was not used or modified.**

Status legend: **PASS** executed and observed; **FAIL** executed and observed defect; **BLOCKED** dependency unavailable; **NOT RUN** not executed; **N/A** not applicable to this application.

---

## 1. Environment and preflight

| ID | Check | Result | Evidence |
|---|---|---|---|
| ENV-01 | Isolated server starts, bind loopback only | PASS | `artifacts/final-qa/qa_server.py`; API responses |
| ENV-02 | Synthetic projects (`qa-alpha`, `qa-beta`) served | PASS | `/api/projects`; `audit-results.json` |
| ENV-03 | No production project state read/write | PASS | isolated root `artifacts/final-qa/isolated-root`; telemetry `persist=False`; synthetic server.log |
| ENV-04 | Synthetic activity event | PASS | `activity-results.json`; `panel-activity-*.png` |
| ENV-05 | Browser automation available | PASS | Edge 158.0.4370.61, Chrome 158.0.8127.109 |
| ENV-06 | Firefox/WebKit browser automation | BLOCKED | Playwright-compatible executables not installed |
| ENV-07 | axe-core automated accessibility | BLOCKED | package not installed |
| ENV-08 | Lighthouse | BLOCKED | not installed |
| ENV-09 | Video recording | BLOCKED | Playwright ffmpeg binary missing |
| ENV-10 | Screenshot capture | PASS | 26 screenshots in `screenshots/` |
| ENV-11 | Playwright trace | PASS | `traces/main-journey.zip` (8.4 MB) |
| ENV-12 | Synthetic data only; no real accounts/orders/payments | PASS | no such features exist in this app |

---

## 2. Route/API inventory

| ID | Route | Method | Expected | Actual | Status |
|---|---|---|---|---|---|
| R-01 | `/` | GET | 200 activity page | 200, Persian RTL | PASS |
| R-02 | `/live` | GET | 200 live dashboard | 200 | PASS |
| R-03 | `/live/` | GET | 200 live dashboard | 200 | PASS |
| R-04 | `/api/projects` | GET | JSON projects | 200, 2 synthetic projects | PASS |
| R-05 | `/api/live` | GET | JSON snapshot | 200 | PASS |
| R-06 | `/api/live?project=qa-alpha` | GET | project-linked snapshot | 200, state tokens 77,126 | PASS |
| R-07 | `/api/live?project=does-not-exist` | GET | project not found/404 | 200 with `project:null`, no error | FAIL (QA-010) |
| R-08 | `/api/live/stream` | GET | SSE | 200 stream; UI `زنده · SSE` | PASS |
| R-09 | `/activity` | GET | JSON activity | 200; synthetic row | PASS |
| R-10 | `/status` | GET | JSON status | 200 | PASS |
| R-11 | `/fonts/Vazirmatn-400.woff2` | GET | 200 font | 200 | PASS |
| R-12 | `/fonts/not-a-font.woff2` | GET | 404 | 404 | PASS |
| R-13 | `/this-route-does-not-exist` | GET | 404 or redirect | 200 activity page | FAIL (QA-003) |

---

## 3. Navigation / E2E

| ID | Journey | Viewport | Browser | Result | Evidence |
|---|---|---|---|---|---|
| E2E-01 | Fresh load `/` | 1440×900 | Edge | PASS; no console/page errors | `panel-1440x900.png` |
| E2E-02 | Header link `/` → `/live` | 1440×900 | Edge | PASS | `journeys` in audit-results |
| E2E-03 | Browser Back `/live` → `/` | 1440×900 | Edge | PASS | audit-results |
| E2E-04 | Browser Forward `/` → `/live` | 1440×900 | Edge | PASS | audit-results |
| E2E-05 | Auto-selection of project | 1440×900 | Edge | PASS: `qa-alpha` | audit-results |
| E2E-06 | Select done project `qa-alpha` | 1440×900 | Edge | PASS: 2/2, State 77.1K, Session unknown | `live-1440x900-alpha.png` |
| E2E-07 | Select blocked project `qa-beta` | 1440×900 | Edge | PASS: 1/2, blocked, error surfaced | `live-1440x900-beta.png` |
| E2E-08 | Select no-project state | 1440×900 | Edge | PASS: no Session/consumption shown | `live-1440x900-no-project.png` |
| E2E-09 | Pause live updates | 1440×900 | Edge | PASS: label `ادامه`, live `متوقف` | `live-1440x900-paused.png` |
| E2E-10 | Resume updates | 1440×900 | Edge | PASS: live `زنده · SSE` | audit-results |
| E2E-11 | Change range 60→300 | 1440×900 | Edge | PASS; request `seconds=300` observed | audit-results |
| E2E-12 | Export JSON | 1440×900 | Edge | PASS; 7.6 KB file | `downloads/json-*.json` |
| E2E-13 | Export CSV | 1440×900 | Edge | PASS; 1.0 KB file | `downloads/csv-*.csv` |
| E2E-14 | Refresh selection persistence | 1440×900 | Edge | FAIL: `qa-beta` → `qa-alpha` | audit-results; QA-001 |
| E2E-15 | Unknown route | 1440×900 | Edge | FAIL: 200 fallback page | `unknown-route.png`; QA-003 |
| E2E-16 | Keyboard Enter on pause/export | 1440×900 | Edge | PASS functionally; focus ring absent | `keyboard-results.json`; QA-013 |
| E2E-17 | Two tabs select different projects | 1200×800 | Edge | PASS; backend state unchanged; tabs independent | recovery-results `two-tabs-independent` |
| E2E-18 | Direct `/live?project=qa-beta` | 1440×900 | Edge | FAIL: selects `qa-alpha` | `recovery-direct-project-url.png`; QA-009 |

---

## 4. Negative/recovery

| ID | Scenario | Result | Observed | Status |
|---|---|---|---|---|
| REC-01 | `/api/live` abort at initial load | User sees normal SSE state; failure hidden | console ERR_FAILED; footer/live normal | FAIL QA-007 |
| REC-02 | `/api/live` HTTP 500 at initial load | Same masking; no visible error | console 500; live SSE | FAIL QA-007 |
| REC-03 | SSE stream abort | Stuck `در حال اتصال…`; no polling fallback | 2 console errors; no recovery | FAIL QA-008 |
| REC-04 | Invalid project API | 200 + `project:null` | no 4xx | FAIL QA-010 |
| REC-05 | Two-tab state consistency | Backend unchanged; independent selection | both tabs selected different projects | PASS |
| REC-06 | Repeated pause toggle | 3 transitions stable | stopped/live/stopped | PASS |
| REC-07 | Backend data integrity | `/api/projects` hash unchanged after interactions | before == after | PASS |
| REC-08 | Session expiry / login recovery | No authentication/session feature | N/A | N/A |

---

## 5. Model-Based Testing

| ID | State/transition | Executed | Result |
|---|---|---|---|
| MBT-01 | `LOADING → PROJECT_ALPHA` auto-select | Yes | PASS |
| MBT-02 | `PROJECT_ALPHA → PROJECT_BETA` | Yes | PASS |
| MBT-03 | `PROJECT_BETA → NO_PROJECT` | Yes | PASS |
| MBT-04 | `NO_PROJECT → PROJECT_ALPHA` | Yes | PASS |
| MBT-05 | `PROJECT_ALPHA → PAUSED` | Yes | PASS |
| MBT-06 | `PAUSED → PROJECT_ALPHA` | Yes | PASS |
| MBT-07 | `PROJECT_ALPHA → RANGE_300` | Yes | PASS |
| MBT-08 | `PROJECT_BETA → RELOADED` | Yes | FAIL: reset to alpha |
| MBT-09 | `PROJECT_ALPHA → API_FAILURE` | Yes | FAIL: masked by SSE |
| MBT-10 | `PROJECT_ALPHA → STREAM_FAILURE` | Yes | FAIL: stuck connecting |
| MBT-11 | `UNKNOWN_ROUTE` invalid transition | Yes | FAIL: 200 fallback |
| MBT-12 | invalid project API | Yes | FAIL: 200 null project |
| MBT-13 | transition-pair coverage | NOT RUN | not measured |

**State coverage observed:** 9 of 10 modeled states; **valid transition coverage:** 7 of 8 modeled valid transitions (reload is the failing transition); **invalid/failure transitions:** 4 tested; **transition pairs:** NOT MEASURED.

---

## 6. Responsive

| ID | Page | Viewport | Horizontal overflow | Touch targets <44px | Console/network | Status |
|---|---|---|---|---|---|---|
| RESP-01 | `/live` | 320×700 | Yes (scrollWidth 375) | 5 | 0/0 | FAIL QA-011 |
| RESP-02 | `/live` | 360×800 | Yes (scrollWidth 375) | 5 | 0/0 | FAIL QA-011 |
| RESP-03 | `/live` | 390×844 | No | 5 | 0/0 | PASS layout; targets FAIL QA-015 |
| RESP-04 | `/live` | 430×932 | No | 5 | 0/0 | PASS layout; targets FAIL |
| RESP-05 | `/live` | 768×1024 | No | 5 | 0/0 | PASS layout; targets FAIL |
| RESP-06 | `/live` | 1280×800 | No | 5 | 0/0 | PASS layout; targets FAIL |
| RESP-07 | `/live` | 1440×900 | No | 5 | 0/0 | PASS layout; targets FAIL |
| RESP-08 | `/live` | 1920×1080 | No | 5 | 0/0 | PASS layout; targets FAIL |
| RESP-09 | `/` | 1440×900 | No | 0 | 0/0 | PASS |
| RESP-10 | `/` | 390×844 | Yes (scrollWidth 512; table 488) | 0 | 0/0 | FAIL QA-012 |
| RESP-11 | `/` | 320×700 | Yes (scrollWidth 512; table 488) | 0 | 0/0 | FAIL QA-012 |

---

## 7. Cross-browser

| ID | Browser | Engine | Version | Executed | Result |
|---|---|---|---|---|---|
| BR-01 | Microsoft Edge | Chromium | 158.0.4370.61 | Yes | PASS; no console/network errors |
| BR-02 | Google Chrome | Chromium | 158.0.8127.109 | Yes | PASS; no console/network errors |
| BR-03 | Firefox | Gecko | — | No | BLOCKED: executable not installed |
| BR-04 | WebKit/Safari | WebKit | — | No | BLOCKED: executable not installed |

No compatibility claim is made for Firefox or WebKit.

---

## 8. Accessibility

| ID | Check | Result | Evidence |
|---|---|---|---|
| A11Y-01 | `lang=fa`, `dir=rtl` | PASS | audit-results `.dom` |
| A11Y-02 | Single meaningful `h1` | PASS | audit-results |
| A11Y-03 | Selects have accessible names | PASS (`aria-label` پروژه/بازه) | audit-results |
| A11Y-04 | Buttons have text names | PASS | audit-results |
| A11Y-05 | Duplicate IDs | PASS: none | audit-results |
| A11Y-06 | Canvas text alternatives | FAIL: 4 canvases no aria/role | QA-004 |
| A11Y-07 | Visible focus indicator | FAIL: `outline:none`; focus outline `none` | QA-013 |
| A11Y-08 | Color contrast (custom) | FAIL: 17 text elements at 3.85:1 | QA-014 |
| A11Y-09 | Touch target size | FAIL: 5 controls 31–33px high | QA-015 |
| A11Y-10 | axe-core automated scan | BLOCKED | not installed |
| A11Y-11 | Screen-reader manual verification | BLOCKED | no screen reader/assistive tech available |
| A11Y-12 | Keyboard operation | PASS functionally (Enter toggles pause, exports) | keyboard-results |

---

## 9. Performance

| Metric | Value | Notes |
|---|---|---|
| DOMContentLoaded | 104.2 ms | local isolated server |
| Load | 134.5 ms | local isolated server |
| LCP | 148 ms | local isolated server |
| CLS | **0.2186** | measured; >0.1; layout shift from MAIN/cards after data load |
| Long tasks | none | observer |
| Resources | 6 | |
| Transfer | 77,085 bytes | |
| JS heap | 1 MB | |
| `/api/live` response | 9.7 ms | local |
| Lighthouse | BLOCKED | not installed |

Performance is local-only; network/production latency was not measured.

---

## 10. Unit/integration and health

| ID | Check | Result | Evidence |
|---|---|---|---|
| TEST-01 | `python -m unittest discover -s tests` | **183 passed** | `unit-tests.txt`; `Ran 183 tests in 35.353s; OK` |
| TEST-02 | `python -m supervisor health --model qwen3:4b` | **9/9 OK** | `health.txt` |
| TEST-03 | DSH SDK real dispatch (Phase 5 evidence) | PASS previously; not re-run in this audit | docs/PHASE5 |
| TEST-04 | Browser E2E | executed; see matrix | audit-results |
| TEST-05 | Visual regression against approved baseline | NOT RUN | no approved baselines existed |
| TEST-06 | Firefox/WebKit | BLOCKED | no executables |
| TEST-07 | axe/Lighthouse | BLOCKED | not installed |

---

## 11. Visual regression

| ID | Page/state | Baselines | Result |
|---|---|---|---|
| VIS-01 | `/` desktop | none approved | baseline captured; **no regression verdict** |
| VIS-02 | `/live` initial/alpha/beta/paused/no-project | none approved | baseline captured; **no regression verdict** |
| VIS-03 | `/live` 8 viewports | none approved | baseline captured; **no regression verdict** |
| VIS-04 | `/` mobile 320/390 | none approved | baseline captured; **no regression verdict** |
| VIS-05 | Cross-run pixel comparison | no stable baseline (dynamic clock/charts) | NOT RUN |

New screenshots are **unapproved candidate baselines** and must not be accepted automatically.

---

## 12. Summary counts

- Routes checked: 13 (200: 11, 404: 1, invalid 200: 1).
- E2E journeys: 18 matrix entries; 15 PASS, 3 FAIL.
- Negative/recovery: 8 executed, 5 FAIL, 3 PASS; auth/session N/A.
- MBT: 9/10 states observed; 7/8 valid transitions; 4 invalid/failure transitions; transition-pair NOT MEASURED.
- Responsive: 11 viewport checks; 7 pass layout, 4 fail (2 live, 2 panel).
- Cross-browser: 2 Chromium browsers pass; 2 engines blocked.
- Accessibility: 6 custom/manual checks PASS; 4 FAIL; 2 BLOCKED.
- Defects: 17 open; 0 S0/S1, 10 S2, 7 S3.
- Unit: 183/183 pass.
- Health: 9/9 pass.
