/* FINAL-QA browser audit for the isolated Supervisor panel.
 * Read-only except artifacts/. Never points at the production panel.
 */
const { chromium } = require('../../_e2e/pw/node_modules/playwright-core');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const BASE = process.env.QA_URL || 'http://127.0.0.1:8773';
const OUT = path.resolve(__dirname);
const SHOTS = path.join(OUT, 'screenshots');
const DOWNLOADS = path.join(OUT, 'downloads');
for (const dir of [SHOTS, DOWNLOADS, path.join(OUT, 'logs')]) fs.mkdirSync(dir, { recursive: true });

const results = {
  generated_at: new Date().toISOString(),
  base_url: BASE,
  environment: {},
  routes: [],
  journeys: [],
  mbt: { states: [], transitions: [] },
  ui: {},
  accessibility: {},
  visual: {},
  responsive: [],
  cross_browser: [],
  performance: {},
  console_errors: [],
  network_errors: [],
  downloads: [],
  screenshots: [],
  blocked: [],
  limitations: [],
  defects: [],
};

const shot = async (page, name, fullPage = true) => {
  const file = path.join(SHOTS, name + '.png');
  await page.screenshot({ path: file, fullPage });
  results.screenshots.push(path.relative(OUT, file));
  return file;
};

const attach = (page, bucket) => {
  const consoleErrors = [];
  const pageErrors = [];
  const networkErrors = [];
  page.on('console', msg => {
    if (msg.type() === 'error') consoleErrors.push({ text: msg.text(), location: msg.location() });
  });
  page.on('pageerror', err => pageErrors.push(String(err && err.stack || err)));
  page.on('requestfailed', req => networkErrors.push({
    url: req.url(), error: req.failure() ? req.failure().errorText : 'request failed',
  }));
  page.on('response', res => {
    if (res.status() >= 400) networkErrors.push({ url: res.url(), status: res.status() });
  });
  bucket.push({ consoleErrors, pageErrors, networkErrors });
  return { consoleErrors, pageErrors, networkErrors };
};

const waitUI = async (page, ms = 2200) => {
  await page.waitForTimeout(ms);
};

const api = async (page, pathname) => {
  return await page.evaluate(async (url) => {
    const started = performance.now();
    const res = await fetch(url, { cache: 'no-store' });
    const text = await res.text();
    let body = null;
    try { body = JSON.parse(text); } catch (e) {}
    return { status: res.status, duration_ms: performance.now() - started,
             content_type: res.headers.get('content-type'), text: text.slice(0, 2000), body };
  }, pathname);
};

const routeStatus = async (page, pathname) => {
  const started = Date.now();
  const res = await page.goto(BASE + pathname, { waitUntil: 'domcontentloaded', timeout: 20000 });
  await waitUI(page, 700);
  return {
    path: pathname, status: res ? res.status() : 0,
    url: page.url(), title: await page.title(), duration_ms: Date.now() - started,
  };
};

async function open(browser, viewport = { width: 1440, height: 900 }, channel = 'msedge') {
  const context = await browser.newContext({
    viewport, locale: 'fa-IR', timezoneId: 'Asia/Tehran', deviceScaleFactor: 1,
    acceptDownloads: true,
  });
  const page = await context.newPage();
  return { context, page };
}

