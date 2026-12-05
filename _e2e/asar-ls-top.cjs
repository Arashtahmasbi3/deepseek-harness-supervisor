const fs = require('fs');
const d = process.argv[2];
const names = fs.readdirSync(d).sort();
for (const n of names) console.log(n);
