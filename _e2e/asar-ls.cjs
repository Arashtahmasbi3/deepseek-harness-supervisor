const fs = require('fs');
const path = require('path');
const dirs = process.argv.slice(2);

function walk(d, depth, out, maxDepth) {
  if (depth > maxDepth) return;
  let entries;
  try { entries = fs.readdirSync(d, { withFileTypes: true }); }
  catch (e) { out.push(d + '  <ERR ' + (e && e.code) + '>'); return; }
  for (const ent of entries) {
    const p = path.join(d, ent.name);
    if (ent.isDirectory()) walk(p, depth + 1, out, maxDepth);
    else out.push(p);
  }
}

for (const d of dirs) {
  const out = [];
  walk(d, 0, out, 4);
  console.log('===== ' + d + ' =====');
  out.slice(0, 300).forEach(x => console.log(x));
  if (out.length > 300) console.log('... (' + (out.length - 300) + ' more entries)');
  console.log('');
}
