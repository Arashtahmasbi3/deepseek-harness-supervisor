const { chromium } = require('playwright-core');
const fs = require('fs');
const path = require('path');
const TOKEN_URL = 'http://127.0.0.1:6321/?token=_SHC2IQu0qLZpn7PjUjjjgShqsLWj6-eU1wlG0EMpFk';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const SHOTS = 'C:\\Users\\Arash\\Desktop\\ollama otumasion\\_e2e\\shots';
const OUT = 'C:\\Users\\Arash\\Desktop\\ollama otumasion\\_e2e';
const results = [];
let cerr = [], perr = [], freqs = [];

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, permissions: ['clipboard-read', 'clipboard-write'] });
  const page = await ctx.newPage();
  page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') cerr.push(`[${m.type()}] ${m.text()}`); });
  page.on('pageerror', e => perr.push(e.message));
  page.on('requestfailed', r => freqs.push(`${r.method()} ${r.url()} -> ${(r.failure() && r.failure().errorText) || '?'}`));

  await page.goto(TOKEN_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(4000);

  async function test(name, fn) {
    const b = cerr.length;
    const r = { name, status: 'PASS', details: [] };
    try { await fn(page, r); } catch (e) { r.status = 'FAIL'; r.details.push('EXC: ' + (e.message || e)); }
    r.console = cerr.slice(b);
    results.push(r);
    console.log(`[${r.status}] ${name} :: ${r.details.join(' | ')}`);
    if (r.console.length) console.log('    console: ' + r.console.join(' || '));
  }

  async function openSessionActions(page, titleText) {
    await page.getByText(titleText, { exact: false }).first().hover();
    await page.waitForTimeout(400);
    const btn = page.locator('[aria-label^="Session actions for"]').first();
    await btn.click();
    await page.waitForTimeout(500);
  }

  // 1. Rename session
  await test('rename-session', async (page, r) => {
    await openSessionActions(page, 'Say exactly: OK');
    await page.getByRole('menuitem', { name: /Rename/ }).click();
    await page.waitForTimeout(500);
    const input = page.locator('input').filter({ hasNot: page.locator('[type=file]') }).first();
    const anyInput = page.locator('input[type="text"], [role="textbox"], textarea').first();
    r.details.push('renameInput=' + (await anyInput.count()));
    if (await anyInput.count()) {
      await anyInput.fill('E2E Renamed Session');
      await page.keyboard.press('Enter');
      await page.waitForTimeout(800);
    }
    const body = await page.evaluate(() => document.body.innerText);
    r.details.push('renamed=' + body.includes('E2E Renamed Session'));
    await page.screenshot({ path: path.join(SHOTS, 'rename.png') });
  });

  // 2. Copy Session ID
  await test('copy-session-id', async (page, r) => {
    await openSessionActions(page, 'E2E Renamed Session');
    await page.getByRole('menuitem', { name: /Copy Session ID/ }).click();
    await page.waitForTimeout(500);
    const clip = await page.evaluate(() => navigator.clipboard.readText().catch(() => ''));
    r.details.push('clipboard=' + JSON.stringify(clip).slice(0, 100));
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
  });

  // 3. Fork session
  await test('fork-session', async (page, r) => {
    await openSessionActions(page, 'E2E Renamed Session');
    await page.getByRole('menuitem', { name: /Fork session/ }).click();
    await page.waitForTimeout(1000);
    const body = await page.evaluate(() => document.body.innerText);
    r.details.push('forkOccurred=' + /E2E Renamed Session/.test(body));
    await page.screenshot({ path: path.join(SHOTS, 'fork.png') });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
  });

  // 4. Model change
  await test('model-change', async (page, r) => {
    await page.getByRole('button', { name: /Select model/i }).click();
    await page.waitForTimeout(700);
    // dump model list
    const models = await page.evaluate(() => {
      const d = document.querySelector('[role="dialog"], [role="listbox"], [role="menu"]');
      return d ? d.innerText.replace(/\s+/g, ' ').trim().slice(0, 600) : 'NONE';
    });
    r.details.push('models=' + JSON.stringify(models));
    await page.screenshot({ path: path.join(SHOTS, 'model-list.png') });
    // click a different model if present (avoid the current one)
    const alt = page.locator('[role="dialog"], [role="listbox"], [role="menu"]').getByText(/V4|R1|Chat|Reasoner|Flash/i).first();
    if (await alt.count()) { await alt.click(); await page.waitForTimeout(800); }
    const cur = await page.getByRole('button', { name: /Select model/i }).getAttribute('aria-label');
    r.details.push('currentAfter=' + cur);
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
  });

  // 5. File attachment
  await test('file-attach', async (page, r) => {
    const tmp = path.join(OUT, 'sample-upload.txt');
    fs.writeFileSync(tmp, 'E2E sample upload content\nline2\n');
    const fi = page.locator('input[type="file"]').first();
    await fi.setInputFiles(tmp).catch(e => { r.details.push('setInputFiles err: ' + e.message); });
    await page.waitForTimeout(1200);
    const body = await page.evaluate(() => document.body.innerText);
    r.details.push('attachmentShown=' + body.includes('sample-upload'));
    await page.screenshot({ path: path.join(SHOTS, 'file-attach.png') });
  });

  // 6. Right sidebar tabs
  await test('right-sidebar-tabs', async (page, r) => {
    await page.getByRole('button', { name: 'Open right sidebar' }).click();
    await page.waitForTimeout(800);
    // dump sidebar buttons
    const btns = await page.evaluate(() => Array.from(document.querySelectorAll('button')).map(b => (b.getAttribute('aria-label') || b.innerText || '').replace(/\s+/g, ' ').trim()).filter(t => /terminal|files|preview|document|close|collapse/i.test(t)).slice(0, 20));
    r.details.push('sidebarBtns=' + JSON.stringify(btns));
    await page.screenshot({ path: path.join(SHOTS, 'right-sidebar2.png') });
    // try clicking a Terminal tab if present
    const term = page.getByRole('button', { name: /terminal/i }).first();
    if (await term.count()) { await term.click(); await page.waitForTimeout(600); }
    const hasTerm = await page.evaluate(() => /Terminal/i.test(document.body.innerText));
    r.details.push('terminalOpened=' + hasTerm);
  });

  // 7. Agent teamwork toggle
  await test('agent-teamwork-toggle', async (page, r) => {
    await page.getByRole('button', { name: /Select model/i }).click();
    await page.waitForTimeout(600);
    const toggle = page.getByText(/Enable agent teamwork/i).first();
    r.details.push('toggleFound=' + (await toggle.count()));
    if (await toggle.count()) { await toggle.click(); await page.waitForTimeout(500); }
    await page.screenshot({ path: path.join(SHOTS, 'agent-teamwork.png') });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
  });

  console.log('\n=== FINAL ===');
  console.log('pageErrors(' + perr.length + '): ' + perr.join(' || '));
  console.log('failedReqs(' + freqs.length + '): ' + freqs.join(' || '));
  fs.writeFileSync(path.join(OUT, 'results3.json'), JSON.stringify({ results, perr, freqs, cerr }, null, 2));
  await browser.close();
})();
