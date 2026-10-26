"""A room paused with no recorded reason is resumed once, warned about when it happens again, and ended when nothing takes it.

rig-bridge-2026-09-30: room cef83df6 stood paused 1.5 h and no journal line named a caller. 2026-10-19 on CT 109: twelve rooms were
paused; six were reviewers the goal-watch had reaped as hung (it paused them and wrote nothing), the rest carried a mark
(ceiling cut, hand-over, operator stop). Four groups: the reading, the record, the rig's own pauses, the sweep."""
import json
import os

import pytest

import conftest
from rigcore import unexplained
from rigcore.common import places
from rigcore import superseded as sup
from rigcore.panel import taskclose

NOW = 1_800_000_000.0
MIN = 60.0


def _read(relative):
    with open(os.path.join(conftest.REPO_ROOT, relative), encoding="utf-8") as handle:
        return handle.read()


# ------------------------------------------------------------------------------------------------ 1 the reading (pure)

def test_every_mark_the_rig_writes_explains_a_pause():
    for held in ({places.OPERATOR_STOP: {"at": 1, "why": "parked attempts_day"}}, {"ceiling_cut": True}, {"handed_over": "abcd1234-0000"},
                 {"task_parked": "attempts_day"}, {"stall_gave_up": True}, {"abandoned": {"at": 1}}, {"superseded_by": "abcd1234-0"},
                 {"merged": True}, {places.PAUSE_RECORD: {"at": NOW, "by": "goal-watch", "why": "hung reviewer"}}):
        assert places.pause_why(held, NOW), held


def test_a_room_with_no_mark_is_an_unexplained_pause():
    assert places.pause_why({}, NOW) == "" and places.pause_why(None, NOW) == ""
    assert places.pause_why({"task": "t", "inherit_of": "x"}, NOW) == ""


def test_a_pause_record_explains_only_the_pause_it_was_written_for():
    held = {places.PAUSE_RECORD: {"at": NOW - 5 * 3600, "by": "handover", "why": "heir held"}}
    assert places.pause_why(held, NOW - 5 * 3600 + 10 * MIN)                      # an in-flight step landed after the stop: still it
    assert places.pause_why(held, NOW) == ""                                        # the room ran since: this is a later, unrecorded pause
    assert places.pause_why(held) != ""                                             # no clock to compare with: the record stands


def test_the_card_says_why_or_says_nobody_knows():
    assert "goal-watch: hung" in taskclose.room_verdict({"status": "paused", "pause_why": "goal-watch: hung reviewer"})[1]
    assert "no recorded reason" in taskclose.room_verdict({"status": "paused", "pause_why": ""})[1]


# ------------------------------------------------------------------------------------------------ 2 the record

@pytest.fixture
def snap(tmp_path):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.records as records
    d = tmp_path / "snaps"
    d.mkdir()

    def put(cid, **row):
        (d / ("%s.goal.json" % cid)).write_text(json.dumps(row), encoding="utf-8")

    def get(cid):
        return json.loads((d / ("%s.goal.json" % cid)).read_text(encoding="utf-8"))
    return records, str(d), put, get


def test_mark_pause_writes_caller_and_reason_on_an_existing_record_only(snap):
    records, d, put, get = snap
    put("a", task="t")
    assert records.mark_pause("a", "goal-watch", "hung reviewer", snap_dir=d)
    note = get("a")[places.PAUSE_RECORD]
    assert note["by"] == "goal-watch" and note["why"] == "hung reviewer" and note["at"] > 0 and get("a")["task"] == "t"
    assert places.pause_why(get("a"), note["at"])
    assert not records.mark_pause("ghost", "x", "y", snap_dir=d)                    # never makes a record


def test_the_sweep_stamps_are_kept_short(snap):
    records, d, put, get = snap
    put("a")
    for i in range(8):
        records.mark_pause_sweep("a", "resumed", now=100.0 + i, snap_dir=d)
    records.mark_pause_sweep("a", "warned", now=500.0, snap_dir=d)
    note = get("a")[records.PAUSE_SWEEP]
    assert note["resumed"] == [103.0, 104.0, 105.0, 106.0, 107.0] and note["warned"] == 500.0


# ------------------------------------------------------------------------------------------------ 3 the rig's own pauses

def test_pause_and_note_records_first_then_stops_and_pauses(monkeypatch):
    import rigcore.records as records
    order = []
    monkeypatch.setattr(records, "note_pause", lambda cid, by, why: order.append(("note", cid, by, why)))
    monkeypatch.setattr(records._canvas, "oh_post", lambda path, body: order.append(("post", path)))
    records.pause_and_note("cid1", "goal-watch", "reaped")
    assert order == [("note", "cid1", "goal-watch", "reaped"), ("post", "/conversations/cid1/goal/stop"), ("post", "/conversations/cid1/pause")]


def test_pause_and_note_pauses_even_when_the_record_fails(monkeypatch):
    import rigcore.records as records
    posted = []
    monkeypatch.setattr(records, "mark_pause", lambda *a, **k: (_ for _ in ()).throw(OSError("disk")))
    monkeypatch.setattr(records._canvas, "oh_post", lambda path, body: posted.append(path))
    records.pause_and_note("cid1", "x", "y")
    assert len(posted) == 2


