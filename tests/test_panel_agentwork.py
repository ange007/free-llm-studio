"""Panel result capture paginates real messages and keeps projects when evidence is unavailable."""
import base64
import io
import json
import subprocess
import tarfile
import types

import pytest

from rigcore.common import agentwork as work
from rigcore.panel import agentwork as panelwork
import rigcore.panel.dash_rooms as dashboard


CID = "12345678-1234-1234-1234-123456789abc"
NAME = "agent-panel-fixture"


def test_lifecycle_census_is_fresh_raw_canvas_only_and_keeps_review_metadata(monkeypatch):
    subject = CID
    reviewer = "22345678-1234-1234-1234-123456789abc"
    calls = []
    rooms = [
        dict(id=subject, execution_status="finished", tags={"projects": NAME, "branch": "main", "task": "fixture-task"},
             workspace={"working_dir": "/workspace/" + NAME}, created_at="created", updated_at="updated"),
        dict(id=reviewer, execution_status=" RUNNING ", tags={"projects": NAME + ",other-fixture", "reviewof": CID[:8],
                                                           "workdir": "/workspace/.worktrees/" + CID, "inheritof": subject}),
    ]

    def census(timeout):
        calls.append(timeout)
        return rooms

    monkeypatch.setattr(panelwork, "panel", types.SimpleNamespace(canvas_rooms=census))
    monkeypatch.setattr(dashboard, "dash_rooms", lambda: pytest.fail("lifecycle must never enrich dashboard rows"))
    rows = panelwork.agentwork_rows()
    assert rows[0] == dict(cid=subject, status="finished", project=NAME, projects=NAME, workdir="/workspace/" + NAME,
                           branch="main", task="fixture-task", updated="updated", live=False, review_of="", parent="")
    assert rows[1]["project"] == "" and work.projects_of(rows[1]) == sorted([NAME, "other-fixture"])
    assert rows[1]["status"] == "running" and rows[1]["live"] is True
    assert rows[1]["review_of"] == CID[:8] and rows[1]["parent"] == subject
    assert rows[1]["workdir"] == "/workspace/.worktrees/" + CID
    rooms[0]["execution_status"] = "paused"
    assert panelwork.agentwork_rows()[0]["status"] == "paused"
    assert calls == [10, 10]


@pytest.mark.parametrize("rooms", [None, {}, [None], [{"id": CID}], [{"id": CID, "execution_status": {}}],
                                    [{"id": CID, "execution_status": "finished", "tags": {"projects": []}}]])
def test_unreadable_lifecycle_census_fails_closed(monkeypatch, rooms):
    monkeypatch.setattr(panelwork, "panel", types.SimpleNamespace(canvas_rooms=lambda timeout: rooms))
    with pytest.raises(OSError, match="unreadable|invalid"):
        panelwork.agentwork_rows()


def git(tree, *args):
    got = subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    return got.stdout.strip()


@pytest.fixture
def panel(monkeypatch, tmp_path):
    real_dispose = panelwork._dispose
    root = tmp_path / "projects"
    tree = root / NAME
    tree.mkdir(parents=True)
    git(tree, "init", "-q", "-b", "main")
    git(tree, "config", "user.name", "Fixture")
    git(tree, "config", "user.email", "fixture@example.invalid")
    (tree / "source.txt").write_text("source result\n")
    git(tree, "add", ".")
    git(tree, "commit", "-qm", "result")
    store = tmp_path / "saved"
    row = dict(cid=CID, project=NAME, status="finished", workdir=str(tree), updated="2026-01-01T00:00:00Z")
    state = dict(rows=[row], now=100, requests=[], disposed=[], releases=[], holds=[])
    fake = types.SimpleNamespace(PROJECTS_ROOT=str(root), SNAP_DIR=str(tmp_path / "snap"), _CACHE={})
    monkeypatch.setattr(panelwork, "panel", fake)
    monkeypatch.setattr(panelwork, "store", lambda: str(store))
    monkeypatch.setattr(panelwork, "agentwork_rows", lambda: state["rows"])
    monkeypatch.setattr(panelwork.records, "worktree_here", lambda value: value)
    monkeypatch.setattr(panelwork.stores, "goal", lambda cid: {"outcome": "done", "outcome_note": "verified", "branch": "main"})

    def event(timestamp, source, text, kind="MessageEvent"):
        return dict(timestamp=timestamp, source=source, kind=kind,
                    llm_message={"role": "assistant" if source == "agent" else "user", "content": [{"type": "text", "text": text}]})

    pages = [
        {"items": [event("04", "user", "Acknowledged"), event("03", "agent", "Final result")], "next_page_id": "older/page+1"},
        {"items": [event("02", "agent", "Working"), event("01", "user", "Start")], "next_page_id": ""},
    ]

    def canvas(path, timeout):
        state["requests"].append(path)
        assert timeout == 30
        return pages[1 if "page_id=" in path else 0]

    fake.canvas = canvas
    original_sweep = work.sweep_projects
    monkeypatch.setattr(work, "sweep_projects", lambda *a, **kw: original_sweep(*a, now=state["now"], **kw))
    monkeypatch.setattr(panelwork.settings, "get", lambda key: 45 if key == "rooms.agent_project_cleanup_minutes" else 60)
    monkeypatch.setattr(panelwork.holds, "hold", lambda *a, **kw: state["holds"].append(a) or (True, ""))
    monkeypatch.setattr(panelwork.holds, "give_back", lambda *a: state["releases"].append(a))
    monkeypatch.setattr(panelwork, "_dispose", lambda target, cids: state["disposed"].append((target, cids)))
    return dict(tree=tree, root=root, store=store, row=row, state=state, fake=fake, real_dispose=real_dispose)


