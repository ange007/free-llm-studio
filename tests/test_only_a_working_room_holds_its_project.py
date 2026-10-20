"""Only a room that is working holds its project (rigcore.common.places.stale; docs/research/2026-10-13 audit, section 1).

2026-10-11..12, vicus: room 94209042, an idle heir with 0 LLM calls, held the project's only place for hours although
`HEIR_HOLD_H` is one hour. The clock it was judged by was the canvas `updated_at`, and the rig's own tag writes (12 of them
between 17:05 and 21:55) bumped it. 59 % of the project locks held during idle ticks belonged to rooms that were not running.

The rule is one function, fed by one reading of the room's activity (its last event that is not the rig's own tag write). Everything below runs the real rule;
only the canvas, the goal records and the clock are stubbed.
"""
import io
import json
import time

import pytest

import conftest

HOUR = 3600.0


def _places():
    from rigcore.common import places
    return places


def _event(kind, stamp, **extra):
    return dict({"kind": kind, "timestamp": stamp}, **extra)


# ------------------------------------------------------------------------------------------ the one reading of activity

def test_last_step_is_the_newest_event_that_is_not_a_rig_tag_write():
    p = _places()
    events = [_event("ActionEvent", "2026-10-11T16:01:31.861055"),
              _event("ConversationStateUpdateEvent", "2026-10-12T21:55:17.117890", key="tags"),
              _event("UserRejectObservation", "2026-10-11T16:01:32.001246"),
              _event("PauseEvent", "2026-10-12T22:00:00.000000")]
    assert p.last_step(events) == p.epoch("2026-10-12T22:00:00")
    assert p.last_step([e for e in events if e["kind"] != "PauseEvent"]) == p.epoch("2026-10-11T16:01:32")
    assert p.last_step([]) is None and p.last_step(None) is None


def test_tag_writes_do_not_count_and_error_events_do():
    p = _places()
    tags = _event("ConversationStateUpdateEvent", "2026-10-12T21:55:17", key="tags")
    assert p.is_activity(tags) is False
    for kind in ("ConversationErrorEvent", "AgentErrorEvent", "MessageEvent", "ActionEvent"):
        assert p.is_activity(_event(kind, "2026-10-12T21:55:17")) is True
    assert p.is_activity(_event("ConversationStateUpdateEvent", "2026-10-12T21:55:17", key="execution_status")) is True
    error = _event("ConversationErrorEvent", "2026-10-12T06:19:00.1")
    assert p.last_step([tags, error]) == p.epoch("2026-10-12T06:19:00")


def test_a_page_with_no_activity_falls_back_to_its_oldest_event_then_to_creation():
    p = _places()
    page = [_event("ConversationStateUpdateEvent", "2026-10-12T21:55:17", key="tags"),
            _event("ConversationStateUpdateEvent", "2026-10-12T17:05:00", key="tags")]
    assert p.last_step(page, "2026-10-01T00:00:00Z") == p.epoch("2026-10-12T17:05:00")     # not the creation, 11 days older
    assert p.last_step([], "2026-10-01T00:00:00Z") == p.epoch("2026-10-01T00:00:00")
    assert p.last_step([], None) is None


# ------------------------------------------------------------------------------------------ the rule

def test_a_silent_room_holds_only_while_its_last_step_is_young():
    p = _places()
    now = 10 * HOUR * 100
    assert p.stale({}, now - 5 * HOUR, now) is False
    assert p.stale({}, now - 7 * HOUR, now) is True


def test_an_heir_holds_one_hour_and_an_unknown_age_holds():
    p = _places()
    now = 10 * HOUR * 100
    assert p.stale({"inherit_of": "parent"}, now - 0.5 * HOUR, now) is False
    assert p.stale({"inherit_of": "parent"}, now - 1.5 * HOUR, now) is True
    assert p.stale({"inherit_of": "parent"}, None, now) is False


def test_handed_over_parked_or_given_up_holds_nothing_whatever_the_step():
    p = _places()
    for flag in ("handed_over", "task_parked", "stall_gave_up"):
        assert p.stale({flag: "x"}, time.time(), time.time()) is True


