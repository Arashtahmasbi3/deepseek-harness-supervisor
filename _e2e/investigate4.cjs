const { chromium } = require('playwright-core');
const fs = require('fs');
const path = require('path');
const TOKEN_URL = 'http://127.0.0.1:6321/?token=_SHC2IQu0qLZpn7PjUjjjgShqsLWj6-eU1wlG0EMpFk';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const SHOTS = 'C:\\Users\\Arash\\Desktop\\ollama otumasion\\_e2e\\shots';

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const cerr = [];
  page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') cerr.push(`[${m.type()}] ${m.text()}`); });

  // First load in light mode
  await page.goto(TOKEN_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(4000);

  // theme: emulate dark and check color-scheme
  console.log('=== THEME (emulateMedia dark) ===');
  const lightBg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.waitForTimeout(1000);
  const darkScheme = await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme);
  const darkBg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  console.log(`lightBg=${lightBg}; after emulate dark -> scheme=${darkScheme}, bg=${darkBg}`);
  await page.screenshot({ path: path.join(SHOTS, 'theme-dark.png') });
  await page.emulateMedia({ colorScheme: 'light' });
  await page.waitForTimeout(500);

  // Open settings and explore tabs
  await page.getByRole('button', { name: 'Account menu' }).click();
  await page.waitForTimeout(400);
  await page.locator('[role="menuitem"]', { hasText: /settings/i }).first().click();
  await page.waitForTimeout(1000);

  // dump settings tab structure
  const tabsInfo = await page.evaluate(() => {
    const dlg = document.querySelector('[role="dialog"]');
    if (!dlg) return null;
    // find clickable tab-like elements
    const cand = Array.from(dlg.querySelectorAll('button, [role="tab"], [role="listitem"], a')).map(e => ({
      tag: e.tagName, role: e.getAttribute('role'), text: (e.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 60), aria: e.getAttribute('aria-selected') || '', cls: (e.className && typeof e.className === 'string') ? e.className.slice(0, 60) : ''
    })).filter(x => /Account|General|Models|Built-in|Agent presets|Close|Open config/i.test(x.text));
    return cand;
  });
  console.log('=== SETTINGS TAB CANDIDATES ===\n' + JSON.stringify(tabsInfo, null, 2));

  // Click General tab
  const general = page.locator('[role="dialog"]').getByText(/^General$/).first();
  console.log('\nGeneral tab found:', await general.count());
  await general.click().catch(() => {});
  await page.waitForTimeout(800);
  let gen = await page.evaluate(() => {
    const d = document.querySelector('[role="dialog"]');
    return d ? d.innerText.replace(/\s+/g, ' ').trim().slice(0, 1500) : 'NONE';
  });
  console.log('=== GENERAL TAB CONTENT ===\n' + gen);
  await page.screenshot({ path: path.join(SHOTS, 'settings-general.png') });

  // Click Models tab
  const models = page.locator('[role="dialog"]').getByText(/^Models$/).first();
  await models.click().catch(() => {});
  await page.waitForTimeout(800);
  let mod = await page.evaluate(() => {
    const d = document.querySelector('[role="dialog"]');
    return d ? d.innerText.replace(/\s+/g, ' ').trim().slice(0, 1500) : 'NONE';
  });
  console.log('\n=== MODELS TAB CONTENT ===\n' + mod);
  await page.screenshot({ path: path.join(SHOTS, 'settings-models.png') });

  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);

  console.log('\n=== CONSOLE ERRORS ===\n' + cerr.join('\n'));
  await browser.close();
})();
