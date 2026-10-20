#!/usr/bin/env python3
r"""A room tree's half-installed node_modules is noticed by what is missing, not only by the runner.

THE MEASUREMENT (2026-09-24, app host 192.168.1.247, sk-run md5 2b36afbe5738731324947a584d15eb0d - after
rig/.a-component-gate-can-go-green.py)

  After that patch, `sk-run npm pie-js test --in=<key>` over the six pie-js room trees: the two linked
  trees and f7d54b0f 443/443 green, but three trees whose node_modules is their own and has `vitest`
  (so the runner check let them through) could not be measured:

  * af4b7d15 (node_modules written 2026-09-24 04:52, 235 entries, no `fabric`, no `react`):
    `> vitest run`, `Bus error (core dumped)`, `---EXIT:135---` in 1 s - no summary at all.
  * 0b043ca4 (02:51, 284 entries): `fabric` 6.9.1 is there, but its exports["."].import
    `./dist/index.min.mjs` is not (dist/ holds index.js, index.min.js, _virtual) - `Failed to resolve
    entry for package "fabric"`, 35 of 37 files failed to collect, `Tests 30 passed (30)`.
  * 902c23b8 (Sep 21): 4 wrapper tests fail on its own node_modules (reported here, not judged).

  The shared volume nodedeps_pie-js has every one of those entries, and on it the canonical run is
  443/443.

WHAT CHANGES (sk-run)

  tree_lacks_runner becomes tree_lacks_deps: besides the npm script's runner, every dependency and
  devDependency declared by the tree's own package.json and its workspace packages' (`@types/*` and the
  workspace's own names excepted) must have an entry file that exists - exports["."] (import, default,
  require, recursively), else module, else main, else index.js - in the tree's node_modules (hoisted or
  the workspace package's own). A dependency that is missing or broken there and whole in the shared
  volume is named on the NOTE line, and the run uses the shared volume, read-only, as the runner case
  already did. A dependency the volume does not have either is left alone: that is the room's own new
  dependency, and its absence is the room's to see.

  The workspace packages' own node_modules in such a tree are masked too, with what the canonical
  checkout has at that place (its directory read-only, or an empty tmpfs - on pie-js both are empty):
  af4b7d15's packages/core/node_modules held an interrupted npm reify (`.fabric-MvZNSfVx` beside a
  `fabric/` with no entry file), and with the root volume alone it still shadowed it - `Failed to
  resolve entry for package "fabric"`, 36 of 38 files.

Idempotent (the slug is the marker), exact anchors, exits non-zero on a miss before writing, bash -n
before install, temp + os.replace, mode preserved, `.bak-<slug>`, post-install assertions.

Usage:  python3 .a-component-gate-can-go-green-deps.py [--sk-run PATH]
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SLUG = "a-component-gate-can-go-green-deps"
REPO = Path(__file__).resolve().parent.parent

ap = argparse.ArgumentParser()
ap.add_argument("--sk-run", default=str(REPO / "devtools-stacks" / "app-host-scripts" / "sk-run"))
opts = ap.parse_args()
SK_RUN = Path(opts.sk_run)
if not SK_RUN.is_file():
    sys.exit("missing %s" % SK_RUN)
src = SK_RUN.read_text(encoding="utf-8")

OLD_FN = '''# The npm script's own runner (`vitest` for `vitest run`), when the shared volume has it and the room's
# tree does not - a node_modules that is there but half-installed. Measured 2026-09-23 on 0c6429f5:
# `.bin/vitest -> ../vitest/vitest.mjs` and no `vitest` at all, and the suite ended `---EXIT:216---`.
tree_lacks_runner() {
  [ "$verb" = npm ] || return 0
  tlr="$(python3 -c 'import json, sys
s = str((json.load(open(sys.argv[1])).get("scripts") or {}).get(sys.argv[2]) or "").split()
print(s[0] if s else "")' "$1/package.json" "${arg:-test}" 2>/dev/null)"
  case "$tlr" in ""|*[!A-Za-z0-9._-]*) return 0 ;; esac
  tlr_vol="$(docker volume inspect -f '{{.Mountpoint}}' "$2" 2>/dev/null)"
  [ -n "$tlr_vol" ] && [ -e "$tlr_vol/.bin/$tlr" ] || return 0
  [ -e "$1/node_modules/.bin/$tlr" ] || echo "$tlr"
}
'''
NEW_FN = '''# What a room tree's own node_modules lacks that the shared volume has: a node_modules that is there but
# half-installed. The npm script's runner first (measured 2026-09-23 on 0c6429f5: `.bin/vitest ->
# ../vitest/vitest.mjs` and no `vitest`, `---EXIT:216---`), then every dependency the tree's own
# package.json files declare, by its entry file (a-component-gate-can-go-green-deps, 2026-09-24:
# af4b7d15 had no `fabric` and died of `Bus error` in a second; 0b043ca4 had fabric 6.9.1 without the
# `dist/index.min.mjs` its exports name, and 35 of 37 files failed to collect). A dependency the volume
# does not have either is the room's own new one and is not counted. Prints the names, or nothing.
tree_lacks_deps() {
  tld_vol="$(docker volume inspect -f '{{.Mountpoint}}' "$2" 2>/dev/null)"
  [ -n "$tld_vol" ] || return 0
  python3 - "$1" "$tld_vol" "$verb" "${arg:-test}" 2>/dev/null <<'TLD_PY'
import glob, json, os, sys
tree, vol, verb, script = sys.argv[1:5]

def load(p):
    try:
        with open(p) as fh:
            return json.load(fh)
    except Exception:
        return {}

def entry(pj):
    def pick(x):
        if isinstance(x, str):
            return x
        if isinstance(x, dict):
            for k in ("import", "default", "require", "node"):
                got = pick(x.get(k))
                if got:
                    return got
        return None
    exp = pj.get("exports")
    got = pick(exp.get(".") if isinstance(exp, dict) and "." in exp else exp)
    return got or pj.get("module") or pj.get("main") or "index.js"

def whole(base, name):
    d = os.path.join(base, name)
    pj = load(os.path.join(d, "package.json"))
    if not pj:
        return False
    e = entry(pj)
    if not isinstance(e, str) or os.path.isabs(e) or ".." in e.split("/"):
        return True
    # A package with no entry file of its own at all (a CLI, a types-only one) is judged by package.json.
    if not any(k in pj for k in ("exports", "module", "main")) and not os.path.exists(os.path.join(d, "index.js")):
        return True
    return os.path.exists(os.path.join(d, e))

root = load(os.path.join(tree, "package.json"))
lacks = []
if verb == "npm":
    words = str((root.get("scripts") or {}).get(script) or "").split()
    run = words[0] if words else ""
    if run and os.path.exists(os.path.join(vol, ".bin", run)) and not os.path.exists(os.path.join(tree, "node_modules", ".bin", run)):
        lacks.append(run)
dirs = [tree]
ws = root.get("workspaces") or []
if isinstance(ws, dict):
    ws = ws.get("packages") or []
for pat in ws:
    if isinstance(pat, str) and ".." not in pat and not pat.startswith("/"):
        dirs += [d for d in sorted(glob.glob(os.path.join(tree, pat))) if os.path.isfile(os.path.join(d, "package.json"))]
local = set(filter(None, (load(os.path.join(d, "package.json")).get("name") for d in dirs)))
for d in dirs:
    pj = load(os.path.join(d, "package.json"))
    for field in ("dependencies", "devDependencies"):
        for name in (pj.get(field) or {}):
            if name in local or name in lacks or name.startswith("@types/"):
                continue
            if whole(os.path.join(d, "node_modules"), name) or whole(os.path.join(tree, "node_modules"), name):
                continue
            if whole(vol, name):
                lacks.append(name)
if lacks:
    print(" ".join(lacks[:6]) + (" (+%d more)" % (len(lacks) - 6) if len(lacks) > 6 else ""))
    # The workspace packages' own node_modules would still shadow the volume: say which exist.
    for d in dirs[1:]:
        nm = os.path.join(d, "node_modules")
        if os.path.isdir(nm) and not os.path.islink(nm):
            print("nested:" + os.path.relpath(nm, tree))
TLD_PY
  return 0
}
'''
OLD_CALL = '''          lacks="$(tree_lacks_runner "$wt" "$vol")"
          if [ -n "$lacks" ]; then
            echo "NOTE: $wt/node_modules has no working '$lacks' (the shared $vol has it) - this run uses the shared volume, read-only"
'''
NEW_CALL = '''          lacks="$(tree_lacks_deps "$wt" "$vol")"
          if [ -n "$lacks" ]; then
            echo "NOTE: $wt/node_modules is missing or has a broken $(printf '%s\\n' "$lacks" | sed -n 1p), which the shared $vol has whole - this run uses the shared volume, read-only"
            # And the workspace packages' own node_modules in the tree, which would shadow it: each gets
            # what the canonical checkout has at that place - its directory read-only, or nothing.
            for rel in $(printf '%s\\n' "$lacks" | sed -n 's/^nested://p'); do
              case "$rel" in /*|*..*|*[!A-Za-z0-9._/@-]*) continue ;; esac
              if [ -d "$(app_source "$target")/$rel" ] && [ -n "$(ls -A "$(app_source "$target")/$rel" 2>/dev/null)" ]; then
                mounts="$mounts -v $(app_source "$target")/$rel:$workdir/$rel:ro"
              else
                mounts="$mounts --tmpfs $workdir/$rel"
              fi
            done
'''

if SLUG in src:
    print("%s: %s already patched" % (SLUG, SK_RUN))
    patched = src
else:
    patched = src
    for anchor, new, what in ((OLD_FN, NEW_FN, "tree_lacks_runner"), (OLD_CALL, NEW_CALL, "its call")):
        n = patched.count(anchor)
        if n != 1:
            sys.exit("anchor '%s': found %d times in %s, expected 1 - run .a-component-gate-can-go-green.py first"
                     % (what, n, SK_RUN))
        patched = patched.replace(anchor, new, 1)

if patched != src:
    fd, tmp = tempfile.mkstemp(dir=str(SK_RUN.parent), prefix=".sk-run.tmp-")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(patched)
    check = subprocess.run(["bash", "-n", tmp], capture_output=True, text=True)
    if check.returncode != 0:
        os.unlink(tmp)
        sys.exit("bash -n refused the patched sk-run: %s" % check.stderr.strip()[:400])
    # The embedded checker is Python: it has to parse too, before anything is installed.
    body = NEW_FN.split("<<'TLD_PY'\n", 1)[1].split("\nTLD_PY\n", 1)[0]
    compile(body, "tree_lacks_deps", "exec")
    shutil.copymode(SK_RUN, tmp)
    backup = SK_RUN.with_name(SK_RUN.name + ".bak-" + SLUG)
    if not backup.exists():
        shutil.copy2(SK_RUN, backup)
    os.replace(tmp, SK_RUN)
    print("%s: %s patched (backup %s)" % (SLUG, SK_RUN, backup))

live = SK_RUN.read_text(encoding="utf-8")
for needle in ("tree_lacks_deps() {", '"$(tree_lacks_deps "$wt" "$vol")"', "\nTLD_PY\n", SLUG):
    if needle not in live:
        sys.exit("post-install check failed: %r is not in %s" % (needle, SK_RUN))
if "tree_lacks_runner" in live:
    sys.exit("post-install check failed: tree_lacks_runner is still in %s" % SK_RUN)
if subprocess.run(["bash", "-n", str(SK_RUN)]).returncode != 0:
    sys.exit("post-install check failed: bash -n")
if not os.access(str(SK_RUN), os.X_OK):
    sys.exit("post-install check failed: %s lost its mode" % SK_RUN)
print("  %s md5 %s" % (SK_RUN, hashlib.md5(live.encode("utf-8")).hexdigest()))  # noqa: S324
