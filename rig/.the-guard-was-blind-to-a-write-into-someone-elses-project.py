#!/usr/bin/env python3
"""Narrow the cross-project exception `deny-shared-checkout-writes.py` was shipped with today.

That guard's own docstring carves out an exception on purpose: "Writing to a *different* project's
checkout is left alone... cross-project work is a real thing here (a room filing a task file into
free-llm, for one)". Measured minutes later, live: room `64f9ee49` (worktree only in `libs/@foundation`,
task `foundation-assets-13-file-url-in-ssr`) wrote two throwaway Playwright specs straight into the
**shared** `vicus` checkout - a project it had no worktree in at all - because that is exactly the
exception the guard leaves open. Its own file header even says "not a keeper test", so it was never meant
to be committed anywhere; it landed in the tree `vicus-app-1` serves regardless.

The fix keeps the cited legitimate case (a task file dropped into another project's `docs/TASKS/`) and
closes everything else: a cross-project write now has to land under `<project>/docs/TASKS/` to be allowed;
anything else outside a room's own tree is refused, the same way an own-project write already is.

Idempotent: a no-op once the marker is present.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/canvas-workspace/deny-shared-checkout-writes.py"
LIVE_HOOK_DIR = "/root/.openhands-canvas/hooks"
LIVE = LIVE_HOOK_DIR + "/deny-shared-checkout-writes.py"
BAK = LIVE + ".bak-cross-project-gap"
MARKER = "def all_project_checkouts("

OLD_DOCSTRING_TAIL = '''  * only into that room's own project's shared checkout, or into another room's worktree. Writing to a
    *different* project's checkout is left alone on purpose: cross-project work is a real thing here
    (a room filing a task file into free-llm, for one), and a guard that breaks it would be turned off.
'''

NEW_DOCSTRING_TAIL = '''  * into that room's own project's shared checkout, into another room's worktree, or into a
    *different* project's shared checkout outside its `docs/TASKS/` - which stays open, since cross-project
    work is real (a room filing a task file into free-llm, for one).

    Widened 2026-09-21, minutes after the first version shipped: room `64f9ee49`, worktree only in
    `libs/@foundation`, used the cross-project exception exactly as designed and wrote two files marked
    "not a keeper test" straight into the shared `vicus` checkout - a project it held no tree in at all.
    The exception now covers only what it was written for.
'''

OLD_SHARED_FN = '''def shared_checkouts(leaf):
    """Where the project the room is working on lives when it is *not* a worktree."""
    found = []
    if not leaf:
        return found
    for root in ROOTS:
        for where in [os.path.join(root, leaf)] + [os.path.join(root, c, leaf) for c in CONTAINERS]:
            if os.path.isdir(where) and norm(where) not in found:
                found.append(norm(where))
    return found
'''

NEW_SHARED_FN = '''def shared_checkouts(leaf):
    """Where the project the room is working on lives when it is *not* a worktree."""
    found = []
    if not leaf:
        return found
    for root in ROOTS:
        for where in [os.path.join(root, leaf)] + [os.path.join(root, c, leaf) for c in CONTAINERS]:
            if os.path.isdir(where) and norm(where) not in found:
                found.append(norm(where))
    return found


def all_project_checkouts(exclude_leaf):
    """Every *other* project's shared checkout: {normalised path: project name}.

    Same shape as `shared_checkouts()`, widened to every project rather than one leaf - this is what lets
    a cross-project write be judged instead of waved through. `exclude_leaf` is the room's own project, so
    its checkout is never doubly reported here (the earlier, stricter check already owns that path).
    """
    found = {}
    for root in ROOTS:
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for name in names:
            if name.startswith(".") or name == exclude_leaf:
                continue
            top = os.path.join(root, name)
            if not os.path.isdir(top):
                continue
            if name in CONTAINERS:
                try:
                    subnames = os.listdir(top)
                except OSError:
                    subnames = []
                for sub in subnames:
                    if sub == exclude_leaf or sub.startswith("."):
                        continue
                    sp = os.path.join(top, sub)
                    if os.path.isdir(os.path.join(sp, ".git")):
                        found[norm(sp)] = sub
            elif os.path.isdir(os.path.join(top, ".git")):
                found[norm(top)] = name
    return found
'''

OLD_LOOP_TAIL = '''            if any(under(path, base) for base in trees):
                print(json.dumps({
                    "decision": "deny",
                    "reason": (
                        "Refused: `%s` belongs to another room's worktree, not to yours. Rooms run "
                        "concurrently and each owns one tree; writing into somebody else's corrupts a "
                        "task you cannot see. Your own tree is `%s` (room %s) - stay inside it."
                        % (path, own, str(room)[:8])),
                }, ensure_ascii=False))
                return 2
    return 0
'''

NEW_LOOP_TAIL = '''            if any(under(path, base) for base in trees):
                print(json.dumps({
                    "decision": "deny",
                    "reason": (
                        "Refused: `%s` belongs to another room's worktree, not to yours. Rooms run "
                        "concurrently and each owns one tree; writing into somebody else's corrupts a "
                        "task you cannot see. Your own tree is `%s` (room %s) - stay inside it."
                        % (path, own, str(room)[:8])),
                }, ensure_ascii=False))
                return 2
            other = next(((base, name) for base, name in others.items() if under(path, base)), None)
            if other:
                base, project = other
                rel = os.path.relpath(path, base)
                if rel == "docs/TASKS" or rel.startswith("docs/TASKS" + os.sep):
                    continue                            # the one cross-project case this guard leaves open
                print(json.dumps({
                    "decision": "deny",
                    "reason": (
                        "Refused: `%s` is inside `%s`'s shared checkout, a project you have no worktree "
                        "in at all. Measured 2026-09-21: a room used exactly this path to drop a "
                        "throwaway file straight into another project's live tree.\\n"
                        "The one cross-project write this guard allows is a task file under "
                        "`%s/docs/TASKS/` - everything else belongs in your own project, or nowhere."
                        % (path, project, project)),
                }, ensure_ascii=False))
                return 2
    return 0
'''

OLD_SHARED_CALL = '''    shared = shared_checkouts(leaf)
    trees = [norm(os.path.join(root, ".worktrees")) for root in ROOTS]'''
NEW_SHARED_CALL = '''    shared = shared_checkouts(leaf)
    others = all_project_checkouts(leaf)
    trees = [norm(os.path.join(root, ".worktrees")) for root in ROOTS]'''


def main():
    src = open(LOCAL, encoding="utf-8").read()
    if MARKER in src:
        print("local source already patched")
    else:
        for name, chunk in (("docstring tail", OLD_DOCSTRING_TAIL), ("shared_checkouts", OLD_SHARED_FN),
                            ("loop tail", OLD_LOOP_TAIL), ("shared call", OLD_SHARED_CALL)):
            if src.count(chunk) != 1:
                print("the %s block is not where it was expected (%d matches) - aborting"
                      % (name, src.count(chunk)), file=sys.stderr)
                return 1
        src = src.replace(OLD_DOCSTRING_TAIL, NEW_DOCSTRING_TAIL, 1)
        src = src.replace(OLD_SHARED_FN, NEW_SHARED_FN, 1)
        src = src.replace(OLD_LOOP_TAIL, NEW_LOOP_TAIL, 1)
        src = src.replace(OLD_SHARED_CALL, NEW_SHARED_CALL, 1)
        ast.parse(src)
        open(LOCAL, "w", encoding="utf-8").write(src)
        print("local source patched")

    ast.parse(open(LOCAL, encoding="utf-8").read())

    def ssh(cmd):
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=120)

    live = ssh("grep -c '%s' %s || true" % (MARKER, LIVE)).stdout.strip()
    if live.isdigit() and int(live) > 0:
        print("already installed live, nothing to do")
        return 0

    mode = ssh("stat -c %a " + LIVE)
    if mode.returncode != 0:
        print("could not read the live file: " + mode.stderr, file=sys.stderr)
        return 1
    mode = mode.stdout.strip()

    if ssh("cp -p %s %s" % (LIVE, BAK)).returncode != 0:
        print("backup failed", file=sys.stderr)
        return 1

    tmp = "/tmp/deny-shared-checkout-writes.cross-project-gap"
    up = subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                         LOCAL, "%s:%s" % (HOST, tmp)], capture_output=True, text=True, timeout=120)
    if up.returncode != 0:
        print("scp failed: " + up.stderr, file=sys.stderr)
        return 1

    check = "python3 -c " + repr("import ast; ast.parse(open('%s').read())" % tmp)
    install = ssh("%s && chmod %s %s && mv %s %s" % (check, mode, tmp, tmp, LIVE))
    if install.returncode != 0:
        print("install failed: " + install.stderr, file=sys.stderr)
        return 1

    after = ssh("grep -c '%s' %s || true" % (MARKER, LIVE)).stdout.strip()
    if not after.isdigit() or int(after) < 1:
        print("post-install verify failed", file=sys.stderr)
        return 1
    in_bak = ssh("grep -c '%s' %s || true" % (MARKER, BAK)).stdout.strip()
    if not in_bak.isdigit() or int(in_bak) != 0:
        print("the backup already carries the change - refusing", file=sys.stderr)
        return 1

    print("installed and verified (a per-call hook - nothing to restart)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
