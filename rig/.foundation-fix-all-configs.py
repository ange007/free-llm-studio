# -*- coding: utf-8 -*-
"""The same dead path is in all four @foundation test configs, so all four suites were silent.

`base-state/vitest.config.ts` computed `path.resolve(__dirname, '../../kontrl')`, which was right until
`@foundation` moved into `libs/` and then pointed at `Domains/libs/kontrl` - a directory that does not
exist. Every package alias resolved to nothing and three of four spec files collected zero tests. Fixing
that (plus a bare `'@'` alias that swallowed `@casl/ability`, a missing `Vue.use(VueI18n)`, and one test
that described behaviour the store does not have) took base-state from `Tests 1 passed (1)` to
`Tests 25 passed (25)`.

Measured afterwards: `theme-core`, `app-kernel` and `app-widgets` each carry the same `../../kontrl` line
and hold 5, 3 and 5 spec files. So the same fix is applied to each, and each suite is then run to see what
it actually says - which is the point of the task: "a run that works without an application".

The reference application is found by walking up, and a miss **throws**: a dead alias is silent, and
silence is what hid four suites.
"""
import io
import os
import re
import subprocess

ROOT = "/opt/data/cloud/mega/Domains/libs/@foundation"
PACKAGES = ("theme-core", "app-kernel", "app-widgets")

WALK = """(() => {
    let here = __dirname;
    for (let up = 0; up < 6; up += 1) {
        const candidate = path.resolve(here, 'kontrl');
        if (fs.existsSync(path.join(candidate, 'node_modules'))) {
            return candidate;
        }
        here = path.dirname(here);
    }
    throw new Error('this package borrows its peer packages from the reference application, and no '
        + 'directory above ' + __dirname + ' contains kontrl/node_modules - run the app install first');
})()"""

for name in PACKAGES:
    path = os.path.join(ROOT, name, "vitest.config.ts")
    if not os.path.exists(path):
        print("  %-12s no vitest config" % name)
        continue
    text = io.open(path, encoding="utf-8").read()
    if "borrows its peer packages from the reference application" in text:
        print("  %-12s already walks up" % name)
        continue
    fresh, count = re.subn(r"path\.resolve\(__dirname,\s*'\.\./\.\./kontrl'\)", WALK, text)
    if not count:
        print("  %-12s the kontrl path is written differently - left alone" % name)
        continue
    # A bare '@' string alias matches every scoped package, so `@casl/ability` becomes `<src>casl/ability`.
    fresh = re.sub(r"\{\s*find:\s*'@',\s*replacement:\s*([^}]+?)\s*\}",
                   r"{ find: /^@\\//, replacement: `${\1}/` }", fresh)
    if "import fs from 'node:fs';" not in fresh:
        fresh = fresh.replace("import path from 'node:path';",
                              "import fs from 'node:fs';\nimport path from 'node:path';", 1)
    io.open(path + ".bak-kontrlpath", "w", encoding="utf-8").write(text)
    io.open(path, "w", encoding="utf-8", newline="\n").write(fresh)
    print("  %-12s the reference application is found by walking up" % name)

print()
for name in PACKAGES + ("base-state",):
    done = subprocess.run(
        ["docker", "run", "--rm", "-v", "/opt/data/cloud/mega/Domains:/workspace",
         "-w", "/workspace/libs/@foundation/" + name, "node:22-slim",
         "sh", "-c", "npx vitest run --reporter=basic 2>&1 | grep -E '^ +(Test Files|Tests) ' | head -2"],
        capture_output=True, text=True, timeout=900)
    lines = [line.strip() for line in (done.stdout or "").split("\n") if line.strip()]
    print("  %-12s %s" % (name, "  |  ".join(lines) or (done.stderr or "no summary")[-90:]))
