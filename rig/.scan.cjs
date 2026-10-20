const fs = require('fs');
const path = require('path');

const skip = new Set(['.git', 'node_modules', '.venv', '__pycache__', '.worktrees']);
const out = [];

(function walk(dir) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (skip.has(entry.name)) continue;
    const p = path.join(dir, entry.name);
    if (entry.isDirectory()) { walk(p); continue; }
    let stat;
    try { stat = fs.statSync(p); } catch { continue; }
    if (stat.size > 3000000) continue;
    let text;
    try { text = fs.readFileSync(p, 'utf8'); } catch { continue; }
    const hits = text.match(/[А-Яа-яІіЇїЄєҐґ]/g);
    if (hits) out.push([hits.length, p.split(path.sep).join('/')]);
  }
})(process.argv[2] || '.');

out.sort((a, b) => b[0] - a[0]);
console.log('files:', out.length, 'cyrillic chars:', out.reduce((s, x) => s + x[0], 0));
for (const [n, p] of out.slice(0, 50)) console.log(String(n).padStart(7), p);
