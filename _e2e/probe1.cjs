const { chromium } = require('playwright-core');

const TOKEN_URL = 'http://127.0.0.1:6321/?token=_SHC2IQu0qLZpn7PjUjjjgShqsLWj6-eU1wlG0EMpFk';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const OUT = 'C:\\Users\\Arash\\Desktop\\ollama otumasion\\_e2e';

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'en-US' });
  const page = await context.newPage();

  const consoleMsgs = [];
  const pageErrors = [];
  const failedReqs = [];
  const apiReqs = [];
  page.on('console', m => consoleMsgs.push(`[${m.type()}] ${m.text()}`));
  page.on('pageerror', e => pageErrors.push(e.message));
  page.on('requestfailed', r => failedReqs.push(`${r.method()} ${r.url()} -> ${(r.failure() && r.failure().errorText) || 'unknown'}`));
  page.on('request', r => { if (/\/api\//.test(r.url())) apiReqs.push(`${r.method()} ${r.url()}`); });

  let status;
  try {
    const resp = await page.goto(TOKEN_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
    status = resp.status();
  } catch (e) {
    console.log('GOTO ERROR:', e.message);
    await browser.close();
    process.exit(2);
  }
  console.log('GOTO status:', status);
  await page.waitForTimeout(5000);

  console.log('TITLE:', await page.title());
  console.log('URL:', page.url());

  const info = await page.evaluate(() => {
    const boot = globalThis.__DSH_BOOT__;
    return {
      hasBoot: !!boot,
      bootType: typeof boot,
      bootKeys: boot ? Object.keys(boot) : [],
      bodyText: (document.body.innerText || '').slice(0, 2500),
      inputCount: document.querySelectorAll('textarea, [contenteditable="true"]').length,
      buttonTexts: Array.from(document.querySelectorAll('button')).slice(0, 40).map(b => (b.innerText || b.getAttribute('aria-label') || '').trim()).filter(Boolean),
    };
  });
  console.log('\n=== BOOT ===');
  console.log('hasBoot:', info.hasBoot, 'type:', info.bootType);
  console.log('bootKeys:', JSON.stringify(info.bootKeys));
  console.log('\n=== BODY TEXT ===\n' + info.bodyText);
  console.log('\n=== INPUT COUNT ===', info.inputCount);
  console.log('\n=== BUTTONS ===\n' + JSON.stringify(info.buttonTexts, null, 2));

  await page.screenshot({ path: OUT + '\\shot-home.png', fullPage: false });

  console.log('\n=== API REQUESTS ===\n' + apiReqs.join('\n'));
  console.log('\n=== CONSOLE (' + consoleMsgs.length + ') ===\n' + consoleMsgs.slice(0, 100).join('\n'));
  console.log('\n=== PAGE ERRORS (' + pageErrors.length + ') ===\n' + pageErrors.join('\n'));
  console.log('\n=== FAILED REQUESTS (' + failedReqs.length + ') ===\n' + failedReqs.join('\n'));

  await browser.close();
})();
