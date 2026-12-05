const { chromium } = require('playwright-core');
const TOKEN_URL = 'http://127.0.0.1:6321/?token=_SHC2IQu0qLZpn7PjUjjjgShqsLWj6-eU1wlG0EMpFk';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();

  // capture full headers of one /api request
  let captured = null;
  page.on('request', r => {
    if (!captured && /\/api\/session\/list/.test(r.url())) {
      captured = { url: r.url(), headers: r.allHeaders() };
    }
  });

  await page.goto(TOKEN_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(4000);

  console.log('=== captured /api/session/list full headers ===');
  console.log(JSON.stringify(captured, null, 2));

  console.log('\n=== context.cookies() ===');
  console.log(JSON.stringify(await context.cookies(), null, 2));

  const storage = await page.evaluate(() => {
    const out = { cookie: document.cookie, localStorage: {}, sessionStorage: {} };
    for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); out.localStorage[k] = (localStorage.getItem(k) || '').slice(0, 120); }
    for (let i = 0; i < sessionStorage.length; i++) { const k = sessionStorage.key(i); out.sessionStorage[k] = (sessionStorage.getItem(k) || '').slice(0, 120); }
    return out;
  });
  console.log('\n=== document.cookie ===\n' + JSON.stringify(storage.cookie));
  console.log('\n=== localStorage ===\n' + JSON.stringify(storage.localStorage, null, 2));
  console.log('\n=== sessionStorage ===\n' + JSON.stringify(storage.sessionStorage, null, 2));

  await browser.close();
})();
