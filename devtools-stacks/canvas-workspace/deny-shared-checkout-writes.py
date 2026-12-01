#!/usr/bin/env python3
"""Refuse a write into the shared checkout from a room that has a worktree of its own.

Measured 2026-09-21: room `ec726fc7` was dispatched with `worktree: true` and a correct working
directory of `/workspace/.worktrees/ec726fc7-…/vicus`. It wrote eight files into
`/opt/data/cloud/mega/Domains/vicus` as well — the shared checkout `vicus-app-1` serves `/app` from.
Seven of the eight were byte-identical to the same paths in its own tree, so it saved the same work
twice, once correctly and once into the tree the live site reads. `rig-canvas-19` had already fixed
this once by giving every room a real worktree; this room had one and wrote outside it anyway.

Nothing was broken. From inside the canvas container the same projects root is mounted three times —
`/workspace`, `/projects` and `/opt/data/cloud/mega/Domains` — so `/workspace/<project>` is the shared
checkout and is reachable from any room. Only a convention separated it from the room's own tree, and a
convention is not a guard.

Reproduced before this was written, on a disposable project, with the payload dumped from a real run:

    {"event_type": "PreToolUse", "tool_name": "file_editor",
     "tool_input": {"command": "create", "path": "/workspace/hookguard-probe/src/probe-shared.txt", …},
     "session_id": "7a12e0da-…", "working_dir": "/workspace/.worktrees/7a12e0da-…/hookguard-probe"}

`working_dir` is in every event, which is the whole of what this needs: a room with a worktree says so
in its own working directory, and a room without one cannot match the pattern at all.

What is refused, and nothing else:

  * only when `working_dir` is `<root>/.worktrees/<room>/<leaf>` — an ordinary conversation, whose
    working directory is the project itself, never matches and is never touched. That is deliberate:
    refusing writes there would break normal use of the canvas, where the shared checkout is the only
    tree there is.
  * only a *write*: the file editor's create/insert/replace commands, and the shell verbs that move
    bytes (a redirect target, `cp`/`mv`/`tee`/`rm`/`sed -i` and friends). Reading the shared checkout
    stays free — a room compares itself against master all the time.
  * into that room's own project's shared checkout, into another room's worktree, or into a
    *different* project's shared checkout outside its `docs/TASKS/` - which stays open, since cross-project
    work is real (a room filing a task file into free-llm, for one).

    Widened 2026-09-21, minutes after the first version shipped: room `64f9ee49`, worktree only in
    `libs/@foundation`, used the cross-project exception exactly as designed and wrote two files marked
    "not a keeper test" straight into the shared `vicus` checkout - a project it held no tree in at all.
    The exception now covers only what it was written for.

There is no relief valve, unlike `dedupe-reads.py` and `big-read-guard.py`. Those refuse something the
agent may legitimately need, so they let one call through every so often to avoid a deadlock. This one
cannot deadlock anything: the same write succeeds one directory over, and the refusal says which
directory. A valve here would just be the defect on a timer.
"""
import json
import os
import re
import shlex
import sys

# The same tree is mounted at each of these inside the canvas container (docker inspect agent-canvas).
# A path under any of them is the shared checkout; `/workspace` is only the most familiar name for it.
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canvasroots  # noqa: E402 - the one list of the tree's spellings, beside the hooks
ROOTS = canvasroots.shared_roots()

# Directories that hold packages rather than being one - the same list `oh-hooks-apply` walks. A room on
# `libs/@foundation` gets a worktree whose leaf is `@foundation`, so the shared checkout has to be looked
# for one level down as well.
CONTAINERS = ("libs", "components")

WORKTREE = re.compile(r"^(?P<root>.*?)/\.worktrees/(?P<room>[^/]+)(?:/(?P<leaf>[^/]+))?/?$")

# `view` and `undo_edit` are not here: the first reads, the second cannot reach a file this guard
# would have let be written in the first place.
EDITOR_WRITES = {"create", "write", "insert", "str_replace", "str_replace_editor", "edit", "append"}

# Shell verbs whose *last* argument is what they write.
DEST_LAST = {"cp", "mv", "install", "ln", "rsync"}
# Shell verbs whose every path argument is written.
DEST_ALL = {"tee", "touch", "mkdir", "rm", "rmdir", "truncate", "chmod", "chown", "dd", "patch"}


def norm(path):
    return os.path.normpath(path).rstrip("/") or "/"


def under(path, base):
    base = norm(base)
    return path == base or path.startswith(base + "/")


def candidates(path, working_dir):
    """Every spelling of one target worth checking: as written, and with its parent resolved.

    A new file has no inode to resolve, so the parent is what gets `realpath`'d; the unresolved form is
    kept too, because the roots above are bind mounts rather than symlinks and `realpath` will not map
    one onto another.
    """
    if not path:
        return []
    raw = path if os.path.isabs(path) else os.path.join(working_dir, path)
    out = [norm(raw)]
    parent = os.path.dirname(raw) or "/"
    try:
        resolved = os.path.join(os.path.realpath(parent), os.path.basename(raw))
    except OSError:
        resolved = raw
    if norm(resolved) not in out:
        out.append(norm(resolved))
    return out


