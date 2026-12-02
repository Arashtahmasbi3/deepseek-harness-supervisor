const fs = require('node:fs');
const path = require('node:path');
const p = path.join(process.env.APPDATA, 'AI Desktop', 'custom-providers.json');
const raw = fs.readFileSync(p, 'utf8');
const data = JSON.parse(raw);
const ok = (data.providers || []).filter(
  (e) => e && e.id && e.label && e.baseUrl && e.model
);
console.log(JSON.stringify({
  version: data.version,
  total: (data.providers || []).length,
  valid: ok.map((e) => `${e.id} -> ${e.baseUrl} (${e.model})`),
}));
