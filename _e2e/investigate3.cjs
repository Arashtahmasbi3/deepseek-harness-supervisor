const { chromium } = require('playwright-core');
const fs = require('fs');
const path = require('path');
const TOKEN_URL = 'http://127.0.0.1:6321/?token=_SHC2IQu0qLZpn7PjUjjjgShqsLWj6-eU1wlG0EMpFk';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const SHOTS = 'C:\\Users\\Arash\\Desktop\\ollama otumasion\\_e2e\\shots';

async function dumpOverlay(page, label) {
  await page.waitForTimeout(700);
  const o = await page.evaluate(() => {
    const sel = '[role="menu"], [role="dialog"], [role="listbox"], [data-radix-popper-content-wrapper], [role="menu"] [role="menuitem"]';
    const items = Array.from(document.querySelectorAll('[role="menuitem"], [role="menuitemradio"], [role="menuitemcheckbox"]')).map(e => (e.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 80));
    const dlg = Array.from(document.querySelectorAll('[role="dialog"]')).map(e => (e.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 1000));
    return { items, dlg };
  });
  console.log(`\n=== ${label} ===`);
  console.log('menuitems: ' + JSON.stringify(o.items));
  console.log('dialogs: ' + JSON.stringify(o.dlg));
  await page.screenshot({ path: path.join(SHOTS, label.replace(/[^a-z0-9]+/gi, '-') + '.png') });
  return o;
}

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const cerr = [];
  page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') cerr.push(`[${m.type()}] ${m.text()}`); });
  await page.goto(TOKEN_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(4000);

  // Account menu
  await page.getByRole('button', { name: 'Account menu' }).click();
  const acct = await dumpOverlay(page, 'account-menu');
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);

  // click Settings inside account menu if present (try again by opening and clicking)
  await page.getByRole('button', { name: 'Account menu' }).click();
  await page.waitForTimeout(500);
  const settingsItem = page.locator('[role="menuitem"]', { hasText: /settings/i }).first();
  console.log('\nsettings menuitem found:', await settingsItem.count());
  if (await settingsItem.count()) {
    await settingsItem.click();
    await page.waitForTimeout(1200);
    await dumpOverlay(page, 'settings');
    const tabs = await page.evaluate(() => Array.from(document.querySelectorAll('[role="tab"]')).map(t => (t.innerText || '').replace(/\s+/g, ' ').trim()));
    console.log('settings tabs: ' + JSON.stringify(tabs));
    // theme-related buttons inside settings
    const themeBtns = await page.evaluate(() => Array.from(document.querySelectorAll('button')).filter(b => /theme|dark|light|appearance|color|حالت/i.test((b.getAttribute('aria-label')||'')+' '+(b.innerText||'')+' '+(b.getAttribute('title')||''))).map(b => ({aria:b.getAttribute('aria-label'), text:(b.innerText||'').replace(/\s+/g,' ').trim().slice(0,60), title:b.getAttribute('title')})));
    console.log('theme-related buttons: ' + JSON.stringify(themeBtns, null, 2));
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
  } else {
    console.log('no settings menuitem in account menu; closing');
    await page.keyboard.press('Escape');
  }

  // "More" panel
  await page.getByRole('button', { name: 'More' }).click();
  await dumpOverlay(page, 'more-panel');
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);

  console.log('\n=== CONSOLE ERRORS ===\n' + cerr.join('\n'));
  await browser.close();
})();
