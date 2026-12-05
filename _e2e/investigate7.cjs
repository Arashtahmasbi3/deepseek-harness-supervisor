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

  await page.getByRole('button', { name: /Select model/i }).click();
  await page.waitForTimeout(700);

  // dump every element in any popper/popover
  const pop = await page.evaluate(() => {
    const roots = document.querySelectorAll('[role="dialog"], [role="listbox"], [role="menu"], [data-radix-popper-content-wrapper]');
    const out = [];
    roots.forEach(r => {
      out.push({ tag: r.tagName, role: r.getAttribute('role'), cls: (r.className || '').slice(0, 50), text: (r.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 400) });
      r.querySelectorAll('button, [role="option"], [role="menuitem"], [role="listbox"], li, [data-value], input, [role="combobox"]').forEach(e => {
        out.push({ tag: e.tagName, role: e.getAttribute('role'), text: (e.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 80), aria: e.getAttribute('aria-label'), val: e.getAttribute('data-value'), cls: (e.className && typeof e.className === 'string') ? e.className.slice(0, 50) : '' });
      });
    });
    return out;
  });
  console.log('=== MODEL POPOVER ELEMENTS ===');
  console.log(JSON.stringify(pop, null, 2));
  await page.screenshot({ path: path.join(SHOTS, 'model-popover2.png') });

  // Now click the model value "DeepSeek-V4.1-Flash" and dump again
  const modelValue = page.getByText('DeepSeek-V4.1-Flash', { exact: true }).last();
  console.log('\nmodel value count:', await modelValue.count());
  await modelValue.click().catch(() => {});
  await page.waitForTimeout(800);
  const pop2 = await page.evaluate(() => {
    const roots = document.querySelectorAll('[role="dialog"], [role="listbox"], [role="menu"], [data-radix-popper-content-wrapper]');
    const out = [];
    roots.forEach(r => {
      out.push({ tag: r.tagName, role: r.getAttribute('role'), text: (r.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 600) });
    });
    return out;
  });
  console.log('\n=== AFTER CLICK MODEL VALUE ===');
  console.log(JSON.stringify(pop2, null, 2));
  await page.screenshot({ path: path.join(SHOTS, 'model-list2.png') });

  await browser.close();
})();
