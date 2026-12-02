const fs = require('node:fs');
const path = require('node:path');

const base = process.argv[2];
const needle = (process.argv[3] || 'token').toLowerCase();
const maxFiles = 400;
const maxHits = 40;

let scanned = 0;
let hits = 0;

function walk(dir, depth) {
  if (depth > 6 || scanned > maxFiles || hits >= maxHits) return;
  let items;
  try {
    items = fs.readdirSync(dir, { withFileTypes: true });
  } catch (e) {
    return;
  }
  for (const item of items) {
    if (scanned > maxFiles || hits >= maxHits) return;
    const full = path.join(dir, item.name);
    if (item.isDirectory()) {
      if (item.name === 'node_modules' || item.name === '.git') continue;
      walk(full, depth + 1);
      continue;
    }
    if (!/readme|\.md$/i.test(item.name)) continue;
    let stat;
    try {
      stat = fs.statSync(full);
    } catch (e) {
      continue;
    }
    if (stat.size > 120000) continue;
    scanned += 1;
    let text;
    try {
      text = fs.readFileSync(full, 'utf8');
    } catch (e) {
      continue;
    }
    const lines = text.split('\n');
    lines.forEach((line, index) => {
      if (hits >= maxHits) return;
      if (line.toLowerCase().includes(needle)) {
        hits += 1;
        console.log(full + ':' + (index + 1) + ': ' + line.trim().slice(0, 160));
      }
    });
  }
}

walk(base, 0);
console.log('--- scanned ' + scanned + ' files, ' + hits + ' hits ---');