def test_snapshot_paginates_and_preserves_last_agent_message(panel):
    p = panel
    result = panelwork.snapshot(CID)
    assert [m["text"] for m in result["messages"]] == ["Start", "Working", "Final result", "Acknowledged"]
    assert result["last_message"]["text"] == "Final result"
    assert result["outcome"] == "done" and result["outcome_note"] == "verified"
    assert len(p["state"]["requests"]) == 2
    assert "page_id=older%2Fpage%2B1" in p["state"]["requests"][1]
    assert work.chunk(str(p["store"]), CID)["eof"]


def test_snapshot_maps_canvas_worktree_to_host_sources(panel, monkeypatch):
    p = panel
    project = "components/fixture"
    # Canvas keeps a room's project beneath its workspace; the panel sees the same
    # tree beneath a different host mount, never a local /workspace directory.
    host_tree = p["root"] / ".worktrees" / CID / project
    host_tree.parent.mkdir(parents=True)
    p["tree"].rename(host_tree)
    canvas_tree = "/workspace/.worktrees/" + CID + "/" + project
    monkeypatch.setattr(panelwork.config, "CANVAS_PROJECT_ROOT", "/workspace")
    p["state"]["rows"] = [dict(p["row"], project=project, workdir=canvas_tree)]
    result = panelwork.snapshot(CID)
    payload = base64.b64decode(work.chunk(str(p["store"]), CID)["data"])
    assert result["commits"] == [git(host_tree, "rev-parse", "HEAD")]
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
        assert tar.extractfile("trees/0/source.txt").read() == b"source result\n"


def test_saved_result_is_returned_after_room_disappears(panel):
    captured = panelwork.snapshot(CID)
    panel["state"]["rows"] = []
    panel["fake"].canvas = lambda *a, **kw: pytest.fail("saved result should not read missing room events")
    result, status = panelwork.agentwork_answer({"action": "result", "cid": CID})
    assert status == 200 and result == {"ok": True, "result": captured}


def test_repeated_event_cursor_refuses_incomplete_snapshot(panel):
    panel["fake"].canvas = lambda *a, **kw: {"items": [], "next_page_id": "same-page"}
    result, status = panelwork.agentwork_answer({"action": "result", "cid": CID})
    assert status == 409 and "repeated" in result["error"]
    assert work.result(str(panel["store"]), CID) == {}


def test_all_terminal_rooms_are_archived_before_cleanup(panel):
    p = panel
    other = "22345678-1234-1234-1234-123456789abc"
    p["state"]["rows"] = [dict(p["row"], status="stopped"), dict(p["row"], cid=other, status="error")]
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)
    assert panelwork.sweep() == []
    p["state"]["now"] = 100 + 45 * 60 - 1
    assert panelwork.sweep() == [] and p["state"]["disposed"] == []
    p["state"]["now"] += 1
    assert panelwork.sweep() == [NAME]
    assert p["state"]["disposed"] == [(str(p["tree"]), [CID, other])]
    assert work.result(str(p["store"]), CID) and work.result(str(p["store"]), other)
    assert len(p["state"]["releases"]) == len(p["state"]["holds"]) == 3


def test_active_peer_prevents_panel_cleanup_past_deadline(panel):
    p = panel
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)
    panelwork.sweep()
    p["state"]["now"] = 5000
    p["state"]["rows"].append(dict(p["row"], cid="active-room", status="running"))
    assert panelwork.sweep() == [] and p["state"]["disposed"] == []
    assert p["tree"].exists()


