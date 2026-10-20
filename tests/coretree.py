"""git's tree hash of a directory, in plain Python (no git, no .git): what `git write-tree` would say for it.

Used by tests/test_core_pin.py, which compares the tree of the working `core/` with the one `core.pin` names, so a tar-loaded test slot
(which has no .git) can still prove that core/ is the pinned commit and nothing else. The rules are git's own:
  * a blob is sha1("blob <len>\\0" + bytes); a file is mode 100644, or 100755 when its owner may execute it; a symlink is mode 120000 and
    its blob is the link target;
  * a tree is sha1("tree <len>\\0" + entries), an entry being "<mode> <name>\\0" + the 20 raw bytes of the hash, mode 40000 for a
    directory (no leading zero), entries sorted by name as bytes with a directory sorting as if its name ended in "/";
  * git holds no empty directory, so an empty directory is left out.
Nothing is skipped but `__pycache__` (the interpreter's own output, never in a commit): a stale extra file in core/ must fail.
"""
import hashlib
import os
import stat

SKIPPED_DIRS = ("__pycache__",)
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def blob_hash(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _entries(path):
    out = []
    for name in os.listdir(path):
        if name in SKIPPED_DIRS:
            continue
        full = os.path.join(path, name)
        info = os.lstat(full)
        raw = os.fsencode(name)
        if stat.S_ISLNK(info.st_mode):
            out.append((raw, b"120000", blob_hash(os.fsencode(os.readlink(full)))))
        elif stat.S_ISDIR(info.st_mode):
            sub = _tree(full)
            if sub is not None:
                out.append((raw + b"/", b"40000", sub))
        elif stat.S_ISREG(info.st_mode):
            with open(full, "rb") as fh:
                data = fh.read()
            out.append((raw, b"100755" if info.st_mode & 0o100 else b"100644", blob_hash(data)))
    return out


def _tree(path):
    entries = sorted(_entries(path), key=lambda e: e[0])
    if not entries:
        return None
    body = b"".join(mode + b" " + (key[:-1] if mode == b"40000" else key) + b"\0" + bytes.fromhex(sha) for key, mode, sha in entries)
    return hashlib.sha1(b"tree %d\0" % len(body) + body).hexdigest()


def tree_hash(path):
    """The git tree hash (40 hex digits) of the directory `path`; the empty tree's hash when nothing is in it."""
    return _tree(path) or EMPTY_TREE