def test_a_rig_step_in_flight_keeps_the_place_and_a_dead_one_does_not():
    p = _places()
    now = 10 * HOUR * 100
    old_step = now - 20 * HOUR
    assert p.stale({"rig_step": {"merge": {"at": now - 600, "until": now + 600}}}, old_step, now) is False
    assert p.stale({"rig_step": {"merge": {"at": now - 2 * HOUR, "until": now - 60}}}, old_step, now) is True
    assert p.stale({"rig_step": {"merge": {"at": now - 600, "until": now - 60}, "gate": {"at": now, "until": now + 60}}},
                   old_step, now) is False                                       # one kind past its bound, another in flight
    assert p.stale({"rig_step": {"merge": {"at": now}}}, old_step, now) is True     # no bound: not in flight
    assert p.stale({}, old_step, now) is True


@pytest.fixture
def goals(tmp_path, monkeypatch):
    """The real goal-record writer over a temp directory; returns it (a dict of cid -> record is read back with `read`)."""
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.records as records
    monkeypatch.setattr(records, "goal_path", lambda cid, snap_dir=None: str(tmp_path / (str(cid) + ".goal.json")))
    monkeypatch.setattr(records, "tags_recall", lambda cid: {})
    monkeypatch.setattr(records, "tags_mirror", lambda cid, row: None)
    records._TAGS_TRIED.clear()

    def read(cid):
        path = tmp_path / (cid + ".goal.json")
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    records.read = read
    return records


def test_a_rig_step_is_stamped_while_it_runs_and_cleared_when_it_ends(goals):
    records = goals
    records.save_goal("c1", {"task": "t"})
    seen = []

    @records.rig_step("merge", ttl_s=900)
    def merge(cid, boom=False):
        seen.append(dict((records.read(cid) or {}).get("rig_step") or {}))
        if boom:
            raise RuntimeError("merge failed")
        return "merged"
    assert merge("c1") == "merged"
    stamp = seen[0]["merge"]
    assert 800 < stamp["until"] - stamp["at"] <= 900 and "rig_step" not in records.read("c1")
    with pytest.raises(RuntimeError):
        merge("c1", boom=True)
    assert "rig_step" not in records.read("c1"), "a step that raised must not keep the room's place"


def test_one_key_per_kind_so_clearing_one_leaves_the_others(goals):
    records = goals
    records.save_goal("c2", {"task": "t"})
    records.mark_step("c2", "gate", 1000)
    records.mark_step("c2", "merge", 500)
    records.end_step("c2", "merge")
    assert list(records.read("c2")["rig_step"]) == ["gate"]
    with records.stepping("c2", "lint", 100):
        assert sorted(records.read("c2")["rig_step"]) == ["gate", "lint"]
    assert list(records.read("c2")["rig_step"]) == ["gate"]
    records.end_step("c2", "gate")
    assert "rig_step" not in records.read("c2") and records.read("c2")["task"] == "t"


def test_stamping_a_room_with_no_record_creates_no_record(goals):
    records = goals
    with records.stepping("ghost", "gate", 100):
        assert records.read("ghost") is None
    assert records.read("ghost") is None


# ------------------------------------------------------------------------------------------ rig-autodispatch

def _write_goal(goal_dir, cid, **fields):
    with io.open(str(goal_dir / (cid + ".goal.json")), "w", encoding="utf-8") as fh:
        json.dump(fields, fh)


def _row(cid, status, steps_ago_h, task="t1"):
    """A panel row the way review-server builds it: `updated` is FRESH (the rig's own tag write), `last_step` is the truth."""
    return {"cid": cid, "status": status, "project": "p", "task": task,
            "updated": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()), "last_step": time.time() - steps_ago_h * HOUR}


@pytest.fixture
def ad(tmp_path):
    goal_dir = tmp_path / "goals"
    goal_dir.mkdir()
    module = conftest.load_autodispatch(tmp_path, env={"AUTODISPATCH_GOAL_DIR": str(goal_dir)})
    _write_goal(goal_dir, "heirheir1", inherit_of="parentpar")
    return module, goal_dir


def test_a_paused_room_and_its_idle_heir_hold_nothing_however_often_the_rig_touches_them(ad):
    """The second path of the audit: `places.admit` counts a task's attempts (a paused room and its heir) as ONE place. That
    place must still end - here neither attempt has made a step for hours, while the canvas `updated` of both keeps being fresh."""
    module, _goals = ad
    rows = [_row("parentpar", "paused", 8), _row("heirheir1", "idle", 3)]
    busy, _troubled, released, _errors = module.project_locks(rows)
    assert busy == {} and released == ["parentpa on p", "heirheir on p"]
    ok, why, _category = module.project_usable("p", busy, {}, {}, policy={})
    assert "working there" not in why


