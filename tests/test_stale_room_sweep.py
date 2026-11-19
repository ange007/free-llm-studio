"""rigcore.superseded.stale_candidates / run_stale: the sweep that ENDS rooms nobody comes back to - its task is done,
a newer attempt replaced it, or it is a reviewer of a room that is over - and, as firmly, the rooms it never touches.

2026-10-18: nine rooms sat paused for days on tasks long merged or superseded, and the panel counted them as work."""
import datetime
import json
import os

import rigcore.common.places as places
import rigcore.superseded as sup

NOW = 1_800_000_000.0
H = 24.0


def _stamp(hours_ago):
    return datetime.datetime.fromtimestamp(NOW - hours_ago * 3600, datetime.timezone.utc).isoformat()


def room(cid, status="paused", idle_h=48, created_h=100, task="t1", project="p", **tags):
    return {"id": cid, "execution_status": status, "created_at": _stamp(created_h), "updated_at": _stamp(idle_h),
            "tags": dict({"task": task, "project": project}, **tags) if task else dict({"project": project}, **tags)}


def cands(rooms, goals=None, done=lambda r: "", recommended=None, owner=(), hours=H):
    return sup.stale_candidates(rooms, goals or {}, NOW, hours, done, recommended or {}, set(owner))


def ruled(rooms, **kw):
    return sorted((r["id"], rule) for r, rule, _ in cands(rooms, **kw))


# ------------------------------------------------------------------------------------------------ (a) the task is done

def test_a_room_on_a_task_in_done_is_ended_in_every_idle_state():
    rooms = [room("pau11111", "paused"), room("err22222", "error"), room("idl33333", "idle"), room("fin44444", "finished")]
    assert ruled(rooms, done=lambda r: "in done/") == [(c, "task_done") for c in ("err22222", "fin44444", "idl33333", "pau11111")]


def test_a_paused_room_whose_record_says_merged_is_ended_but_a_finished_merged_card_is_not():
    rooms = [room("pau11111", "paused"), room("fin22222", "finished"), room("tag33333", "paused", merged="true")]
    goals = {"pau11111": {"merged": True}, "fin22222": {"merged": True}}
    assert ruled(rooms, goals=goals) == [("pau11111", "task_done"), ("tag33333", "task_done")]


def test_an_open_task_is_not_ended_by_silence_alone():
    assert cands([room("pau11111")]) == []


# ---------------------------------------------------------------------------------------------------- (b) superseded

def test_an_older_attempt_behind_a_newer_one_is_ended_unless_it_is_the_recommended_one():
    rooms = [room("old11111", "error", created_h=100), room("new22222", "error", idle_h=30, created_h=60)]
    assert ruled(rooms, recommended={"t1": "new22222-0000"}) == [("old11111", "superseded")]
    assert ruled(rooms, recommended={"t1": "old11111-0000"}) == []                    # the panel's pick of an open task stays


def test_the_panel_pick_decides_not_the_newest_room():
    rooms = [room("old11111", "error", created_h=100), room("new22222", "error", idle_h=30, created_h=60)]
    assert ruled(rooms, recommended={"t1": "old11111"}) == []
    assert [c for c, _ in ruled(rooms, recommended={"t1": "zzz99999"})] == ["old11111"]


def test_no_recommendation_means_no_newer_attempt_rule_and_a_record_mark_still_counts():
    rooms = [room("old11111", "error", created_h=100), room("new22222", "error", idle_h=30, created_h=60)]
    assert cands(rooms) == []
    assert ruled(rooms, goals={"old11111": {"superseded_by": "new22222"}}) == [("old11111", "superseded")]


def test_the_newest_attempt_and_another_task_are_left_alone():
    rooms = [room("old11111", "error", created_h=100), room("new22222", "error", created_h=60),
             room("oth33333", "paused", task="t2", created_h=100)]
    assert ruled(rooms, recommended={"t1": "new22222", "t2": "oth33333"}) == [("old11111", "superseded")]


# ----------------------------------------------------------------------------------------------------- (c) a reviewer

def test_a_reviewer_of_a_merged_gone_superseded_or_finished_task_room_is_ended():
    rooms = [room("mrg11111"), room("sup22222"), room("dne33333", task="t3"), room("ok444444", task="t4"),
             room("r1555555", task="", reviewof="mrg11111"), room("r2666666", task="", reviewof="sup22222"),
             room("r3777777", task="", reviewof="gone9999"), room("r4888888", task="", reviewof="dne33333"),
             room("r5999999", task="", reviewof="ok444444")]
    goals = {"mrg11111": {"merged": True}, "sup22222": {"superseded_by": "x1111111"},
             "r1555555": {"review_of": "mrg11111"}, "r2666666": {"review_of": "sup22222"},
             "r3777777": {"review_of": "gone9999"}, "r4888888": {"review_of": "dne33333"}, "r5999999": {"review_of": "ok444444"}}
    got = dict(ruled(rooms, goals=goals, done=lambda r: "in done/" if r["tags"]["task"] == "t3" else ""))
    assert [c for c in got if got[c] == "reviewer"] == ["r1555555", "r2666666", "r3777777", "r4888888"]
    assert "r5999999" not in got


def test_a_reviewer_of_a_live_room_stays():
    rooms = [room("par11111", "finished"), room("rev22222", "paused", task="", reviewof="par11111")]
    assert cands(rooms, goals={"rev22222": {"review_of": "par11111"}}) == []


# --------------------------------------------------------------------------------------------------------- never touch

def _ended_everything():
    return dict(done=lambda r: "in done/")


