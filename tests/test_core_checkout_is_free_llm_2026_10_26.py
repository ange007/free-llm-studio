# -*- coding: utf-8 -*-
"""The core checkout is ~/Domains/free-llm (task rig-repo-2026-10-23-the-agent-repo-is-free-llm-studio-and-the-core-is-free-llm, step 2).

core-pin, rig-ship and releasecut default to it and fall back to ~/Domains/free-llm-core only while the new directory is missing, a rule
marked `alias until the next release` so the next release can find and drop it. No other live line names the old path.
"""
import os
import subprocess
import sys

import pytest

import conftest
from test_rig_ship import rs

sys.path.insert(0, os.path.join(conftest.REPO_ROOT, "rig"))
import releasecut  # noqa: E402

MARK = "alias until the next release"
# History and frozen records keep the old path: dated task files, research, design, the pinned core copy, the one-shot patch scripts (live and archived under rig/applied),
# the rename kit's own fixtures, this test.
HISTORY = (":!docs/TASKS", ":!docs/research", ":!docs/design", ":!docs/SESSION-*", ":!core", ":!rig/.*.py", ":!rig/applied",
           ":!tests/test_rig_rename_kit_2026_10_25.py", ":!tests/test_core_checkout_is_free_llm_2026_10_26.py")


def _home(monkeypatch, tmp_path, new, old):
    for name, there in (("free-llm", new), ("free-llm-core", old)):
        if there:
            (tmp_path / "Domains" / name).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CORE_PIN_REPO", raising=False)
    return tmp_path / "Domains"


@pytest.mark.parametrize("new,old,want", [(False, False, "free-llm"), (True, False, "free-llm"), (True, True, "free-llm"), (False, True, "free-llm-core")])
def test_releasecut_and_rig_ship_pick_the_new_directory_and_fall_back_to_the_old_only_when_it_is_missing(monkeypatch, tmp_path, new, old, want):
    domains = _home(monkeypatch, tmp_path, new, old)
    assert releasecut.default_core_checkout(str(tmp_path)) == str(domains / want)
    assert rs.core_repo_facts("a" * 40).where == str(domains / want)


def test_an_explicit_core_pin_repo_is_never_replaced(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path, False, True)
    monkeypatch.setenv("CORE_PIN_REPO", str(tmp_path / "mine"))
    assert rs.core_repo_facts("a" * 40).where == str(tmp_path / "mine")


def test_core_pin_defaults_to_the_new_directory_and_marks_its_alias():
    src = open(os.path.join(conftest.REPO_ROOT, "rig", "core-pin"), encoding="utf-8").read()
    assert '${CORE_PIN_REPO:-$HOME/Domains/free-llm}' in src
    assert any("Domains/free-llm-core" in ln and MARK in ln for ln in src.splitlines())


def test_the_old_path_survives_only_on_alias_lines():
    out = subprocess.run(["git", "grep", "-n", "Domains/free-llm-core", "--", "."] + list(HISTORY), cwd=conftest.REPO_ROOT,
                         stdout=subprocess.PIPE, universal_newlines=True).stdout.splitlines()
    assert [ln for ln in out if MARK not in ln] == []
    for path in ("rig/releasecut.py", "rig/rig-ship"):
        assert MARK in open(os.path.join(conftest.REPO_ROOT, path), encoding="utf-8").read()