def test_failed_room_read_never_disposes_owned_project(panel):
    p = panel
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)

    def unavailable(*a, **kw):
        raise OSError("fixture Canvas unavailable")

    p["fake"].canvas = unavailable
    assert panelwork.sweep() == []
    p["state"]["now"] = 5000
    assert panelwork.sweep() == []
    assert p["state"]["disposed"] == [] and p["tree"].exists()
    assert len(p["state"]["releases"]) == 2


def test_panel_resumption_restarts_cleanup_countdown(panel):
    p = panel
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)
    panelwork.sweep()
    p["state"]["now"] = 1000
    p["state"]["rows"] = [dict(p["row"], status="running", updated="running")]
    assert panelwork.sweep() == []
    p["state"]["now"] = 2000
    p["state"]["rows"] = [dict(p["row"], updated="finished-again")]
    assert panelwork.sweep() == []
    p["state"]["now"] = 2800
    assert panelwork.sweep() == [] and p["state"]["disposed"] == []
    p["state"]["now"] = 4700
    assert panelwork.sweep() == [NAME]


def test_cleanup_refreshes_files_even_when_terminal_updated_stamp_does_not_change(panel):
    p = panel
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)
    assert panelwork.sweep() == []
    first_digest = work.result(str(p["store"]), CID)["artifact_sha256"]
    (p["tree"] / "source.txt").write_text("late recovered result\n")
    p["state"]["now"] = 2800
    assert panelwork.sweep() == [NAME]
    latest = work.result(str(p["store"]), CID)
    assert latest["artifact_sha256"] != first_digest
    data = base64.b64decode(work.chunk(str(p["store"]), CID)["data"])
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        assert tar.extractfile("trees/0/source.txt").read() == b"late recovered result\n"


def test_normal_room_delete_captures_owned_result_before_sources_disappear(panel):
    p = panel
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)
    assert work.result(str(p["store"]), CID) == {}
    panelwork.before_delete(CID)
    saved = work.result(str(p["store"]), CID)
    assert saved["last_message"]["text"] == "Final result"
    entry = json.loads((p["store"] / "projects.json").read_text())[NAME]
    assert entry["room_ids"] == [CID] and entry["ended_at"]
    p["state"]["rows"] = []
    assert panelwork.snapshot(CID) == saved
    assert work.chunk(str(p["store"]), CID)["eof"]


def test_normal_room_delete_refuses_when_owned_result_cannot_be_captured(panel):
    p = panel
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)

    def unavailable(*a, **kw):
        raise OSError("fixture events unreadable")

    p["fake"].canvas = unavailable
    with pytest.raises(OSError, match="events unreadable"):
        panelwork.before_delete(CID)
    assert work.result(str(p["store"]), CID) == {} and p["tree"].exists()
    entry = json.loads((p["store"] / "projects.json").read_text())[NAME]
    assert "ended_at" not in entry


def test_normal_delete_does_not_start_countdown_while_peer_is_active(panel):
    p = panel
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)
    p["state"]["rows"].append(dict(p["row"], cid="active-peer", status="running"))
    panelwork.before_delete(CID)
    entry = json.loads((p["store"] / "projects.json").read_text())[NAME]
    assert entry["room_ids"] == [CID] and "ended_at" not in entry


def test_normal_project_delete_hook_never_claims_prefix_ownership(panel, monkeypatch):
    monkeypatch.setattr(panelwork, "snapshot", lambda *a, **kw: pytest.fail("unregistered project must stay ordinary"))
    assert panelwork.before_delete(CID) is None


def test_verified_saved_digest_lets_cleanup_delete_without_recapturing(panel, monkeypatch):
    p = panel
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)
    saved = panelwork.snapshot(CID)
    entries = json.loads((p["store"] / "projects.json").read_text())
    entries[NAME]["deleting_at"] = 100
    work.fs.write_json(str(p["store"] / "projects.json"), entries)
    monkeypatch.setattr(panelwork, "snapshot", lambda *a, **kw: pytest.fail("already archived delete must not reacquire capture lock"))
    assert panelwork.before_delete(CID, saved["artifact_sha256"]) is None


def test_old_valid_digest_without_deletion_marker_cannot_skip_late_result(panel):
    p = panel
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)
    saved = panelwork.snapshot(CID)
    (p["tree"] / "source.txt").write_text("late corrected source\n")
    p["fake"].canvas = lambda *a, **kw: {"items": [{
        "kind": "MessageEvent", "source": "agent", "timestamp": "05",
        "llm_message": {"role": "assistant", "content": [{"type": "text", "text": "Late correction completed"}]}}]}
    panelwork.before_delete(CID, saved["artifact_sha256"])
    latest = work.result(str(p["store"]), CID)
    assert latest["artifact_sha256"] != saved["artifact_sha256"]
    assert latest["last_message"]["text"] == "Late correction completed"
    data = base64.b64decode(work.chunk(str(p["store"]), CID)["data"])
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        assert tar.extractfile("trees/0/source.txt").read() == b"late corrected source\n"


