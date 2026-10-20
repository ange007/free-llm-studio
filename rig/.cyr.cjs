const fs = require('fs');

for (const file of process.argv.slice(2)) {
  const lines = fs.readFileSync(file, 'utf8').split('\n');
  lines.forEach((l, i) => {
    if (/[А-Яа-яІіЇїЄєҐґ]/.test(l)) console.log(file + ':' + (i + 1) + '|' + l);
  });
}
