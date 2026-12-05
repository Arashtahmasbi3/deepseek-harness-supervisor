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

  // pick a stable existing session to rename: use "Say exactly: OK"
  const titleText = 'Say exactly: OK';
  await page.getByText(titleText, { exact: false }).first().hover();
  await page.waitForTimeout(400);
  await page.locator('[aria-label^="Session actions for"]').first().click();
  await page.waitForTimeout(500);
  await page.getByRole('menuitem', { name: /Rename/ }).click();
  await page.waitForTimeout(700);

  // dump the rename dialog
  const dlg = await page.evaluate(() => {
    const d = document.querySelector('[role="dialog"]');
    if (!d) return null;
    const inputs = Array.from(d.querySelectorAll('input')).map(i => ({ type: i.type, value: i.value, ph: i.placeholder, cls: (i.className || '').slice(0, 50) }));
    const btns = Array.from(d.querySelectorAll('button')).map(b => ({ text: (b.innerText || '').trim(), aria: b.getAttribute('aria-label') }));
    return { text: d.innerText.replace(/\s+/g, ' ').trim().slice(0, 400), inputs, btns };
  });
  console.log('=== RENAME DIALOG ===');
  console.log(JSON.stringify(dlg, null, 2));
  await page.screenshot({ path: path.join(SHOTS, 'rename-dialog.png') });

  // Now fill the dialog's input and click the confirm button (if any)
  const d = page.locator('[role="dialog"]');
  const inp = d.locator('input').first();
  if (await inp.count()) {
    await inp.fill('E2E-Renamed-Test');
    await page.waitForTimeout(200);
    // look for a confirm/save button
    const saveBtn = d.locator('button').filter({ hasText: /save|rename|confirm|ok|done/i }).first();
    console.log('saveBtn count:', await saveBtn.count());
    if (await saveBtn.count()) { await saveBtn.click(); await page.waitForTimeout(800); }
    else { await page.keyboard.press('Enter'); await page.waitForTimeout(800); }
  }

  const body = await page.evaluate(() => document.body.innerText);
  console.log('renamed present:', body.includes('E2E-Renamed-Test'));
  console.log('dialog still open:', await page.locator('[role="dialog"]').count());
  await page.screenshot({ path: path.join(SHOTS, 'rename-result.png') });

  await browser.close();
})();
