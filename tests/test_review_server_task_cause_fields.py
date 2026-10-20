"""The dashboard task row carries `owner_hold` and `cause` (retry-by-cause, design 8): what the panel shows of a task comes from the rules the dispatcher and the
bridge share (`parked.owner_hold_detail`, `cause.gate_of`), not from a mark's sentence. `task_cause_fields` is the one function that builds both.
"""
import json
import time

import conftest
from rigcore.common import editsig, parked

TEXT = "---\nid: t\nseverity: minor\nacceptance: \"it works\"\n---\n# t\n\nDo it.\n"


def _server(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    rs.SNAP_DIR = str(snaps)
    root = tmp_path / "projects" / "demo-proj" / "docs" / "TASKS"
    root.mkdir(parents=True)
    (root / "t.md").write_text(TEXT, encoding="utf-8")
    rs.PROJECTS_ROOT = str(tmp_path / "projects")
    rs._CACHE.clear()
    return rs, snaps


def test_a_task_nobody_holds_has_no_owner_hold(tmp_path):
    rs, _snaps = _server(tmp_path)
    owner_hold, cause = rs.task_cause_fields("demo-proj", "t", "", {})
    assert owner_hold is None and cause["gate"] == "" and cause["pending"] is False


def test_a_park_is_the_owner_hold_with_its_kind_and_reason_and_a_cleared_on_lifts_it_once(tmp_path):
    rs, snaps = _server(tmp_path)
    entry = editsig.observe(str(snaps), "demo-proj", "t", editsig.file_sig(str(tmp_path / "projects"), "demo-proj", "t"), now=1)
    parked.park(str(snaps), "demo-proj", "t", "check_unmeasurable", "the named test was not found on two heads", cid="aaaaaaaa", sig=editsig.version_tag(entry),
                now=time.time() - 60)
    rs._CACHE.clear()
    owner_hold, _cause = rs.task_cause_fields("demo-proj", "t", "", {})
    assert owner_hold["kind"] == "check_unmeasurable" and "two heads" in owner_hold["reason"]
    rs._CACHE.clear()
    lifted, _cause = rs.task_cause_fields("demo-proj", "t", "2026-10-15", {})
    assert lifted is None, "a cleared_on first seen now lifts a park written before it"


def test_the_cause_carries_the_gate_the_audits_verdict_and_a_pending_look(tmp_path):
    rs, snaps = _server(tmp_path)
    row = {"task": "t", "projects": ["demo-proj"], "created": "2026-10-14T10:00:00Z", "branch": "task/x", "check_cmd": "pytest t", "check_green": True,
           "review_verdict": "ok", "merge_ok": False, "merge_why": "junk files in the diff"}
    (snaps / "aaaaaaaa-0000.goal.json").write_text(json.dumps(row), encoding="utf-8")
    rs._stores.room_audit = lambda: {}
    rs._CACHE.clear()
    _hold, cause = rs.task_cause_fields("demo-proj", "t", "", {"status": "finished", "updated": "2026-10-14T10:05:00Z"})
    assert cause["gate"] == "merge_refused_other" and "junk" in cause["why"]
    # the audit judged the room empty and said what comes next
    rs._CACHE.clear()
    audit = {"judged": {"t": {"cid": "aaaaaaaa", "kind": "empty", "next": "retry_rung"}}, "told": {"t": {"cid": "aaaaaaaa", "kind": "empty", "claim": "updated x"}}}
    rs._stores.room_audit = lambda: audit
    _hold, cause = rs.task_cause_fields("demo-proj", "t", "", {"status": "finished", "updated": "2026-10-14T10:05:00Z"})
    assert (cause["kind"], cause["next"], cause["claim"]) == ("empty", "retry_rung", "updated x")
