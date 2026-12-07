// Set the DeepSeek API key through the app's own preload bridge.
// The key is read from DEEPSEEK_KEY and is never printed.
const port = process.env.CDP_PORT || '9223';
const key = process.env.DEEPSEEK_KEY || '';

if (!key) {
  console.log(JSON.stringify({ ok: false, error: 'DEEPSEEK_KEY is empty' }));
  process.exit(2);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function targets() {
  const res = await fetch(`http://127.0.0.1:${port}/json`);
  if (!res.ok) throw new Error(`CDP HTTP ${res.status}`);
  return res.json();
}

(async () => {
  let page = null;
  for (let i = 0; i < 60; i += 1) {
    try {
      const list = await targets();
      page = list.find((item) => item.type === 'page' && item.webSocketDebuggerUrl);
      if (page) break;
    } catch (err) {
      // app still starting
    }
    await sleep(500);
  }
  if (!page) {
    console.log(JSON.stringify({ ok: false, error: 'no CDP page target' }));
    process.exit(1);
  }

  const ws = new WebSocket(page.webSocketDebuggerUrl);
  let id = 0;
  const pending = new Map();
  const send = (method, params = {}) =>
    new Promise((resolve, reject) => {
      const mid = ++id;
      pending.set(mid, { resolve, reject });
      ws.send(JSON.stringify({ id: mid, method, params }));
    });

  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve, { once: true });
    ws.addEventListener('error', reject, { once: true });
  });
  ws.addEventListener('message', (event) => {
    const msg = JSON.parse(event.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
    }
  });

  await send('Runtime.enable');
  const expression = `(async () => {
    if (!window.api || !window.api.settings || !window.api.settings.setApiKey) {
      return { ok: false, error: 'preload settings API unavailable' };
    }
    const key = ${JSON.stringify(key)};
    const saved = await window.api.settings.setApiKey('deepseek', key);
    const active = await window.api.settings.setActiveProvider('deepseek');
    return {
      ok: true,
      activeProvider: active.activeProvider,
      hasKey: Boolean(active.providers && active.providers.deepseek && active.providers.deepseek.hasApiKey),
      keyCount: (active.providers && active.providers.deepseek && active.providers.deepseek.keyCount) || 0,
      model: (active.providers && active.providers.deepseek && active.providers.deepseek.model) || '',
      savedActive: saved.activeProvider
    };
  })()`;
  const result = await send('Runtime.evaluate', {
    expression,
    awaitPromise: true,
    returnByValue: true,
    userGesture: true,
  });
  const value = result && result.result ? result.result.value : null;
  console.log(JSON.stringify(value || { ok: false, error: 'empty evaluate result' }));
  ws.close();
  process.exit(value && value.ok ? 0 : 1);
})().catch((err) => {
  console.log(JSON.stringify({ ok: false, error: String(err && err.message || err) }));
  process.exit(1);
});
