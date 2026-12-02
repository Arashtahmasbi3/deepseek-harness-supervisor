// CDP probe: open the DSH web UI, list interactive elements and screenshot.
// Usage: node drive.js <token-url> <out.png>
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const url = process.argv[2];
const out = process.argv[3] || 'shot.png';
const chromePath = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const port = 9444;
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'dshdrive-'));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitFor(fn, t = 20000) {
  const until = Date.now() + t;
  while (Date.now() < until) { try { return await fn(); } catch (e) { await sleep(400); } }
  throw new Error('timeout');
}

(async () => {
  const chrome = spawn(chromePath, [
    '--headless=new', '--disable-gpu', '--window-size=1600,1000',
    `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
    '--no-first-run', 'about:blank',
  ], { stdio: 'ignore' });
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
    ws.addEventListener('message', (e) => {
      const m = JSON.parse(e.data);
      if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.rej(new Error(m.error.message)) : p.res(m.result); }
    });
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 1600, height: 1000, deviceScaleFactor: 1, mobile: false });
    await sleep(9000);
    const probe = await send('Runtime.evaluate', { returnByValue: true, expression: `(() => {
      const els = [...document.querySelectorAll('button, input, textarea, a, [role="button"], [contenteditable="true"]')].slice(0, 80).map(el => ({
        tag: el.tagName, id: el.id, cls: (el.className||'').toString().slice(0,60),
        text: (el.innerText||'').replace(/\\s+/g,' ').slice(0,60),
        ph: el.placeholder || '', type: el.type || ''
      }));
      return { title: document.title, url: location.href, bodyHead: document.body.innerText.slice(0, 300), els };
    })()` });
    console.log(JSON.stringify(probe.result.value, null, 2));
    const shot = await send('Page.captureScreenshot', { format: 'png' });
    fs.writeFileSync(out, Buffer.from(shot.data, 'base64'));
    console.log('SHOT', out, fs.statSync(out).size);
    ws.close();
  } catch (err) {
    console.log(JSON.stringify({ error: String(err && err.message || err) }));
    process.exitCode = 1;
  } finally { chrome.kill(); }
})();
