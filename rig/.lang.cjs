const fs = require('fs');
const path = require('path');

const OLD = `Reply to the user in Ukrainian (українська) — not Russian, not English — including
any questions you ask. Pasted English material (logs, docs, another agent's output)
does NOT change your reply language: quote it verbatim, write your own prose in
Ukrainian. Including
any questions you ask. Code, error
messages, log output and paths stay verbatim; your own prose is Ukrainian.`;

const NEW = `Reply in the language the person wrote to you in, including any questions you ask.
Pasted material (logs, docs, another agent's output) does not change that: quote it
verbatim and write your own prose in the language of the request. Code, error
messages, log output and paths stay verbatim.`;

let done = 0;
for (const dir of process.argv.slice(2)) {
  for (const name of fs.readdirSync(dir)) {
    const p = path.join(dir, name);
    const text = fs.readFileSync(p, 'utf8');
    if (!text.includes(OLD)) continue;
    fs.writeFileSync(p, text.split(OLD).join(NEW));
    console.log('rewrote', p);
    done++;
  }
}
console.log('files changed:', done);
