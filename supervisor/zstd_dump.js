const fs = require('node:fs');
const zlib = require('node:zlib');

const input = process.argv[2];
const output = process.argv[3];
const buf = fs.readFileSync(input);

const MAGIC = Buffer.from([0x28, 0xb5, 0x2f, 0xfd]);

function frameStarts(buffer) {
  const starts = [];
  let index = buffer.indexOf(MAGIC, 0);
  while (index !== -1) {
    starts.push(index);
    index = buffer.indexOf(MAGIC, index + 4);
  }
  return starts;
}

const starts = frameStarts(buf);
let text = '';
let decoded = 0;
let failed = 0;

if (starts.length === 0) {
  text = zlib.zstdDecompressSync(buf).toString('utf8');
  decoded = 1;
} else {
  for (let i = 0; i < starts.length; i += 1) {
    const begin = starts[i];
    const end = i + 1 < starts.length ? starts[i + 1] : buf.length;
    try {
      text += zlib.zstdDecompressSync(buf.subarray(begin, end)).toString('utf8');
      decoded += 1;
    } catch (err) {
      failed += 1;
    }
  }
}

fs.writeFileSync(output, text, 'utf8');
console.log(JSON.stringify({ bytesIn: buf.length, frames: starts.length, decoded, failed, bytesOut: text.length }));
