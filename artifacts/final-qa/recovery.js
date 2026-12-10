/* Negative/recovery and state-consistency checks for FINAL-QA. */
const { chromium } = require('../../_e2e/pw/node_modules/playwright-core');
const fs = require('fs');
const path = require('path');

const BASE = process.env.QA_URL || 'http://127.0.0.1:8773';
const OUT = path.resolve(__dirname);
const SHOTS = path.join(OUT, 'screenshots');
fs.mkdirSync(SHOTS, { recursive: true });
const results = { generated_at: new Date().toISOString(), base_url: BASE, scenarios: [], state: {} };

const attach = (page) => {
  const consoleErrors = [], pageErrors = [], networkErrors = [];
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', e => pageErrors.push(String(e && e.stack || e)));
  page.on('requestfailed', r => networkErrors.push({ url: r.url(),
    error: r.failure() ? r.failure().errorText : 'failed' }));
  page.on('response', r => { if (r.status() >= 400) networkErrors.push({ url: r.url(), status: r.status() }); });
  return { consoleErrors, pageErrors, networkErrors };
};

async function snapshotState(page) {
  return await page.evaluate(async () => {
    const res = await fetch('/api/projects', { cache: 'no-store' });
    const data = await res.json();
    const projects = (data.projects || []).map(p => ({
      id: p.id, phase: p.phase, passed: p.steps && p.steps.passed,
      total: p.steps && p.steps.total, state_tokens: p.state_tokens && p.state_tokens.total,
      errors: p.errors || [],
    }));
    return { generated_at: data.generated_at, projects,
             text: JSON.stringify(projects) };
  });
}

async function scenario(browser, name, fn) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 },
                                              locale: 'fa-IR', acceptDownloads: true });
  const page = await context.newPage();
  const errors = attach(page);
  let value = null, failure = null;
  try { value = await fn(page, context); }
  catch (err) { failure = String(err && err.stack || err); }
  await page.screenshot({ path: path.join(SHOTS, `recovery-${name}.png`), fullPage: true });
  results.scenarios.push({ name, value, failure,
                           console_errors: errors.consoleErrors,
                           page_errors: errors.pageErrors,
                           network_errors: errors.networkErrors });
  await context.close();
}

async function main() {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  results.environment = { edge: browser.version(), base_url: BASE };

  await scenario(browser, 'baseline', async page => {
    await page.goto(BASE + '/live', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2200);
    const before = await snapshotState(page);
    await page.selectOption('#project', 'qa-beta'); await page.waitForTimeout(1200);
    await page.selectOption('#project', 'qa-alpha'); await page.waitForTimeout(1200);
    const after = await snapshotState(page);
    return { before: before.projects, after: after.projects, same: before.text === after.text,
             live: await page.locator('#live-text').innerText() };
  });

  await scenario(browser, 'api-live-aborted', async page => {
    await page.route('**/api/live?**', route => route.abort('failed'));
    await page.goto(BASE + '/live', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2600);
    return { live: await page.locator('#live-text').innerText(),
             footer: await page.locator('#footer-state').innerText().catch(() => ''),
             kpi: await page.locator('#kpi-ds').innerText() };
  });

  await scenario(browser, 'api-live-500', async page => {
    await page.route('**/api/live?**', route => route.fulfill({
      status: 500, contentType: 'application/json', body: '{"error":"synthetic upstream failure"}',
    }));
    await page.goto(BASE + '/live', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2600);
    return { live: await page.locator('#live-text').innerText(),
             footer: await page.locator('#footer-state').innerText().catch(() => '') };
  });

  await scenario(browser, 'stream-aborted', async page => {
    await page.route('**/api/live/stream*', route => route.abort('failed'));
    await page.goto(BASE + '/live', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(3500);
    return { live: await page.locator('#live-text').innerText(),
             footer: await page.locator('#footer-state').innerText().catch(() => '') };
  });

  await scenario(browser, 'invalid-project', async page => {
    const res = await page.request.get(BASE + '/api/live?project=does-not-exist');
    const body = await res.json();
    return { status: res.status(), project: body.project,
             deepseek: body.deepseek, project_count: (await (await page.request.get(
               BASE + '/api/projects')).json()).projects.length };
  });

  await scenario(browser, 'direct-project-url', async page => {
    await page.goto(BASE + '/live?project=qa-beta', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2300);
    return { selected: await page.locator('#project').inputValue(),
             live: await page.locator('#live-text').innerText() };
  });

  await scenario(browser, 'pause-toggle-repeated', async page => {
    await page.goto(BASE + '/live', { waitUntil: 'domcontentloaded' }); await page.waitForTimeout(2000);
    const states = [];
    for (let i = 0; i < 3; i++) {
      await page.click('#pause'); await page.waitForTimeout(600);
      states.push({ label: await page.locator('#pause').innerText(),
                    live: await page.locator('#live-text').innerText() });
    }
    return states;
  });

  // Two independent tabs: selection changes must not mutate project data.
  const c1 = await browser.newContext({ viewport: { width: 1200, height: 800 }, locale: 'fa-IR' });
  const c2 = await browser.newContext({ viewport: { width: 1200, height: 800 }, locale: 'fa-IR' });
  const p1 = await c1.newPage(), p2 = await c2.newPage();
  const e1 = attach(p1), e2 = attach(p2);
  await p1.goto(BASE + '/live', { waitUntil: 'domcontentloaded' });
  await p2.goto(BASE + '/live', { waitUntil: 'domcontentloaded' });
  await p1.waitForTimeout(2000); await p2.waitForTimeout(1000);
  const before = await snapshotState(p1);
  await p1.selectOption('#project', 'qa-alpha'); await p2.selectOption('#project', 'qa-beta');
  await p1.waitForTimeout(1200);
  const sel1 = await p1.locator('#project').inputValue();
  const sel2 = await p2.locator('#project').inputValue();
  const after = await snapshotState(p1);
  results.scenarios.push({
    name: 'two-tabs-independent', value: { before: before.projects, after: after.projects,
      same_backend: before.text === after.text, tab1: sel1, tab2: sel2 },
    console_errors: [...e1.consoleErrors, ...e2.consoleErrors],
    page_errors: [...e1.pageErrors, ...e2.pageErrors],
    network_errors: [...e1.networkErrors, ...e2.networkErrors],
  });
  await c1.close(); await c2.close();

  // Normal state snapshot for final consistency.
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const p = await ctx.newPage(); await p.goto(BASE + '/live', { waitUntil: 'domcontentloaded' });
  results.state.after = await snapshotState(p);
  await ctx.close();
  await browser.close();

  results.summary = {
    scenarios: results.scenarios.length,
    failed_scenarios: results.scenarios.filter(s => s.failure).length,
    console_errors: results.scenarios.reduce((n, s) => n + s.console_errors.length, 0),
    page_errors: results.scenarios.reduce((n, s) => n + s.page_errors.length, 0),
    network_errors: results.scenarios.reduce((n, s) => n + s.network_errors.length, 0),
  };
  fs.writeFileSync(path.join(OUT, 'recovery-results.json'), JSON.stringify(results, null, 2));
  console.log(JSON.stringify(results.summary, null, 2));
}

main().catch(err => { console.error(err && err.stack || err); process.exit(1); });
