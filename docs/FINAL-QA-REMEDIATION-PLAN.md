# FINAL QA — Remediation Plan

**Audit date:** 2026-12-09  
**Status:** audit-only; no fixes implemented. This is a prioritized backlog.

Ordering reflects user impact and release risk, not only severity.

---

## Release gate

**Current verdict: CONDITIONAL PASS** — no S0/S1 found, but 10 S2 and 7 S3 defects are open and required cross-engine/axe/visual-baseline coverage is blocked. Do not treat this as an unconditional production release.

**Minimum conditions to move toward PASS:**

1. All P1/P2 items below fixed and re-tested.
2. Firefox and WebKit executed or explicitly accepted as unsupported.
3. axe-core/manual screen-reader checks completed.
4. Approved visual baselines established and compared.
5. Final full suite + browser E2E re-run with zero unexpected console/network errors.

---

## P1 — fix before mobile/wide release

### R-01 / QA-011 — Mobile live dashboard overflow and header collision

- **Fix:** add a narrow-screen topbar layout; remove `white-space:nowrap` or allow controlled wrapping; stack brand/controls; set min-width 0; test at 320/360/390.
- **Acceptance:** `scrollWidth <= innerWidth` at 320/360/390; title/controls bounding boxes inside viewport; no clipped controls.
- **Regression:** responsive Playwright screenshots + geometry assertions.

### R-02 / QA-012 — Activity page mobile table overflow

- **Fix:** add `<meta name="viewport" content="width=device-width, initial-scale=1">`; wrap table in horizontal scroll container; stack fields at narrow widths or hide low-priority columns.
- **Acceptance:** no page-level horizontal overflow at 320/390; all values readable; table remains accessible.
- **Regression:** activity page responsive matrix.

---

## P2 — fix before broad release

### R-03 / QA-007 — Masked initial `/api/live` failure

- Keep a persistent error/stale-data flag; do not let SSE `onopen` clear it; show banner until a successful snapshot; label “stream connected but data stale”.
- Acceptance: abort/500 at boot → visible error/banner; recovery after unroute; no false “live” claim.
- Regression: route-abort/500 Playwright tests.

### R-04 / QA-008 — SSE failure no fallback

- Add connect timeout, retry/backoff, and polling fallback after N failures; show `reconnecting/offline`.
- Acceptance: abort SSE for 5s → polling starts and data resumes; no indefinite “در حال اتصال…”.
- Regression: stream abort test with polling assertion.

### R-05 / QA-001 / QA-009 — Project selection persistence and deep link

- Parse/validate `?project=`, update URL on selection, persist to localStorage with API validation; invalid value falls back safely with a message.
- Acceptance: reload keeps selection; direct `?project=qa-beta` selects beta; invalid id shows fallback/error.
- Regression: reload/deep-link tests.

### R-06 / QA-013 — Focus visibility

- Add `:focus-visible` outline/box-shadow for all controls; remove unconditional `outline:none`.
- Acceptance: computed outline/box-shadow visible for Tab focus; screenshot evidence.
- Regression: keyboard tab traversal + style assertions.

### R-07 / QA-014 — Contrast

- Raise `--dim` text color or use it only for non-text; target ≥4.5:1 for normal text.
- Acceptance: custom contrast scan has 0 normal-text failures; manual review.
- Regression: contrast scan on live/panel.

### R-08 / QA-004 — Chart alternatives

- Add chart accessible name/role and text summary/table; keep canvas decorative where possible.
- Acceptance: each chart has accessible name and textual equivalent; screen-reader check.
- Regression: DOM accessibility assertions.

### R-09 / QA-016 — CLS

- Reserve heights for cards/feed; use skeletons/placeholders; avoid inserting above content; re-measure cold load.
- Acceptance: CLS <0.1 across 3 runs; no layout jumps >0.05.
- Regression: PerformanceObserver CLS test.

---

## P3 — polish/hardening

| ID | Fix | Acceptance | Regression |
|---|---|---|---|
| R-10 / QA-002 | derive panel address from `window.location.host` | strip shows actual port | host assertion |
| R-11 / QA-003 | 404 unknown routes | 404 page and no panel content | route test |
| R-12 / QA-010 | 404/400 invalid project | stable error schema, no 200 | API test |
| R-13 / QA-015 | 44px touch targets | coarse-pointer target assertions | touch emulation |
| R-14 / QA-005 | minimum readable font sizes | computed font-size checks | visual review |
| R-15 / QA-006 | activity empty state | guidance visible when empty | empty-log test |
| R-16 / QA-017 | local auth/token or explicit trust doc | documented boundary; optional token | unauthorized request test |

---

## Test completion backlog (blocked coverage)

1. **Firefox/WebKit** — install Playwright browsers or explicitly declare Chromium-only; rerun responsive/browser checks.
2. **axe-core** — add dependency in an isolated QA environment; run WCAG 2.2 AA rules; combine with manual screen-reader checks.
3. **Visual baselines** — capture approved baselines after fixes; store under a deliberate baseline policy; compare future runs; never auto-approve.
4. **Video** — install ffmpeg for Playwright video; record primary journeys.
5. **Lighthouse** — run against isolated server; record LCP/CLS/INP and route rankings.
6. **Real device testing** — at least one physical mobile device with touch.

---

## Re-test exit criteria

- Unit/integration: 183/183 + new regression tests pass.
- Browser E2E: all critical journeys pass; 0 unexpected console/page/network errors.
- MBT: all valid transitions + invalid/failure transitions pass; transition-pair coverage measured.
- Responsive: 320/360/390/430/768/1280/1440/1920 no unintended overflow.
- Accessibility: 0 automated normal-text contrast failures; focus visible; chart alternatives; no critical axe findings.
- Performance: CLS <0.1; no long tasks >200ms on cold load; API timings captured.
- Visual: approved baselines compared; intentional diffs human-approved.
- No open S0/S1; all P1/P2 closed or explicitly accepted by release owner.
