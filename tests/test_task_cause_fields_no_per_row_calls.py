"""`task_cause_fields` is asked once per open task of a listing. The fix-pending fact it carries (`cause.fix_pending`) must cost no canvas call, no shell and no
subprocess per row: installed with a canvas call per row it made /api/inbox take 85 s. The recommended attempt is built once per request and handed in."""
import json
import subprocess

import conftest
from rigcore import admission

ROWS = 30


def _server(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    rs.SNAP_DIR = str(snaps)
    rs.PROJECTS_ROOT = str(tmp_path / "projects")
    rs._stores.room_audit = lambda: {}
    for n in range(ROWS):
        row = {"task": "t%d" % n, "projects": ["demo-proj"], "created": "2026-10-14T10:00:00Z", "branch": "task/x%d" % n,
               "review_verdict": "changes", "review_findings": "x"}
        (snaps / ("%08d-0000.goal.json" % (n + 1))).write_text(json.dumps(row), encoding="utf-8")
    rs._CACHE.clear()
    rs._FIX_INPUTS.clear()
    return rs


def _count_calls(monkeypatch):
    calls = []

    def spy(name):
        def run(*args, **kwargs):
            calls.append(name)
            raise RuntimeError("no call may be made per row")
        return run
    monkeypatch.setattr(admission._canvas, "oh_post", spy("canvas"))
    monkeypatch.setattr(subprocess, "run", spy("subprocess"))
    return calls


def test_a_listing_of_rows_makes_no_canvas_or_shell_call_per_row(tmp_path, monkeypatch):
    rs = _server(tmp_path)
    calls = _count_calls(monkeypatch)
    causes = [rs.task_cause_fields("demo-proj", "t%d" % n, "", {"status": "finished"}, recommended={})[1] for n in range(ROWS)]
    assert calls == [], "per-row calls are back: %s" % calls[:3]
    assert all(c["gate"] == "review_changes" and c["fix_pending"] is True for c in causes)


def test_the_recommended_attempt_handed_in_decides_and_a_shared_cache_serves_other_callers(tmp_path, monkeypatch):
    rs = _server(tmp_path)
    calls = _count_calls(monkeypatch)
    assert rs.task_cause_fields("demo-proj", "t0", "", {}, recommended={"t0": "99999999-other"})[1]["fix_pending"] is False, "another attempt is recommended"
    rs.remember_fix_inputs("tasks", {"demo-proj": {"t0": "99999999-other"}})
    assert rs.task_cause_fields("demo-proj", "t0", "", {})[1]["fix_pending"] is False, "the cached dict is read when none is handed in"
    assert rs.task_cause_fields("demo-proj", "t1", "", {})[1]["fix_pending"] is True
    rs._FIX_INPUTS["tasks"] = (0, rs._FIX_INPUTS["tasks"][1])
    assert rs.task_cause_fields("demo-proj", "t0", "", {})[1]["fix_pending"] is True, "an expired entry says nothing"
    assert calls == []
