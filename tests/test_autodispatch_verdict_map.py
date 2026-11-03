"""The dispatcher says, in `last.json`, what it decided about EVERY open task of its pass (`verdicts: {"project/task": [category, code]}`), so the one state
model can read "is this task eligible" from one place instead of asking the dispatcher's rules again (design 2026-10-22, step 3). Tier 1, no network."""
import json

from test_rigcore_dispatcher import _load


def _row(task):
    return {"id": task, "severity": "minor", "age": 1.0}


def test_a_pass_leaves_a_verdict_on_every_task_eligible_held_or_its_projects(tmp_path, monkeypatch):
    ad, _mods = _load(tmp_path)
    pages = {"alpha": {"open": [_row("a-1"), _row("a-2")]}, "beta": {"open": [_row("b-1")]}}
    monkeypatch.setattr(ad, "mode", lambda: ("on", "test"))
    monkeypatch.setattr(ad, "rig_onbase", None)
    monkeypatch.setattr(ad, "say_line", lambda text="": None)
    monkeypatch.setattr(ad, "tell", lambda text, **kw: True)
    monkeypatch.setattr(ad, "lane_paused", lambda: (False, ""))
    monkeypatch.setattr(ad, "dispatch_lane", lambda: ("code", "test lane"))
    monkeypatch.setattr(ad, "lane_chain", lambda lane: (["link"], "one link"))
    monkeypatch.setattr(ad, "budget_ok", lambda lane, links: (True, "budget: fine"))
    monkeypatch.setattr(ad, "audit_verdicts", lambda: {})
    monkeypatch.setattr(ad, "panel_get", lambda path, timeout=90: {"rows": []} if path.endswith("/rooms") else pages)
    monkeypatch.setattr(ad, "run_read", lambda kind: [])
    monkeypatch.setattr(ad, "project_locks", lambda rows: ({}, {}, [], []))
    monkeypatch.setattr(ad, "recently_dispatched_tasks", lambda hours: set())
    monkeypatch.setattr(ad, "front_matter", lambda path: ({}, ""))
    monkeypatch.setattr(ad, "project_usable", lambda project, *rest: (project == "alpha", "its base is broken", "held"))
    monkeypatch.setattr(ad, "judge_task", lambda project, row, *rest: (row["id"] == "a-1", "the file says it is blocked", "other"))
    monkeypatch.setattr(ad, "rank", lambda project, row: 1)
    monkeypatch.setattr(ad, "project_priority", lambda project: 0)
    monkeypatch.setattr(ad, "pick_with_lane_gate", lambda candidates, state, on, lane, called=False: (None, []))
    ad._LAST.clear()
    ad.write_state({})
    assert ad.run(True) == 0
    assert ad._LAST["verdicts"] == {"alpha/a-1": ["eligible", ""], "alpha/a-2": ["other", "blocked"], "beta/b-1": ["held", "base_broken"]}
    ad.write_last(0)
    with open(ad.LAST, encoding="utf-8") as handle:
        assert json.load(handle)["verdicts"] == ad._LAST["verdicts"]
