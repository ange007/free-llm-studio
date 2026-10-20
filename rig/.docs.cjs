// Dump the lines of a Python file that are documentation (comments and docstrings) and contain Cyrillic.
// Runtime strings are left alone: their audience is the owner's Telegram chat, not a reader of the code.
const fs = require('fs');

const lines = fs.readFileSync(process.argv[2], 'utf8').split('\n');
const from = Number(process.argv[3] || 1);
const to = Number(process.argv[4] || lines.length);
const cyr = /[А-Яа-яІіЇїЄєҐґ]/;

let inDoc = false;
let quote = '';
const out = [];

lines.forEach((line, i) => {
  const n = i + 1;
  const flat = line.trim();
  let isDoc = inDoc;

  if (!inDoc) {
    const m = flat.match(/^[rbfu]*("""|''')/);
    if (m) {
      quote = m[1];
      const rest = flat.slice(flat.indexOf(quote) + 3);
      isDoc = true;
      if (!rest.includes(quote)) inDoc = true;
    }
  } else if (flat.includes(quote)) {
    inDoc = false;
  }

  if (n < from || n > to) return;
  if (!cyr.test(line)) return;
  if (flat.startsWith('#') || isDoc) out.push(n + '|' + line);
});

console.log(out.join('\n'));
console.log('--- documentation lines with cyrillic in this window:', out.length);
