#!/usr/bin/env python3
"""rig-canvas-2026-09-23-two-room-trees-shared-one-git-admin-entry: a room tree's registration
names a path every host can open, so no host's `git worktree prune` can remove a live one.

What was measured (2026-09-23, components/pie-js on the application host 192.168.1.247):

* The canvas cuts a room's tree inside its container (vendored
  openhands/agent_server/conversation_service.py `_create_conversation_worktree`: a
  `git worktree prune` in the repository, then `git worktree add`). git names the admin entry after
  the tree's leaf plus the first free counter (`pie-js`, `pie-js1`, ... `pie-js11`) and writes its
  `gitdir` file in the container's spelling, `/workspace/.worktrees/<id>/<leaf>/.git`.
* `/workspace` exists only in the container. On the application host (only
  /opt/data/cloud/mega/Domains) and on devtools LXC 109 (/mnt/mega and /opt/data/...), `git worktree
  list` marks such an entry `prunable`, and any `git worktree prune` there removes it.
* Room ab5fe151 was cut at 17:32 UTC as `pie-js11`. At 17:51 UTC a proving agent ran, on the
  application host, `git -C /opt/data/cloud/mega/Domains/components/pie-js worktree prune` after
  removing its own scratch tree (session transcript agent-ae28659b532b28fe7, `.scratch/change.sh`).
  The hourly `sk-worktree gc` - which does repair the spelling before its own prune - had last run at
  17:25 and would next run at 18:25, so ab5fe151's entry was still `/workspace`-spelled and was the one
  entry that prune removed. Room b0999862 was cut next and git handed it the freed name `pie-js11`;
  ab5fe151's tree still pointed there, and answered `git branch --show-current` with b0999862's branch.
* The other automated prunes: the canvas's own (in the container, where /workspace resolves), the
  bridge's teardown (also in the container), review-server's `sweep_initializing_worktrees` (on LXC 109,
  where /workspace does not resolve - it did not fire that afternoon) and `sk-worktree gc` (host side,
  after its repair). Any ad-hoc prune on either host is a fourth, and cannot be forbidden.
* Reproduced on a scratch repository on the application host: an entry whose gitdir is spelled under
  a prefix the host cannot open is removed by `prune` ("gitdir file points to non-existent location"),
  the next `worktree add` takes the same name, and the first tree reports the second tree's branch.
  With a symlink making that prefix resolve to the real root, `prune` keeps the entry, the next tree
  gets the next name, and the first tree keeps its own branch.

The fix: the container's two spellings of the projects root (`/workspace` and `/projects`, both fixed
in agent-canvas/compose.yaml) exist as symlinks to the projects root on each host that runs git on
these repositories. git's prune only asks whether the recorded path exists, so every prune on every
side then removes an entry only when its tree is really gone - and a name git hands out again can then
never belong to a tree that is still on disk, which is what makes the reuse harmless.

Why not the alternatives: `git worktree lock` is honoured by every prune, but a locked tree also refuses
`git worktree remove --force` (it takes `-f -f`), which is what the bridge's teardown runs, so every
room would outlive its own ending. Per-room unique admin names need either the vendored canvas code
patched (an image update undoes it) or a rename after the fact (the same window as the prune). Faster
repair (a minute timer instead of the hourly gc) narrows the window without closing it.

Two targets, one per host, each patched in place:

  python3 .a-room-tree-path-resolves-on-every-host.py sk-worktree  /usr/local/bin/sk-worktree
  python3 .a-room-tree-path-resolves-on-every-host.py oh-provision /usr/local/bin/oh-provision

sk-worktree (application host): `ensure_path_aliases` creates the missing aliases and reports one that
exists and points elsewhere, never replacing it; `gc` (hourly) and `repair` call it first, so an
application host provisioned without it heals within the hour. oh-provision (devtools): the same
aliases to WORKSPACE_ROOT, since review-server prunes there.

Idempotent: a second run finds the marker and writes nothing. Exits non-zero on a missed anchor.
"""
import os
import shutil
import subprocess
import sys
import tempfile

SLUG = "a-room-tree-path-resolves-on-every-host"
MARK = "rig-canvas-2026-09-23-two-room-trees-shared-one-git-admin-entry"

