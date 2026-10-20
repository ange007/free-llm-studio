"""The rig-stale-holds installer turns the pre-fix file into the repo copy, once, and refuses a drifted file."""
import os
import subprocess
import sys

import conftest

REPO_COPY = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-stale-holds")
PATCH = os.path.join(conftest.REPO_ROOT, "rig", ".rig-stale-holds-exits-zero-after-a-report.py")


def _edits():
    text = open(PATCH, encoding="utf-8").read()
    ns = {}
    exec(text[text.index("EDITS = ["):text.index("\nif MARKER not in src:")], ns)
    return ns["EDITS"]


def test_installer_reproduces_the_repo_copy_and_is_idempotent(tmp_path):
    new = open(REPO_COPY, encoding="utf-8").read()
    old = new
    for before, after in _edits():
        assert old.count(after) == 1
        old = old.replace(after, before, 1)
    assert old != new and "--strict" not in old
    target = tmp_path / "rig-stale-holds"
    target.write_text(old, encoding="utf-8")
    env = dict(os.environ, RIG_STALE_HOLDS=str(target), RIG_STALE_HOLDS_REPO=REPO_COPY)
    first = subprocess.run([sys.executable, PATCH], env=env, capture_output=True, text=True)
    assert first.returncode == 0, first.stdout + first.stderr
    assert target.read_text(encoding="utf-8") == new
    assert (tmp_path / "rig-stale-holds.bak-rig-stale-holds-exits-zero-after-a-report").read_text(encoding="utf-8") == old
    second = subprocess.run([sys.executable, PATCH], env=env, capture_output=True, text=True)
    assert second.returncode == 0 and "already installed" in second.stdout


def test_installer_refuses_a_drifted_file(tmp_path):
    new = open(REPO_COPY, encoding="utf-8").read()
    old = new
    for before, after in _edits():
        old = old.replace(after, before, 1)
    target = tmp_path / "rig-stale-holds"
    target.write_text(old.replace("--lift", "--lyft", 1), encoding="utf-8")      # an unrelated local edit
    env = dict(os.environ, RIG_STALE_HOLDS=str(target), RIG_STALE_HOLDS_REPO=REPO_COPY)
    got = subprocess.run([sys.executable, PATCH], env=env, capture_output=True, text=True)
    assert got.returncode != 0
    assert "differs" in (got.stdout + got.stderr)
