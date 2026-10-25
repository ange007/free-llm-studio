#!/usr/bin/env python3
"""Record that a room wrote into a project's MAIN tree, so the merge can tell a room's leftover from a person's edit.

rig-canvas-2026-10-08-hooks-feed-the-dirty-tree-writer-ledger. `rigcore.merge.dirt` names the writer of each
uncommitted file in a main tree; its strongest evidence is a ledger row, and measured 2026-10-11 nothing wrote one: on
host 109 no ledger existed, so every leftover that differed from a room's branch read "unknown" and blocked a merge.
This hook is what writes the room rows. It never blocks and never prints: it only looks and appends.

Two events, one file:
  * PreToolUse (called last by hooks-dispatch.py, so a call another guard refused is not recorded):
      - a file_editor `create`/`str_replace`/`insert` whose path lies in a main tree is recorded at once;
      - a shell command: the main trees it can touch (the working dir and every projects-root path the text names)
        get their `git status` fingerprinted into `hooks-state/dirt-<session>.json`. No shell parsing.
  * PostToolUse (its own entry in hooks.json): the same trees are fingerprinted again and every file whose status line
    or size/mtime differs from before is recorded. A command that changed nothing records nothing.
A "main tree" is a project's own checkout under the projects root; anything under `.worktrees/` is a room's own tree
and is not recorded. Rows go to `<ledger>/room-<session>.jsonl` (this room is that file's only writer, so the bridge and
the container never share a lock file); the shape is documented in rigcore/merge/dirt.py, the only reader.

Known limit: a change the OWNER or another room makes inside the same tree while one of this room's commands runs is
attributed to this room too (the window is that one command). A later edit is never blamed on an older row: the reader
ignores a row older than the file's mtime by more than its slack.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canvasroots  # noqa: E402 - the one list of the tree's spellings, beside the hooks
ROOTS = canvasroots.shared_roots()
LEDGER_DIR = os.environ.get("DIRT_LEDGER_DIR", "/home/openhands/.openhands/dirt-writes")
STATE_DIR = os.environ.get("DIRT_STATE_DIR", "/home/openhands/.openhands/hooks-state")
EDITOR_WRITES = {"create", "str_replace", "insert", "write", "append", "overwrite", "edit", "undo_edit"}
SHELL_WORDS = ("terminal", "bash", "shell", "exec", "cmd")
MAX_TREES = 2                      # a command naming more trees than this fingerprints the first ones only
MAX_FILES = 3000                   # a status longer than this is a build artefact tree, not an edit
MAX_ROWS = 200                     # rows one command may record
KEEP_ROWS = 400                    # rows kept per room file (the same ceiling dirt.MAX_LEDGER)
STATUS_TIMEOUT_S = 6


def store():
    """The rig's shared store helper (`filestore.py`, installed next to this file), or None."""
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "filestore.py")
        spec = importlib.util.spec_from_file_location("hook_filestore", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:                                        # noqa: BLE001
        return None


def main_tree(path):
    """(tree, project) when `path` lies in a project's main checkout, else None. `project` is the tree's path under
    the projects root (`vicus`, `libs/foundation`). The root itself carries an empty .git (compose comment), so the
    walk starts below it."""
    path = os.path.normpath(str(path or ""))
    for root in ROOTS:
        if not path.startswith(root + "/"):
            continue
        parts = path[len(root) + 1:].split("/")
        if ".worktrees" in parts:
            return None
        walk = root
        for part in parts:
            walk = walk + "/" + part
            if os.path.exists(walk + "/.git"):
                return walk, walk[len(root) + 1:]
    return None


def shell_trees(event):
    """Main trees a shell command can touch: its working dir and every projects-root path its text names."""
    tool_input = event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
    text = " ".join(str(tool_input.get(k) or "") for k in ("command", "cmd", "input", "text"))
    candidates = [str(event.get("working_dir") or "")]
    for root in ROOTS:
        candidates += re.findall(re.escape(root) + r"/[^\s'\";&|<>()$`]+", text)
    found = {}
    for candidate in candidates:
        hit = main_tree(candidate) if candidate else None
        if hit:
            found[hit[0]] = hit[1]
    return dict(list(found.items())[:MAX_TREES])


def status(tree):
    """{path: [status code, size, mtime_ns]} of `git status` in `tree`, or None when git could not say."""
    try:
        done = subprocess.run(["git", "-C", tree, "status", "--porcelain=v1", "-z", "-uall"],
                              capture_output=True, timeout=STATUS_TIMEOUT_S)
    except Exception:                                        # noqa: BLE001 - slow or broken: record nothing
        return None
    if done.returncode != 0:
        return None
    rows, parts, i = {}, done.stdout.decode("utf-8", "replace").split("\0"), 0
    while i < len(parts) and len(rows) < MAX_FILES:
        entry, i = parts[i], i + 1
        if len(entry) < 4:
            continue
        code, path = entry[:2], entry[3:]
        if code[0] in "RC":
            i += 1                                           # a rename carries its old path as the next field
        try:
            seen = os.stat(tree + "/" + path)
            rows[path] = [code, seen.st_size, seen.st_mtime_ns]
        except OSError:
            rows[path] = [code, 0, 0]
    return rows


def record(fs, session, project, path, note):
    row = {"project": project, "path": path, "kind": "room", "cid": session, "task": "", "note": note[:120],
           "at": time.time()}
    try:
        os.makedirs(LEDGER_DIR, exist_ok=True)
        os.chmod(LEDGER_DIR, 0o777)                          # the bridge (root) and this container's uid both write here
    except OSError:
        pass
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", session)[:64]
    fs.append_jsonl(os.path.join(LEDGER_DIR, "room-%s.jsonl" % safe), row, keep=KEEP_ROWS)


def state_path(session):
    return os.path.join(STATE_DIR, "dirt-%s.json" % re.sub(r"[^A-Za-z0-9._-]+", "_", session)[:64])


def before(fs, event, session):
    tool = str(event.get("tool_name") or "").lower()
    args = event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
    if "editor" in tool:
        if str(args.get("command") or "").lower() in EDITOR_WRITES:
            hit = main_tree(args.get("path"))
            if hit:
                path = os.path.normpath(str(args.get("path")))[len(hit[0]) + 1:]
                record(fs, session, hit[1], path, "editor %s" % args.get("command"))
        return
    if not any(word in tool for word in SHELL_WORDS):
        return
    trees = shell_trees(event)
    snaps = {tree: {"project": project, "files": status(tree)} for tree, project in trees.items()}
    snaps = {tree: snap for tree, snap in snaps.items() if snap["files"] is not None}
    if snaps:
        fs.write_json(state_path(session), {"at": time.time(), "trees": snaps, "command": _command(args)})


def _command(args):
    return " ".join(str(args.get("command") or args.get("cmd") or "").split())[:60]


def after(fs, event, session):
    saved = fs.read_json(state_path(session), {}, dict)
    trees = saved.get("trees") or {}
    if not trees:
        return
    fs.discard(state_path(session))
    left = MAX_ROWS
    for tree, snap in trees.items():
        now = status(tree)
        if now is None:
            continue
        was = snap.get("files") or {}
        for path, sig in sorted(now.items()):
            if left > 0 and was.get(path) != sig:
                record(fs, session, snap.get("project") or "", path, "shell: %s" % saved.get("command", ""))
                left -= 1


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                        # noqa: BLE001
        return 0
    if not isinstance(event, dict):
        return 0
    fs = store()
    session = str(event.get("session_id") or event.get("conversation_id") or "")
    if fs is None or not session:
        return 0
    kind = str(event.get("event_type") or event.get("hook_event_name") or "").lower()
    try:
        (after if kind.startswith("post") else before)(fs, event, session)
    except Exception as e:                                   # noqa: BLE001 - a recorder must never take the agent's hands away
        print("record-dirt: %s" % str(e)[:120], file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
