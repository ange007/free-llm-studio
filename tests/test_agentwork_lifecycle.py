"""Temporary projects are removed only after a durable, usable result and an idle grace period."""
import base64
import hashlib
import io
import json
import os
import subprocess
import tarfile

import pytest

from rigcore.common import agentwork as work


def test_saved_result_expires_after_backup_retention_when_room_is_gone(tmp_path):
    cid = "12345678-1234-1234-1234-123456789abc"
    folder = tmp_path / "results" / cid
    folder.mkdir(parents=True)
    (folder / "result.json").write_text(json.dumps(dict(captured_at=100)))
    (folder / "files.tar.gz").write_bytes(b"saved")
    assert work.prune_results(str(tmp_path), {cid}, 30, now=100 + 31 * 86400) == []
    assert work.prune_results(str(tmp_path), set(), 30, now=100 + 29 * 86400) == []
    assert work.prune_results(str(tmp_path), set(), 30, now=100 + 31 * 86400) == [cid]
    assert not folder.exists()


CID = "12345678-1234-1234-1234-123456789abc"
NAME = "agent-fixture"


def git(tree, *args):
    got = subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    return got.stdout.strip()


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "projects"
    tree = root / NAME
    tree.mkdir(parents=True)
    git(tree, "init", "-q", "-b", "main")
    git(tree, "config", "user.name", "Fixture")
    git(tree, "config", "user.email", "fixture@example.invalid")
    (tree / "tracked.txt").write_text("base\n")
    git(tree, "add", ".")
    git(tree, "commit", "-qm", "base")
    base = git(tree, "rev-parse", "HEAD")
    (tree / "committed.txt").write_text("committed result\n")
    git(tree, "add", ".")
    git(tree, "commit", "-qm", "room work")
    head = git(tree, "rev-parse", "HEAD")
    (tree / "tracked.txt").write_text("uncommitted result\n")
    (tree / "staged.txt").write_text("staged result\n")
    git(tree, "add", "staged.txt")
    (tree / "untracked.txt").write_text("untracked result\n")
    (tree / "node_modules").mkdir()
    (tree / "node_modules" / "dependency.js").write_text("excluded\n")
    store = tmp_path / "results-store"
    row = {"cid": CID, "project": NAME, "status": "finished"}
    messages = [
        {"source": "user", "text": "Please produce the result."},
        {"source": "agent", "text": "The result is ready."},
        {"source": "user", "text": "Thank you."},
    ]

    def snapshot(cid):
        assert cid == CID
        return work.capture(str(store), cid, row, {"outcome": "done", "branch": "main"},
                            messages, [str(tree)], base=base)

    return dict(root=root, tree=tree, store=store, row=row, base=base, head=head,
                snapshot=snapshot, messages=messages)


def sweep(p, now, rows=None, snapshot=None, **kwargs):
    return work.sweep_projects(str(p["store"]), str(p["root"]), [p["row"]] if rows is None else rows,
                      snapshot or p["snapshot"], cleanup_minutes=45, now=now, **kwargs)


def registered(p):
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)


