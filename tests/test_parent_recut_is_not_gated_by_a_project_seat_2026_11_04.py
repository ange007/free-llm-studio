"""A due parent re-cut is made in the pass before any seat or lane gate: it is one model call and needs no room seat (2026-11-04).

components/pie-js had its seats full (2/2, held `project_busy`), so its burned depth-2 stages never reached the pick loop, where the re-cut used to
be asked for, and eight of them waited. `picking.recut_pass` now asks for the stages of an eligible task AND of a seat-full project; the pick
loop only skips a stage whose re-cut is due. Still one re-cut per tick; the loop guard is `parked.recut_state` / parent-recuts.json (unchanged).
"""
from test_rigcore_dispatcher import _load

STAGE = "t-s2-a-s3-z"
FULL = "room(s) abc12345 working there (limit 2)"


def _row(task):
    return {"id": task, "severity": "minor", "age": 1.0}


def _pass(tmp_path, monkeypatch, usable, due, dirty=""):
    ad, mods = _load(tmp_path)
    pages = {"full": {"open": [_row(STAGE), _row("t-s2-a-s3-y")]}}
    cuts = []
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
    monkeypatch.setattr(ad, "project_usable", lambda project, *rest: usable)
    monkeypatch.setattr(ad, "canon_dirty_hold", lambda project: dirty)
    monkeypatch.setattr(ad, "judge_task", lambda project, row, *rest: (False, "x", "other"))
    monkeypatch.setattr(ad, "project_priority", lambda project: 0)
    monkeypatch.setattr(mods["taskstate"], "recut_due", lambda project, task: "t-s2-a" if task in due else "")

    def recut(project, stage, parent, state, live, called, proof=None):
        cuts.append((project, stage, parent, called))
        return True
    monkeypatch.setattr(mods["picking"], "recut_parent", recut)
    ad._LAST.clear()
    ad.write_state({})
    assert ad.run(True) == 0
    return cuts


def test_a_stage_in_a_project_whose_seats_are_full_is_re_cut_once_per_tick(tmp_path, monkeypatch):
    cuts = _pass(tmp_path, monkeypatch, (False, FULL, "held"), due={STAGE, "t-s2-a-s3-y"})
    # the first due stage is cut; the next one is handed the tick's spent call, which `recut_parent` answers by waiting (its own one-call rule)
    assert cuts == [("full", STAGE, "t-s2-a", False), ("full", "t-s2-a-s3-y", "t-s2-a", True)]


def test_a_held_project_that_is_not_about_seats_is_not_re_cut(tmp_path, monkeypatch):
    assert _pass(tmp_path, monkeypatch, (False, "its base is broken", "held"), due={STAGE}) == []
    assert _pass(tmp_path, monkeypatch, (False, "project held by owner until 12:00 UTC", "held"), due={STAGE}) == []


def test_a_full_project_with_staged_changes_in_its_tree_is_not_re_cut(tmp_path, monkeypatch):
    assert _pass(tmp_path, monkeypatch, (False, FULL, "held"), due={STAGE}, dirty="its canonical tree has staged changes") == []


def test_nothing_due_cuts_nothing(tmp_path, monkeypatch):
    assert _pass(tmp_path, monkeypatch, (False, FULL, "held"), due=set()) == []
