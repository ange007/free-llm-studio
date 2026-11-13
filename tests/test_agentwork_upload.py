"""Input batches become exact git baselines only in unused, explicitly owned temporary projects."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import time
import types

import pytest

from rigcore.common import agentwork as work
from rigcore.panel import agentwork as panelwork


NAME = "agent-upload-fixture"


def git(tree, *args):
    got = subprocess.run(["git", "-C", str(tree), *args], capture_output=True)
    assert got.returncode == 0, got.stderr
    return got.stdout


def file(path="inputs/source.bin", data=b"input\x00\xff\r\n"):
    return dict(path=path, data=base64.b64encode(data).decode(), sha256=hashlib.sha256(data).hexdigest())


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "projects"
    tree = root / NAME
    tree.mkdir(parents=True)
    git(tree, "init", "-q", "-b", "main")
    git(tree, "config", "user.name", "Fixture")
    git(tree, "config", "user.email", "fixture@example.invalid")
    (tree / "README.md").write_text("existing baseline\n")
    git(tree, "add", ".")
    git(tree, "commit", "-qm", "baseline")
    store = tmp_path / "state"
    work.register(str(store), NAME, str(tree), now=100)
    return types.SimpleNamespace(root=root, tree=tree, store=store, rooms=[], tmp=tmp_path)


def upload(p, files=None, **kwargs):
    return work.upload(str(p.store), str(p.root), NAME, [file()] if files is None else files,
                       lambda: p.rooms, **kwargs)


def unchanged(p, head, index):
    assert git(p.tree, "rev-parse", "HEAD") == head
    assert (p.tree / ".git" / "index").read_bytes() == index
    assert git(p.tree, "status", "--porcelain") == b""
    assert sorted(item.name for item in p.tree.iterdir()) == [".git", "README.md"]
    assert not list(p.store.glob("upload-index-*"))


def test_upload_commits_exact_binary_bytes_and_new_native_worktrees_inherit_them(project):
    p = project
    before = git(p.tree, "rev-parse", "HEAD").decode().strip()
    payload = b"input\x00\xff\r\n"
    result = upload(p, [file(data=payload), file("empty.txt", b"")])
    assert result["project"] == NAME and result["commit"] != before
    assert result["files"] == [dict(path="inputs/source.bin", size=len(payload), sha256=hashlib.sha256(payload).hexdigest()),
                               dict(path="empty.txt", size=0, sha256=hashlib.sha256(b"").hexdigest())]
    assert git(p.tree, "show", "HEAD:inputs/source.bin") == payload
    assert git(p.tree, "diff", "HEAD^", "HEAD", "--name-only").splitlines() == [b"empty.txt", b"inputs/source.bin"]
    assert git(p.tree, "status", "--porcelain") == b""
    native = p.tmp / "native"
    git(p.tree, "worktree", "add", "-q", "-b", "room-input", str(native))
    assert (native / "inputs" / "source.bin").read_bytes() == payload


@pytest.mark.parametrize("path", ["/tmp/source", "../source", "a/../../source", "C:/source", "C:\\source", "\\\\host\\source",
                                 ".git/config", "a/.Git/config", ".agent/state", ".freellm/branch", ".rig/state",
                                 "docs/TASKS/task.md", "DOCS/tasks/task.md",
                                 "a//b", "a/./b", "bad\nname"])
def test_unsafe_or_reserved_paths_never_write(project, path):
    p = project
    head, index = git(p.tree, "rev-parse", "HEAD"), (p.tree / ".git/index").read_bytes()
    with pytest.raises(ValueError):
        upload(p, [file(path)])
    unchanged(p, head, index)


@pytest.mark.parametrize("files", [
    [file(), dict(file("second"), sha256="0" * 64)],
    [file(), dict(file("second"), data="not base64!")],
    [file("same"), file("same")],
    [file("parent"), file("parent/child")],
    [file("README.md")], [], [file(str(n)) for n in range(101)],
])
def test_entire_batch_is_validated_before_any_write(project, files):
    p = project
    head, index = git(p.tree, "rev-parse", "HEAD"), (p.tree / ".git/index").read_bytes()
    with pytest.raises(ValueError):
        upload(p, files)
    unchanged(p, head, index)


def test_total_decoded_size_is_bounded(project):
    with pytest.raises(ValueError, match="size limit"):
        upload(project, [file("a", b"abc"), file("b", b"def")], max_bytes=5)
    assert not (project.tree / "a").exists()


def test_analysis_input_can_keep_rule_document_names_below_inputs(project):
    result = upload(project, [file("inputs/AGENTS.md"), file("inputs/CLAUDE.md")])
    assert [row["path"] for row in result["files"]] == ["inputs/AGENTS.md", "inputs/CLAUDE.md"]


@pytest.mark.parametrize("staged", [False, True])
def test_dirty_or_staged_existing_changes_are_preserved_and_refused(project, staged):
    p = project
    (p.tree / "README.md").write_text("user's pending work\n")
    if staged:
        git(p.tree, "add", "README.md")
    before = git(p.tree, "status", "--porcelain")
    index = (p.tree / ".git/index").read_bytes()
    with pytest.raises(ValueError, match="clean git"):
        upload(p)
    assert git(p.tree, "status", "--porcelain") == before
    assert (p.tree / "README.md").read_text() == "user's pending work\n"
    assert (p.tree / ".git/index").read_bytes() == index


def test_symlink_parent_never_receives_upload(project):
    p = project
    outside = p.tmp / "outside"
    outside.mkdir()
    os.symlink(outside, p.tree / "link", target_is_directory=True)
    # A committed symlink keeps the repository clean, so path validation must reject it.
    git(p.tree, "add", "link")
    git(p.tree, "commit", "-qm", "fixture link")
    with pytest.raises(ValueError, match="symlink"):
        upload(p, [file("link/file")])
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("marker", ["removed_at", "deleting_at"])
def test_cleaned_or_deleting_project_refuses_input(project, marker):
    p = project
    entries = work.fs.read_json(str(p.store / "projects.json"), {}, dict)
    entries[NAME][marker] = 100
    work.fs.write_json(str(p.store / "projects.json"), entries)
    with pytest.raises(ValueError, match="cleaned up"):
        upload(p)


@pytest.mark.parametrize("room", [{"project": NAME, "status": "finished"}, {"projects": NAME + ",other", "status": "running"}])
def test_any_associated_room_prevents_upload_even_if_finished(project, room):
    project.rooms = [room]
    with pytest.raises(ValueError, match="precede"):
        upload(project)


def test_deleted_but_tracked_room_still_prevents_upload(project):
    p = project
    work.fs.write_json(str(p.store / "rooms.json"), {"fixture-room": {"project": NAME}})
    with pytest.raises(ValueError, match="precede"):
        upload(p)


def test_unregistered_and_replaced_projects_are_never_mutated(project):
    p = project
    p.tree.rename(p.tmp / "original")
    p.tree.mkdir()
    with pytest.raises(ValueError, match="replaced"):
        upload(p)
    assert list(p.tree.iterdir()) == []
    work.fs.write_json(str(p.store / "projects.json"), {})
    with pytest.raises(ValueError, match="absent"):
        upload(p)


@pytest.mark.parametrize("fault", ["file", "index", "ref"])
def test_write_or_commit_failure_rolls_back_all_files_directories_index_and_head(project, monkeypatch, fault):
    p = project
    head, index = git(p.tree, "rev-parse", "HEAD"), (p.tree / ".git/index").read_bytes()
    real_write, real_git = work.fs.atomic_write, work._agentwork_git
    injected = []

    def fail_write(path, *a, **kw):
        wanted = p.tree / ("nested/second" if fault == "file" else ".git/index")
        if fault != "ref" and Path(path) == wanted and not injected:
            injected.append(True)
            raise OSError("fixture write failure")
        return real_write(path, *a, **kw)

    def fail_git(tree, *a, **kw):
        if fault == "ref" and "update-ref" in a:
            raise OSError("fixture ref failure")
        return real_git(tree, *a, **kw)

    monkeypatch.setattr(work.fs, "atomic_write", fail_write)
    monkeypatch.setattr(work, "_agentwork_git", fail_git)
    with pytest.raises(OSError, match="fixture"):
        upload(p, [file("nested/first"), file("nested/second")])
    unchanged(p, head, index)


def test_panel_upload_returns_metadata_and_uses_configured_raw_byte_limit(project, monkeypatch):
    p = project
    monkeypatch.setattr(panelwork, "store", lambda: str(p.store))
    monkeypatch.setattr(panelwork, "panel", types.SimpleNamespace(PROJECTS_ROOT=str(p.root)))
    monkeypatch.setattr(panelwork, "agentwork_rows", lambda: [])
    monkeypatch.setattr(panelwork.settings, "get", lambda key: 1)
    body, status = panelwork.agentwork_answer(dict(action="upload", project=NAME, files=[file()]))
    assert status == 200 and body["ok"] is True and body["commit"]
    assert "data" not in body["files"][0]


def test_timeout_after_successful_ref_update_reports_committed_batch(project, monkeypatch):
    real_git = work._agentwork_git

    def timeout_after_commit(tree, *args, **kwargs):
        result = real_git(tree, *args, **kwargs)
        if "update-ref" in args:
            raise subprocess.TimeoutExpired("git update-ref", 120)
        return result

    monkeypatch.setattr(work, "_agentwork_git", timeout_after_commit)
    result = upload(project)
    assert git(project.tree, "rev-parse", "HEAD").decode().strip() == result["commit"]
    assert (project.tree / "inputs/source.bin").read_bytes() == b"input\x00\xff\r\n"
    assert git(project.tree, "status", "--porcelain") == b""


def test_idle_panel_sweep_without_results_never_reads_full_room_census(project, monkeypatch):
    p = project
    work.fs.write_json(str(p.store / "projects.json"), {})
    monkeypatch.setattr(panelwork, "store", lambda: str(p.store))
    monkeypatch.setattr(panelwork, "agentwork_rows", lambda: pytest.fail("idle sweep must not read dashboard rooms"))
    assert panelwork.sweep() == []


def test_manual_only_results_still_reach_backup_retention_pruning(project, monkeypatch):
    p = project
    work.fs.write_json(str(p.store / "projects.json"), {})
    manual = p.store / "results" / "manual-fixture"
    work.fs.write_json(str(manual / "result.json"), {"captured_at": time.time() - 31 * 24 * 3600})
    monkeypatch.setattr(panelwork, "store", lambda: str(p.store))
    reads = []
    monkeypatch.setattr(panelwork, "agentwork_rows", lambda: reads.append(True) or [])
    monkeypatch.setattr(panelwork.settings, "get", lambda key: 30)
    assert panelwork.sweep() == []
    assert reads and not manual.exists()


def test_unborn_repository_result_preserves_files_staged_patch_and_branch(tmp_path, monkeypatch):
    root = tmp_path / "projects"
    tree = root / "unborn-fixture"
    tree.mkdir(parents=True)
    git(tree, "init", "-q", "-b", "main")
    (tree / "staged.txt").write_text("staged original\n")
    git(tree, "add", "staged.txt")
    (tree / "staged.txt").write_text("working correction\n")
    (tree / "untracked.txt").write_text("untracked result\n")
    cid = "12345678-1234-1234-1234-123456789abc"
    store = tmp_path / "saved"
    monkeypatch.setattr(panelwork, "store", lambda: str(store))
    monkeypatch.setattr(panelwork, "panel", types.SimpleNamespace(PROJECTS_ROOT=str(root), canvas=lambda *a, **kw: {"items": []}))
    monkeypatch.setattr(panelwork, "agentwork_rows", lambda: [{"cid": cid, "project": "unborn-fixture", "status": "finished", "workdir": str(tree)}])
    monkeypatch.setattr(panelwork.records, "worktree_here", lambda path: path)
    monkeypatch.setattr(panelwork.stores, "goal", lambda *a: {"outcome": "done"})
    monkeypatch.setattr(panelwork.settings, "get", lambda *a: 1)
    saved = panelwork.snapshot(cid)
    assert saved["commits"] == [None] and saved["changes"][0]["head"] is None
    assert "staged original" in saved["changes"][0]["diff"]
    assert "working correction" in saved["changes"][0]["diff"]
    payload = base64.b64decode(work.chunk(str(store), cid)["data"])
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
        assert not any(name.endswith(".bundle") for name in tar.getnames())
        metadata = json.load(tar.extractfile("git/repo-0-unborn.json"))
        assert metadata["head"] == "refs/heads/main" and "staged original" in metadata["staged_diff"]
        assert tar.extractfile("trees/0/staged.txt").read() == b"working correction\n"
        assert tar.extractfile("trees/0/untracked.txt").read() == b"untracked result\n"
