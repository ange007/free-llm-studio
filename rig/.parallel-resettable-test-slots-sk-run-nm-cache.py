#!/usr/bin/env python3
"""sk-run's `install --in=<key>` for a component shares node_modules with proj-test/rig-test-env slots
on the identical lockfile, instead of paying `npm ci` again per room.

THE MEASUREMENT (2026-09-30): agents rebuilt a Linux toolchain from scratch at every step - clone,
uv/node download, Playwright chromium download - 10-20 minutes each time; pie-js e2e could not run at
all (no browser was ever installed for it); rooms, the gate and operator agents all test concurrently
on the same two hosts with no shared cache. Design: docs/research/2026-09-30-test-slots.md. The new
mechanism is `devtools-stacks/app-host-scripts/slotenv.py`, installed here as
`/usr/local/lib/slotenv.py`; `proj-test` and `rig-test-env` are separate, standalone tools that use it.

WHAT CHANGES IN sk-run, and why it is safe for a live room

  * Two variables (`SLOTENV`, `NM_CACHE_PUBLISH_SRC`) declared once, both inert unless a verb opts in.
  * `run()` gains a publish-on-success hook, gated on `NM_CACHE_PUBLISH_SRC` being non-empty. Every verb
    but the one below leaves it unset, so `run()`'s behaviour for `tests`, `e2e`, `up`, `migrate`, ... is
    byte-for-byte unchanged - the hook is a single guarded `if`, not a rewrite of the function.
  * `install <component> --in=<key>` (a room installing its own dependencies, the one case `src` is the
    room's own tree rather than the canonical checkout): before `npm ci`, a lockfile-hash cache hit is
    copied in with `cp -a --reflink=auto` (never a hardlink, so a test that writes inside node_modules
    cannot mutate the shared entry or another room's copy) and `npm ci` is skipped outright via the
    existing `run()` transport, so the output contract (`---EXIT:0---`) is identical to what a normal
    `run` produces; a miss changes nothing (falls straight through to today's `tool_run ... npm ci`) and
    publishes the result afterwards. `install <component> tree` (the canonical checkout, whose
    node_modules every room's link points at) and application installs are untouched - the cache exists
    only for the exact case that already meant "a room's own copy", never the shared source of truth.
  * Every new code path fails open: no `/usr/local/lib/slotenv.py`, no python3, or any error from either,
    and sk-run behaves exactly as it did before this patch (`[ -x "$SLOTENV" ]` guards every call, `||
    true` on the publish, and a failed seed simply leaves `$src/node_modules` however the seed attempt
    left it before falling through to the unmodified `npm ci`).
  * The heavy-job semaphore is not touched here: `slotenv.py`'s own `heavy_acquire()` takes sk-run's
    `/var/lock/sk-heavy.lock` itself, in the same shared/exclusive mode `heavy_guard` already uses, so a
    `proj-test`/`rig-test-env` heavy job and an `sk-run` heavy verb already contend for one lock without
    sk-run's code changing at all.

Idempotent: every edit is guarded by a marker (`SLOTENV=/usr/local/lib/slotenv.py`); a second run prints
"already patched" and installs nothing twice.

Run on the app host (VM 105) as root: python3 this.py [/usr/local/bin/sk-run]
  SLOTENV_SRC defaults to /tmp/slotenv.py (the repo's devtools-stacks/app-host-scripts/slotenv.py,
  staged there by the installer before this script runs).
"""
import ast
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SLUG = "parallel-resettable-test-slots"
SK_RUN = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SK_RUN", "/usr/local/bin/sk-run"))
SLOTENV_SRC = Path(os.environ.get("SLOTENV_SRC", "/tmp/slotenv.py"))
SLOTENV_DST = Path(os.environ.get("SLOTENV_DST", "/usr/local/lib/slotenv.py"))
MARK = "SLOTENV=/usr/local/lib/slotenv.py"

for p in (SK_RUN, SLOTENV_SRC):
    if not p.is_file():
        sys.exit("missing %s" % p)

