#!/usr/bin/env python3
"""Tell rooms and the implementer sub-agent to validate what they changed before they say "done".

THE MEASUREMENT (2026-09-24, devtools LXC 109)

  * /usr/local/share/oh-skills/01-workspace.md.tmpl md5 b57e03ebd8dcd361de3dc4729e573571 (== the repo's
    devtools-stacks/oh-skills/01-workspace.md.tmpl): its "There is no PHP here" list names every ServerKit
    run tool and no way to merely check a file - the only PHP check a room had was a whole test suite.
  * /root/.openhands-canvas/agents/implementer.md md5 a0af5810e6f059f932a9a7702237d3e4: tools terminal +
    file_editor, lane `snippet` (20000 input tokens), 15 steps; nothing in it can check PHP.
  * validate_code (serverkit-mcp) and POST http://192.168.1.232:8933/validate answer with one OK / FAIL
    line per file (validate-code-in-the-project-runtime, -mcp). A PHP check of 3 files: 0.5 s; a TS file in
    kontrl: 2.7 s; in pie-js: 2.1 s - cheap enough to be a rule, not an option.

WHAT CHANGES

  * the template gains a `validate_code` bullet and a rule under it; `oh-workspace-skill` renders it into
    /root/.openhands-canvas/skills/01-workspace.md and the stored skills snapshot, as it always does;
  * implementer.md gains one paragraph (the curl form - it has no MCP tools). Its frontmatter, hooks and
    the rest of its body belong to the sub-agent pilot and are not touched.

Idempotent (markers `validate_code` / `/validate`). Exits non-zero on a missing anchor, before writing.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SLUG = "validate-code-in-the-project-runtime-skill"
TMPL = Path(os.environ.get("OH_TMPL", "/usr/local/share/oh-skills/01-workspace.md.tmpl"))
IMPL = Path(os.environ.get("OH_IMPL", "/root/.openhands-canvas/agents/implementer.md"))
RENDER = os.environ.get("OH_RENDER", "/usr/local/bin/oh-workspace-skill")
SK_HOST = os.environ.get("SK_MCP_HOST", "192.168.1.232")


def write(path, text):
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".%s.tmp-" % path.name)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    shutil.copystat(path, tmp)
    st = path.stat()
    os.chown(tmp, st.st_uid, st.st_gid)
    bak = path.with_name(path.name + ".bak-" + SLUG)
    if not bak.exists():
        shutil.copy2(path, bak)
    os.replace(tmp, path)


# ------------------------------------------------------------------ 1. the always-on workspace skill
T_ANCHOR = '''- `run_e2e` — the Playwright e2e suite ({{E2E}}), against the app's real running `web`+`app`,'''
T_BLOCK = '''- `validate_code` — check the files you changed, in the project's own runtime: `php -l`,
  `node --check`, `tsc`/`vue-tsc` with the project's tsconfig (errors in the given files only), python,
  `bash -n`, json, yaml. `validate_code("kontrl", ["app/X.php", "resources/js/src/y.ts"], ref="<tree id>")`,
  or absolute paths in your tree; ~0.5 s for PHP, ~3 s for TypeScript. Each line is `OK <file>` or
  `FAIL <file>:<line>:<col>: <message>`
'''
T_RULE_ANCHOR = '''"Cannot verify because there is no PHP" is never the end of a task.'''
T_RULE = '''"Cannot verify because there is no PHP" is never the end of a task. Before you call a change done, run
`validate_code` on every file you changed; a `FAIL` line means it is not done.'''

tmpl = tmpl_orig = TMPL.read_text(encoding="utf-8")
if "`validate_code`" not in tmpl:
    for anchor in (T_ANCHOR, T_RULE_ANCHOR):
        if tmpl.count(anchor) != 1:
            sys.exit("template anchor found %d times, expected 1: %r" % (tmpl.count(anchor), anchor[:60]))
    tmpl = tmpl.replace(T_ANCHOR, T_BLOCK + T_ANCHOR, 1).replace(T_RULE_ANCHOR, T_RULE, 1)
    write(TMPL, tmpl)
    print("%s: template patched" % SLUG)
else:
    print("%s: template already has validate_code" % SLUG)

# ------------------------------------------------------------------ 2. the implementer sub-agent
I_ANCHOR = '''Stop rule: you have 15 steps and a small context.'''
I_BLOCK = '''Before you report `done`, validate every file you changed - this sandbox has no php, and this is the
only syntax check PHP gets here (one step; ~0.5 s for PHP, ~3 s for TypeScript):
`curl -s http://%s:8933/validate -d project=<project> -d path=<absolute path> -d path=<...>`
Each line is `OK <file>` or `FAIL <file>:<line>:<col>: <message>`; the last is `---EXIT:0---` when all
are OK. A FAIL is not done: fix it, or report it under NOTES.

''' % SK_HOST

impl = impl_orig = IMPL.read_text(encoding="utf-8") if IMPL.is_file() else None
if impl is None:
    print("%s: %s is not there - nothing to add to" % (SLUG, IMPL))
elif "/validate -d project=" in impl:
    print("%s: implementer.md already validates" % SLUG)
else:
    if impl.count(I_ANCHOR) != 1:
        sys.exit("implementer.md anchor found %d times, expected 1 - the pilot changed it; add the paragraph by hand"
                 % impl.count(I_ANCHOR))
    impl = impl.replace(I_ANCHOR, I_BLOCK + I_ANCHOR, 1)
    write(IMPL, impl)
    print("%s: implementer.md patched" % SLUG)

# ------------------------------------------------------------------ 3. render, and check what the rooms read
if tmpl != tmpl_orig or os.environ.get("OH_FORCE_RENDER"):
    r = subprocess.run([RENDER], capture_output=True, text=True, timeout=300)
    print(r.stdout.strip()[-1500:])
    if r.returncode != 0:
        sys.exit("render failed: %s" % r.stderr.strip()[-500:])

rendered = Path("/root/.openhands-canvas/skills/01-workspace.md").read_text(encoding="utf-8")
for needle in ("`validate_code` — check the files you changed", "run\n`validate_code` on every file you changed"):
    if needle not in rendered:
        sys.exit("post-install check failed: %r is not in the rendered skill" % needle)
if "{{" in rendered:
    sys.exit("post-install check failed: an unrendered placeholder is left in the skill")
if IMPL.is_file():
    live = IMPL.read_text(encoding="utf-8")
    if "/validate -d project=" not in live or not live.startswith("---\n"):
        sys.exit("post-install check failed: implementer.md")
for p in (TMPL, IMPL, Path("/root/.openhands-canvas/skills/01-workspace.md")):
    if p.is_file():
        print("  %s md5 %s" % (p, hashlib.md5(p.read_bytes()).hexdigest()))     # noqa: S324
