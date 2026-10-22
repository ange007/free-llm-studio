"""The writer ledger of project main trees: who wrote a file there (a room, a rig tool, a person).

Level 0 on purpose: a rig tool at any level (`rigcore.split`, the merge, hygiene) must be able to say "I wrote this" and
`rigcore.merge.dirt` must be able to read it. Only `rigcore.merge.dirt` turns rows into a decision.

One directory, `DIRT_LEDGER_DIR` (`/canvas/dirt-writes` in the bridge, `/home/openhands/.openhands/dirt-writes` in the canvas
container, `/root/.openhands-canvas/dirt-writes` on host 109: one folder), one `.jsonl` file per writer:
`room-<cid>.jsonl` (the canvas hook `record-dirt.py` appends there; it carries a copy of this row shape), `tool.jsonl` (rig
tools), `person.jsonl` (`rig-dirt mine`). A file has one writing side, so the bridge (root) and the container (another uid)
never fight over one lock file; every append goes through `filestore.append_jsonl`.

A row is {"project", "path", "kind", "cid", "task", "note", "at"}: `project` is the tree's path under the projects root
(`vicus`, `libs/foundation`), `path` is relative to that tree, `at` is epoch seconds.
"""
import os
import re
import time

import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.projectlist as _projectlist

KIND_ROOM = "room"
KIND_TOOL = "tool"
KIND_PERSON = "person"

LEDGER_DAYS = 30                     # a writer file untouched for this long is not read (a room's file ends with the room)
MAX_ROWS = 400                       # rows kept per writer file
_SAFE_WORD = re.compile(r"[^A-Za-z0-9._-]+")


def ledger_dir():
    return _config.DIRT_LEDGER_DIR


def project_of(root):
    """The ledger's name for the tree at `root`: its path under the projects root (`vicus`, `libs/foundation`). The host
    and the bridge see the projects root at different paths, so a root outside both falls back to its last segment (plus
    its container folder)."""
    root = os.path.normpath(str(root)).replace(os.sep, "/")
    for base in (_config.CANVAS_PROJECT_ROOT, _config.CANON_ROOT):
        base = str(base or "").rstrip("/")
        if base and root.startswith(base + "/"):
            return root[len(base) + 1:]
    parts = root.split("/")
    return "/".join(parts[-2:]) if len(parts) > 1 and parts[-2] in _projectlist.CONTAINERS else parts[-1]


def writer_file(kind, cid=""):
    if kind == KIND_ROOM and cid:
        return "room-%s.jsonl" % _SAFE_WORD.sub("_", str(cid))[:64]
    return "%s.jsonl" % (kind if kind in (KIND_TOOL, KIND_PERSON) else KIND_TOOL)


def record_write(project, path, kind, cid="", task="", note=""):
    """Say that `kind` (room/tool/person) wrote `path` of `project` just now. The reader ignores a row older than a later
    write to the file, so somebody's later edit is never blamed on this row."""
    folder = ledger_dir()
    os.makedirs(folder, exist_ok=True)
    try:
        os.chmod(folder, 0o777)                                       # the canvas container writes here as another uid
    except OSError:
        pass
    row = {"project": str(project), "path": str(path), "kind": kind, "cid": str(cid or ""), "task": str(task or ""),
           "note": str(note or "")[:120], "at": time.time()}
    _fs.append_jsonl(os.path.join(folder, writer_file(kind, cid)), row, keep=MAX_ROWS)


def record_writes(project, paths, kind, cid="", task="", note=""):
    """`record_write` for a rig tool's batch. Returns whether it all landed and never raises: a ledger that cannot be
    written must not stop the tool whose work it describes (the file then reads "unknown", which waits, never loses)."""
    try:
        for path in paths or []:
            record_write(project, path, kind, cid, task, note)
        return True
    except Exception:                                                # noqa: BLE001
        return False


def rows(project):
    """{path: newest row} for `project` over every writer file touched in the last LEDGER_DAYS."""
    folder, cutoff, latest = ledger_dir(), time.time() - LEDGER_DAYS * 86400, {}
    for name in _fs.names(folder, ".jsonl"):
        target = os.path.join(folder, name)
        try:
            if os.path.getmtime(target) < cutoff:
                continue
        except OSError:
            continue
        for row in _fs.read_jsonl(target):
            path = row.get("path")
            if row.get("project") == project and path and row.get("at", 0) >= latest.get(path, {}).get("at", 0):
                latest[path] = row
    return latest


__all__ = ["KIND_ROOM", "KIND_TOOL", "KIND_PERSON", "ledger_dir", "project_of", "writer_file", "record_write", "record_writes", "rows"]