async function main() {
  results.environment = {
    base_url: BASE,
    node: process.version,
    platform: process.platform,
    viewport_default: '1440x900',
    browser_engine: 'Chromium (Edge/Chrome channels)',
    note: 'Firefox and WebKit executables are not installed; tests for them are BLOCKED.',
  };
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  results.environment.edge_version = browser.version();
  const { context, page } = await open(browser);
  const normal = [];
  let current = attach(page, normal);

  // ---------- routes / navigation ----------
  const routes = ['/', '/live', '/live/', '/api/projects', '/activity', '/status',
                  '/fonts/Vazirmatn-400.woff2', '/fonts/not-a-font.woff2',
                  '/this-route-does-not-exist'];
  for (const route of routes) {
    if (route.startsWith('/fonts/')) {
      const res = await page.request.get(BASE + route);
      results.routes.push({ path: route, status: res.status(), url: BASE + route,
                            content_type: res.headers()['content-type'] || '', title: '' });
      continue;
    }
    const info = await routeStatus(page, route);
    if (route.startsWith('/api/') || route === '/activity' || route === '/status') {
      const data = await api(page, route);
      info.api = { status: data.status, duration_ms: data.duration_ms,
                   content_type: data.content_type, body: data.body, text: data.text };
    }
    results.routes.push(info);
  }

  // Main page + live page
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' }); await waitUI(page, 1800);
  await shot(page, 'panel-1440x900');
  results.ui.panel = await page.evaluate(() => ({
    title: document.title, lang: document.documentElement.lang,
    dir: document.documentElement.dir,
    h1: [...document.querySelectorAll('h1')].map(e => e.innerText.trim()),
    body_text: document.body.innerText.slice(0, 3000),
    links: [...document.querySelectorAll('a')].map(a => ({ text: a.innerText.trim(), href: a.getAttribute('href') })),
  }));
  const panelErrors = current.consoleErrors.length + current.pageErrors.length;

  // Navigate via visible link, back and forward.
  current = attach(page, normal);
  await page.click('a[href="/live"]');
  await waitUI(page, 2500);
  results.journeys.push({ name: 'panel-to-live', url: page.url(), ok: page.url().includes('/live'),
                          console_errors: current.consoleErrors.length,
                          page_errors: current.pageErrors.length });
  await page.goBack(); await waitUI(page, 700);
  results.journeys.push({ name: 'browser-back-to-panel', url: page.url(),
                          ok: page.url().replace(/\/$/, '') === BASE.replace(/\/$/, '') });
  await page.goForward(); await waitUI(page, 2200);
  results.journeys.push({ name: 'browser-forward-to-live', url: page.url(),
                          ok: page.url().includes('/live') });
  await shot(page, 'live-1440x900-initial');

  // Project inventory and selection
  await page.waitForFunction(() => document.querySelectorAll('#project option').length > 2, null, { timeout: 15000 });
  results.ui.project_options = await page.locator('#project option').allTextContents();
  results.ui.default_project = await page.locator('#project').inputValue();
  results.ui.live_text = await page.locator('#live-text').innerText();

  const selectProject = async (value) => {
    await page.selectOption('#project', value);
    await waitUI(page, 1800);
    return {
      value, selected: await page.locator('#project').inputValue(),
      live: await page.locator('#live-text').innerText(),
      card: await page.locator('#project-body').innerText(),
      kpi_ds: await page.locator('#kpi-ds').innerText(),
      text: (await page.locator('body').innerText()).slice(0, 2500),
    };
  };
  results.ui.project_alpha = await selectProject('qa-alpha');
  await shot(page, 'live-1440x900-alpha');
  results.ui.project_beta = await selectProject('qa-beta');
  await shot(page, 'live-1440x900-beta');
  results.ui.project_none = await selectProject('');
  await shot(page, 'live-1440x900-no-project');
  results.mbt.states = ['initial/loading', 'project_alpha', 'project_beta', 'no_project', 'paused'];
  results.mbt.transitions = [
    'LOAD -> project_alpha (auto-select first)',
    'project_alpha -> project_beta (select change)',
    'project_beta -> no_project (select empty)',
  ];

  // Pause / resume
  await selectProject('qa-alpha');
  await page.click('#pause');
  const pauseLabel = await page.locator('#pause').innerText();
  const pausedLive = await page.locator('#live-text').innerText();
  const beforePause = await page.locator('#kpi-ds').innerText();
  await page.waitForTimeout(1400);
  const afterPause = await page.locator('#kpi-ds').innerText();
  await shot(page, 'live-1440x900-paused');
  await page.click('#pause');
  await waitUI(page, 2200);
  results.ui.pause_resume = {
    pause_label: pauseLabel, paused_live: pausedLive,
    kpi_before: beforePause, kpi_after_wait: afterPause,
    resumed_label: await page.locator('#pause').innerText(),
    resumed_live: await page.locator('#live-text').innerText(),
    kpi_after_resume: await page.locator('#kpi-ds').innerText(),
  };
  results.mbt.transitions.push('project_alpha -> paused (click)');
  results.mbt.transitions.push('paused -> project_alpha (resume)');

  // Range selection and request URL.
  const rangeRequest = page.waitForRequest(req => req.url().includes('/api/live?seconds=300'),
                                            { timeout: 10000 }).catch(() => null);
  await page.selectOption('#range', '300');
  await rangeRequest;
  await waitUI(page, 1500);
  results.ui.range = { selected: await page.locator('#range').inputValue(),
                        live: await page.locator('#live-text').innerText() };
  results.mbt.transitions.push('project_alpha -> range_300 (select)');

  // Downloads (JSON/CSV) with actual files.
  for (const [button, label] of [['#export-json', 'json'], ['#export-csv', 'csv']]) {
    try {
      const [download] = await Promise.all([
        page.waitForEvent('download', { timeout: 8000 }),
        page.click(button),
      ]);
      const name = `${label}-${Date.now()}.${label}`;
      const target = path.join(DOWNLOADS, name);
      await download.saveAs(target);
      results.downloads.push({ button, suggested: download.suggestedFilename(),
                                file: path.relative(OUT, target), bytes: fs.statSync(target).size });
    } catch (err) {
      results.downloads.push({ button, error: String(err && err.message || err) });
    }
  }

  // Unknown-route direct access / fallback.
  await page.goto(BASE + '/this-route-does-not-exist', { waitUntil: 'domcontentloaded' });
  await waitUI(page, 500);
  results.ui.unknown_route = { url: page.url(), status_text: await page.title(),
                               body: (await page.locator('body').innerText()).slice(0, 500) };
  await shot(page, 'unknown-route');

  // Reload selection consistency.
  await page.goto(BASE + '/live', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => document.querySelectorAll('#project option').length > 2, null, { timeout: 15000 });
  await selectProject('qa-beta');
  await page.reload({ waitUntil: 'domcontentloaded' }); await waitUI(page, 2300);
  results.ui.reload_selection = { before: 'qa-beta', after: await page.locator('#project').inputValue() };

  // Keyboard traversal.
  await page.goto(BASE + '/live', { waitUntil: 'domcontentloaded' }); await waitUI(page, 2200);
  await page.evaluate(() => document.activeElement && document.activeElement.blur());
  const tabOrder = [];
  for (let i = 0; i < 10; i++) {
    await page.keyboard.press('Tab');
    tabOrder.push(await page.evaluate(() => {
      const el = document.activeElement;
      return { tag: el && el.tagName, id: el && el.id, text: el && (el.innerText || el.getAttribute('aria-label') || '').slice(0, 60),
               outline: el ? getComputedStyle(el).outlineStyle : '' };
    }));
  }
  results.accessibility.tab_order = tabOrder;

  // DOM accessibility snapshot + color contrast.
  results.accessibility.dom = await page.evaluate(() => {
    const ids = {};
    const duplicates = [];
    document.querySelectorAll('[id]').forEach(el => {
      ids[el.id] = (ids[el.id] || 0) + 1;
      if (ids[el.id] === 2) duplicates.push(el.id);
    });
    const parse = (value) => {
      const m = String(value).match(/rgba?\(([^)]+)\)/);
      if (!m) return null;
      const parts = m[1].split(',').map(x => parseFloat(x.trim()));
      return { r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1 };
    };
    const lum = (c) => {
      const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
      return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
    };
    const bgOf = (el) => {
      let node = el;
      while (node) {
        const c = parse(getComputedStyle(node).backgroundColor);
        if (c && c.a > 0.9) return c;
        node = node.parentElement;
      }
      return { r: 14, g: 20, b: 32, a: 1 };
    };
    const contrast = [];
    const nodes = [...document.querySelectorAll('h1,h2,h3,p,span,b,td,th,label,button,a,option')];
    for (const el of nodes) {
      if (!el.offsetParent && getComputedStyle(el).position !== 'fixed') continue;
      const text = (el.innerText || '').trim();
      if (!text || text.length > 120) continue;
      const fg = parse(getComputedStyle(el).color);
      if (!fg) continue;
      const bg = bgOf(el);
      const l1 = lum(fg), l2 = lum(bg);
      const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
      if (ratio < 4.5) contrast.push({ tag: el.tagName, id: el.id, text: text.slice(0, 60),
                                       ratio: Math.round(ratio * 100) / 100,
                                       color: getComputedStyle(el).color });
    }
    const interactive = [...document.querySelectorAll('button,a,select,input,[role="button"]')];
    return {
      lang: document.documentElement.lang, dir: document.documentElement.dir,
      title: document.title,
      h1: [...document.querySelectorAll('h1')].map(e => e.innerText.trim()),
      heading_order: [...document.querySelectorAll('h1,h2,h3')].map(e => e.tagName + ':' + e.innerText.trim().slice(0, 60)),
      duplicates,
      buttons: [...document.querySelectorAll('button')].map(b => ({ id: b.id, text: b.innerText.trim(),
        aria: b.getAttribute('aria-label'), disabled: b.disabled })),
      selects: [...document.querySelectorAll('select')].map(s => ({ id: s.id, aria: s.getAttribute('aria-label'),
        labels: s.labels ? s.labels.length : 0, value: s.value })),
      canvases: [...document.querySelectorAll('canvas')].map(c => ({ id: c.id, aria: c.getAttribute('aria-label'),
        role: c.getAttribute('role') })),
      links: [...document.querySelectorAll('a')].map(a => ({ text: a.innerText.trim(), href: a.getAttribute('href'),
        aria: a.getAttribute('aria-label') })),
      images_without_alt: [...document.querySelectorAll('img:not([alt])')].map(i => i.src),
      low_contrast: contrast.slice(0, 30),
      low_contrast_count: contrast.length,
      interactive_count: interactive.length,
      small_targets: interactive.filter(el => {
        const r = el.getBoundingClientRect();
        return r.width < 44 || r.height < 44;
      }).map(el => ({ tag: el.tagName, id: el.id, text: (el.innerText || '').trim().slice(0, 40),
                      w: Math.round(el.getBoundingClientRect().width),
                      h: Math.round(el.getBoundingClientRect().height) })),
      tabindex_negative: document.querySelectorAll('[tabindex="-1"]').length,
    };
  });

  // Performance observers via init script on a fresh page.
  const perfContext = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'fa-IR' });
  const perfPage = await perfContext.newPage();
  await perfPage.addInitScript(() => {
    window.__qaPerf = { lcp: 0, cls: 0, long_tasks: [] };
    try {
      new PerformanceObserver(list => {
        for (const entry of list.getEntries()) window.__qaPerf.lcp = entry.startTime;
      }).observe({ type: 'largest-contentful-paint', buffered: true });
      new PerformanceObserver(list => {
        for (const entry of list.getEntries()) if (!entry.hadRecentInput) window.__qaPerf.cls += entry.value;
      }).observe({ type: 'layout-shift', buffered: true });
      new PerformanceObserver(list => {
        for (const entry of list.getEntries()) window.__qaPerf.long_tasks.push(entry.duration);
      }).observe({ type: 'longtask', buffered: true });
    } catch (e) {}
  });
  await perfPage.goto(BASE + '/live', { waitUntil: 'domcontentloaded' });
  await perfPage.waitForTimeout(3000);
  results.performance.live = await perfPage.evaluate(() => {
    const nav = performance.getEntriesByType('navigation')[0] || {};
    const resources = performance.getEntriesByType('resource');
    return {
      domcontentloaded_ms: nav.domContentLoadedEventEnd,
      load_ms: nav.loadEventEnd,
      response_ms: nav.responseEnd,
      lcp_ms: window.__qaPerf ? window.__qaPerf.lcp : null,
      cls: window.__qaPerf ? Math.round(window.__qaPerf.cls * 10000) / 10000 : null,
      long_tasks: window.__qaPerf ? window.__qaPerf.long_tasks : [],
      resource_count: resources.length,
      transfer_bytes: resources.reduce((sum, r) => sum + (r.transferSize || 0), 0),
      js_heap_mb: performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1048576 * 10) / 10 : null,
    };
  });
  results.performance.api = await api(perfPage, '/api/live?project=qa-alpha&seconds=60');
  results.performance.panel = {};
  await perfPage.goto(BASE + '/', { waitUntil: 'domcontentloaded' }); await perfPage.waitForTimeout(1800);
  results.performance.panel = await perfPage.evaluate(() => {
    const nav = performance.getEntriesByType('navigation')[0] || {};
    return { domcontentloaded_ms: nav.domContentLoadedEventEnd, load_ms: nav.loadEventEnd };
  });
  await perfContext.close();

  // Responsive screenshots + overflow/touch measurements.
  const viewports = [
    [320, 700, 'small-mobile'], [360, 800, 'mobile'], [390, 844, 'iphone'],
    [430, 932, 'large-mobile'], [768, 1024, 'tablet'], [1280, 800, 'laptop'],
    [1440, 900, 'desktop'], [1920, 1080, 'large-desktop'],
  ];
  for (const [width, height, label] of viewports) {
    const vp = await browser.newContext({ viewport: { width, height }, locale: 'fa-IR' });
    const p = await vp.newPage();
    const errs = attach(p, []);
    await p.goto(BASE + '/live', { waitUntil: 'domcontentloaded' });
    await p.waitForTimeout(2500);
    await p.screenshot({ path: path.join(SHOTS, `responsive-${label}-${width}x${height}.png`), fullPage: true });
    results.screenshots.push(`screenshots/responsive-${label}-${width}x${height}.png`);
    const metrics = await p.evaluate(() => {
      const overflow = [];
      for (const el of document.querySelectorAll('body *')) {
        const r = el.getBoundingClientRect();
        if (r.width > 0 && (r.right > innerWidth + 1 || r.left < -1)) {
          overflow.push({ tag: el.tagName, id: el.id, cls: (el.className || '').toString().slice(0, 50),
                          left: Math.round(r.left), right: Math.round(r.right) });
        }
      }
      return {
        innerWidth, innerHeight,
        scrollWidth: document.documentElement.scrollWidth,
        scrollHeight: document.documentElement.scrollHeight,
        horizontal_overflow: document.documentElement.scrollWidth > innerWidth + 1,
        overflow: overflow.slice(0, 20),
        touch_targets: [...document.querySelectorAll('button,select,a')].filter(el => {
          const r = el.getBoundingClientRect();
          return r.width < 44 || r.height < 44;
        }).map(el => ({ tag: el.tagName, id: el.id, text: (el.innerText || '').trim().slice(0, 40),
                        w: Math.round(el.getBoundingClientRect().width),
                        h: Math.round(el.getBoundingClientRect().height) })).slice(0, 20),
      };
    });
    results.responsive.push({ label, width, height, ...metrics,
                              console_errors: errs.consoleErrors.length,
                              network_errors: errs.networkErrors.length });
    await vp.close();
  }

  // Cross-browser: Chromium via Edge and Chrome (both available).
  results.cross_browser.push({ browser: 'msedge', version: browser.version(),
                               executed: true, engine: 'Chromium' });
  await browser.close();

  let chrome = null;
  try {
    chrome = await chromium.launch({ channel: 'chrome', headless: true });
    const cctx = await chrome.newContext({ viewport: { width: 1440, height: 900 }, locale: 'fa-IR' });
    const cp = await cctx.newPage();
    const cerrs = attach(cp, []);
    await cp.goto(BASE + '/live', { waitUntil: 'domcontentloaded' }); await cp.waitForTimeout(2200);
    await shot(cp, 'cross-browser-chrome-1440x900');
    const cstate = await cp.evaluate(() => ({
      project_options: [...document.querySelectorAll('#project option')].map(o => o.textContent),
      live: document.querySelector('#live-text') && document.querySelector('#live-text').innerText,
      overflow: document.documentElement.scrollWidth > innerWidth + 1,
      title: document.title,
    }));
    results.cross_browser.push({ browser: 'chrome', version: chrome.version(), executed: true,
                                 engine: 'Chromium', state: cstate,
                                 console_errors: cerrs.consoleErrors.length,
                                 network_errors: cerrs.networkErrors.length });
    await cctx.close(); await chrome.close();
  } catch (err) {
    results.cross_browser.push({ browser: 'chrome', executed: false, error: String(err && err.message || err) });
  }
  results.cross_browser.push({ browser: 'firefox', executed: false,
                               reason: 'Playwright Firefox executable not installed' });
  results.cross_browser.push({ browser: 'webkit', executed: false,
                               reason: 'Playwright WebKit executable not installed' });
  results.blocked.push('Firefox and WebKit cross-browser runs (no executables installed)');
  results.blocked.push('axe-core automated accessibility engine (not installed)');
  results.blocked.push('Lighthouse (not installed)');
  results.blocked.push('Browser video recording (ffmpeg missing)');

  // Collect errors from the main scenario.
  results.console_errors = normal.flatMap(item => item.consoleErrors || []);
  results.network_errors = normal.flatMap(item => item.networkErrors || []);

  // Defect candidates are evidence-backed observations; no fixes applied.
  const addDefect = (id, title, severity, priority, route, expected, actual, evidence) => {
    results.defects.push({ id, title, severity, priority, route, expected, actual, evidence,
                           status: 'open' });
  };
  if (results.ui.reload_selection.before !== results.ui.reload_selection.after) {
    addDefect('QA-001', 'Selected project is not persisted across reload',
              'S2', 'P2', '/live',
              'Selected project remains selected after reload or is represented in URL.',
              `Before reload: ${results.ui.reload_selection.before}; after reload: ${results.ui.reload_selection.after}`,
              'live-1440x900-beta.png / project select value');
  }
  addDefect('QA-002', 'Panel port label is hard-coded to 127.0.0.1:8771',
            'S3', 'P2', '/live',
            'Displayed panel address matches the actual serving port.',
            'Isolated server runs on 8773 but UI strip says 127.0.0.1:8771',
            'live-1440x900-initial.png');
  const unknown = results.routes.find(r => r.path === '/this-route-does-not-exist');
  if (unknown && unknown.status === 200) {
    addDefect('QA-003', 'Unknown route returns the panel page with HTTP 200',
              'S3', 'P2', '/this-route-does-not-exist',
              'Unknown routes should return a clear 404 page or redirect to a known route.',
              'HTTP 200 and the activity panel content is shown.',
              'unknown-route.png');
  }
  if ((results.ui.project_alpha.card || '').includes('—') && results.ui.project_alpha.card.includes('Session')) {
    // Not a defect by itself; unknown session is a valid data state and is
    // deliberately displayed as unknown rather than zero.
  }
  const smallButtons = (results.ui.accessible || {});
  addDefect('QA-004', 'Canvas charts have no accessible text alternative',
            'S2', 'P2', '/live',
            'Charts should expose a text summary or accessible name/table.',
            `Canvases: ${JSON.stringify((results.accessibility.dom || {}).canvases || [])}`,
            'live-1440x900-initial.png');
  addDefect('QA-005', 'Primary header text uses very small font sizes on desktop/mobile',
            'S3', 'P2', '/live',
            'Critical labels should remain comfortably readable at 100% zoom.',
            'Multiple UI labels use 9.5–11px CSS font sizes (header/legend/footer).',
            'live-1440x900-initial.png / responsive-mobile.png');
  addDefect('QA-006', 'No explicit empty-state guidance for the activity table',
            'S3', 'P3', '/',
            'Empty activity should explain what the table will show and how to generate activity.',
            'Table is empty with only a footer note.',
            'panel-1440x900.png');

  fs.writeFileSync(path.join(OUT, 'audit-results.json'), JSON.stringify(results, null, 2));
  fs.writeFileSync(path.join(OUT, 'console-errors.json'), JSON.stringify(results.console_errors, null, 2));
  fs.writeFileSync(path.join(OUT, 'network-errors.json'), JSON.stringify(results.network_errors, null, 2));
  console.log(JSON.stringify({ ok: true, output: OUT,
                               screenshots: results.screenshots.length,
                               routes: results.routes.length,
                               defects: results.defects.length,
                               console_errors: results.console_errors.length,
                               network_errors: results.network_errors.length }, null, 2));
}

main().catch(err => {
  console.error(err && err.stack || err);
  results.fatal = String(err && err.stack || err);
  fs.writeFileSync(path.join(OUT, 'audit-results.json'), JSON.stringify(results, null, 2));
  process.exit(1);
});