def test_the_goal_watch_reaper_and_the_handover_stop_name_themselves():
    """Static: the goal-watch reaper and `_stop_and_pause` go through `pause_and_note` (a bare `oh_post .../pause` there was the bug)."""
    watch = _read("devtools-stacks/studio-bridge/goal-watch.py")
    assert '_records.pause_and_note(rcid, "goal-watch"' in watch and "b.oh_post(path_ % rcid" not in watch
    assert '_records.pause_and_note(cid, "handover"' in _read("devtools-stacks/rig-core/rigcore/handover.py")


# ------------------------------------------------------------------------------------------------ 4 the sweep

def row(cid, status="paused", silent_min=60, task="t1", project="p", created="2026-10-19T01:00:00Z", **extra):
    return dict({"cid": cid, "status": status, "last_step": NOW - silent_min * MIN, "task": task, "project": project, "created": created,
                 "review_of": "", "merged": "", "workdir": "/workspace/.worktrees/%s/p" % cid}, **extra)


class Run:
    """The three injected calls, recording what they were asked."""

    def __init__(self, refuse=""):
        self.resumed, self.ended, self.told, self.refuse = [], [], [], refuse

    def go(self, rows, goals=None, dirty=lambda r: False, apply=True, now=NOW, **kw):
        return unexplained.run_unexplained(rows, goals or {}, now, self.resume, self.ended.append, dirty,
                               lambda sev, kind, text: self.told.append((sev, kind, text)), apply=apply, **kw)

    def resume(self, cid):
        self.resumed.append(cid)
        return self.refuse


@pytest.fixture
def marks(monkeypatch):
    records = unexplained._records                                # the module the sweep itself holds (load_bridge may swap the package)
    seen = []
    monkeypatch.setattr(records, "mark_pause_sweep", lambda cid, what, now=None, snap_dir=None: seen.append((cid, what)))
    monkeypatch.setattr(records, "card_record_outcome", lambda cid, action, state, text, source, payload=None: seen.append((cid, action, state)))
    return seen


def test_an_unexplained_pause_is_resumed_once_with_one_info_notice(marks):
    r = Run()
    done, skipped = r.go([row("aaaa1111-x", silent_min=20), row("bbbb2222-x", task="t2", silent_min=30)])
    assert r.resumed == ["aaaa1111-x", "bbbb2222-x"] and [d[3] for d in done] == ["resume", "resume"] and not skipped
    assert [(sev, kind) for sev, kind, _ in r.told] == [("info", "resumed-unexplained")]                  # one notice for the pass
    assert "aaaa1111" in r.told[0][2] and "bbbb2222" in r.told[0][2]
    assert ("aaaa1111-x", "resumed") in marks


def test_a_pause_younger_than_fifteen_minutes_is_left_alone(marks):
    r = Run()
    assert r.go([row("aaaa1111-x", silent_min=10)]) == ([], []) and not r.resumed


def test_an_explained_pause_is_left_alone(marks):
    r = Run()
    goals = {"aaaa1111-x": {"ceiling_cut": True}, "bbbb2222-x": {places.OPERATOR_STOP: {"at": 1, "why": "panel stop"}},
             "cccc3333-x": {places.PAUSE_RECORD: {"at": NOW - 3600, "by": "goal-watch", "why": "reaped"}}}
    r.go([row("aaaa1111-x", task="t1"), row("bbbb2222-x", task="t2"), row("cccc3333-x", task="t3")], goals)
    assert not r.resumed and not r.told and not marks


def test_a_second_unexplained_pause_within_the_hour_warns_and_does_not_resume(marks):
    r = Run()
    goals = {"aaaa1111-x": {"pause_sweep": {"resumed": [NOW - 30 * MIN]}}}
    done, _ = r.go([row("aaaa1111-x", silent_min=20)], goals)
    assert [d[3] for d in done] == ["warn"] and not r.resumed
    assert [(sev, kind) for sev, kind, _ in r.told] == [("warn", "paused-again:aaaa1111")]
    assert ("aaaa1111-x", "warned") in marks


def test_the_warning_is_given_once_per_pause_and_the_room_is_never_resumed_in_a_loop(marks):
    r = Run()
    goals = {"aaaa1111-x": {"pause_sweep": {"resumed": [NOW - 30 * MIN], "warned": NOW - 5 * MIN}}}
    assert r.go([row("aaaa1111-x", silent_min=20)], goals) == ([], []) and not r.resumed and not r.told


def test_an_hour_after_the_resume_a_new_unexplained_pause_is_resumed_again(marks):
    r = Run()
    goals = {"aaaa1111-x": {"pause_sweep": {"resumed": [NOW - 3 * 3600]}}}
    assert [d[3] for d in r.go([row("aaaa1111-x", silent_min=20)], goals)[0]] == ["resume"]


