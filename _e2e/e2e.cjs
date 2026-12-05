const { chromium } = require('playwright-core');
const fs = require('fs');
const path = require('path');

const TOKEN_URL = 'http://127.0.0.1:6321/?token=_SHC2IQu0qLZpn7PjUjjjgShqsLWj6-eU1wlG0EMpFk';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const OUT = 'C:\\Users\\Arash\\Desktop\\ollama otumasion\\_e2e';
const SHOTS = path.join(OUT, 'shots');
fs.mkdirSync(SHOTS, { recursive: true });

const results = [];
let consoleErrors = [];
let pageErrors = [];
let failedReqs = [];

function snapshot(name) { return path.join(SHOTS, name); }

async function run() {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'en-US' });
  const page = await context.newPage();

  page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') consoleErrors.push(`[${m.type()}] ${m.text()}`); });
  page.on('pageerror', e => pageErrors.push(e.message));
  page.on('requestfailed', r => failedReqs.push(`${r.method()} ${r.url()} -> ${(r.failure() && r.failure().errorText) || '?'}`));

  async function test(name, fn) {
    const before = consoleErrors.length;
    const r = { name, status: 'PASS', details: [], consoleErrors: [] };
    try {
      await fn(page, r);
    } catch (e) {
      r.status = 'FAIL';
      r.details.push('EXCEPTION: ' + (e.message || e));
    }
    r.consoleErrors = consoleErrors.slice(before);
    results.push(r);
    console.log(`[${r.status}] ${name}`);
    if (r.details.length) console.log('      ' + r.details.join(' | '));
    if (r.consoleErrors.length) console.log('      console: ' + r.consoleErrors.join(' || '));
  }

  // 1. Bootstrap
  await test('01_bootstrap', async (page, r) => {
    const resp = await page.goto(TOKEN_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
    r.details.push('goto=' + resp.status());
    await page.waitForTimeout(4000);
    const title = await page.title();
    r.details.push('title=' + title);
    const input = page.locator('[contenteditable="true"]');
    if (await input.count() === 0) throw new Error('chat input not found');
    r.details.push('chatInput=present');
    if (pageErrors.length) throw new Error('pageErrors: ' + pageErrors.join('; '));
    await page.screenshot({ path: snapshot('01-bootstrap.png') });
  });

  // 2. Sidebar / session list
  await test('02_sessionList', async (page, r) => {
    const body = await page.evaluate(() => document.body.innerText);
    ['New Session', 'Workspaces', 'Plugins', 'Signed in to DeepSeek'].forEach(t => {
      if (!body.includes(t)) throw new Error('missing text: ' + t);
    });
    r.details.push('sidebar text present');
    await page.screenshot({ path: snapshot('02-session-list.png') });
  });

  // 3. New session
  await test('03_newSession', async (page, r) => {
    const before = await page.evaluate(() => document.querySelectorAll('button').length);
    // The main "New Session" button (first one in sidebar top)
    const nb = page.getByRole('button', { name: /^New Session/i }).first();
    await nb.click();
    await page.waitForTimeout(1500);
    const body = await page.evaluate(() => document.body.innerText);
    r.details.push('clicked New Session; body still has input: ' + body.includes('Describe what you want'));
    // Check a session got created (hard to assert without session count; just log URL)
    r.details.push('url=' + page.url());
    await page.screenshot({ path: snapshot('03-new-session.png') });
  });

  // 4. Search sessions
  await test('04_searchSessions', async (page, r) => {
    const s = page.getByPlaceholder('Search session names');
    if (await s.count() === 0) { r.details.push('search input not found'); return; }
    await s.fill('سلام');
    await page.waitForTimeout(800);
    const vis = await page.evaluate(() => document.body.innerText);
    r.details.push('search="سلام"; has match text: ' + (vis.includes('سلام')));
    await s.fill('');
    await page.waitForTimeout(300);
  });

  // 5. Theme toggle (look for a button with sun/moon aria or title)
  await test('05_themeToggle', async (page, r) => {
    const before = await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme);
    // find theme button: try common labels
    let toggled = false;
    for (const sel of [
      'button[aria-label*="theme" i]', 'button[aria-label*="dark" i]', 'button[aria-label*="light" i]',
      'button[title*="theme" i]', 'button[title*="dark" i]', 'button[title*="light" i]'
    ]) {
      const b = page.locator(sel).first();
      if (await b.count()) { await b.click(); toggled = true; break; }
    }
    await page.waitForTimeout(600);
    const after = await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme);
    r.details.push(`themeToggleFound=${toggled}; scheme ${before} -> ${after}`);
    if (toggled && before === after) r.details.push('WARN: toggle clicked but scheme unchanged');
    if (!toggled) r.details.push('INFO: no theme toggle button found by aria/title; checking settings later');
    await page.screenshot({ path: snapshot('05-theme.png') });
  });

  // 6. Settings panel
  await test('06_settingsPanel', async (page, r) => {
    // Try "More" or a settings button
    let opened = false;
    for (const name of [/settings/i, /more/i]) {
      const b = page.getByRole('button', { name }).first();
      if (await b.count()) { await b.click(); opened = true; break; }
    }
    await page.waitForTimeout(1000);
    const dialog = await page.evaluate(() => {
      const d = document.querySelector('[role="dialog"]');
      if (!d) return null;
      return (d.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 600);
    });
    r.details.push('settingsOpened=' + opened + '; dialog=' + (dialog ? JSON.stringify(dialog) : 'none'));
    await page.screenshot({ path: snapshot('06-settings.png') });
    // close dialog if open
    const esc = await page.keyboard.press('Escape');
    await page.waitForTimeout(400);
  });

  // 7. Model selector
  await test('07_modelSelector', async (page, r) => {
    // Model selector shows "DeepSeek-V4.1-Flash" text; click it
    const m = page.getByText(/DeepSeek/i).last();
    await m.click().catch(() => {});
    await page.waitForTimeout(800);
    const menu = await page.evaluate(() => {
      const d = document.querySelector('[role="menu"], [role="listbox"]');
      return d ? (d.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 500) : null;
    });
    r.details.push('modelMenu=' + (menu ? JSON.stringify(menu) : 'none'));
    await page.screenshot({ path: snapshot('07-model.png') });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
  });

  // 8. Empty message send
  await test('08_emptySend', async (page, r) => {
    const input = page.locator('[contenteditable="true"]').first();
    await input.click();
    await input.pressSequentially('   ');
    await page.waitForTimeout(300);
    // find send button state: try to locate a send button
    const sendBtn = page.locator('button[aria-label*="send" i], button[aria-label*="Send" i]').first();
    const sendExists = await sendBtn.count();
    let disabled = null;
    if (sendExists) disabled = await sendBtn.isDisabled().catch(() => null);
    r.details.push('sendButtonExists=' + sendExists + ' disabled=' + disabled);
    // press Enter and check no user bubble appeared
    await page.keyboard.press('Enter');
    await page.waitForTimeout(800);
    const body = await page.evaluate(() => document.body.innerText);
    r.details.push('afterEnterStillEmpty=' + !body.includes('workspace-write'));
    await input.fill('');
  });

  // 9. Send a real message and observe streaming
  await test('09_sendMessage', async (page, r) => {
    const input = page.locator('[contenteditable="true"]').first();
    await input.click();
    await input.pressSequentially('Say exactly: OK');
    await page.waitForTimeout(300);
    const sendBtn = page.locator('button[aria-label*="send" i], button[aria-label*="Send" i]').first();
    if (await sendBtn.count()) { await sendBtn.click(); r.details.push('sent via button'); }
    else { await page.keyboard.press('Enter'); r.details.push('sent via Enter'); }
    // wait for user bubble + streaming
    await page.waitForTimeout(3000);
    const body1 = await page.evaluate(() => document.body.innerText);
    const userMsgShown = body1.includes('Say exactly: OK');
    r.details.push('userMsgShown=' + userMsgShown);
    // capture streaming state
    await page.screenshot({ path: snapshot('09-chat-streaming.png') });
    // wait a bit more
    await page.waitForTimeout(8000);
    const body2 = await page.evaluate(() => document.body.innerText);
    r.details.push('assistantReply=' + body2.includes('OK') + ' (final length ' + body2.length + ')');
    await page.screenshot({ path: snapshot('09-chat-final.png') });
  });

  // 10. Persian RTL message
  await test('10_persianMessage', async (page, r) => {
    const input = page.locator('[contenteditable="true"]').first();
    await input.click();
    await input.pressSequentially('سلام دنیا');
    await page.waitForTimeout(300);
    const sendBtn = page.locator('button[aria-label*="send" i], button[aria-label*="Send" i]').first();
    if (await sendBtn.count()) await sendBtn.click(); else await page.keyboard.press('Enter');
    await page.waitForTimeout(1500);
    const info = await page.evaluate(() => {
      const els = Array.from(document.querySelectorAll('*')).filter(e => e.innerText && e.innerText.includes('سلام دنیا'));
      const el = els[els.length - 1];
      if (!el) return null;
      const cs = getComputedStyle(el);
      return { dir: cs.direction, textAlign: cs.textAlign, found: true };
    });
    r.details.push('persianRender=' + JSON.stringify(info));
    await page.screenshot({ path: snapshot('10-persian.png') });
  });

  // Final audit
  console.log('\n=== FINAL AUDIT ===');
  console.log('pageErrors(' + pageErrors.length + '): ' + pageErrors.join(' || '));
  console.log('failedReqs(' + failedReqs.length + '): ' + failedReqs.join(' || '));
  console.log('consoleErrors total(' + consoleErrors.length + '):');
  consoleErrors.forEach(c => console.log('  ' + c));

  fs.writeFileSync(path.join(OUT, 'results.json'), JSON.stringify({ results, pageErrors, failedReqs, consoleErrors }, null, 2));
  await browser.close();
}

run().catch(e => { console.error('RUN FAILED', e); process.exit(1); });
