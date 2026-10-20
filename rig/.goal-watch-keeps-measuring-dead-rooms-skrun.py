#!/usr/bin/env python3
"""sk-run: a missing or empty room tree says "room retired", and `npm` on a project without package.json says so.

THE MEASUREMENT (2026-10-03, goal-watch journal on 109, 6 h: 2,975 lines)

goal-watch re-measured ~58 finished or dead rooms every pass (1099 pie-js and 1043 @foundation sk-run calls).
Each answer was one of

  * `worktree <path> does not exist`                      - the room's tree is gone;
  * `'pie-js' declares no toolchain and has neither package.json nor composer.json`
                                                          - the tree is the `git init` skeleton the agent
    server makes of a released room's path (docs/TASKS/done/rig-bridge-2026-09-30-a-released-worktree-comes-
    back-as-an-empty-git-init.md): no project files, `.git` a directory, branch master;
  * `npm: not found`, exit 127, for `npm run test` in a PHP container (components/poster-gen: composer.json,
    no package.json, `.freellm/toolchain` php).

All three read as defects of the project and became `test_unmeasured` on the room, which blocks its merge as
"done over an unmeasured run".

WHAT CHANGES (four anchored edits to /usr/local/bin/sk-run)

  1. the missing-tree refusal begins `room retired:` (the rigcore gate matches those words);
  2. a tree with no project files and no `.git` link file is refused with `room retired:` and the cause
     (`tree-rm` still removes it);
  3. the "declares no toolchain" refusal names what the directory does hold;
  4. `npm` for a component that declares a toolchain but has no package.json prints npm's own
     `Missing script` line and `---EXIT:1---` without starting a container; the gate takes that to its
     no-suite fallback instead of reading "npm: not found" as a suite that failed to start.

Nothing else moves. Idempotent (marker `rig-bridge-2026-10-03: a tree that is gone`), anchors exact, `bash -n`
before and after, a `.bak-<slug>` backup, a drift check against the repo copy when SK_RUN_REPO is given.

Run on the app host (VM 105) as root:  python3 rig/.goal-watch-keeps-measuring-dead-rooms-skrun.py
Test against a copy:                    SK_RUN=/tmp/sk-run-copy python3 ...
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

SLUG = "goal-watch-keeps-measuring-dead-rooms-skrun"
TARGET = Path(os.environ.get("SK_RUN", "/usr/local/bin/sk-run"))
MARKER = "rig-bridge-2026-10-03: a tree that is gone"

if not TARGET.is_file():
    sys.exit("no sk-run at %s" % TARGET)

src = original = TARGET.read_text(encoding="utf-8")

EDITS = [
    # 1. missing tree
    ('''  [ -d "$WT_DIR" ] || deny "worktree $WT_DIR does not exist"
''',
     '''  # rig-bridge-2026-10-03: a tree that is gone is the room's retirement, not a defect of the project. The
  # watcher's callers read this sentence (the first words are matched), and must not record it as a failed
  # or unmeasured run of the project.
  [ -d "$WT_DIR" ] || deny "room retired: worktree $WT_DIR does not exist - the room's tree was removed with its room or its branch. This is not a project defect and nothing in it can be measured"
'''),
    # 2. the git-init skeleton
    ('''  WT_DIR="$WT_REAL"
  # The database key comes from the short name''',
     '''  WT_DIR="$WT_REAL"
  # rig-bridge-2026-10-03: the empty tree. A tree with no project files and a `.git` that is a directory is
  # the skeleton the agent server makes (`git init`, branch master) when a conversation starts or is resumed
  # in a path whose worktree was released. Every later call then said "declares no toolchain and has neither
  # package.json nor composer.json" (~1500 times: pie-js, @foundation), which reads as the project's fault.
  # It is the room's retirement. `tree-rm` still has to be able to remove it.
  if [ "$verb" != tree-rm ] && [ ! -f "$WT_DIR/.git" ] &&
     [ -z "$(find "$WT_DIR" -mindepth 1 -maxdepth 1 ! -name .git ! -name node_modules 2>/dev/null | head -n 1)" ]; then
    deny "room retired: $WT_DIR holds no project files, only a git-init skeleton (the agent server makes one of a released room's path). The work is on the room's branch; a reviewer start re-adds the tree (git worktree add). This is not a project defect and nothing in it can be measured"
  fi
  # The database key comes from the short name'''),
    # 3. name what the directory holds
    ('''  [ -n "$name" ] || deny "'$target' declares no toolchain and has neither package.json nor composer.json"
''',
     '''  [ -n "$name" ] || deny "'$target' declares no toolchain and has neither package.json nor composer.json (looked in $src, which holds: $(ls -A "$src" 2>/dev/null | head -n 6 | tr '\\n' ' '))"
'''),
    # 4. npm without package.json
    ('''      [ "${arg:-test}" = "build" ] && heavy_guard -x
      tool_run "$app" npm run "${arg:-test}"
''',
     '''      [ "${arg:-test}" = "build" ] && heavy_guard -x
      # rig-bridge-2026-10-03: `npm` needs node. A component with no package.json (poster-gen: composer.json,
      # `.freellm/toolchain` php) has no npm suite, and its php container has no npm - `npm run test` there
      # was "npm: not found", exit 127, which the gate read as a suite that failed to start. Say what npm
      # itself says of a package without the script; the gate takes that to its no-suite fallback.
      if [ ! -f "$(call_source "$app")/package.json" ] && [ -n "$(tool_of "$(call_source "$app")" "$(app_source "$app")")" ]; then
        echo "npm error Missing script: \\"${arg:-test}\\""
        echo "(no package.json in $(call_source "$app"): a $(tool_of "$(call_source "$app")" "$(app_source "$app")") project has no npm suite - not run in its container)"
        echo "---EXIT:1---"
        exit 1
      fi
      tool_run "$app" npm run "${arg:-test}"
'''),
]

if MARKER not in src:
    for i, (old, new) in enumerate(EDITS, 1):
        if src.count(old) != 1:
            sys.exit("anchor %d missing or ambiguous (%d hits) - sk-run has drifted from the repo copy this "
                     "patch was written against; read it before patching" % (i, src.count(old)))
    for old, new in EDITS:
        src = src.replace(old, new, 1)

repo = os.environ.get("SK_RUN_REPO")
if repo and MARKER in src:
    # drift check: what we would install must be what the repo says sk-run is
    if Path(repo).read_text(encoding="utf-8") != src:
        sys.exit("the patched sk-run differs from %s - the live file carries other changes; reconcile first" % repo)

if src == original:
    print("%s: already installed, nothing to do" % SLUG)
    sys.exit(0)

backup = TARGET.with_name(TARGET.name + ".bak-" + SLUG)
if not backup.exists():
    shutil.copy2(TARGET, backup)

tmp = TARGET.with_name(TARGET.name + ".tmp-" + SLUG)
with open(tmp, "w", encoding="utf-8") as handle:
    handle.write(src)
    handle.flush()
    os.fsync(handle.fileno())
shutil.copystat(TARGET, tmp)
check = subprocess.run(["bash", "-n", str(tmp)], capture_output=True, text=True)   # noqa: S603, S607
if check.returncode != 0:
    os.unlink(tmp)
    sys.exit("bash -n refused the patched sk-run, nothing installed:\n%s" % check.stderr.strip())
os.replace(tmp, TARGET)

live = TARGET.read_text(encoding="utf-8")
if subprocess.run(["bash", "-n", str(TARGET)]).returncode != 0:    # noqa: S603, S607
    sys.exit("post-install check failed: bash -n refuses the installed file")
for needle in ("room retired: worktree", "room retired: $WT_DIR holds no project files",
               "looked in $src, which holds:", "npm error Missing script"):
    if needle not in live:
        sys.exit("post-install check failed: %r not in the installed file" % needle)
print("%s: installed into %s (backup %s)" % (SLUG, TARGET, backup.name))