def shared_checkouts(leaf):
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


def editor_targets(args):
    if str(args.get("command") or "").lower() not in EDITOR_WRITES:
        return []
    return [str(args.get("path") or "")]


def shell_targets(text):
    """Paths a shell line would write to. Conservative: unparseable means no opinion."""
    targets = []
    for piece in re.split(r"[;&|\n]+", text or ""):
        try:
            words = shlex.split(piece, comments=True)
        except ValueError:
            continue
        # redirects first: `> path`, `>> path`, `2> path`
        for index, word in enumerate(words):
            hit = re.match(r"^\d*>>?$", word)
            if hit and index + 1 < len(words):
                targets.append(words[index + 1])
            elif re.match(r"^\d*>>?[^>]", word):
                targets.append(re.sub(r"^\d*>>?", "", word))
        words = [w for w in words if not re.match(r"^\d*>>?", w)]
        if not words:
            continue
        head = os.path.basename(words[0])
        rest = words[1:]
        if head == "sed" and not any(a.startswith("-i") for a in rest):
            continue                                    # sed without -i only prints
        if head in DEST_LAST:
            paths = [a for a in rest if not a.startswith("-")]
            if paths:
                targets.append(paths[-1])
                if head == "mv":
                    # A move also WRITES its sources - it removes them. Only the destination used to
                    # be looked at, so `mv /workspace/<project> /workspace/<project>_temp` (new name,
                    # no project there, nothing to match) passed (2026-10-05, a room renamed the live
                    # checkout of an app). The sources of a move are judged like any other write.
                    targets.extend(paths[:-1])
        elif head in DEST_ALL or head == "sed":
            targets.extend(a for a in rest if not a.startswith("-"))
    return [t for t in targets if t and not t.startswith("$")]


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                   # noqa: BLE001 - an unreadable event stops nobody
        return 0

    working_dir = str(event.get("working_dir") or "") or os.getcwd()
    match = WORKTREE.match(norm(working_dir))
    if not match:
        return 0                                        # no worktree of its own: not this guard's business

    own = norm(working_dir)
    room = match.group("room")
    leaf = match.group("leaf")
    tool = (event.get("tool_name") or "").lower()
    args = event.get("tool_input") or {}
    if not isinstance(args, dict):
        return 0

    if "editor" in tool:
        wanted = editor_targets(args)
    elif any(word in tool for word in ("terminal", "bash", "shell", "exec")):
        text = "\n".join(str(args.get(k) or "") for k in ("command", "cmd", "input", "text"))
        wanted = shell_targets(text)
    else:
        return 0

    shared = shared_checkouts(leaf)
    others = all_project_checkouts(leaf)
    trees = [norm(os.path.join(root, ".worktrees")) for root in ROOTS]
    # A room dispatched on two projects gets a tree per project under one room id; all of them are its own.
    mine = [norm(os.path.join(root, ".worktrees", room)) for root in ROOTS] + [own]

    for target in wanted:
        for path in candidates(target, own):
            if any(under(path, base) for base in mine):
                break                                   # its own tree: the right place, always allowed
            hit = next((base for base in shared if under(path, base)), "")
            if hit:
                inside = os.path.join(own, os.path.relpath(path, hit))
                print(json.dumps({
                    "decision": "deny",
                    "reason": (
                        "Refused: `%s` is inside the SHARED checkout of this project, not inside your "
                        "worktree. That directory is what the live containers serve (`vicus-app-1` "
                        "mounts /app from it) and what every other room reads as master - a write there "
                        "escapes your branch, escapes review, and changes the running site.\n"
                        "Your own tree for this task is `%s`. Write the same file at `%s` instead - the "
                        "path is identical below the project root, only the root differs. If you reached "
                        "that path by joining the project's *name* onto /workspace, join it onto your "
                        "working directory instead, or use a path relative to it."
                        % (path, own, inside)),
                }, ensure_ascii=False))
                return 2
            if any(under(path, base) for base in trees):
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
                if (rel == "docs/TASKS" or rel.startswith("docs/TASKS" + os.sep)) and not canvasroots.tasks_copy_closed(path):
                    continue                            # the one cross-project case this guard leaves open - unless the copy is read-only (C4 rule 3)
                print(json.dumps({
                    "decision": "deny",
                    "reason": (
                        "Refused: `%s` is inside `%s`'s shared checkout, a project you have no worktree "
                        "in at all. Measured 2026-09-21: a room used exactly this path to drop a "
                        "throwaway file straight into another project's live tree.\n"
                        "The one cross-project write this guard allows is a task file under "
                        "`%s/docs/TASKS/` - everything else belongs in your own project, or nowhere."
                        % (path, project, project)),
                }, ensure_ascii=False))
                return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
