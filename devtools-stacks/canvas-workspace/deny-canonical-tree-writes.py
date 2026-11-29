#!/usr/bin/env python3
"""Refuse a room stepping into the canonical project tree, and refuse a dependency install anywhere.

rig-canvas-2026-09-29-a-room-can-write-into-the-live-project-tree: room 00bb4905 ran `cd
/workspace/vicus && composer install --no-dev` at 2026-09-28T20:44:51Z - in the canonical checkout,
not its own worktree (`/workspace/.worktrees/00bb4905.../vicus`) - rewriting the live `vendor/` and
crash-looping `vicus-queue`. The panel's own notices already reported "A room wrote into a SHARED
checkout" for 3fb8ede1 and 40b95573 the same way.

Two things this file refuses, for a room that has a worktree of its own (`working_dir` matches
`<root>/.worktrees/<room>/<leaf>` - an ordinary conversation on the shared checkout is untouched, the
same carve-out `deny-shared-checkout-writes.py` already makes):

1. A shell command that `cd`s (or `pushd`s) into the canonical checkout of ANY project, or into
   another room's worktree - before this file, a command's own destination arguments were the only
   thing checked (`deny-shared-checkout-writes.py`); `composer install`, `npm install`, `rm -rf
   vendor` and a plain `ls` all name no path at all once the room has already `cd`'d there, so nothing
   caught the `cd` itself. This checks the `cd` targets in a command line the same way that file
   checks write targets - resolved against `working_dir`, matched against the same shared-checkout and
   other-worktree tables.

2. `composer install`/`update`/`require`, `npm install`/`ci`/`add`, `yarn add`/`install`, `pnpm
   add`/`install` - anywhere, not only in the canonical tree. Dependencies are installed by the rig
   (`sk-run install`), never by a room, in *any* of its own trees too - a room's own worktree is
   perfectly safe to write into, but a dependency install there still writes a `vendor/`/
   `node_modules` sk-run's own install step already owns, and a room that can run it once can run it
   in the canonical tree by mistake the same way 00bb4905 did (`deny-npm-install.py` catches only a
   parallel-safe project's install into a *shared* tree - a narrower, already-shipped rule this one
   does not replace).

Rig-side calls never reach this file at all: `pre_tool_use` hooks are the canvas SDK's own wrapper
around an *agent's* tool call inside its conversation loop (`hooks-dispatch.py`, wired in through
`.openhands/hooks.json` - see `oh-hooks-apply`). The bridge's own `execute_bash_command` calls
(`oh_post("/bash/execute_bash_command", ...)` in bridge.py) go straight to the canvas sandbox's HTTP
API - a different door, never through the SDK's tool-execution path a hook can see at all. The same is
already true of every other guard in this directory (`deny-git-writes.py` does not special-case the
bridge's own commits either, for the same reason) - confirmed by grep across bridge.py: every
`execute_bash_command` call there is a direct `oh_post`, never a `tool_name`-shaped event this file's
`main()` would even be given.
"""
import json
import os
import posixpath
import re
import shlex
import sys

if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canvasroots  # noqa: E402 - the one list of the tree's spellings, beside the hooks
ROOTS = canvasroots.shared_roots()
CONTAINERS = ("libs", "components")
WORKTREE = re.compile(r"^(?P<root>.*?)/\.worktrees/(?P<room>[^/]+)(?:/(?P<leaf>[^/]+))?/?$")

INSTALL_RE = re.compile(
    r"\bcomposer\s+(install|update|require)\b"
    r"|\bnpm\s+(install|ci|add)\b"
    r"|\byarn\s+(add|install)\b"
    r"|\bpnpm\s+(add|install)\b",
    re.IGNORECASE,
)


def norm(path):
    return os.path.normpath(path).rstrip("/") or "/"


def under(path, base):
    base = norm(base)
    return path == base or path.startswith(base + "/")


def shared_checkouts(leaf):
    """Where the project a room is working on lives when it is *not* a worktree - joined with
    `posixpath.join`, not `os.path.join`: `ROOTS` are always forward-slash (this file only ever runs
    on Linux, inside the canvas container), and `os.path.join` would use the native separator of
    whatever platform runs the test suite instead."""
    found = []
    if not leaf:
        return found
    for root in ROOTS:
        for where in [posixpath.join(root, leaf)] + [posixpath.join(root, c, leaf) for c in CONTAINERS]:
            if os.path.isdir(where) and norm(where) not in found:
                found.append(norm(where))
    return found


def all_project_checkouts(exclude_leaf):
    found = {}
    for root in ROOTS:
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for name in names:
            if name.startswith(".") or name == exclude_leaf:
                continue
            top = posixpath.join(root, name)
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
                    sp = posixpath.join(top, sub)
                    if os.path.isdir(posixpath.join(sp, ".git")):
                        found[norm(sp)] = sub
            elif os.path.isdir(posixpath.join(top, ".git")):
                found[norm(top)] = name
    return found


