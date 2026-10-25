#!/usr/bin/env python3
"""Refuse a dependency install into a parallel-safe project's shared node_modules.

rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel, clause 4. A project's rooms are only
ever allowed to run at the same time once it is marked parallel-safe on /tasks - and the one thing that
made the plain one-room-per-project lock necessary for a component in the first place was `npm install`
writing into the tree every room's own `node_modules` is a symlink into: pie-js-12's own room ran it in
that shared tree on 2026-09-26, around its SIGBUS failures (the task's own evidence). Two rooms of the
same parallel-safe project must never do that again - dependencies for such a project are installed by
the rig (`sk-run install`), never by a room.

A project not marked parallel-safe is entirely unaffected by this file: the one-room-per-project lock
still protects it the way it always has, a plain `npm install` there is completely ordinary, and refusing
it would only be in the way.

Which project a room belongs to is read off its own working directory, the same way
`deny-shared-checkout-writes.py` already does: a worktree's own leaf name, resolved back to a project id
by looking for a shared checkout of that name under the projects root or under `libs/`/`components/`. A
room with no worktree of its own (`working_dir` outside `.worktrees/`) is not touched at all - the
one-room lock already covers it and it cannot be running in parallel with anything in the first place.
"""
import json
import os
import re
import sys

if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canvasroots  # noqa: E402 - the one list of the tree's spellings, beside the hooks
ROOTS = canvasroots.shared_roots()
CONTAINERS = ("libs", "components")
WORKTREE = re.compile(r"^(?P<root>.*?)/\.worktrees/(?P<room>[^/]+)(?:/(?P<leaf>[^/]+))?/?$")

# The settings registry's store (rigcore.common.settings), /var/lib/rig on the host, bind-mounted read-only into this
# container as /rig. Its `projects` member is each project's own policy. Read fresh on every call: a project raised to
# parallel-safe must take effect on the next tool call, not on the next room. A copy of the one reader's three lines
# rather than an import: this hook runs in the canvas container, which has no rigcore.
POLICY_FILE = "/rig/settings.json"

INSTALL_RE = re.compile(
    r"\bnpm\s+(install|ci|i)\b"
    r"|\byarn\s+(add|install)\b"
    r"|\bpnpm\s+(add|install)\b",
    re.IGNORECASE,
)

CMD_KEYS = ("command", "cmd", "commands", "input", "text")


def norm(path):
    return os.path.normpath(path).rstrip("/") or "/"


def project_of(working_dir):
    """The project id (e.g. `components/pie-js`) a worktree's own leaf name resolves to, or "" when
    this is not a room worktree at all, or the leaf resolves to no known project."""
    match = WORKTREE.match(norm(working_dir or ""))
    if not match:
        return ""
    leaf = match.group("leaf")
    if not leaf:
        return ""
    for root in ROOTS:
        if os.path.isdir(os.path.join(root, leaf)):
            return leaf
        for container in CONTAINERS:
            if os.path.isdir(os.path.join(root, container, leaf)):
                return "%s/%s" % (container, leaf)
    return ""


def parallel_safe(project):
    try:
        with open(POLICY_FILE, encoding="utf-8") as fh:
            policy = (json.load(fh) or {}).get("projects") or {}
    except (OSError, ValueError, AttributeError):
        return False
    if not isinstance(policy, dict):
        return False
    raw = policy.get(project)
    return isinstance(raw, dict) and bool(raw.get("parallel_safe"))


def command_text(tool_input):
    if not isinstance(tool_input, dict):
        return str(tool_input or "")
    parts = []
    for key in CMD_KEYS:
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

    text = command_text(event.get("tool_input"))
    if not text.strip() or not INSTALL_RE.search(text):
        return 0

    project = project_of(event.get("working_dir") or "")
    if not project or not parallel_safe(project):
        return 0                                    # not a parallel-safe project: not this guard's business

    print(json.dumps({
        "decision": "deny",
        "reason": (
            "Refused: `%s` writes into %s's shared `node_modules` - this project runs more than one "
            "room at once (it is marked parallel-safe), and two rooms installing into the same tree is "
            "exactly what the one-room-per-project lock existed to prevent before this project was "
            "raised past it. Dependencies here are installed by the rig, not by a room - report what you "
            "needed and continue without it, or run the ServerKit tool `install_deps(app, worktree)` yourself "
            "(`sk-run` is not on this sandbox's PATH, and neither is it on a sub-agent's)."
            % (text.strip()[:160], project)),
    }, ensure_ascii=False))
    return 2


if __name__ == "__main__":
    sys.exit(main())