SK_FUNC_ANCHOR = '''cmd="${1:-}"
case "$cmd" in
  prep)
'''
SK_FUNC_NEW = '''# rig-canvas-2026-09-23-two-room-trees-shared-one-git-admin-entry: the canvas registers a room's tree
# in its container's spelling (`/workspace/.worktrees/<id>/<leaf>/.git`), a path that did not exist on
# this host, so ANY `git worktree prune` run here - this script's own gc, or anybody's by hand - removed
# the registration of a live room, and git handed the freed name (`pie-js11`) to the next room: two
# trees, one HEAD, one index. Measured 2026-09-23, rooms ab5fe151 and b0999862. A symlink from each of
# the container's spellings of the projects root to this host's makes the recorded path open here too,
# so a prune removes an entry only when its tree is really gone. An existing path is never replaced.
WORKTREE_PATH_ALIASES="${WORKTREE_PATH_ALIASES:-/workspace /projects}"
ensure_path_aliases() {
  for spelling in $WORKTREE_PATH_ALIASES; do
    if [ -e "$spelling" ] || [ -L "$spelling" ]; then
      [ "$(readlink -f "$spelling")" = "$(readlink -f "$CANON")" ] && continue
      echo "path alias $spelling exists and is not $CANON - left alone; a tree registered under $spelling is prunable from this host"
    elif [ -n "${SK_GC_DRY_RUN:-}" ]; then
      echo "would create path alias $spelling -> $CANON"
    elif ln -s "$CANON" "$spelling" 2>/dev/null; then
      echo "path alias created: $spelling -> $CANON"
    else
      echo "path alias $spelling could not be created - a tree registered under it is prunable from this host"
    fi
  done
}

cmd="${1:-}"
case "$cmd" in
  prep)
'''
SK_REPAIR_ANCHOR = '''    # for which `prep` has been skipped since rig-host-68.
    target="${2:-}"
'''
SK_REPAIR_NEW = '''    # for which `prep` has been skipped since rig-host-68.
    ensure_path_aliases
    target="${2:-}"
'''
SK_GC_ANCHOR = '''    case "${2:-}" in --dry-run|-n) SK_GC_DRY_RUN=1 ;; esac
    : > "$KEPT.new"
'''
SK_GC_NEW = '''    case "${2:-}" in --dry-run|-n) SK_GC_DRY_RUN=1 ;; esac
    # Before any prune below: a registration in the canvas's spelling must resolve here first.
    ensure_path_aliases
    : > "$KEPT.new"
'''

OP_ANCHOR = '''  ' _ "$WT_ROOT"
fi

# The identity and the safe.directory list every git call inside a room depends on.'''
OP_NEW = '''  ' _ "$WT_ROOT"
fi

# rig-canvas-2026-09-23-two-room-trees-shared-one-git-admin-entry: the canvas registers each room's
# tree in its own spelling of the projects root (`/workspace`, and `/projects` - both fixed in
# agent-canvas/compose.yaml), which did not exist on this host. review-server's worktree sweep runs
# `git worktree prune` here, and so does anybody's by hand; every such prune removed the registration
# of each live room still in that spelling, and git handed the freed name to the next room, so two
# trees shared one HEAD (measured 2026-09-23, components/pie-js, rooms ab5fe151 and b0999862). The
# same two names as links to the workspace make the recorded path open here too. The application
# host gets the same links from `sk-worktree gc`. An existing path is reported, never replaced.
for spelling in /workspace /projects; do
  if [ ! -d "$WT_BASE" ]; then
    echo "  skipped: $spelling - no workspace at $WT_BASE"
  elif [ -e "$spelling" ] || [ -L "$spelling" ]; then
    if [ "$(readlink -f "$spelling")" = "$(readlink -f "$WT_BASE")" ]; then
      echo "  [ok] $spelling already resolves to $WT_BASE"
    else
      echo "  [!!] $spelling exists and is not $WT_BASE - left alone; a room tree registered under it"
      echo "       is prunable from this host"
    fi
  else
    act "$spelling -> $WT_BASE (the canvas's spelling of the projects root, so a prune here keeps live rooms)" \\
      ln -s "$WT_BASE" "$spelling"
  fi
done

# The identity and the safe.directory list every git call inside a room depends on.'''

TARGETS = {
    "sk-worktree": [(SK_FUNC_ANCHOR, SK_FUNC_NEW), (SK_REPAIR_ANCHOR, SK_REPAIR_NEW),
                    (SK_GC_ANCHOR, SK_GC_NEW)],
    "oh-provision": [(OP_ANCHOR, OP_NEW)],
}
ASSERT = {
    "sk-worktree": ["ensure_path_aliases() {", "    ensure_path_aliases\n    target=",
                    "    ensure_path_aliases\n    : > \"$KEPT.new\""],
    "oh-provision": ["for spelling in /workspace /projects; do", 'ln -s "$WT_BASE" "$spelling"'],
}


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in TARGETS:
        sys.exit("usage: %s sk-worktree|oh-provision <path>" % sys.argv[0])
    kind, path = sys.argv[1], sys.argv[2]
    with open(path, encoding="utf-8", newline="") as fh:
        text = fh.read()
    if MARK in text and all(a in text for a in ASSERT[kind]):
        print("already applied: %s" % path)
        return 0
    if MARK in text:
        sys.exit("FAIL: %s carries the marker but not every part of the patch - fix by hand" % path)
    new = text
    for old, repl in TARGETS[kind]:
        n = new.count(old)
        if n != 1:
            sys.exit("FAIL: anchor found %d times in %s:\n%s" % (n, path, old[:200]))
        new = new.replace(old, repl, 1)
    mode = os.stat(path).st_mode & 0o7777
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".%s." % SLUG, dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(new)
        chk = subprocess.run(["bash", "-n", tmp], capture_output=True, text=True)
        if chk.returncode != 0:
            sys.exit("FAIL: bash -n: %s" % chk.stderr.strip())
        os.chmod(tmp, mode)
        shutil.copy2(path, path + ".bak-" + SLUG)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    with open(path, encoding="utf-8", newline="") as fh:
        after = fh.read()
    for a in ASSERT[kind]:
        if a not in after:
            sys.exit("FAIL: post-install assertion missing: %r" % a)
    if (os.stat(path).st_mode & 0o7777) != mode:
        sys.exit("FAIL: mode changed on %s" % path)
    print("patched %s (%s), backup %s.bak-%s" % (path, kind, path, SLUG))
    return 0


if __name__ == "__main__":
    sys.exit(main())
