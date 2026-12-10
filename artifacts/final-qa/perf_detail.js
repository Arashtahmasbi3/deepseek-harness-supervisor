const { chromium } = require('../../_e2e/pw/node_modules/playwright-core');
const fs = require('fs');
const path = require('path');
const BASE = process.env.QA_URL || 'http://127.0.0.1:8773';
const OUT = path.resolve(__dirname);
(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'fa-IR' });
  const page = await context.newPage();
  await page.addInitScript(() => {
    window.__shifts = [];
    new PerformanceObserver(list => {
      for (const e of list.getEntries()) if (!e.hadRecentInput) {
        window.__shifts.push({ value: e.value, start: e.startTime,
          sources: (e.sources || []).map(s => ({ node: s.node ? (s.node.id || s.node.className || s.node.tagName) : '',
            previous: s.previousRect, current: s.currentRect })) });
      }
    }).observe({ type: 'layout-shift', buffered: true });
  });
  await page.goto(BASE + '/live', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3500);
  const data = await page.evaluate(() => ({ shifts: window.__shifts,
    total: window.__shifts.reduce((n, s) => n + s.value, 0) }));
  fs.writeFileSync(path.join(OUT, 'performance-detail.json'), JSON.stringify(data, null, 2));
  console.log(JSON.stringify({ total: data.total, entries: data.shifts.length,
    top: data.shifts.slice(0, 5) }, null, 2));
  await context.close(); await browser.close();
})().catch(e => { console.error(e.stack || e); process.exit(1); });
