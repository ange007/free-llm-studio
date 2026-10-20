const fs = require('fs');
const path = require('path');

const OLD = `# Межа памʼяті тут, а не через \`docker update\`: та тримається на контейнері й зникає разом із
    # ним при перестворенні. Стеля щедра - сенс у тому, щоб винний упав сам, а не виштовхав
    # місток і canvas у своп.`;

const NEW = `# The memory limit lives here, not in \`docker update\`: that one is attached to the container and
    # disappears with it when the container is recreated. The ceiling is generous — the point is that
    # the guilty container falls over itself instead of pushing the bridge and canvas into swap.`;

const skip = new Set(['.git', 'node_modules', '__pycache__', 'attic']);
let hits = 0;

(function walk(dir) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (skip.has(entry.name)) continue;
    const p = path.join(dir, entry.name);
    if (entry.isDirectory()) { walk(p); continue; }
    if (!/\.ya?ml$/.test(entry.name)) continue;
    const text = fs.readFileSync(p, 'utf8');
    if (!text.includes(OLD)) continue;
    fs.writeFileSync(p, text.split(OLD).join(NEW));
    console.log('rewrote', p);
    hits++;
  }
})(process.argv[2] || '.');

console.log('files changed:', hits);