def test_unverified_digest_does_not_bypass_result_capture(panel, monkeypatch):
    p = panel
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)
    panelwork.snapshot(CID)
    calls = []
    monkeypatch.setattr(panelwork, "snapshot", lambda cid, force=False: calls.append((cid, force)))
    assert panelwork.before_delete(CID, "0" * 64) is None
    assert calls == [(CID, True)]


def test_tracked_normal_room_delete_preserves_result_without_owning_project(panel):
    p = panel
    panelwork.track(CID, NAME, str(p["tree"]))
    panelwork.before_delete(CID)
    assert work.result(str(p["store"]), CID)["last_message"]["text"] == "Final result"
    assert not (p["store"] / "projects.json").exists()
    p["state"]["rows"] = []
    p["state"]["now"] = 10000
    assert panelwork.sweep() == [] and p["state"]["disposed"] == []
    assert p["tree"].exists()
    assert panelwork.snapshot(CID)["last_message"]["text"] == "Final result"


def test_sweep_captures_tracked_terminal_room_without_removing_normal_project(panel):
    p = panel
    panelwork.track(CID, NAME, str(p["tree"]))
    assert panelwork.sweep() == []
    assert work.result(str(p["store"]), CID)["outcome"] == "done"
    p["state"]["now"] = 10000
    assert panelwork.sweep() == [] and p["state"]["disposed"] == []
    assert p["tree"].exists()
    assert NAME not in json.loads((p["store"] / "projects.json").read_text())


def test_dispose_removes_validated_host_view_of_foreign_recorded_worktree(panel, monkeypatch):
    p = panel
    local_room = p["root"] / ".worktrees" / CID / "fixture"
    local_room.mkdir(parents=True)
    (local_room / "source.txt").write_text("archived room source\n")
    foreign = "/workspace/.worktrees/" + CID + "/fixture"
    monkeypatch.setattr(panelwork.config, "CANVAS_PROJECT_ROOT", "/workspace")
    p["state"]["rows"] = []  # panel has already deleted the room's own conversation
    calls = []

    def recorded_git(tree, *args):
        calls.append((tree, args))
        if args == ("worktree", "list", "--porcelain"):
            return ("worktree " + str(p["tree"]) + "\n\nworktree " + foreign + "\n").encode()
        assert args == ("worktree", "remove", "--force", foreign)
        return b""  # Git deregisters the foreign spelling; local files remain for cleanup.

    monkeypatch.setattr(work, "_agentwork_git", recorded_git)
    p["real_dispose"](str(p["tree"]), [CID])
    assert not p["tree"].exists() and not local_room.exists()
    assert calls[-1][1] == ("worktree", "remove", "--force", foreign)


@pytest.mark.parametrize("projects", [NAME, NAME + ",another-fixture"])
def test_active_peer_with_only_projects_tag_prevents_cleanup(panel, projects):
    p = panel
    work.register(str(p["store"]), NAME, str(p["tree"]), now=100)
    assert panelwork.sweep() == []
    p["state"]["now"] = 10000
    p["state"]["rows"].append({"cid": "active-reviewer", "projects": projects, "status": "running"})
    assert panelwork.sweep() == [] and p["state"]["disposed"] == []
    assert p["tree"].exists()
    entry = json.loads((p["store"] / "projects.json").read_text())[NAME]
    assert "ended_at" not in entry


def test_reviewer_can_capture_existing_subjects_native_project_worktree(panel, monkeypatch):
    p = panel
    reviewer = "22345678-1234-1234-1234-123456789abc"
    subject_tree = p["root"] / ".worktrees" / CID / NAME
    subject_tree.parent.mkdir(parents=True)
    git(p["tree"], "worktree", "add", "-q", "-b", "subject-source", str(subject_tree))
    (subject_tree / "source.txt").write_text("reviewed subject source\n")
    monkeypatch.setattr(panelwork.config, "CANVAS_PROJECT_ROOT", "/workspace")
    p["state"]["rows"].append(dict(p["row"], cid=reviewer, review_of=CID[:8],
                                    workdir="/workspace/.worktrees/" + CID + "/" + NAME))
    saved = panelwork.snapshot(reviewer)
    assert saved["cid"] == reviewer and saved["room"]["review_of"] == CID[:8]
    assert saved["commits"] == [git(subject_tree, "rev-parse", "HEAD")]
    data = base64.b64decode(work.chunk(str(p["store"]), reviewer)["data"])
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        assert tar.extractfile("trees/0/source.txt").read() == b"reviewed subject source\n"
