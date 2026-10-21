"""2026-10-20/21, CT 109: the failure breaker tripped at 01:29 UTC on the last three rooms the scheduler dispatched - 433bdfc1 (pie-js-30-s3, `error`
MaxIterations), d362cf9b (pie-js-32-s4, `error` MaxIterations, but its heir 655f8303 MERGED the task at 02:34) and bf193345 (pie-js-30-s3 again, finished, 0
commits). Three rooms, two tasks, one of them merged: 278 refusals over 14 h, nothing dispatched, so nothing could end well and nothing could re-judge the
streak; the operator dropped the key by hand at 16:00. Four readings are pinned here: a merged task is not a failure, one task is one witness however many rooms
it burned, a tripped breaker lets one probe through every `BREAKER_PROBE_H` hours, and the trip card is told again on the next trip after a hand reset.
Tier 1, no network."""
import json
import time

from test_rigcore_dispatcher import _load

PIE = "components/pie-js"
S3 = "pie-js-30-a-mixed-selection-has-a-style-panel-s3-shared-tool-fields"
S4 = "pie-js-32-filter-entries-recomposite-the-whole-stack-s4-invalidate-and-export"
CACHE = "pie-js-32-filter-entries-recomposite-the-whole-stack-s3-reuse-cache-on-scrub"


def _entry(cid, task, at):
    return {"cid": cid, "project": PIE, "task": task, "at": at, "day": "2026-10-20"}


def _row(cid, task, status, merged="", calls=300, branch="task/x"):
    return {"cid": cid, "task": task, "project": PIE, "status": status, "merged": merged, "calls": calls, "branch": branch}


def _incident():
    """The dispatch history and the panel rows as they stood at 01:29 on 2026-10-21 (the heir 655f8303 had not merged yet; it did at 02:34)."""
    dispatched = [_entry("510c45ff", CACHE, 10), _entry("433bdfc1", S3, 20), _entry("d362cf9b", S4, 30), _entry("bf193345", S3, 40)]
    rows = {"510c45ff": _row("510c45ff", CACHE, "finished", merged="True"),
            "433bdfc1": _row("433bdfc1", S3, "error"),
            "d362cf9b": _row("d362cf9b", S4, "error"),
            "bf193345": _row("bf193345", S3, "finished", calls=127)}
    return dispatched, rows


def _no_commits(mods, monkeypatch):
    monkeypatch.setattr(mods["branches"], "commits_ahead", lambda project, branch: 0)
    monkeypatch.setattr(mods["optional"], "infra_fault", None)


def test_the_incident_streak_was_two_tasks_and_one_of_them_merged_so_it_does_not_trip(tmp_path, monkeypatch):
    ad, mods = _load(tmp_path)
    _no_commits(mods, monkeypatch)
    dispatched, rows = _incident()
    rows["655f8303"] = _row("655f8303", S4, "finished", merged="True", calls=74)       # the heir that merged s4
    judged = ad.scheduler_failure_streak(dispatched, rows)
    assert [(cid, bad) for cid, _p, _t, bad, _w in judged] == [("510c45ff", False), ("d362cf9b", False), ("bf193345", True)]
    assert not ad.streak_all_bad(judged)


