const { chromium } = require('playwright-core');
const TOKEN_URL = 'http://127.0.0.1:6321/?token=_SHC2IQu0qLZpn7PjUjjjgShqsLWj6-eU1wlG0EMpFk';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });

  // capture token mechanism + account responses
  const acct = [];
  page.on('request', r => {
    const u = r.url();
    if (/\/api\/account\//.test(u)) {
      acct.push({ method: r.method(), url: u, headers: r.headers(), postData: r.postData() });
    }
  });
  page.on('response', async r => {
    const u = r.url();
    if (/\/api\/account\//.test(u)) {
      let body = '';
      try { body = await r.text(); } catch {}
      acct.push({ response: true, status: r.status(), url: u, body: body.slice(0, 500) });
    }
  });

  await page.goto(TOKEN_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(5000);

  console.log('=== ACCOUNT API REQUESTS/RESPONSES ===');
  console.log(JSON.stringify(acct, null, 2));

  // token mechanism: check a generic /api request headers (e.g. session/list)
  const sessHdr = [];
  page.on('request', r => {
    if (/\/api\/session\/list/.test(r.url()) && sessHdr.length === 0) {
      sessHdr.push({ url: r.url(), headers: r.headers() });
    }
  });
  // trigger a session/list by reloading? already loaded. just dump what we have.
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(4000);
  if (sessHdr.length) console.log('\n=== SESSION/LIST REQUEST HEADERS ===\n' + JSON.stringify(sessHdr, null, 2));
  else console.log('\n(no session/list captured on reload)');

  // dump all icon buttons with aria-label/title across the page
  const icons = await page.evaluate(() => {
    return Array.from(document.querySelectorAll('button')).map(b => ({
      aria: b.getAttribute('aria-label') || '',
      title: b.getAttribute('title') || '',
      text: (b.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 60),
      svg: !!b.querySelector('svg'),
      cls: (b.className && typeof b.className === 'string') ? b.className.slice(0, 60) : ''
    })).filter(x => x.svg || x.aria || x.title);
  });
  console.log('\n=== ICON BUTTONS ===\n' + JSON.stringify(icons, null, 2));

  await browser.close();
})();