def test_one_working_attempt_keeps_the_task_one_place_and_the_stale_one_does_not_count(ad):
    module, _goals = ad
    rows = [_row("parentpar", "paused", 8), _row("heirheir1", "idle", 0.1)]
    busy, _troubled, released, _errors = module.project_locks(rows)
    assert [r["cid"] for r in busy["p"]] == ["heirheir"] and released == ["parentpa on p"]
    ok, why, category = module.project_usable("p", busy, {}, {}, policy={})
    assert ok is False and category == "held" and "heirheir" in why and "parentpa" not in why


def test_a_merge_in_flight_keeps_an_idle_room_in_its_project(ad):
    module, goal_dir = ad
    _write_goal(goal_dir, "mergingrm", rig_step={"merge": {"at": time.time() - 60, "until": time.time() + 600}})
    busy, _troubled, released, _errors = module.project_locks([_row("mergingrm", "idle", 30)])
    assert [r["cid"] for r in busy["p"]] == ["mergingr"] and released == []


def test_a_room_whose_age_is_unknown_still_holds(ad):
    module, _goals = ad
    row = _row("parentpar", "paused", 8)
    row["last_step"] = None
    busy, _troubled, released, _errors = module.project_locks([row])
    assert "p" in busy and released == []


def test_an_errored_room_is_judged_by_its_last_step_not_by_updated(ad):
    from rigcore.common import stale
    room = {"status": "error", "updated": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()), "last_step": time.time() - 9 * HOUR}
    assert stale.error_hold_left_h(room) == 0.0
    assert stale.error_hold_left_h(dict(room, last_step=time.time() - 1 * HOUR)) > 4.0


# ------------------------------------------------------------------------------------------ review-server's reader

def test_the_panel_reads_the_last_activity_and_falls_back_to_the_oldest_event_of_the_page(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    asked = []
    items = [_event("ConversationStateUpdateEvent", "2026-10-12T21:55:17.117890", key="tags"),
             _event("ActionEvent", "2026-10-11T16:01:31.861055")]
    rs.canvas = lambda path, timeout=60: asked.append(path) or {"items": items}
    places = _places()
    assert rs.room_last_step("cid-a", "2026-10-11T15:57:21Z") == places.epoch("2026-10-11T16:01:31")
    rs.canvas = lambda path, timeout=60: {"items": items[:1]}
    assert rs.room_last_step("cid-b", "2026-10-11T15:57:21Z") == places.epoch("2026-10-12T21:55:17")   # the page's oldest, not creation


def test_the_panel_holds_a_room_whose_events_it_could_not_read(tmp_path):
    rs = conftest.load_review_server(tmp_path)

    def down(path, timeout=60):
        raise OSError("canvas down")
    rs.canvas = down
    assert rs.room_last_step("cid-c", "2026-10-11T15:57:21Z") is None
    rs.canvas = lambda path, timeout=60: pytest.fail("a failed read is cached, not repeated")
    assert rs.room_last_step("cid-c", "2026-10-11T15:57:21Z") is None
    assert rs.dispatch_room_holds("paused", "cid-c", "2026-10-11T15:57:21Z") is True


# ------------------------------------------------------------------------------------------ the bridge's gate

def test_the_bridge_gate_frees_the_project_of_a_paused_room_and_its_heir_with_no_recent_step(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.admission as admission
    fresh = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
    rooms = [{"id": "parentpar", "execution_status": "paused", "updated_at": fresh, "created_at": fresh,
              "tags": {"project": "p", "task": "t1"}},
             {"id": "heirheir1", "execution_status": "idle", "updated_at": fresh, "created_at": fresh,
              "tags": {"project": "p", "task": "t1"}}]
    steps = {"parentpar": time.time() - 8 * HOUR, "heirheir1": time.time() - 3 * HOUR}
    goals = {"heirheir1": {"inherit_of": "parentpar"}}
    monkeypatch.setattr(admission._canvas, "conversations", lambda limit=10: [dict(r) for r in rooms])
    monkeypatch.setattr(admission._canvas, "room_step", lambda cid, created="": steps[cid])
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: goals.get(cid) or {})
    monkeypatch.setattr(admission._records, "project_policy_all", lambda: {})
    monkeypatch.setattr(admission._settings, "get", lambda key, project=None: {
        "rooms.max_running": 3, "rooms.count_reviewers": True}[key])
    admission._GRANTS.clear()
    assert admission.may_start(["p"], "t2", grant=False) == (True, "")
    steps["heirheir1"] = time.time() - 600                      # the heir took a step ten minutes ago: the place is held again
    ok, why = admission.may_start(["p"], "t2", grant=False)
    assert ok is False and "heirheir" in why