def resolve(path, working_dir):
    if not path:
        return norm(working_dir)
    raw = path if os.path.isabs(path) or path.startswith("/") else posixpath.join(working_dir, path)
    return norm(raw)


def cd_targets(text):
    """Every path a `cd`/`pushd` in this command line names - conservative: an unparseable piece is
    skipped rather than guessed at."""
    targets = []
    for piece in re.split(r"[;&|\n]+", text or ""):
        try:
            words = shlex.split(piece, comments=True)
        except ValueError:
            continue
        if not words:
            continue
        head = os.path.basename(words[0])
        if head in ("cd", "pushd") and len(words) > 1:
            arg = next((w for w in words[1:] if not w.startswith("-")), None)
            if arg:
                targets.append(arg)
    return targets


def command_text(tool_input):
    if not isinstance(tool_input, dict):
        return str(tool_input or "")
    parts = []
    for key in ("command", "cmd", "commands", "input", "text"):
        value = tool_input.get(key)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            parts.extend(str(item) for item in value)
    return "\n".join(parts)


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                        # noqa: BLE001 - an unreadable event stops nobody
        return 0

    tool = (event.get("tool_name") or "").lower()
    if not any(word in tool for word in ("terminal", "bash", "shell", "exec", "cmd", "run")):
        return 0

    working_dir = str(event.get("working_dir") or "") or os.getcwd()
    match = WORKTREE.match(norm(working_dir))
    if not match:
        return 0                                    # no worktree of its own: not this guard's business

    own = norm(working_dir)
    room = match.group("room")
    leaf = match.group("leaf")
    text = command_text(event.get("tool_input"))
    if not text.strip():
        return 0

    m = INSTALL_RE.search(text)
    if m:
        print(json.dumps({
            "decision": "deny",
            "reason": (
                "Refused: `%s` installs dependencies directly - the rig installs them instead "
                "(`sk-run install`), in any of a room's trees, canonical or its own. Report what you "
                "needed installed and continue without it, or ask for `sk-run install` to be run for "
                "you; your own worktree for this task is `%s`."
                % (m.group(0).strip(), own)),
        }, ensure_ascii=False))
        return 2

    shared = shared_checkouts(leaf)
    others = all_project_checkouts(leaf)
    trees = [norm(posixpath.join(root, ".worktrees")) for root in ROOTS]
    mine = [norm(posixpath.join(root, ".worktrees", room)) for root in ROOTS] + [own]

    for raw_target in cd_targets(text):
        path = resolve(raw_target, own)
        if any(under(path, base) for base in mine):
            continue                                        # its own tree: always allowed
        hit = next((base for base in shared if under(path, base)), "")
        if hit:
            print(json.dumps({
                "decision": "deny",
                "reason": (
                    "Refused: `cd %s` steps into the SHARED checkout of this project, not into your "
                    "worktree. That directory is what the live containers serve and what every other "
                    "room reads as master - working there (even just to run a command) escapes your "
                    "branch, escapes review, and can rewrite the running site (measured 2026-09-28: a "
                    "room ran `composer install` there and rewrote vicus's live `vendor/`, crash-"
                    "looping `vicus-queue`).\n"
                    "Your own tree for this task is `%s` - `cd` there instead." % (raw_target, own)),
            }, ensure_ascii=False))
            return 2
        if any(under(path, base) for base in trees):
            print(json.dumps({
                "decision": "deny",
                "reason": (
                    "Refused: `cd %s` steps into another room's worktree, not yours. Your own tree is "
                    "`%s` (room %s) - stay inside it." % (raw_target, own, str(room)[:8])),
            }, ensure_ascii=False))
            return 2
        other = next(((base, name) for base, name in others.items() if under(path, base)), None)
        if other:
            base, project = other
            # `posixpath.relpath`, not `os.path.relpath`: forward-slash result on every platform this
            # file (Linux-only in production) or its test suite (any platform) happens to run on.
            rel = posixpath.relpath(path, base)
            if (rel == "docs/TASKS" or rel.startswith("docs/TASKS/")) and not canvasroots.tasks_copy_closed(path):
                continue                                    # the one cross-project case left open - unless the project's copy is read-only (C4 rule 3)
            print(json.dumps({
                "decision": "deny",
                "reason": (
                    "Refused: `cd %s` steps into `%s`'s shared checkout, a project you have no "
                    "worktree in at all. Stay in your own tree (`%s`), or ask for a worktree there "
                    "too." % (raw_target, project, own)),
            }, ensure_ascii=False))
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
