const fs = require('node:fs');
const zlib = require('node:zlib');

const text = fs.readFileSync(process.argv[2]);
const out = zlib.zstdCompressSync(Buffer.from(text));
fs.writeFileSync(process.argv[3], out);