def test_a_refused_resume_is_not_recorded_and_the_next_pass_asks_again(marks):
    r = Run(refuse="no place: kontrl is full")
    done, skipped = r.go([row("aaaa1111-x")])
    assert [s[3:] for s in skipped] == [("resume", "no place: kontrl is full")] and not r.told and not marks


def test_an_unexplained_pause_older_than_a_day_is_ended_with_a_card_note_and_no_notice(marks):
    r = Run()
    done, _ = r.go([row("aaaa1111-x", silent_min=25 * 60)])
    assert [d[3] for d in done] == ["close"] and r.ended == ["aaaa1111-x"] and not r.resumed
    assert ("aaaa1111-x", "stale_sweep", "abandoned") in marks
    assert r.told == [], "an ended room is not announced: the panel log has a line, the daily summary a count"


def test_a_room_with_uncommitted_work_is_not_ended(marks):
    r = Run()
    done, skipped = r.go([row("aaaa1111-x", silent_min=25 * 60)], dirty=lambda row_: True)
    assert not done and [s[3:] for s in skipped] == [("close", "uncommitted work")] and not r.ended


def test_a_dry_run_lists_and_does_nothing(marks):
    r = Run()
    done, _ = r.go([row("aaaa1111-x"), row("bbbb2222-x", task="t2", silent_min=25 * 60)], apply=False)
    assert [d[3] for d in done] == ["resume", "close"] and not r.resumed and not r.ended and not r.told and not marks


def test_a_room_with_a_successor_is_left_to_the_stale_rules(marks):
    r = Run()
    older, newer = row("aaaa1111-x", created="2026-10-19T01:00:00Z"), row("bbbb2222-x", status="running", created="2026-10-19T02:00:00Z")
    assert r.go([older, newer]) == ([], []) and not r.resumed                                            # a newer attempt of the task
    first, second = row("rev11111-x", task="", review_of="par00000-x"), row("rev22222-x", task="", review_of="par00000-x", created="2026-10-19T03:00:00Z")
    parent = row("par00000-x", status="running", task="t9")
    done, _ = r.go([first, second, parent])
    assert [d[0] for d in done] == ["rev22222"]                                                          # only the newest reviewer, not the replaced one


def test_a_reviewer_whose_room_is_gone_or_handed_over_is_left_to_the_stale_rules(marks):
    r = Run()
    rev = row("rev11111-x", task="", review_of="par00000-x")
    assert r.go([rev]) == ([], [])                                                                       # its room is not on the canvas
    assert r.go([rev, row("par00000-x", status="finished", task="t9")], {"par00000-x": {"handed_over": "heir00000"}}) == ([], [])


def test_only_paused_rooms_are_touched(marks):
    r = Run()
    assert r.go([row("a1111111-x", status="running"), row("b2222222-x", status="error", task="t2"), row("c3333333-x", status="idle", task="t3")]) == ([], [])


def test_the_pass_ships_live_and_the_registry_row_turns_it_back_to_a_list():
    """rig-room-2026-10-26: live by default (the registry's `rooms.pause_sweep_live`), no rig.conf dry-run switch any more."""
    script = _read("devtools-stacks/host-scripts/room-superseded-close")
    assert '_settings.get("rooms.pause_sweep_live")' in script and "handle_unexplained(apply)" in script and "PAUSE_SWEEP_DRY_RUN" not in script


# ------------------------------------------------------------------------------------------------ the stale sweep's two new reviewer readings

def _stamp(h):
    import datetime
    return datetime.datetime.fromtimestamp(NOW - h * 3600, datetime.timezone.utc).isoformat()


def _canvas_room(cid, status="paused", idle_h=48, created_h=100, task="t1", **tags):
    return {"id": cid, "execution_status": status, "created_at": _stamp(created_h), "updated_at": _stamp(idle_h),
            "tags": dict({"project": "p"}, **dict(tags, **({"task": task} if task else {})))}


def _ruled(rooms, goals):
    return sorted((r["id"], rule, why) for r, rule, why in sup.stale_candidates(rooms, goals, NOW, 24.0, lambda r: "", {}, set()))


def test_the_reviewer_of_a_handed_over_room_is_ended():
    rooms = [_canvas_room("par00000", "finished", idle_h=1, created_h=200), _canvas_room("rev11111", task="", reviewof="par00000")]
    got = _ruled(rooms, {"par00000": {"handed_over": "heir"}})
    assert [(c, rule) for c, rule, _ in got] == [("rev11111", "reviewer")] and "handed over" in got[0][2]
    assert _ruled(rooms, {}) == []                                                                        # an ordinary finished room still has its reviewer


def test_a_reaped_reviewer_is_ended_once_a_newer_one_stands():
    rooms = [_canvas_room("par00000", "idle", idle_h=1, created_h=200), _canvas_room("rev11111", task="", reviewof="par00000", created_h=60),
             _canvas_room("rev22222", "running", idle_h=1, task="", reviewof="par00000", created_h=30)]
    got = _ruled(rooms, {})
    assert [(c, rule) for c, rule, _ in got] == [("rev11111", "reviewer")] and "rev22222" in got[0][2]
