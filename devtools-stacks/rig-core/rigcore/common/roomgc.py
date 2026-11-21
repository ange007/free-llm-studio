"""`rigcore.common.roomgc` - save what a room's tree holds before the room is deleted. Host-safe: standard library, git through `treekeep`.

rig-room-2026-10-26-ended-rooms-are-deleted-not-just-marked: an ended room is deleted by the sweep (`room-superseded-close`), and a tree with real
uncommitted work, or one git cannot read, must not take that work with it. `save(tree, ...)` puts it in a dated backup directory first:

- a tree with real work (`treekeep.WORK`): `work.patch` (`git diff HEAD --binary`: staged and unstaged changes of tracked files) and the untracked
  files that are not generated (`treekeep.is_junk`), copied under `untracked/`;
- a broken tree (`treekeep.BROKEN`): `tree.tar.gz` of the whole directory, generated paths (`node_modules` and the rest of the junk list) left out.

Only NAMES are returned (they go to the journal and the panel's actions log); no file content is ever read into a log line. A save that fails
raises `OSError`, and the caller keeps the room.
"""
import os
import shutil
import tarfile
import time

import rigcore.common.filestore as _fs
import rigcore.common.treekeep as _treekeep

PATCH, UNTRACKED, TAR = "work.patch", "untracked", "tree.tar.gz"


class Kept(Exception):
    """Raised by an `abandon` callback that decided, at the last moment, to leave the room: its work could not be saved, or the panel refused the
    deletion (a room is working on the task). A sweep lists the room as kept, with the message, and goes on to the next."""


class DeleteRefused(Kept):
    """A `Kept` for a refusal of the panel that is not a reasoned one (the room is not working): a failure that can repeat for ever. A sweep counts
    it (`superseded.run_stale`) and gives the room up after `rooms.stale_delete_tries` of the same cause."""


def backup_dir(root, cid, now):
    """`<root>/<UTC date>/<short cid>`: one dated directory per day, one subdirectory per room."""
    return os.path.join(root, time.strftime("%Y-%m-%d", time.gmtime(now)), str(cid)[:8])


def _untracked(lines, junk):
    """The untracked, not generated paths of porcelain `lines`."""
    return [line[3:].strip().strip('"') for line in lines if line.startswith("??") and not _treekeep.is_junk(line[3:], junk)]


def _copy_untracked(tree, name, dest, junk):
    """Copy the untracked path `name` (a file, or a directory minus its generated parts) into `dest`; the names copied, relative."""
    source = os.path.join(tree, name.rstrip("/"))
    target = os.path.join(dest, name.rstrip("/"))
    if os.path.isdir(source) and not os.path.islink(source):
        done = []
        for here, dirs, files in os.walk(source):
            relative = os.path.relpath(here, tree).replace(os.sep, "/")
            dirs[:] = [d for d in dirs if not _treekeep.is_junk(relative + "/" + d, junk)]
            for file_name in files:
                path = relative + "/" + file_name
                if _treekeep.is_junk(path, junk):
                    continue
                os.makedirs(os.path.join(dest, relative), exist_ok=True)
                shutil.copy2(os.path.join(tree, path), os.path.join(dest, path), follow_symlinks=False)
                done.append(path)
        return done
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copy2(source, target, follow_symlinks=False)
    return [name.rstrip("/")]


def _tar_tree(tree, target, junk):
    """`tree` as a gzip tar at `target`, every generated path left out (`node_modules` first of all)."""
    def leave_out(info):
        return None if _treekeep.is_junk(info.name.split("/", 1)[1] if "/" in info.name else "", junk) else info
    with tarfile.open(target, "w:gz") as archive:
        archive.add(tree, arcname="tree", filter=leave_out)


def save(tree, kind, lines, dest, junk=_treekeep.INSTALL_ONLY, git=None):
    """Save the work of `tree` (`kind` and `lines` as `treekeep.tree_reading` said) under `dest`; the NAMES saved. A clean or gone tree saves nothing.
    Raises `OSError` when a patch or a copy did not land (an empty patch of a tree whose work is untracked files only is not a failure)."""
    if kind not in (_treekeep.WORK, _treekeep.BROKEN):
        return []
    os.makedirs(dest, exist_ok=True)
    if kind == _treekeep.BROKEN:
        _tar_tree(tree, os.path.join(dest, TAR), junk)
        if not os.path.exists(os.path.join(dest, TAR)):
            raise OSError("the tar of a broken tree was not written")
        return [TAR]
    git = git or _treekeep._git_run
    names = []
    code, patch = git(tree, "diff", "HEAD", "--binary")
    if code != 0:
        raise OSError("git diff HEAD failed in the tree")
    if patch.strip():
        _fs.atomic_write(os.path.join(dest, PATCH), patch)
        names.append(PATCH)
    for name in _untracked(lines, junk):
        names += [UNTRACKED + "/" + one for one in _copy_untracked(tree, name, os.path.join(dest, UNTRACKED), junk)]
    if not names:
        raise OSError("the tree holds work but nothing of it could be saved")
    return names


def prune(root, now, keep_days):
    """Remove the dated directories (`YYYY-MM-DD`) under `root` older than `keep_days`; the names removed. Anything else in `root` is left alone."""
    gone = []
    try:
        entries = sorted(os.listdir(root))
    except OSError:
        return gone
    limit = time.strftime("%Y-%m-%d", time.gmtime(now - float(keep_days) * 86400))
    for entry in entries:
        if len(entry) == 10 and entry[4] == "-" and entry[7] == "-" and entry < limit:
            shutil.rmtree(os.path.join(root, entry), ignore_errors=True)
            gone.append(entry)
    return gone


__all__ = ['PATCH', 'TAR', 'UNTRACKED', 'Kept', 'backup_dir', 'prune', 'save']
