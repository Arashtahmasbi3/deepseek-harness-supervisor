const { chromium } = require('playwright-core');
const TOKEN_URL = 'http://127.0.0.1:6321/?token=_SHC2IQu0qLZpn7PjUjjjgShqsLWj6-eU1wlG0EMpFk';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, locale: 'en-US' });
  await page.goto(TOKEN_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(4000);

  const dump = await page.evaluate(() => {
    const out = {};
    const q = (s) => Array.from(document.querySelectorAll(s)).map(e => ({
      tag: e.tagName,
      cls: (e.className && typeof e.className === 'string') ? e.className.slice(0, 120) : '',
      text: (e.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 120),
      aria: e.getAttribute('aria-label') || '',
      role: e.getAttribute('role') || '',
      ph: e.getAttribute('placeholder') || '',
      type: e.getAttribute('type') || '',
    }));
    out.textareas = q('textarea');
    out.contenteditables = q('[contenteditable="true"]');
    out.dialogs = q('[role="dialog"]');
    out.tabs = q('[role="tab"]');
    out.tooltips = q('[role="tooltip"]');
    out.buttonsAll = Array.from(document.querySelectorAll('button')).length;
    out.inputs = q('input');
    out.selects = q('select');
    out.menus = q('[role="menu"]');
    out.menuitems = q('[role="menuitem"]');
    out.navs = q('nav');
    out.asides = q('aside');
    out.main = q('main');
    out.headers = q('header');
    // color scheme
    out.colorScheme = getComputedStyle(document.documentElement).colorScheme;
    out.bg = getComputedStyle(document.body).backgroundColor;
    return out;
  });

  console.log(JSON.stringify(dump, null, 2));
  await browser.close();
})();
