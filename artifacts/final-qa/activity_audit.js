const { chromium } = require('../../_e2e/pw/node_modules/playwright-core');
const fs = require('fs');
const path = require('path');
const BASE = process.env.QA_URL || 'http://127.0.0.1:8773';
const OUT = path.resolve(__dirname);
const shots = path.join(OUT, 'screenshots');
const result = { generated_at: new Date().toISOString(), pages: [] };

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  for (const [width, height, name] of [[1440, 900, 'desktop'], [390, 844, 'mobile'], [320, 700, 'small-mobile']]) {
    const context = await browser.newContext({ viewport: { width, height }, locale: 'fa-IR' });
    const page = await context.newPage();
    const consoleErrors = [], pageErrors = [], networkErrors = [];
    page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
    page.on('pageerror', e => pageErrors.push(String(e)));
    page.on('requestfailed', r => networkErrors.push({url: r.url(), error: r.failure() && r.failure().errorText}));
    await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2500);
    const file = `panel-activity-${name}-${width}x${height}.png`;
    await page.screenshot({ path: path.join(shots, file), fullPage: true });
    result.pages.push(await page.evaluate((name) => ({
      name,
      innerWidth, scrollWidth: document.documentElement.scrollWidth,
      horizontal_overflow: document.documentElement.scrollWidth > innerWidth + 1,
      rows: [...document.querySelectorAll('#feed tbody tr')].map(tr => tr.innerText.replace(/\s+/g, ' ').slice(0, 300)),
      counters: ['c-pass', 'c-fail', 'c-err', 'c-total'].map(id => [id, document.getElementById(id) && document.getElementById(id).innerText]),
      state: document.getElementById('state') && document.getElementById('state').innerText,
      table_width: document.querySelector('table') && Math.round(document.querySelector('table').getBoundingClientRect().width),
      small_targets: [...document.querySelectorAll('a')].filter(a => {
        const r = a.getBoundingClientRect(); return r.width < 44 || r.height < 44;
      }).length,
    }), name));
    result.pages[result.pages.length - 1].console_errors = consoleErrors;
    result.pages[result.pages.length - 1].page_errors = pageErrors;
    result.pages[result.pages.length - 1].network_errors = networkErrors;
    result.pages[result.pages.length - 1].screenshot = file;
    await context.close();
  }
  await browser.close();
  fs.writeFileSync(path.join(OUT, 'activity-results.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result.pages.map(p => ({name:p.name, overflow:p.horizontal_overflow,
    scrollWidth:p.scrollWidth, rows:p.rows.length, state:p.state, counters:p.counters,
    console_errors:p.console_errors.length, network_errors:p.network_errors.length})), null, 2));
})().catch(e => { console.error(e.stack || e); process.exit(1); });
