// Aggregate DSH session usage from a zstd-compressed v4 JSONL session.
// Usage: node zstd_usage.js <session.v4.jsonl.zstd>
// Output: {"ok":true,"session":"...","model":"...","steps":N,"toolCalls":N,
//          "tokens":{"input":N,"output":N,"cacheRead":N,"cacheWrite":N,"total":N},
//          "lastTime":ms,"bytesIn":N}
const fs = require('node:fs');
const zlib = require('node:zlib');

const input = process.argv[2];
const MAGIC = Buffer.from([0x28, 0xb5, 0x2f, 0xfd]);

function frames(buffer) {
  const starts = [];
  let index = buffer.indexOf(MAGIC, 0);
  while (index !== -1) {
    starts.push(index);
    index = buffer.indexOf(MAGIC, index + 4);
  }
  return starts;
}

function decodedText(buffer) {
  const starts = frames(buffer);
  if (starts.length === 0) {
    return zlib.zstdDecompressSync(buffer).toString('utf8');
  }
  let text = '';
  for (let i = 0; i < starts.length; i += 1) {
    const begin = starts[i];
    const end = i + 1 < starts.length ? starts[i + 1] : buffer.length;
    try {
      text += zlib.zstdDecompressSync(buffer.subarray(begin, end)).toString('utf8');
    } catch (err) {
      // A session being written may have a partial final frame; keep what parsed.
    }
  }
  return text;
}

try {
  const buffer = fs.readFileSync(input);
  const text = decodedText(buffer);
  const out = {
    ok: true,
    session: '',
    model: '',
    provider: '',
    steps: 0,
    toolCalls: 0,
    tokens: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 },
    lastTime: 0,
    bytesIn: buffer.length,
  };
  let lines = 0;
  for (const line of text.split('\n')) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    let event;
    try {
      event = JSON.parse(trimmed);
    } catch (err) {
      continue;
    }
    lines += 1;
    const data = event.data || {};
    if (event.type === 'session') out.session = String(data.id || event.id || out.session);
    if (event.type === 'step/start') out.steps += 1;
    if (event.type === 'tool/call') out.toolCalls += 1;
    if (event.type === 'request/header') {
      const cfg = data.header && data.header.config;
      if (cfg) {
        out.model = String(cfg.model || out.model);
        out.provider = String(cfg.provider || out.provider);
      }
    }
    if (event.type === 'model/selection' && data.model) out.model = String(data.model);
    if (event.type === 'assistant/message') {
      const usage = data.usage;
      if (usage) {
        out.tokens.input += Number(usage.inputTokens || 0);
        out.tokens.output += Number(usage.outputTokens || 0);
        out.tokens.cacheRead += Number(usage.cacheReadTokens || 0);
        out.tokens.cacheWrite += Number(usage.cacheWriteTokens || 0);
        out.tokens.total += Number(usage.totalTokens || 0);
      }
      if (typeof data.time === 'number' && data.time > out.lastTime) out.lastTime = data.time;
    }
    if (typeof event.time === 'number' && event.time > out.lastTime) out.lastTime = event.time;
  }
  out.lines = lines;
  process.stdout.write(JSON.stringify(out));
} catch (err) {
  process.stdout.write(JSON.stringify({ ok: false, error: String(err && err.message || err) }));
}
