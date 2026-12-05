// Parameterised CDP driver for MBT: one action per invocation, JSON result.
// Usage: node mbt/cdp.js <token-url> <action> [text]
// actions: probe | new_session | type | send | wait_reply
const { spawn } = require('node:child_process');
const os = require('node:os');
const path = require('node:path');
const fs = require('node:fs');

const url = process.argv[2];
const action = process.argv[3] || 'probe';
const text = process.argv[4] || 'MBT test message';
const chromePath = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const port = 9777;
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'mbt-'));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitFor(fn, t = 20000) {
  const until = Date.now() + t;
  while (Date.now() < until) { try { return await fn(); } catch (e) { await sleep(400); } }
  throw new Error('timeout');
}

(async () => {
  const chrome = spawn(chromePath, [
    '--headless=new', '--disable-gpu', '--window-size=1600,1000',
    `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, '--no-first-run', 'about:blank',
  ], { stdio: 'ignore' });
  const result = { ok: false, action, detail: '' };
  try {
    await waitFor(async () => (await fetch(`http://127.0.0.1:${port}/json/version`)).json());
    const target = await fetch(`http://127.0.0.1:${port}/json/new?${encodeURIComponent(url)}`, { method: 'PUT' }).then((r) => r.json());
    const ws = new WebSocket(target.webSocketDebuggerUrl);
    let id = 0; const pending = new Map();
    const send = (method, params = {}) => new Promise((res, rej) => {
      const mid = ++id; pending.set(mid, { res, rej });
      ws.send(JSON.stringify({ id: mid, method, params }));
    });
    await new Promise((res, rej) => { ws.addEventListener('open', res, { once: true }); ws.addEventListener('error', rej, { once: true }); });
    ws.addEventListener('message', (e) => { const m = JSON.parse(e.data); if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.rej(new Error(m.error.message)) : p.res(m.result); } });
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 1600, height: 1000, deviceScaleFactor: 1, mobile: false });
    await sleep(9000);

    const evalJs = async (expression) => (await send('Runtime.evaluate', { returnByValue: true, expression })).result.value;
    const rect = async (selector) => evalJs(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if(!el) return null; const r = el.getBoundingClientRect(); return {x:r.x+r.width/2, y:r.y+r.height/2}; })()`);
    const click = async (selector) => { const p = await rect(selector); if (!p) return false; await send('Input.dispatchMouseEvent', { type: 'mousePressed', x: p.x, y: p.y, button: 'left', clickCount: 1 }); await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: p.x, y: p.y, button: 'left', clickCount: 1 }); return true; };

    if (action === 'probe') {
      const info = await evalJs(`(() => ({ body: document.body.innerText.slice(0, 400), hasComposer: !!document.querySelector('.GRgSLq_input'), composerText: (document.querySelector('.GRgSLq_input')?.innerText || '').trim() }))()`);
      result.ok = info.hasComposer;
      result.detail = 'composer: ' + (info.hasComposer ? 'present' : 'missing') + ' | body: ' + info.body.slice(0, 120).replace(/\s+/g, ' ');
    } else if (action === 'new_session') {
      const clicked = await click('.wtg9ga_newSession');
      await sleep(2500);
      const info = await evalJs(`(() => ({ hasComposer: !!document.querySelector('.GRgSLq_input'), composerText: (document.querySelector('.GRgSLq_input')?.innerText || '').trim() }))()`);
      result.ok = clicked && info.hasComposer && info.composerText === '';
      result.detail = 'clicked=' + clicked + ' composerEmpty=' + (info.composerText === '');
    } else if (action === 'type') {
      const typed = await evalJs(`(() => { const el = document.querySelector('.GRgSLq_input'); if(!el) return false; el.focus(); el.textContent = ${JSON.stringify(text)}; el.dispatchEvent(new InputEvent('input', {bubbles:true, data:${JSON.stringify(text)}, inputType:'insertText'})); return true; })()`);
      await sleep(400);
      const info = await evalJs(`(() => ({ t: (document.querySelector('.GRgSLq_input')?.innerText || '').trim() }))()`);
      result.ok = typed && info.t === text;
      result.detail = 'composerText=' + JSON.stringify(info.t);
    } else if (action === 'send') {
      const clicked = await click('.GRgSLq_primary');
      await sleep(2000);
      result.ok = clicked;
      result.detail = 'sendClicked=' + clicked;
    } else if (action === 'wait_reply') {
      await sleep(9000);
      const info = await evalJs(`(() => ({ body: document.body.innerText.slice(0, 1500) }))()`);
      result.ok = info.body.includes(text);
      result.detail = 'echoOfUserMsg=' + info.body.includes(text);
    }
    if (action === 'sequence') {
      // one coherent browser session: new_session -> type -> send -> wait_reply
      const results = [];
      const clicked = await click('.wtg9ga_newSession');
      await sleep(2500);
      let info = await evalJs(`(() => ({ has: !!document.querySelector('.GRgSLq_input'), t: (document.querySelector('.GRgSLq_input')?.innerText || '').trim() }))()`);
      results.push({ id: 'new_session', ok: clicked && info.has && info.t === '', detail: 'clicked=' + clicked + ' composerEmpty=' + (info.t === '') });

      const typed = await evalJs(`(() => { const el = document.querySelector('.GRgSLq_input'); if(!el) return false; el.focus(); el.textContent = ${JSON.stringify(text)}; el.dispatchEvent(new InputEvent('input', {bubbles:true, data:${JSON.stringify(text)}, inputType:'insertText'})); return true; })()`);
      await sleep(400);
      info = await evalJs(`(() => ({ t: (document.querySelector('.GRgSLq_input')?.innerText || '').trim() }))()`);
      results.push({ id: 'type', ok: typed && info.t === text, detail: 'composerText=' + JSON.stringify(info.t) });

      const sent = await click('.GRgSLq_primary');
      await sleep(2000);
      results.push({ id: 'send', ok: sent, detail: 'sendClicked=' + sent });

      await sleep(9000);
      info = await evalJs(`(() => ({ body: document.body.innerText.slice(0, 1500) }))()`);
      results.push({ id: 'reply', ok: info.body.includes(text), detail: 'echoOfUserMsg=' + info.body.includes(text) });

      console.log(JSON.stringify(results));
      ws.close();
      return;
    }

    console.log(JSON.stringify(result));
    ws.close();
  } catch (err) {
    result.detail = String(err && err.message || err);
    console.log(JSON.stringify(result));
    process.exitCode = 1;
  } finally { chrome.kill(); }
})();
