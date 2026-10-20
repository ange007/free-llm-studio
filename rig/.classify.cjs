const fs = require('fs');

const lines = fs.readFileSync(process.argv[2], 'utf8').split('\n');
const cyr = /[А-Яа-яІіЇїЄєҐґ]/;
let comment = 0, other = 0, total = 0;
const buckets = new Map();

lines.forEach((l, i) => {
  if (!cyr.test(l)) return;
  total++;
  const flat = l.trim();
  const kind = flat.startsWith('#') ? 'comment' : 'string-or-docstring';
  if (kind === 'comment') comment++; else other++;
  const block = Math.floor(i / 500) * 500;
  buckets.set(block, (buckets.get(block) || 0) + 1);
});

console.log('lines with cyrillic:', total, '| comments:', comment, '| other:', other);
console.log('by 500-line block:');
for (const [b, n] of [...buckets].sort((a, b) => a[0] - b[0])) console.log('  ', b + 1, '-', b + 500, ':', n);