def test_a_room_a_person_stopped_by_hand_is_never_ended_but_a_rig_stop_is_not_a_hand_stop():
    rooms = [room(c) for c in ("pan11111", "tg222222", "btn33333", "bare4444", "cls55555", "abn66666", "gate7777")]
    why = {"pan11111": "panel stop", "tg222222": "telegram /stop", "btn33333": "telegram stop button", "bare4444": "stop",
           "cls55555": "", "abn66666": "abandoned c7292616", "gate7777": "failed closed: the tree is gone"}
    goals = {c: {"operator_stopped": {"at": 1.0, "why": w}} for c, w in why.items() if c != "cls55555"}
    goals["cls55555"] = {"operator_stopped": True}
    assert [c for c, _ in ruled(rooms, goals=goals, **_ended_everything())] == ["abn66666", "gate7777"]


def test_stopped_by_hand_reads_the_reason():
    assert not places.stopped_by_hand({}) and not places.stopped_by_hand({"operator_stopped": None})
    assert places.stopped_by_hand({"operator_stopped": {"why": "panel stop"}}) and places.stopped_by_hand({"operator_stopped": {"at": 1.0}})
    assert not places.stopped_by_hand({"operator_stopped": {"why": "abandoned ab12cd34"}})
    assert not places.stopped_by_hand({"operator_stopped": {"why": "failed closed: x"}})


def test_a_room_that_asks_for_the_owner_is_never_ended():
    rooms = [room("own11111"), room("pau22222")]
    assert ruled(rooms, owner={"own11111"}, **_ended_everything()) == [("pau22222", "task_done")]


def test_a_room_that_works_or_moved_within_the_setting_is_never_ended():
    rooms = [room("run11111", "running"), room("fre22222", idle_h=23), room("pau33333", idle_h=25), room("stk44444", "stuck")]
    assert [c for c, _ in ruled(rooms, **_ended_everything())] == ["pau33333"]
    assert [c for c, _ in ruled(rooms, hours=1, **_ended_everything())] == ["fre22222", "pau33333"]


def test_the_recommended_attempt_of_an_open_task_is_never_ended():
    rooms = [room("old11111", "error", created_h=100), room("new22222", "error", created_h=60)]
    assert "new22222" not in dict(ruled(rooms, recommended={"t1": "new22222"}))


# ------------------------------------------------------------------------------------------------------------ the run

def _run(monkeypatch, rooms, apply, dirty=lambda r: False):
    notes, gone = [], []
    monkeypatch.setattr(sup._records, "card_record_outcome", lambda cid, *a, **k: notes.append((cid, a)))
    ended, skipped = sup.run_stale(rooms, {}, NOW, H, lambda r: "in done/", {}, set(), dirty, gone.append, apply=apply)
    return ended, skipped, notes, gone


def test_apply_writes_one_note_per_room_then_abandons_it(monkeypatch):
    ended, skipped, notes, gone = _run(monkeypatch, [room("pau11111"), room("err22222", "error")], apply=True)
    assert sorted(gone) == ["err22222", "pau11111"] and sorted(c for c, _ in notes) == ["err22222", "pau11111"] and not skipped
    assert all(e[1:] == ("p", "t1", "task_done", "its task is already done (in done/)") for e in ended)
    assert all(a[1] == "abandoned" and "in done/" in a[2] for _, a in notes)


def test_a_dry_run_writes_nothing_and_a_dirty_tree_is_skipped(monkeypatch):
    dirty = lambda r: r["id"] == "dir22222"                                        # noqa: E731
    ended, skipped, notes, gone = _run(monkeypatch, [room("pau11111"), room("dir22222")], apply=False, dirty=dirty)
    assert [e[0] for e in ended] == ["pau11111"] and [s[0] for s in skipped] == ["dir22222"] and not notes and not gone
    ended, skipped, notes, gone = _run(monkeypatch, [room("pau11111"), room("dir22222")], apply=True, dirty=dirty)
    assert gone == ["pau11111"] and [s[0] for s in skipped] == ["dir22222"]


def test_every_rule_has_a_note_in_both_languages():
    root = os.path.join(os.path.dirname(sup.__file__), "i18n")
    for lang in ("en", "uk"):
        with open(os.path.join(root, lang + ".json"), encoding="utf-8") as fh:
            catalogue = json.load(fh)
        for rule in ("task_done", "superseded", "reviewer"):
            assert "{detail}" in catalogue["stale_sweep." + rule] and "{hours}" in catalogue["stale_sweep." + rule]


# ------------------------------------------------------------------------------------------------ (d) the rig ended it for good

def _ended(rung="split", told=True):
    return {"ceiling_cut": True, "ladder_state": {"rung": rung, "told": told}}


def test_a_room_the_rig_ended_for_good_is_swept_after_the_grace_though_its_task_is_open():
    """2026-11-19: 34 rooms the action budget or a repeat had cut (ladder split or park, told) sat paused for up to 8 days: their task was open and no
    newer attempt existed, so none of the three rules above named them, and `rig-stale-holds` reported each every hour."""
    rooms = [room("spl11111"), room("par22222"), room("one33333"), room("new44444", idle_h=3)]
    goals = {"spl11111": _ended("split"), "par22222": _ended("park"), "one33333": _ended("split", told=False), "new44444": _ended("split")}
    assert ruled(rooms, goals=goals) == [("par22222", "ended"), ("spl11111", "ended")], "an end not told yet still holds; a young one waits out the grace"


def test_an_ended_room_the_owner_is_to_answer_or_a_person_stopped_is_left_alone():
    rooms = [room("own11111"), room("hand2222")]
    goals = {"own11111": _ended("park"), "hand2222": dict(_ended("park"), operator_stopped=True)}
    assert ruled(rooms, goals=goals, owner=("own11111",)) == []
