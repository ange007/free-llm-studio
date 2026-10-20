const fs = require('fs');

const table = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));

for (const [file, rows] of Object.entries(table)) {
  const lines = fs.readFileSync(file, 'utf8').split('\n');
  let changed = 0;
  const skipped = [];
  for (const [ln, text] of rows) {
    const i = ln - 1;
    if (!/[А-Яа-яІіЇїЄєҐґ]/.test(lines[i] || '')) { skipped.push(ln); continue; }
    lines[i] = text;
    changed++;
  }
  fs.writeFileSync(file, lines.join('\n'));
  const left = lines.filter(l => /[А-Яа-яІіЇїЄєҐґ]/.test(l)).length;
  console.log(file, '| replaced', changed, '| skipped', skipped.join(',') || '-', '| left', left);
}
