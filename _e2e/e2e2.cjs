const { chromium } = require('playwright-core');
const fs = require('fs');
const path = require('path');
const TOKEN_URL = 'http://127.0.0.1:6321/?token=_SHC2IQu0qLZpn7PjUjjjgShqsLWj6-eU1wlG0EMpFk';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const SHOTS = 'C:\\Users\\Arash\\Desktop\\ollama otumasion\\_e2e\\shots';
const results = [];
let cerr = [];
let perr = [];
let freqs = [];

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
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

  async function openSettings(page) {
    await page.getByRole('button', { name: 'Account menu' }).click();
    await page.waitForTimeout(300);
    await page.locator('[role="menuitem"]', { hasText: /settings/i }).first().click();
    await page.waitForTimeout(800);
  }
  async function clickSettingsNav(page, label) {
    await page.locator('[role="dialog"]').getByText(label, { exact: true }).first().click().catch(() => {});
    await page.waitForTimeout(700);
  }

  // 1. Appearance toggle (General -> Appearance)
  await test('appearance-toggle', async (page, r) => {
    await openSettings(page);
    await clickSettingsNav(page, 'General');
    const dlg = page.locator('[role="dialog"]');
    const before = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    // find Appearance row and its option buttons
    const darkOpt = dlg.getByText('Dark', { exact: true }).first();
    const lightOpt = dlg.getByText('Light', { exact: true }).first();
    const sysOpt = dlg.getByText('System', { exact: true }).first();
    r.details.push('darkOpt=' + (await darkOpt.count()) + ' lightOpt=' + (await lightOpt.count()) + ' sysOpt=' + (await sysOpt.count()));
    await darkOpt.click().catch(() => {});
    await page.waitForTimeout(700);
    const after = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    r.details.push(`bg ${before} -> ${after}`);
    await page.screenshot({ path: path.join(SHOTS, 'appearance-dark.png') });
    // revert to light
    await lightOpt.click().catch(() => {});
    await page.waitForTimeout(500);
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
  });

  // 2. Language dropdown
  await test('language-options', async (page, r) => {
    await openSettings(page);
    await clickSettingsNav(page, 'General');
    const dlg = page.locator('[role="dialog"]');
    const langRow = dlg.getByText('Language', { exact: true }).first();
    r.details.push('langRow=' + (await langRow.count()));
    // click the language value "English"
    await dlg.getByText('English', { exact: true }).first().click().catch(() => {});
    await page.waitForTimeout(600);
    const opts = await page.evaluate(() => Array.from(document.querySelectorAll('[role="option"], [role="menuitem"], [role="listbox"] li, [role="listbox"] [role="option"]')).map(e => (e.innerText || '').replace(/\s+/g,' ').trim()).filter(Boolean).slice(0, 30));
    r.details.push('langOptions=' + JSON.stringify(opts));
    await page.screenshot({ path: path.join(SHOTS, 'language.png') });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
  });

  // 3. Session actions: rename, pin, archive (on a fresh session)
  await test('session-actions', async (page, r) => {
    await page.getByRole('button', { name: /^New Session/i }).first().click();
    await page.waitForTimeout(1200);
    // find the newly created session's "Session actions" button (topmost in list)
    const sessionAction = page.locator('[aria-label^="Session actions for"]').first();
    await sessionAction.click().catch(() => {});
    await page.waitForTimeout(500);
    const menuItems = await page.evaluate(() => Array.from(document.querySelectorAll('[role="menuitem"]')).map(e => (e.innerText || '').replace(/\s+/g,' ').trim()));
    r.details.push('sessionMenu=' + JSON.stringify(menuItems));
    await page.screenshot({ path: path.join(SHOTS, 'session-actions.png') });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
  });

  // 4. Right sidebar open
  await test('right-sidebar', async (page, r) => {
    await page.getByRole('button', { name: 'Open right sidebar' }).click();
    await page.waitForTimeout(900);
    const rs = await page.evaluate(() => document.body.innerText);
    const has = ['Terminal', 'Files', 'Preview'].map(t => t + '=' + rs.includes(t));
    r.details.push('rightSidebar=' + JSON.stringify(has));
    await page.screenshot({ path: path.join(SHOTS, 'right-sidebar.png') });
  });

  // 5. Plugins panel
  await test('plugins-panel', async (page, r) => {
    await page.getByRole('button', { name: 'Plugins' }).click();
    await page.waitForTimeout(1200);
    const body = await page.evaluate(() => document.body.innerText);
    r.details.push('pluginsText=' + body.includes('Plugins') + '; hasMarket=' + /market|browse|install/i.test(body));
    await page.screenshot({ path: path.join(SHOTS, 'plugins-panel.png') });
    // close panel by clicking plugins again
    await page.getByRole('button', { name: 'Plugins' }).click();
    await page.waitForTimeout(400);
  });

  // 6. Automation tasks panel
  await test('automation-tasks', async (page, r) => {
    await page.getByRole('button', { name: 'Automation tasks' }).click();
    await page.waitForTimeout(1000);
    const body = await page.evaluate(() => document.body.innerText);
    r.details.push('hasAutomation=' + /Automation tasks|Schedule|Task/i.test(body));
    await page.screenshot({ path: path.join(SHOTS, 'automation.png') });
  });

  // 7. Model selector
  await test('model-selector', async (page, r) => {
    await page.getByRole('button', { name: /Select model/ }).click();
    await page.waitForTimeout(700);
    const models = await page.evaluate(() => Array.from(document.querySelectorAll('[role="option"], [role="menuitem"], [role="listbox"] *')).map(e => (e.innerText || '').replace(/\s+/g,' ').trim()).filter(Boolean).slice(0, 40));
    r.details.push('modelList=' + JSON.stringify(models));
    await page.screenshot({ path: path.join(SHOTS, 'model-selector.png') });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
  });

  // 8. Workspace chooser
  await test('workspace-chooser', async (page, r) => {
    await page.getByRole('button', { name: 'Choose workspace' }).click();
    await page.waitForTimeout(600);
    const ws = await page.evaluate(() => Array.from(document.querySelectorAll('[role="option"], [role="menuitem"], [role="listbox"] *')).map(e => (e.innerText || '').replace(/\s+/g,' ').trim()).filter(Boolean).slice(0, 40));
    r.details.push('workspaces=' + JSON.stringify(ws));
    await page.screenshot({ path: path.join(SHOTS, 'workspace.png') });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
  });

  // 9. 404 route
  await test('404-route', async (page, r) => {
    const resp = await page.goto('http://127.0.0.1:6321/nonexistent-route-xyz', { waitUntil: 'domcontentloaded', timeout: 30000 }).catch(() => null);
    r.details.push('status=' + (resp ? resp.status() : 'n/a'));
    await page.waitForTimeout(500);
    const body = await page.evaluate(() => document.body.innerText.slice(0, 200));
    r.details.push('body=' + JSON.stringify(body.replace(/\s+/g,' ').trim()));
  });

  console.log('\n=== FINAL ===');
  console.log('pageErrors(' + perr.length + '): ' + perr.join(' || '));
  console.log('failedReqs(' + freqs.length + '): ' + freqs.join(' || '));
  fs.writeFileSync('C:\\Users\\Arash\\Desktop\\ollama otumasion\\_e2e\\results2.json', JSON.stringify({ results, perr, freqs, cerr }, null, 2));
  await browser.close();
})();
