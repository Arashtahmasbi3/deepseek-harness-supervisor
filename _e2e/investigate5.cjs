const { chromium } = require('playwright-core');
const path = require('path');
const TOKEN_URL = 'http://127.0.0.1:6321/?token=_SHC2IQu0qLZpn7PjUjjjgShqsLWj6-eU1wlG0EMpFk';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const SHOTS = 'C:\\Users\\Arash\\Desktop\\ollama otumasion\\_e2e\\shots';

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto(TOKEN_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(4000);

  // 1. Session actions: hover the session title row first
  console.log('=== SESSION ACTIONS MENU ===');
  const title = page.getByText('Say exactly: OK', { exact: false }).first();
  await title.hover();
  await page.waitForTimeout(500);
  const actionBtn = page.locator('[aria-label^="Session actions for"]').first();
  const vis = await actionBtn.isVisible().catch(() => false);
  console.log('session action button visible after hover:', vis);
  if (vis) { await actionBtn.click(); await page.waitForTimeout(800); }
  const overlay = await page.evaluate(() => {
    const nodes = [];
    document.querySelectorAll('[role="menu"], [role="menuitem"], [role="dialog"], [data-radix-popper-content-wrapper], [role="listbox"], [role="option"]').forEach(e => {
      nodes.push({ role: e.getAttribute('role'), text: (e.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 100), cls: (e.className && typeof e.className === 'string') ? e.className.slice(0, 40) : '' });
    });
    return nodes;
  });
  console.log(JSON.stringify(overlay, null, 2));
  await page.screenshot({ path: path.join(SHOTS, 'session-menu2.png') });
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);

  // 2. Model selector
  console.log('\n=== MODEL SELECTOR ===');
  await page.getByRole('button', { name: /Select model/i }).click();
  await page.waitForTimeout(800);
  const m = await page.evaluate(() => {
    const d = document.querySelector('[role="dialog"], [role="listbox"], [role="menu"]');
    return d ? d.innerText.replace(/\s+/g, ' ').trim().slice(0, 900) : 'NONE';
  });
  console.log(m);
  await page.screenshot({ path: path.join(SHOTS, 'model2.png') });
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);

  // 3. Workspace chooser
  console.log('\n=== WORKSPACE CHOOSER ===');
  await page.getByRole('button', { name: 'Choose workspace' }).click();
  await page.waitForTimeout(700);
  const w = await page.evaluate(() => {
    const d = document.querySelector('[role="dialog"], [role="listbox"], [role="menu"]');
    return d ? d.innerText.replace(/\s+/g, ' ').trim().slice(0, 900) : 'NONE';
  });
  console.log(w);
  await page.screenshot({ path: path.join(SHOTS, 'workspace2.png') });
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);

  // 4. Automation tasks panel
  console.log('\n=== AUTOMATION TASKS ===');
  await page.getByRole('button', { name: 'Automation tasks', exact: true }).click();
  await page.waitForTimeout(1000);
  const a = await page.evaluate(() => document.body.innerText);
  console.log('body tail: ' + a.slice(-1500).replace(/\s+/g, ' '));
  await page.screenshot({ path: path.join(SHOTS, 'automation2.png') });

  await browser.close();
})();
