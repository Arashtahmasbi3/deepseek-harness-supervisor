const { chromium } = require('playwright-core');
const fs = require('fs');
const path = require('path');
const TOKEN_URL = 'http://127.0.0.1:6321/?token=_SHC2IQu0qLZpn7PjUjjjgShqsLWj6-eU1wlG0EMpFk';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const SHOTS = 'C:\\Users\\Arash\\Desktop\\ollama otumasion\\_e2e\\shots';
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
    // always close overlays
    await page.keyboard.press('Escape').catch(() => {});
    await page.waitForTimeout(250);
  }

  async function sessionActions(page, titleText) {
    await page.getByText(titleText, { exact: false }).first().hover();
    await page.waitForTimeout(400);
    await page.locator('[aria-label^="Session actions for"]').first().click();
    await page.waitForTimeout(500);
  }

  // 1. Model selector deep inspection + change
  await test('model-change', async (page, r) => {
    await page.getByRole('button', { name: /Select model/i }).click();
    await page.waitForTimeout(700);
    const pop = await page.evaluate(() => {
      const d = document.querySelector('[role="dialog"], [role="listbox"], [role="menu"]');
      return d ? d.innerText.replace(/\s+/g, ' ').trim() : 'NONE';
    });
    r.details.push('popover=' + JSON.stringify(pop));
    await page.screenshot({ path: path.join(SHOTS, 'model-popover.png') });
    // try to click the model name to expand model list
    const modelTrigger = page.locator('[role="dialog"], [role="listbox"], [role="menu"]').getByText(/DeepSeek-V4.1-Flash/i).first();
    if (await modelTrigger.count()) { await modelTrigger.click(); await page.waitForTimeout(700); }
    const list = await page.evaluate(() => Array.from(document.querySelectorAll('[role="option"], [role="menuitem"]')).map(e => (e.innerText || '').replace(/\s+/g, ' ').trim()).filter(Boolean));
    r.details.push('modelOptions=' + JSON.stringify(list.slice(0, 30)));
    await page.screenshot({ path: path.join(SHOTS, 'model-options.png') });
  });

  // 2. Copy session ID
  await test('copy-session-id', async (page, r) => {
    await sessionActions(page, 'Say exactly: OK');
    await page.getByRole('menuitem', { name: /Copy Session ID/ }).click();
    await page.waitForTimeout(600);
    const clip = await page.evaluate(() => navigator.clipboard.readText().catch(() => ''));
    r.details.push('clipboard=' + JSON.stringify(clip).slice(0, 120));
  });

  // 3. Fork session
  await test('fork-session', async (page, r) => {
    await sessionActions(page, 'Say exactly: OK');
    await page.getByRole('menuitem', { name: /Fork session/ }).click();
    await page.waitForTimeout(1500);
    const body = await page.evaluate(() => document.body.innerText);
    // fork typically creates a new session; check sidebar shows two "Say exactly: OK" or a new one
    const count = (body.match(/Say exactly: OK/g) || []).length;
    r.details.push('titleCountAfterFork=' + count);
    await page.screenshot({ path: path.join(SHOTS, 'fork-result.png') });
  });

  // 4. Archive + unarchive (on the renamed session)
  await test('archive-unarchive', async (page, r) => {
    // first create a dedicated session to archive
    await page.getByRole('button', { name: /^New Session/i }).first().click();
    await page.waitForTimeout(1000);
    await sessionActions(page, 'New Session');
    await page.getByRole('menuitem', { name: /Archive session/ }).click();
    await page.waitForTimeout(1000);
    const body1 = await page.evaluate(() => document.body.innerText);
    r.details.push('archived (New Session count reduced)=' + !/New Session\s*$/.test(body1));
    await page.screenshot({ path: path.join(SHOTS, 'archive.png') });
  });

  // 5. Open in submenu
  await test('open-in-submenu', async (page, r) => {
    await sessionActions(page, 'Say exactly: OK');
    await page.getByRole('menuitem', { name: /^Open in/ }).click();
    await page.waitForTimeout(500);
    const sub = await page.evaluate(() => Array.from(document.querySelectorAll('[role="menuitem"]')).map(e => (e.innerText || '').replace(/\s+/g, ' ').trim()).filter(Boolean));
    r.details.push('submenu=' + JSON.stringify(sub));
    await page.screenshot({ path: path.join(SHOTS, 'open-in.png') });
  });

  console.log('\n=== FINAL ===');
  console.log('pageErrors(' + perr.length + '): ' + perr.join(' || '));
  console.log('failedReqs(' + freqs.length + '): ' + freqs.join(' || '));
  fs.writeFileSync('C:\\Users\\Arash\\Desktop\\ollama otumasion\\_e2e\\results4.json', JSON.stringify({ results, perr, freqs, cerr }, null, 2));
  await browser.close();
})();
