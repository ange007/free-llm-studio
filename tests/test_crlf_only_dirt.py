"""crlf_only_dirt (bridge.py): CR-only dirt passes the merge gate, a real content change refuses.

rig-apphost-2026-09-27: MEGA/Windows rewrites the main checkout's line endings to CRLF outside git's
own control - no Linux-side git setting explains it - so the merge gate has to see past pure CR-at-EOL
noise instead of refusing every merge forever. This drives the real function against a real scratch
git repository: an actual `git status --porcelain`, an actual `git diff --ignore-cr-at-eol` on both
sides, exactly the three inputs the caller (`git_finish_branch`) passes it.
"""
import subprocess

import pytest


def _run(repo, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(repo), "-C", str(repo)) + args,
                         capture_output=True, text=True, timeout=timeout)
    return out


def _init_repo(repo):
    repo.mkdir(parents=True, exist_ok=True)
    _run(repo, "init", "-q")
    _run(repo, "config", "user.email", "t@example.com")
    _run(repo, "config", "user.name", "t")
    _run(repo, "config", "core.autocrlf", "false")
    (repo / "file.txt").write_bytes(b"line one\nline two\nline three\n")
    _run(repo, "add", "file.txt")
    _run(repo, "commit", "-q", "-m", "init")


def _porcelain_lines(repo):
    return [ln for ln in _run(repo, "status", "--porcelain").stdout.splitlines() if ln.strip()]


def _diff_ignoring_cr_clean(repo, *args):
    return _run(repo, "diff", "--ignore-cr-at-eol", *args).stdout.strip() == ""


def test_crlf_only_dirt_passes_on_pure_cr_rewrite(bridge, tmp_path):
    repo = tmp_path / "repo-crlf"
    _init_repo(repo)
    # MEGA/Windows rewrote the tracked file to CRLF - same content, no new line, no deletion.
    (repo / "file.txt").write_bytes(b"line one\r\nline two\r\nline three\r\n")

    dirty = _porcelain_lines(repo)
    assert dirty, "the CRLF rewrite must actually show up as dirty in git status for this test to mean anything"
    unstaged_clean = _diff_ignoring_cr_clean(repo)
    staged_clean = _diff_ignoring_cr_clean(repo, "--cached")

    safe, restore = bridge.module.crlf_only_dirt(dirty, unstaged_clean, staged_clean)
    assert safe is True
    assert restore == ["file.txt"]


def test_crlf_only_dirt_refuses_a_real_content_change(bridge, tmp_path):
    repo = tmp_path / "repo-real-change"
    _init_repo(repo)
    (repo / "file.txt").write_bytes(b"line one\r\nline TWO CHANGED\r\nline three\r\n")

    dirty = _porcelain_lines(repo)
    unstaged_clean = _diff_ignoring_cr_clean(repo)
    staged_clean = _diff_ignoring_cr_clean(repo, "--cached")

    safe, restore = bridge.module.crlf_only_dirt(dirty, unstaged_clean, staged_clean)
    assert safe is False
    assert restore == []


def test_crlf_only_dirt_passes_a_clean_tree(bridge, tmp_path):
    repo = tmp_path / "repo-clean"
    _init_repo(repo)
    safe, restore = bridge.module.crlf_only_dirt(_porcelain_lines(repo), True, True)
    assert safe is True
    assert restore == []


def test_crlf_only_dirt_allows_the_regenerated_project_map(bridge, tmp_path):
    """An untracked PROJECT-MAP.md is allow-listed - a room's own tooling regenerates it every run,
    and it carries no edit worth blocking a merge over."""
    repo = tmp_path / "repo-projectmap"
    _init_repo(repo)
    (repo / "PROJECT-MAP.md").write_text("# regenerated\n", encoding="utf-8")
    dirty = _porcelain_lines(repo)
    assert any("PROJECT-MAP.md" in ln for ln in dirty)
    safe, restore = bridge.module.crlf_only_dirt(dirty, True, True)
    assert safe is True
    assert restore == []


def test_crlf_only_dirt_refuses_an_unlisted_untracked_file(bridge, tmp_path):
    repo = tmp_path / "repo-untracked"
    _init_repo(repo)
    (repo / "secret-notes.md").write_text("oops\n", encoding="utf-8")
    dirty = _porcelain_lines(repo)
    safe, restore = bridge.module.crlf_only_dirt(dirty, True, True)
    assert safe is False