def test_capture_keeps_git_history_dirty_files_and_messages(project, tmp_path):
    p = project
    manifest = p["snapshot"](CID)
    assert manifest["commits"] == [p["head"]]
    assert manifest["branch"] == "main" and manifest["outcome"] == "done"
    assert manifest["messages"] == p["messages"]
    assert manifest["last_message"] == p["messages"][1]
    change = manifest["changes"][0]
    assert change["base"] == p["base"]
    assert "A\tcommitted.txt" in change["changed_files"]
    assert "uncommitted result" in change["diff"] and "staged result" in change["diff"]
    assert "?? untracked.txt" in change["status"]
    payload = base64.b64decode(work.chunk(str(p["store"]), CID)["data"])
    assert hashlib.sha256(payload).hexdigest() == manifest["artifact_sha256"]
    assert len(payload) == manifest["artifact_bytes"]
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
        for name, expected in [("committed.txt", b"committed result\n"),
                               ("tracked.txt", b"uncommitted result\n"),
                               ("staged.txt", b"staged result\n"),
                               ("untracked.txt", b"untracked result\n")]:
            assert tar.extractfile("trees/0/" + name).read() == expected
        assert not any("/.git" in name or "/node_modules" in name for name in tar.getnames())
        bundle = tmp_path / "saved.bundle"
        bundle.write_bytes(tar.extractfile("git/repo-0.bundle").read())
    restored = tmp_path / "restored"
    got = subprocess.run(["git", "clone", "-q", str(bundle), str(restored)], capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    assert git(restored, "rev-parse", "HEAD") == p["head"]
    assert git(restored, "show", p["base"] + ":tracked.txt") == "base"


def test_owned_project_waits_45_minutes_and_result_survives_deletion(project):
    p = project
    registered(p)
    assert sweep(p, 100) == []
    assert sweep(p, 100 + 45 * 60 - 1) == []
    assert p["tree"].exists()
    assert sweep(p, 100 + 45 * 60) == [NAME]
    assert not p["tree"].exists()
    assert work.result(str(p["store"]), CID)["last_message"]["text"] == "The result is ready."
    chunk = work.chunk(str(p["store"]), CID)
    assert chunk["eof"] and base64.b64decode(chunk["data"])
    assert sweep(p, 100 + 46 * 60, rows=[]) == []


@pytest.mark.parametrize("status, live", [("running", False), ("paused", False), ("finished", True)])
def test_active_or_nonterminal_room_prevents_deletion(project, status, live):
    p = project
    registered(p)
    sweep(p, 100)
    row = dict(p["row"], status=status, live=live)
    assert sweep(p, 100 + 46 * 60, rows=[row]) == []
    assert p["tree"].exists()


def test_one_active_room_protects_project_even_when_another_finished(project):
    p = project
    registered(p)
    sweep(p, 100)
    assert sweep(p, 5000, rows=[p["row"], dict(p["row"], cid="another-room", status="running")]) == []
    assert p["tree"].exists()


def test_failed_snapshot_retains_project_and_records_reason(project):
    p = project
    registered(p)
    sweep(p, 100)

    def failure(cid):
        raise OSError("fixture snapshot unavailable")

    assert sweep(p, 5000, snapshot=failure) == []
    assert p["tree"].exists()
    entry = json.loads((p["store"] / "projects.json").read_text())[NAME]
    assert entry["error"] == "fixture snapshot unavailable"


def test_prefix_without_explicit_ownership_never_removes_project(project):
    p = project
    assert sweep(p, 100) == []
    assert sweep(p, 5000) == []
    assert p["tree"].exists() and not (p["store"] / "results").exists()


def test_resumption_resets_the_entire_cleanup_countdown(project):
    p = project
    registered(p)
    sweep(p, 100)
    sweep(p, 1000, rows=[dict(p["row"], status="running")])
    assert sweep(p, 2000) == []
    assert sweep(p, 2800) == []  # the old grace period has elapsed
    assert sweep(p, 2000 + 45 * 60 - 1) == []
    assert sweep(p, 2000 + 45 * 60) == [NAME]


def test_missing_project_lease_does_not_start_cleanup(project):
    p = project
    registered(p)
    assert sweep(p, 100, allowed=[]) == []
    assert sweep(p, 5000, allowed=[]) == []
    assert p["tree"].exists() and not (p["store"] / "results").exists()


def test_project_path_change_is_refused_before_removal(project, tmp_path):
    p = project
    registered(p)
    sweep(p, 100)
    moved = tmp_path / "moved"
    p["tree"].rename(moved)
    os.symlink(moved, p["tree"], target_is_directory=True)
    assert sweep(p, 5000) == []
    assert moved.exists() and p["tree"].is_symlink()
    entry = json.loads((p["store"] / "projects.json").read_text())[NAME]
    assert "ownership/path changed" in entry["error"]


def test_replacement_directory_at_owned_path_is_never_removed(project, tmp_path):
    p = project
    registered(p)
    sweep(p, 100)
    p["tree"].rename(tmp_path / "original")
    p["tree"].mkdir()
    sentinel = p["tree"] / "belongs-to-someone-else.txt"
    sentinel.write_text("preserve replacement\n")
    # A replacement can still be a valid repository; the recorded identity must protect it.
    git(p["tree"], "init", "-q", "-b", "main")
    git(p["tree"], "config", "user.name", "Fixture")
    git(p["tree"], "config", "user.email", "fixture@example.invalid")
    git(p["tree"], "add", ".")
    git(p["tree"], "commit", "-qm", "replacement")
    assert sweep(p, 5000, snapshot=lambda cid: work.result(str(p["store"]), cid)) == []
    assert sentinel.read_text() == "preserve replacement\n"
    entry = json.loads((p["store"] / "projects.json").read_text())[NAME]
    assert "directory was replaced" in entry["error"]
