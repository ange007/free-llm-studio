"""`core/` is exactly the commit `core.pin` names (docs/research/2026-10-18-core-as-a-dependency-design.md, guard 1 of section 3).

`core/` is a pinned copy of the free-llm-core repo, written by `rig/core-pin` and never edited here. `core.pin` holds the core commit and
the git tree hash of the whole directory. This test recomputes that hash from the files on disk, in plain Python (tests/coretree.py), so
it works in a tar-loaded test slot that has no `.git`, and compares it with the pin: a hand edit, a stray file or a half-finished re-pin
fails here, with the way out in the message. Before step 1c there is no `core.pin`: the check skips (it asserts nothing about a switch
that has not happened). The hasher itself is checked on every run, against git when git is there.
"""
import os
import re
import shutil
import subprocess

import pytest

import conftest
from coretree import EMPTY_TREE, blob_hash, tree_hash

PIN = os.path.join(conftest.REPO_ROOT, "core.pin")
CORE = os.path.join(conftest.REPO_ROOT, "core")


def read_pin(path):
    """core.pin -> {'commit': sha, 'tree': sha}: the first `commit` and `tree` line (a `:` or `=` after the word is read too); a
    missing one is simply absent. Same reading as rig-ship's parse_core_pin."""
    got = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r"^\s*(commit|tree)\s*[:=\s]\s*([0-9a-f]{40})\s*$", line)
            if m and m.group(1) not in got:
                got[m.group(1)] = m.group(2)
    return got


def test_core_is_the_pinned_commit():
    if not os.path.isfile(PIN):
        pytest.skip("no core.pin yet: the core has not been pinned into this repo (design step 1c)")
    pin = read_pin(PIN)
    assert set(pin) == {"commit", "tree"}, "core.pin must have a `commit <40 hex>` and a `tree <40 hex>` line"
    assert os.path.isdir(CORE), "core.pin exists but core/ does not: restore core/, or re-run rig/core-pin <core-ref>"
    got = tree_hash(CORE)
    assert got == pin["tree"], (
        "core/ is tree %s but core.pin pins %s (core commit %s). core/ is read-only here: it changes only through "
        "`rig/core-pin <core-ref>`, which rewrites core/ and core.pin together. Undo a hand edit with `git checkout -- core`, or change the "
        "code in the free-llm-core repo and re-pin." % (got, pin["tree"], pin["commit"]))


def test_a_blob_and_the_empty_tree_hash_as_git_does(tmp_path):
    assert blob_hash(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"
    assert blob_hash(b"") == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"
    assert tree_hash(str(tmp_path)) == EMPTY_TREE == "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def _tree(tmp_path):
    """A directory with every case a tree hash must get right: nesting, an executable, a name that sorts differently as a directory,
    a symlink, an empty directory and a __pycache__ (both left out)."""
    root = tmp_path / "t"
    (root / "a").mkdir(parents=True)
    (root / "a" / "inner.py").write_bytes(b"x = 1\n")
    (root / "a.b").write_bytes(b"dot\n")                       # "a.b" < "a/" < "a0": the directory sorts as "a/"
    (root / "a0").write_bytes(b"zero\n")
    (root / "run").write_bytes(b"#!/bin/sh\n")
    os.chmod(root / "run", 0o755)
    (root / "lib" / "deep").mkdir(parents=True)
    (root / "lib" / "deep" / "f.txt").write_bytes("ж\n".encode("utf-8"))
    (root / "empty").mkdir()
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "x.pyc").write_bytes(b"\0\1")
    (root / "lib" / "__pycache__").mkdir()
    (root / "lib" / "__pycache__" / "y.pyc").write_bytes(b"\2")
    if hasattr(os, "symlink") and os.name != "nt":
        os.symlink("a.b", root / "link")
    return root


@pytest.mark.skipif(shutil.which("git") is None or os.name == "nt", reason="needs git and a POSIX file system")
def test_the_plain_python_hash_equals_git_write_tree(tmp_path):
    root = _tree(tmp_path)
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, HOME=str(tmp_path))

    gitdir = str(tmp_path / "gitdir")                          # outside the hashed directory: a .git inside it would be hashed too

    def git(*args):
        return subprocess.run(["git", "--git-dir=" + gitdir, "--work-tree=" + str(root)] + list(args), cwd=str(root), env=env, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode().strip()

    git("init", "-q")
    git("config", "core.autocrlf", "false")
    git("config", "core.filemode", "true")
    git("add", "-A", "--", ".", ":(exclude)__pycache__", ":(exclude)lib/__pycache__")
    assert tree_hash(str(root)) == git("write-tree")
    # a changed byte, a changed mode, an extra file and a missing one each give another hash
    base = tree_hash(str(root))
    (root / "a0").write_bytes(b"zerO\n")
    assert tree_hash(str(root)) != base
    (root / "a0").write_bytes(b"zero\n")
    os.chmod(root / "a0", 0o755)
    assert tree_hash(str(root)) != base
    os.chmod(root / "a0", 0o644)
    (root / "stray.txt").write_bytes(b"?")
    assert tree_hash(str(root)) != base
    os.remove(root / "stray.txt")
    assert tree_hash(str(root)) == base
    os.remove(root / "a.b")
    assert tree_hash(str(root)) != base


def test_the_hash_skips_pycache_and_empty_directories_only(tmp_path):
    root = tmp_path / "d"
    root.mkdir()
    (root / "f").write_bytes(b"1")
    base = tree_hash(str(root))
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "m.pyc").write_bytes(b"2")
    (root / "empty").mkdir()
    assert tree_hash(str(root)) == base
    (root / "other-cache").mkdir()
    (root / "other-cache" / "m.pyc").write_bytes(b"2")
    assert tree_hash(str(root)) != base


def test_the_pin_file_reads_the_way_rig_ship_reads_it(tmp_path):
    pin = tmp_path / "core.pin"
    pin.write_text("commit %s\ntree: %s\nsubject core: pin\n" % ("a" * 40, "b" * 40), encoding="utf-8")
    assert read_pin(str(pin)) == {"commit": "a" * 40, "tree": "b" * 40}
    pin.write_text("commit abc\n", encoding="utf-8")
    assert read_pin(str(pin)) == {}
