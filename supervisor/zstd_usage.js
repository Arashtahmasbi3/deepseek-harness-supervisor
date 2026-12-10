// Aggregate DSH v4 session usage from a zstd-compressed JSONL session.
// Usage: node zstd_usage.js <session.v4.jsonl.zstd>
// Output: {"ok":true,"session":"...","model":"...","steps":N,"toolCalls":N,
//          "tokens":{"input":N,"output":N,"cacheRead":N,"cacheWrite":N,"total":N},
//          "usage":{"method":"incremental","events":N,"unique":N,"partial":false},
//          "lastTime":ms,"bytesIn":N}
//
// DSH v4 reports usage per step: each `assistant/message.data.usage` describes
// that step. The session total is the sum over unique (turn, step) records.
// A cumulative emitter must declare `usageMode: "cumulative"` (or set
// DSH_USAGE_MODE=cumulative); then only the latest record is used.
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
  const out = { text: '', frames: starts.length, decoded: 0, failed: 0, empty: 0 };
  if (starts.length === 0) {
    out.text = zlib.zstdDecompressSync(buffer).toString('utf8');
    out.decoded = 1;
    out.frames = 1;
    if (!out.text) out.empty += 1;
    return out;
  }
  for (let i = 0; i < starts.length; i += 1) {
    const begin = starts[i];
    const end = i + 1 < starts.length ? starts[i + 1] : buffer.length;
    try {
      const part = zlib.zstdDecompressSync(buffer.subarray(begin, end)).toString('utf8');
      out.text += part;
      out.decoded += 1;
      if (!part && end - begin > 4) out.empty += 1;
    } catch (err) {
      // A session being written may have a partial final frame; keep what parsed.
      out.failed += 1;
    }
  }
  return out;
}

function num(value) {
  const n = Number(value || 0);
  return Number.isFinite(n) ? n : 0;
}

function normalise(usage) {
  usage = usage || {};
  const inputTokens = num(usage.inputTokens ?? usage.input_tokens ?? usage.input);
  const outputTokens = num(usage.outputTokens ?? usage.output_tokens ?? usage.output);
  const cacheRead = num(usage.cacheReadTokens ?? usage.cache_read_tokens ?? usage.cache_read);
  const cacheWrite = num(usage.cacheWriteTokens ?? usage.cache_write_tokens ?? usage.cache_write);
  let total = num(usage.totalTokens ?? usage.total_tokens ?? usage.total);
  if (!total) total = inputTokens + outputTokens + cacheRead + cacheWrite;
  return { input: inputTokens, output: outputTokens, cacheRead, cacheWrite, total };
}

function modeOf(event) {
  const data = event.data || {};
  const usage = data.usage || {};
  const value = usage.usageMode || usage.usage_mode || data.usageMode || data.usage_mode;
  if (value === 'cumulative' || value === 'incremental') return value;
  if (usage.cumulative === true) return 'cumulative';
  return '';
}

try {
  const buffer = fs.readFileSync(input);
  const decoded = decodedText(buffer);
  const out = {
    ok: true,
    session: '',
    model: '',
    provider: '',
    steps: 0,
    toolCalls: 0,
    tokens: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 },
    usage: {
      method: 'incremental',
      events: 0,
      unique: 0,
      partial: decoded.failed > 0,
      uncertain: decoded.failed > 0,
      frames: decoded.frames,
      decoded: decoded.decoded,
      failed: decoded.failed,
    },
    lastTime: 0,
    bytesIn: buffer.length,
  };

  const records = new Map();
  let order = 0;
  let declared = '';
  let lines = 0;
  let parseErrors = 0;
  for (const line of decoded.text.split('\n')) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    let event;
    try {
      event = JSON.parse(trimmed);
    } catch (err) {
      parseErrors += 1;
      continue;
    }
    lines += 1;
    const data = event.data || {};
    if (event.type === 'session') {
      out.session = String(data.id || event.sessionId || event.id || out.session);
    }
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
        const key = (data.turn !== undefined && data.step !== undefined)
          ? `t${data.turn}:s${data.step}`
          : (event.seq !== undefined ? `seq:${event.seq}` : `idx:${order}`);
        records.set(key, { order, usage: normalise(usage) });
        order += 1;
        out.usage.events += 1;
        const mode = modeOf(event);
        if (mode) declared = mode;
      }
      if (typeof data.time === 'number' && data.time > out.lastTime) out.lastTime = data.time;
    }
    if (typeof event.time === 'number' && event.time > out.lastTime) out.lastTime = event.time;
  }

  const requested = (process.env.DSH_USAGE_MODE || 'auto').toLowerCase();
  const method = requested === 'cumulative' || requested === 'incremental'
    ? requested
    : (declared === 'cumulative' ? 'cumulative' : 'incremental');
  out.usage.method = method;
  out.usage.unique = records.size;

  if (method === 'cumulative') {
    let latest = null;
    for (const record of records.values()) {
      if (!latest || record.order > latest.order) latest = record;
    }
    if (latest) out.tokens = { ...latest.usage };
  } else {
    for (const record of records.values()) {
      out.tokens.input += record.usage.input;
      out.tokens.output += record.usage.output;
      out.tokens.cacheRead += record.usage.cacheRead;
      out.tokens.cacheWrite += record.usage.cacheWrite;
      out.tokens.total += record.usage.total;
    }
  }
  // A partial session means a frame could not be decoded or the last line is
  // incomplete: the totals are a lower bound, not zero, and must be marked.
  out.usage.parse_errors = parseErrors;
  out.usage.empty_frames = decoded.empty;
  if (decoded.failed || decoded.empty || parseErrors || (decoded.text && !decoded.text.endsWith('\n'))) {
    out.usage.partial = true;
  }
  if (out.usage.partial) out.usage.uncertain = true;
  out.lines = lines;
  process.stdout.write(JSON.stringify(out));
} catch (err) {
  process.stdout.write(JSON.stringify({ ok: false, error: String(err && err.message || err) }));
}