# ------------------------------------------------------------------ 1. slotenv.py itself
slotenv_text = SLOTENV_SRC.read_text(encoding="utf-8")
ast.parse(slotenv_text)
if not SLOTENV_DST.exists() or SLOTENV_DST.read_text(encoding="utf-8") != slotenv_text:
    if SLOTENV_DST.exists():
        shutil.copy2(SLOTENV_DST, SLOTENV_DST.with_name(SLOTENV_DST.name + ".bak-" + SLUG))
    fd, tmp = tempfile.mkstemp(dir=str(SLOTENV_DST.parent), prefix=".slotenv.tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(slotenv_text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, SLOTENV_DST)
    print("%s: %s installed" % (SLUG, SLOTENV_DST))
else:
    print("%s: %s already up to date" % (SLUG, SLOTENV_DST))

# ------------------------------------------------------------------ 2. sk-run
src = original = SK_RUN.read_text(encoding="utf-8")

if MARK in src:
    print("%s: sk-run already patched" % SLUG)
else:
    def edit(anchor, new, what):
        global src
        if src.count(anchor) != 1:
            sys.exit("anchor %s: found %d times in sk-run, expected 1 - it changed since this was measured"
                      % (what, src.count(anchor)))
        src = src.replace(anchor, new, 1)

    edit(
        '''HEAVY_FLOOR_MB="${HEAVY_FLOOR_MB:-1200}"
HEAVY_LOCK=/var/lock/sk-heavy.lock

heavy_guard() {''',
        '''HEAVY_FLOOR_MB="${HEAVY_FLOOR_MB:-1200}"
HEAVY_LOCK=/var/lock/sk-heavy.lock

# rig-2026-09-30-test-slots: the node_modules cache a room's own `install --in=<key>` shares with
# proj-test/rig-test-env slots on the identical lockfile - docs/research/2026-09-30-test-slots.md. Both
# are set only around the one branch that uses them; every other verb sees them empty, unchanged.
SLOTENV=/usr/local/lib/slotenv.py
NM_CACHE_PUBLISH_SRC=""

heavy_guard() {''',
        "heavy_guard vars",
    )

    edit(
        '''run() {
  log "app=$app verb=$verb arg=${arg:-} -> $*"
  cd "$dir" || deny "cannot enter $dir"
  timeout "$MAX_SECONDS" "$@" 2>&1
  rc=$?
  echo "---EXIT:$rc---"
  exit 0   # the transport succeeded; the caller reads the exit marker
}''',
        '''run() {
  log "app=$app verb=$verb arg=${arg:-} -> $*"
  cd "$dir" || deny "cannot enter $dir"
  timeout "$MAX_SECONDS" "$@" 2>&1
  rc=$?
  echo "---EXIT:$rc---"
  # rig-2026-09-30-test-slots: publish node_modules to the shared cache after a successful install a
  # verb opted into by setting NM_CACHE_PUBLISH_SRC - empty for every other call, so this is a no-op.
  if [ "$rc" = 0 ] && [ -n "$NM_CACHE_PUBLISH_SRC" ] && [ -x "$SLOTENV" ]; then
    python3 "$SLOTENV" cache nm-put "$NM_CACHE_PUBLISH_SRC/node_modules" "$NM_CACHE_PUBLISH_SRC/package-lock.json" >/dev/null 2>&1 || true
  fi
  exit 0   # the transport succeeded; the caller reads the exit marker
}''',
        "run() publish hook",
    )

    edit(
        '''      elif [ -f "$src/package-lock.json" ]; then
        tool_run "$app" npm ci --no-audit --fund=false
      else
        tool_run "$app" npm install --no-audit --fund=false
      fi
    else''',
        '''      elif [ -f "$src/package-lock.json" ]; then
        if [ -n "${WT_DIR:-}" ] && [ -x "$SLOTENV" ]; then
          nm_cached="$(python3 "$SLOTENV" cache nm-get "$src/package-lock.json" 2>/dev/null || true)"
          if [ -n "$nm_cached" ] && [ -d "$nm_cached" ] &&
             rm -rf "$src/node_modules" && cp -a --reflink=auto "$nm_cached" "$src/node_modules" 2>/dev/null; then
            log "install: node_modules for $app seeded from the slotenv cache ($nm_cached)"
            run sh -c 'echo "node_modules: shared cache hit - npm ci skipped"'
          fi
          NM_CACHE_PUBLISH_SRC="$src"
        fi
        tool_run "$app" npm ci --no-audit --fund=false
      else
        tool_run "$app" npm install --no-audit --fund=false
      fi
    else''',
        "install: component --in=<key> npm ci",
    )

    fd, tmp = tempfile.mkstemp(dir=str(SK_RUN.parent), prefix=".sk-run.tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(src)
    check = subprocess.run(["bash", "-n", tmp], capture_output=True, text=True)
    if check.returncode != 0:
        os.unlink(tmp)
        sys.exit("bash -n refused the patched sk-run: %s" % check.stderr.strip()[:400])
    shutil.copystat(SK_RUN, tmp)
    backup = SK_RUN.with_name(SK_RUN.name + ".bak-" + SLUG)
    if not backup.exists():
        shutil.copy2(SK_RUN, backup)
    os.replace(tmp, SK_RUN)
    print("%s: sk-run patched (backup %s)" % (SLUG, backup.name))

# ------------------------------------------------------------------ post-install assertions
live = SK_RUN.read_text(encoding="utf-8")
for needle in (MARK, "NM_CACHE_PUBLISH_SRC", "cache nm-get", "cache nm-put", "npm ci skipped"):
    if needle not in live:
        sys.exit("post-install check failed: %r is not in %s" % (needle, SK_RUN))
if live.count("\nrun() {") != 1:
    sys.exit("post-install check failed: run() is defined %d times" % live.count("\nrun() {"))
if subprocess.run(["bash", "-n", str(SK_RUN)]).returncode != 0:
    sys.exit("post-install check failed: bash -n")
if not os.access(SK_RUN, os.X_OK):
    sys.exit("post-install check failed: sk-run lost its mode")
ast.parse(SLOTENV_DST.read_text(encoding="utf-8"))
for p in (SK_RUN, SLOTENV_DST):
    print("  %s md5 %s" % (p, hashlib.md5(p.read_bytes()).hexdigest()))     # noqa: S324
