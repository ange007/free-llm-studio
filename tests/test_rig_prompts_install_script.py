"""rig/.rig-prompts-2026-10-04-devtools.py: anchored hunks from the origin/main files to this checkout's.

The pre-install tree is rebuilt from the repo's own files by undoing each hunk, so the test needs no git; the
script must turn it into the repo's files exactly, say "already installed" the second time, and write nothing
when one file has drifted.
"""
import hashlib
import importlib.machinery
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".rig-prompts-2026-10-04-devtools.py")


def _load():
    loader = importlib.machinery.SourceFileLoader("rp_install", SCRIPT)
    spec = importlib.util.spec_from_loader("rp_install", loader)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tree(tmp_path):
    m = _load()
    for repo, live, kind, how, before, after, hunks in m.ENTRIES:
        text = open(os.path.join(conftest.REPO_ROOT, repo), encoding="utf-8", newline="").read()
        if hashlib.md5(text.encode("utf-8")).hexdigest() != after:
            # A one-time install script: once a later change has edited one of its files, the pinned
            # "after" md5 no longer describes the repo, and the script's job is already done.
            pytest.skip("%s changed after this script was applied" % repo)
        for old, new in reversed(hunks):
            assert text.count(new) == 1, (repo, new[:60])
            text = text.replace(new, old, 1)
        assert hashlib.md5(text.encode("utf-8")).hexdigest() == before, repo
        path = str(tmp_path) + live
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8", newline="").write(text)
    return m


def _run(tmp_path, *args):
    return subprocess.run([sys.executable, SCRIPT, "--root", str(tmp_path)] + list(args),
                          capture_output=True, text=True, timeout=120)


def test_check_then_apply_then_already_installed(tmp_path):
    m = _tree(tmp_path)
    got = _run(tmp_path)
    assert got.returncode == 0 and "would be applied" in got.stdout
    got = _run(tmp_path, "--apply")
    assert got.returncode == 0 and "installed: every file has the repo's md5" in got.stdout, got.stdout + got.stderr
    for repo, live, kind, how, before, after, hunks in m.ENTRIES:
        text = open(str(tmp_path) + live, encoding="utf-8", newline="").read()
        assert text == open(os.path.join(conftest.REPO_ROOT, repo), encoding="utf-8", newline="").read(), repo
        assert os.path.exists(str(tmp_path) + live + ".bak-rig-prompts-2026-10-04")
    again = _run(tmp_path, "--apply")
    assert again.returncode == 0 and again.stdout.count("already installed") == len(m.ENTRIES)


def test_a_drifted_file_stops_everything(tmp_path):
    m = _tree(tmp_path)
    live = str(tmp_path) + m.ENTRIES[0][1]
    open(live, "a", encoding="utf-8").write("\n# someone else's edit\n")
    got = _run(tmp_path, "--apply")
    assert got.returncode == 1 and "DRIFT" in got.stdout
    for repo, path, *_rest in m.ENTRIES[1:]:
        assert not os.path.exists(str(tmp_path) + path + ".bak-rig-prompts-2026-10-04")


def test_the_bridge_is_written_in_place():
    m = _load()
    bridge = [e for e in m.ENTRIES if e[1] == "/opt/stacks/studio-bridge/bridge.py"]
    assert bridge and bridge[0][3] == "inplace"
