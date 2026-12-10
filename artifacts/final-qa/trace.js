const { chromium } = require('../../_e2e/pw/node_modules/playwright-core');
const fs = require('fs');
const path = require('path');
const BASE = process.env.QA_URL || 'http://127.0.0.1:8773';
const OUT = path.resolve(__dirname);
fs.mkdirSync(path.join(OUT, 'traces'), { recursive: true });
(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'fa-IR', acceptDownloads: true });
  await context.tracing.start({ screenshots: true, snapshots: true, sources: true });
  const page = await context.newPage();
  const events = [];
  page.on('console', m => { if (m.type() === 'error') events.push({ type: 'console', text: m.text() }); });
  page.on('pageerror', e => events.push({ type: 'pageerror', text: String(e) }));
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(1200);
  await page.click('a[href="/live"]');
  await page.waitForTimeout(2200);
  await page.selectOption('#project', 'qa-beta'); await page.waitForTimeout(1200);
  await page.click('#pause'); await page.waitForTimeout(500);
  await page.click('#pause'); await page.waitForTimeout(1200);
  const [download] = await Promise.all([page.waitForEvent('download', { timeout: 8000 }),
    page.click('#export-json')]);
  const downloadPath = path.join(OUT, 'downloads', 'trace-journey.json');
  await download.saveAs(downloadPath);
  await context.tracing.stop({ path: path.join(OUT, 'traces', 'main-journey.zip') });
  fs.writeFileSync(path.join(OUT, 'trace-events.json'), JSON.stringify({ events,
    download: { suggested: download.suggestedFilename(), bytes: fs.statSync(downloadPath).size },
    url: page.url() }, null, 2));
  await context.close(); await browser.close();
  console.log(JSON.stringify({ ok: true, trace: 'traces/main-journey.zip',
                               download_bytes: fs.statSync(downloadPath).size,
                               console_errors: events.length }, null, 2));
})().catch(e => { console.error(e.stack || e); process.exit(1); });
