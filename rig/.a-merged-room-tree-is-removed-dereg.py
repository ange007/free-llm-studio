#!/usr/bin/env python3
r"""A merged room's tree is deregistered even when `git worktree remove` refuses it.

Measured 2026-09-23 22:25 on LXC 109 with the throwaway room d0c0ffee (components/pilot-teardown, tree
.worktrees/d0c0ffee-.../pilot-teardown, a root-owned storage/ inside like ae2ee82f's): the panel merge
landed (master 2ef7ba4), and git_finish_branch()'s cleanup answered
"fatal: validation failed, cannot remove working tree: ... does not point back to
'.git/worktrees/pilot-teardown'". The tree's .git holds the relative pointer every room tree on this rig
holds (`gitdir: ../../../components/<p>/.git/worktrees/<name>` - read on 0c6429f5's pie-js tree too),
and the check fails from the canvas's side, so the registration stayed, `branch -D` then refused
("used by worktree") and tree-rm on the app host correctly refused a registered tree. The same refusal
had to be cleared by hand for the pilot-card room (poster-gen2) earlier the same night.

tree_teardown() now, when the checkout is still on disk after the cleanup, first deregisters it the way
that was done by hand: only the admin entry under <canon>/.git/worktrees/ whose `gitdir` names exactly
this room's checkout (in either spelling) is removed, then the branch is deleted, then the checkout is
removed as far as uid 10001 can; what is left (root's files) goes through the app host's tree-rm.

Idempotent (the slug is the marker), exact anchors, exits non-zero on a miss, ast.parse before install,
temp + os.replace, mode preserved, `.bak-<slug>`, post-install assertions.

Usage:  python3 rig/.a-merged-room-tree-is-removed-dereg.py [--bridge P]
"""
import ast
import os
import pathlib
import shutil
import sys
import tempfile

SLUG = "a-merged-room-tree-is-removed-dereg"
MARK = SLUG
DEFAULT = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks" / "oh-telegram" / "bridge.py"

PAIRS = [(
    '''    size = seen.split("LEFT:", 1)[-1].strip().split()[0] if "LEFT:" in seen else "?"
    got = sk_call("remove_room_tree",''', '''    size = seen.split("LEFT:", 1)[-1].strip().split()[0] if "LEFT:" in seen else "?"
    # a-merged-room-tree-is-removed-dereg: `git worktree remove` refuses a room tree's relative pointer
    # from here ("does not point back"), so the registration, the branch and the files would all stay.
    # Only the admin entry that names exactly this checkout is dropped, then the branch, then what uid
    # 10001 may delete; root's leftovers go to the app host below.
    canon = project_on_host(project)
    spelled = checkout.replace(CANON_ROOT, CANVAS_PROJECT_ROOT, 1)
    branch = str((recall_goal(cid) or {}).get("branch") or "")
    dereg = ('for a in %s/.git/worktrees/*/; do g=$(cat "$a/gitdir" 2>/dev/null); '
             'case "$g" in "%s/.git"|"%s/.git") rm -rf "$a" && echo "DEREG:$a";; esac; done; '
             % (canon, checkout, spelled))
    if branch.startswith(("task/", "openhands/")):
        dereg += "git -C %s branch -D %s 2>&1 | tail -1; " % (canon, branch)
    dereg += "rm -rf %s 2>/dev/null; [ -e %s ] && echo STILL || echo GONE" % (checkout, checkout)
    try:
        said_dereg = " ".join(str((oh_post("/bash/execute_bash_command", {"command": dereg, "timeout": 180})
                                   or {}).get("stdout") or "").split())
    except Exception as e:                                       # noqa: BLE001
        said_dereg = "не вийшло: %s" % str(e)[:80]
    log("merge:", "%s: дерево відʼєднано вручну - %s" % (project, said_dereg[:200]))
    if said_dereg.endswith("GONE"):
        card_teardown_record(cid, "gone", "дерево %s відʼєднано й прибрано (%s)" % (checkout, said_dereg[:200]))
        return ""
    got = sk_call("remove_room_tree",''')]
MUST = ["a-merged-room-tree-is-removed-dereg", 'case "$g" in "%s/.git"|"%s/.git") rm -rf "$a"']


def main(argv):
    path = pathlib.Path(argv[1]) if len(argv) == 2 and argv[0] == "--bridge" else DEFAULT
    text = path.read_text(encoding="utf-8")
    if MARK in text:
        print("%s: already patched - nothing changed" % path.name)
    else:
        for old, _new in PAIRS:
            if text.count(old) != 1:
                print("%s: anchor found %d times (want 1):\n%s" % (path.name, text.count(old), old[:240]))
                sys.exit(2)
        for old, new in PAIRS:
            text = text.replace(old, new, 1)
        ast.parse(text, filename=str(path))
        mode = os.stat(path).st_mode & 0o7777
        bak = path.with_name(path.name + ".bak-" + SLUG)
        if not bak.exists():
            shutil.copy2(path, bak)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        print("%s: patched (%d anchors), backup %s" % (path.name, len(PAIRS), bak.name))
    text = path.read_text(encoding="utf-8")
    ast.parse(text, filename=str(path))
    for needle in MUST:
        if needle not in text:
            print("post-install check failed: %s lacks %r" % (path.name, needle))
            sys.exit(3)
    print("ok")


main(sys.argv[1:])