def test_a_room_the_canvas_calls_error_whose_branch_merged_is_not_bad(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    _no_commits(mods, monkeypatch)
    bad, why = mods["rooms"].room_ended_badly(PIE, _row("d362cf9b", S4, "error", merged="True"))
    assert bad is False and why == "merged"
    bad, _why = mods["rooms"].room_ended_badly(PIE, _row("433bdfc1", S3, "error"))
    assert bad is True, "an unmerged error is still the scheduler's bad ending"


def test_an_error_room_whose_task_merged_through_another_room_is_not_bad(tmp_path, monkeypatch):
    ad, mods = _load(tmp_path)
    _no_commits(mods, monkeypatch)
    dispatched = [_entry("a1", "t-one", 10), _entry("a2", "t-two", 20), _entry("a3", "t-three", 30)]
    rows = {"a1": _row("a1", "t-one", "error"), "a2": _row("a2", "t-two", "error"), "a3": _row("a3", "t-three", "error")}
    assert ad.streak_all_bad(ad.scheduler_failure_streak(dispatched, rows)), "three tasks, all errored: the breaker's own case"
    rows["heir"] = _row("heir", "t-two", "finished", merged="True")                      # a later room of t-two merged it
    judged = ad.scheduler_failure_streak(dispatched, rows)
    assert [bad for *_rest, bad, _why in judged] == [True, False, True] and not ad.streak_all_bad(judged)


def test_a_task_in_done_is_not_a_failure_either(tmp_path, monkeypatch):
    ad, mods = _load(tmp_path)
    _no_commits(mods, monkeypatch)
    done = tmp_path / "projects" / PIE / "docs" / "TASKS" / "done"
    done.mkdir(parents=True)
    (done / "t-two.md").write_text("x")
    dispatched = [_entry("a1", "t-one", 10), _entry("a2", "t-two", 20), _entry("a3", "t-three", 30)]
    rows = {c: _row(c, t, "error") for c, t in (("a1", "t-one"), ("a2", "t-two"), ("a3", "t-three"))}
    judged = ad.scheduler_failure_streak(dispatched, rows)
    assert [bad for *_rest, bad, _why in judged] == [True, False, True]


def test_several_rooms_of_one_task_are_one_witness(tmp_path, monkeypatch):
    ad, mods = _load(tmp_path)
    _no_commits(mods, monkeypatch)
    dispatched = [_entry("b1", S3, 10), _entry("b2", S3, 20), _entry("b3", S3, 30)]
    rows = {c: _row(c, S3, "error") for c in ("b1", "b2", "b3")}
    judged = ad.scheduler_failure_streak(dispatched, rows)
    assert [cid for cid, *_rest in judged] == ["b3"], "the newest room speaks for the task"
    assert not ad.streak_all_bad(judged), "the same stuck task three times is the task's problem (its attempt and park rules), not three failures of the scheduler"


def test_three_different_tasks_that_all_failed_still_trip_it(tmp_path, monkeypatch):
    ad, mods = _load(tmp_path)
    _no_commits(mods, monkeypatch)
    dispatched = [_entry("c1", "t-1", 10), _entry("c2", "t-1", 15), _entry("c3", "t-2", 20), _entry("c4", "t-3", 30)]
    rows = {c: _row(c, t, "error") for c, t in (("c1", "t-1"), ("c2", "t-1"), ("c3", "t-2"), ("c4", "t-3"))}
    judged = ad.scheduler_failure_streak(dispatched, rows)
    assert [cid for cid, *_rest in judged] == ["c2", "c3", "c4"] and ad.streak_all_bad(judged)


def test_a_task_being_tried_right_now_hides_its_older_failed_rooms(tmp_path, monkeypatch):
    ad, mods = _load(tmp_path)
    _no_commits(mods, monkeypatch)
    dispatched = [_entry("d1", "t-1", 10), _entry("d2", "t-2", 20), _entry("d3", "t-2", 30)]
    rows = {"d1": _row("d1", "t-1", "error"), "d2": _row("d2", "t-2", "error"), "d3": _row("d3", "t-2", "running")}
    assert [cid for cid, *_rest in ad.scheduler_failure_streak(dispatched, rows)] == ["d1"]


# ---- the tick: a tripped breaker re-judges, probes, and tells again after a hand reset

def _tick(tmp_path, monkeypatch, state, rows, through_the_lane=False):
    """`run()` up to the first guard after the breaker (the lane pause, stubbed to stop there): `(lines, told, state_after)`. With
    `through_the_lane` the pass goes on to the breaker's own trip check (the lane, budget and audit reads are stubbed to say yes)."""
    ad, mods = _load(tmp_path)
    _no_commits(mods, monkeypatch)
    lines, told = [], []
    monkeypatch.setattr(ad, "mode", lambda: ("on", "test"))
    monkeypatch.setattr(ad, "rig_onbase", None)
    monkeypatch.setattr(ad, "say_line", lambda text="": lines.append(text))
    monkeypatch.setattr(ad, "tell", lambda text, **kw: told.append((kw.get("kind"), text)) or True)
    monkeypatch.setattr(ad, "panel_get", lambda path, timeout=90: {"rows": list(rows.values())})
    monkeypatch.setattr(ad, "lane_paused", lambda: (not through_the_lane, "stop here, after the breaker"))
    if through_the_lane:
        monkeypatch.setattr(ad, "dispatch_lane", lambda: ("code", "test lane"))
        monkeypatch.setattr(ad, "lane_chain", lambda lane: (["link"], "one link"))
        monkeypatch.setattr(ad, "budget_ok", lambda lane, links: (True, "budget: fine"))
        monkeypatch.setattr(ad, "audit_verdicts", lambda: {})
    ad.write_state(state)
    assert ad.run(True) == 0
    return ad, lines, told, ad.read_state()


def _tripped(hours_ago, **extra):
    """A breaker tripped `hours_ago` on three DIFFERENT tasks that all errored (the only streak that still trips it)."""
    dispatched = [_entry("e1", "t-1", 10), _entry("e2", "t-2", 20), _entry("e3", "t-3", 30)]
    rows = {c: _row(c, t, "error") for c, t in (("e1", "t-1"), ("e2", "t-2"), ("e3", "t-3"))}
    breaker = dict({"tripped": True, "at": time.time() - hours_ago * 3600, "rooms": ["a", "b", "c"]}, **extra)
    return {"breaker": breaker, "breaker_seen": breaker["at"], "breaker_floor": 0, "dispatched": dispatched, "told": {"breaker": time.time() - 5}}, rows


def test_a_tripped_breaker_still_all_bad_refuses_until_the_probe_hour(tmp_path, monkeypatch):
    state, rows = _tripped(1.0)
    _ad, lines, _told, after = _tick(tmp_path, monkeypatch, state, rows)
    assert any("refusing: the failure breaker is tripped" in line for line in lines), lines
    assert not any("stop here" in line for line in lines), "nothing past the breaker ran"
    assert after["breaker"].get("tripped") and "probe_at" not in after["breaker"]


def test_after_the_probe_interval_one_pass_goes_through_and_the_breaker_stays_for_the_next_interval(tmp_path, monkeypatch):
    state, rows = _tripped(4.0)
    _ad, lines, _told, after = _tick(tmp_path, monkeypatch, state, rows)
    assert any("one probe pass is let through" in line for line in lines), lines
    assert any("stop here" in line for line in lines), "the pass went on to the guards after the breaker"
    assert after["breaker"].get("tripped") and time.time() - after["breaker"]["probe_at"] < 60
    state2 = after
    _ad, lines, _told, again = _tick(tmp_path, monkeypatch, state2, rows)
    assert any("refusing: the failure breaker is tripped" in line for line in lines), "the next probe is a full interval away"


def test_a_probe_pass_does_not_re_trip_the_breaker_it_is_probing(tmp_path, monkeypatch):
    """The trip check further down the tick would see the same all-bad streak and rewrite `breaker.at` (and refuse the very pass the probe let through)."""
    state, rows = _tripped(4.0)
    _ad, lines, _told, after = _tick(tmp_path, monkeypatch, state, rows)
    assert not any("the failure breaker trips here" in line for line in lines)
    assert after["breaker"]["at"] == state["breaker"]["at"]


def test_a_tripped_breaker_clears_itself_when_its_tasks_merged_and_tells_once(tmp_path, monkeypatch):
    state, rows = _tripped(0.5)
    rows["heir"] = _row("heir", "t-2", "finished", merged="True")                 # t-2 merged through an heir after the trip
    _ad, lines, told, after = _tick(tmp_path, monkeypatch, state, rows)
    assert any("no longer is all bad" in line for line in lines), lines
    assert not after["breaker"] and [kind for kind, _text in told] == ["breaker-cleared"]
    assert "breaker" not in after["told"], "the next trip must be told again"


def test_the_trip_card_is_told_again_after_a_hand_reset(tmp_path, monkeypatch):
    """The operator dropped the key at 16:00 and `told["breaker"]` stayed (the card is once per ten years): a later trip would have been silent."""
    dispatched, rows = _incident()
    state = {"breaker_seen": time.time() - 1000, "breaker_floor": 0, "dispatched": dispatched, "told": {"breaker": time.time() - 3600}}
    _ad, lines, _told, after = _tick(tmp_path, monkeypatch, state, rows)
    assert any("cleared by hand" in line for line in lines), lines
    assert "breaker" not in after["told"]


def test_a_new_trip_is_told_even_when_an_earlier_trips_mark_is_still_in_the_state(tmp_path, monkeypatch):
    """The live state at 16:00 on 2026-10-21 still carried `told["breaker"]` from the 01:29 trip (the hand reset dropped only the breaker): the next trip was silent."""
    state, rows = _tripped(0.0)
    state["breaker"] = {}                                                   # not tripped now: the pass judges, and trips
    state["breaker_seen"], state["told"] = 0, {"breaker": time.time() - 3600 * 15}
    _ad, lines, told, after = _tick(tmp_path, monkeypatch, state, rows, through_the_lane=True)
    assert any("the failure breaker trips here" in line for line in lines), lines
    assert [kind for kind, _text in told] == ["breaker"] and after["breaker"].get("tripped")
    assert "3 tasks" in told[0][1] and "probe" in told[0][1], "the card says what clears it and that a probe goes through"
