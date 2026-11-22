# -*- coding: utf-8 -*-
"""rig-opencode lays the plugin from the kit checkout's HEAD commit, never from its working tree.

Measured 2026-11-22: the kit checkout on CT 109 was MEGA-synced; HEAD was at the new pin but the working tree still held the old
core/agent-tools/opencode/fl-orchestrate files, and `rig-opencode up` copied the working tree, so the container got the old bundle (the missing_imports
guard only catches absent files, not stale content). sync_plugin now reads the files from git at HEAD: the race is gone. A folder that is no git checkout
is read as it is (the unit tests' plain folders).
"""
import os
import shutil
import subprocess

import pytest

import conftest
from test_opencode_stack_2026_11_09 import load

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
REL = os.path.join("core", "agent-tools", "opencode", "fl-orchestrate")


def _ctl():
    return load(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-opencode"), "rig_opencode_head_under_test")


def _git(repo, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    subprocess.run(["git", "-C", str(repo)] + list(args), check=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)


def _kit(tmp_path, files):
    """A fake kit repo with one commit holding `files` (name -> text) in the plugin folder, and an unrelated file beside it."""
    kit = tmp_path / "kit"
    plugin = kit / REL
    (plugin / "tests").mkdir(parents=True)
    for name, text in files.items():
        (plugin / name).write_text(text)
    (plugin / "tests" / "t.js").write_text("a test")
    (kit / "other.txt").write_text("x")
    _git(kit, "init", "-q")
    _git(kit, "add", "-A")
    _git(kit, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "pin")
    return kit, plugin


def test_the_build_context_gets_the_head_content_not_the_working_tree(tmp_path):
    mod = _ctl()
    kit, plugin = _kit(tmp_path, {"index.js": "new index", "v2.js": "new v2", "package.json": "{}", "README.md": "readme"})
    (plugin / "index.js").write_text("OLD index, the sync is late")             # the tree lags HEAD
    (plugin / "v2.js").write_text("OLD v2")
    (plugin / "late.js").write_text("a file not in HEAD (stale or not yet committed)")
    target = tmp_path / "ctx" / "fl-orchestrate"
    assert mod.sync_plugin(str(plugin), str(target)) == (0, True)
    assert (target / "index.js").read_text() == "new index" and (target / "v2.js").read_text() == "new v2"
    assert sorted(os.listdir(target)) == ["README.md", "index.js", "package.json", "v2.js"]     # the filter holds: no tests/, no file outside HEAD
    assert mod.sync_plugin(str(plugin), str(target)) == (0, False)                               # unchanged: nothing to rebuild


def test_a_file_deleted_at_head_is_removed_from_the_context(tmp_path):
    mod = _ctl()
    kit, plugin = _kit(tmp_path, {"index.js": "i", "consent.js": "c", "package.json": "{}"})
    target = tmp_path / "ctx" / "fl-orchestrate"
    assert mod.sync_plugin(str(plugin), str(target)) == (0, True) and (target / "consent.js").exists()
    _git(kit, "rm", "-q", os.path.join(REL, "consent.js"))
    _git(kit, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "drop consent")
    (plugin / "consent.js").write_text("c")                                                      # the late sync has not removed it from the tree yet
    assert mod.sync_plugin(str(plugin), str(target)) == (0, True)
    assert sorted(os.listdir(target)) == ["index.js", "package.json"]


def test_a_checkout_whose_head_has_no_plugin_is_refused_not_read_from_the_tree(tmp_path, capsys):
    mod = _ctl()
    kit = tmp_path / "kit"
    kit.mkdir()
    _git(kit, "init", "-q")
    (kit / "other.txt").write_text("x")
    _git(kit, "add", "-A")
    _git(kit, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "empty")
    plugin = kit / REL
    plugin.mkdir(parents=True)
    (plugin / "package.json").write_text("{}")                                                   # only in the working tree
    (plugin / "index.js").write_text("untracked")
    target = tmp_path / "ctx" / "fl-orchestrate"
    assert mod.sync_plugin(str(plugin), str(target))[0] == 9
    assert not target.exists() and "no fl-orchestrate" in capsys.readouterr().out


def test_a_plain_folder_is_still_read_as_it_is(tmp_path):
    mod = _ctl()
    source, target = tmp_path / "src", tmp_path / "ctx"
    source.mkdir()
    (source / "package.json").write_text("{}")
    (source / "x.js").write_text("x")
    (source / "notes.txt").write_text("not a plugin file")
    assert mod.sync_plugin(str(source), str(target)) == (0, True) and sorted(os.listdir(target)) == ["package.json", "x.js"]
