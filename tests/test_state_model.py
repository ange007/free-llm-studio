"""The pure parts of the state model: a room's liveness and role, the holder rules, the close plan, the snapshot's bookkeeping, the invariants.
Tier 1, no network; worlds from `state_world`."""
import copy

import pytest

import conftest  # noqa: F401  - puts this checkout's rigcore on the path
import rigcore.state.closeplan as closeplan
import rigcore.state.invariants as invariants
import rigcore.state.model as model
import rigcore.state.roles as roles
import state_world as w

T = "proj-1-the-task"
KEY = "%s/%s" % (w.PROJECT, T)
LIMITS = {"quiet_min": 2, "stuck_min": 15, "lanes": {"slow": {"quiet_min": 5, "stuck_min": 120}}}


def rooms_of(bundle, prev=None):
    return roles.classify_rooms(bundle, prev or {}, w.NOW)


# ------------------------------------------------------------------------------------------------------ one `live`


@pytest.mark.parametrize("status,silent_min,live", [
    ("running", 600, "working"), ("starting", 0, "working"), ("waiting_for_confirmation", 600, "waiting"), ("idle", 3, "quiet"), ("paused", 14, "quiet"),
    ("idle", 15, "stuck"), ("paused", 600, "stuck"), ("stuck", 1, "stopped"), ("error", 1, "stopped"), ("finished", 1, "ended"), ("deleted", 1, "ended"),
    ("", 1, "unknown"), ("something-new", 1, "unknown")])
def test_one_silence_rule_reads_a_status_into_one_liveness(status, silent_min, live):
    assert roles.live_of({"status": status, "queue": "code"}, silent_min, LIMITS, True) == live


def test_a_lane_has_its_own_stuck_limit_and_a_stale_canvas_list_makes_every_room_unknown():
    assert roles.live_of({"status": "idle", "queue": "slow"}, 100, LIMITS, True) == "quiet"
    assert roles.live_of({"status": "idle", "queue": "slow"}, 120, LIMITS, True) == "stuck"
    assert roles.live_of({"status": "running", "queue": "code"}, 1, LIMITS, False) == "unknown"
    bundle = w.world([w.room(w.uid(1), T, status="running", ago=10)], [T])
    bundle["inputs"]["canvas"]["at"] = w.NOW - 300
    assert rooms_of(bundle)[0][w.uid(1)]["live"] == "unknown"


def test_the_last_step_is_the_silence_not_the_canvas_stamp_the_rigs_tag_writes_bump():
    bundle = w.world([w.room(w.uid(1), T, status="paused", ago=10, last_step=w.NOW - 3600)], [T])
    assert rooms_of(bundle)[0][w.uid(1)]["live"] == "stuck"


# ----------------------------------------------------------------------------------------------------------- roles


def test_a_task_in_done_on_the_base_makes_every_attempt_done():
    bundle = w.world([w.room(w.uid(1), T, status="finished"), w.room(w.uid(2), T, status="paused", ago=60)], [], git=w.git_entry([], done=[T]))
    assert {r["role"] for r in rooms_of(bundle)[0].values()} == {"done"}


def orphan_world(**fields):
    return w.world([w.room(w.uid(1), "proj-9-gone", status="finished", **fields)], [])


def test_a_rig_room_whose_task_is_gone_is_an_orphan_only_after_three_builds_in_a_row():
    rooms, _holders, absent = rooms_of(orphan_world())
    assert absent == {"proj/proj-9-gone": 1} and rooms[w.uid(1)]["role"] == "superseded"
    rooms, _holders, absent = rooms_of(orphan_world(), {"absent": {"proj/proj-9-gone": 2}})
    assert absent == {"proj/proj-9-gone": 3} and rooms[w.uid(1)]["role"] == "orphan"
    rooms, _holders, absent = rooms_of(orphan_world(), {"absent": {"proj/proj-9-gone": 9}})
    assert rooms[w.uid(1)]["role"] == "orphan"


def test_an_input_error_a_checkout_off_its_base_or_a_room_not_started_by_the_rig_never_makes_an_orphan():
    seen = {"absent": {"proj/proj-9-gone": 5}}
    broken = orphan_world()
    broken["inputs"]["projects"]["ok"] = False
    assert rooms_of(broken, seen)[0][w.uid(1)]["role"] != "orphan"
    off = orphan_world()
    off["projects"]["proj"]["git"]["on_base"] = False
    assert rooms_of(off, seen)[0][w.uid(1)]["role"] != "orphan"
    assert rooms_of(orphan_world(origin="panel"), seen)[0][w.uid(1)]["role"] != "orphan"
    unreadable = orphan_world()
    unreadable["projects"]["proj"]["git"] = {"readable": False, "name": "", "why": "x"}
    assert rooms_of(unreadable, seen)[0][w.uid(1)]["role"] != "orphan" and rooms_of(unreadable, seen)[2] == {}


def helpers_world(subject_fields=None, goals=None):
    subject = w.room(w.uid(1), T, **dict({"status": "running", "ago": 10}, **(subject_fields or {})))
    return w.world([subject, w.helper(w.uid(2), w.uid(1)), w.helper(w.uid(3), w.uid(1), kind="resolver")], [T], goals)


def test_a_helper_of_the_holder_is_a_reviewer_or_a_resolver_and_holds_no_place():
    rooms, holders, _absent = rooms_of(helpers_world())
    assert holders[KEY]["cid"] == w.uid(1)
    assert (rooms[w.uid(2)]["role"], rooms[w.uid(3)]["role"]) == ("reviewer", "resolver")
    assert not rooms[w.uid(2)]["holds_place"] and not rooms[w.uid(3)]["holds_place"] and rooms[w.uid(1)]["holds_place"]


def test_a_helper_whose_subject_is_over_is_an_orphan_and_one_whose_subject_is_not_the_holder_is_superseded():
    rooms, _holders, _absent = rooms_of(helpers_world({"merged": True, "status": "finished"}))
    assert rooms[w.uid(2)]["role"] == "orphan"
    bundle = helpers_world()
    bundle["rooms"].append(w.room(w.uid(4), T, status="running", ago=5, created_ago=60))        # a newer attempt holds; the first is not the holder any more
    rooms, holders, _absent = rooms_of(bundle)
    assert holders[KEY]["cid"] == w.uid(4) and rooms[w.uid(2)]["role"] == "superseded"
    bundle["rooms"] = [r for r in bundle["rooms"] if r["cid"] != w.uid(1)]
    assert rooms_of(bundle)[0][w.uid(2)]["role"] == "orphan"                                      # its subject is gone from the canvas


# ----------------------------------------------------------------------------------------------------- the holder rules


def test_the_owners_decision_in_flight_outranks_a_working_room():
    bundle = w.world([w.room(w.uid(1), T, status="running", ago=5, created_ago=60), w.room(w.uid(2), T, status="finished", created_ago=9000)], [T],
                     decisions={w.uid(2): {"id": "d", "action": "merge", "age_s": 5, "slow": False}})
    assert rooms_of(bundle)[1][KEY] == {"cid": w.uid(2), "rule": "b", "outranked_newer": False}


def test_the_newest_live_room_holds_and_a_room_silent_past_the_limit_is_not_live():
    bundle = w.world([w.room(w.uid(1), T, status="running", ago=5, created_ago=9000), w.room(w.uid(2), T, status="idle", ago=3600, created_ago=100),
                      w.room(w.uid(3), T, status="running", ago=5, created_ago=500)], [T])
    assert rooms_of(bundle)[1][KEY]["cid"] == w.uid(3)                    # the idle one is newer but stuck: it speaks for nothing
    bundle["rooms"][1].update(ago=0, updated=w.iso(60))
    assert rooms_of(bundle)[1][KEY]["cid"] == w.uid(2)                    # quiet for a minute: still live, and the newest


def test_the_recommended_attempt_is_green_before_red_and_a_dead_room_is_out_first():
    pick = lambda *rows: roles.recommend([dict(w.room(w.uid(n), T, **r), test_green=g, ahead=0) for n, (r, g) in enumerate(rows, 1)])["cid"]
    assert pick(({"ago": 100}, False), ({"ago": 900}, True)) == w.uid(2)
    assert pick(({"status": "error", "ago": 10}, None), ({"ago": 9000}, None)) == w.uid(2)
    assert pick(({"ago": 9000, "reviewed": True}, None), ({"ago": 10}, None)) == w.uid(1)


def test_an_approved_head_only_under_an_attempt_tag_makes_an_attempt_ineligible():
    green = w.room(w.uid(1), T, status="finished", merge_ok=True, reviewed=True)
    goals = {w.uid(1): w.goal(task=T, review_ok_head="dead" * 10, review_verdict="ok")}
    git = w.git_entry([T], attempts={"attempt/old": "dead" * 10})
    assert rooms_of(w.world([green], [T], goals, git=git))[1] == {}
    git["refs"]["heads"]["task/x"] = "dead" * 10
    assert rooms_of(w.world([green], [T], goals, git=git))[1][KEY]["cid"] == w.uid(1)


def test_an_attempt_the_rig_moved_on_from_is_not_recommended():
    moved = w.room(w.uid(1), T, status="finished")
    goals = {w.uid(1): w.goal(task=T, operator_stopped={"at": 1, "why": "abandoned 12345678"})}
    assert rooms_of(w.world([moved], [T], goals))[1] == {}


# -------------------------------------------------------------------------------------------------------- close plans


def plan_of(role, **fields):
    room = {"cid": w.uid(1), "role": role, "kind": "attempt", "origin": "rig", "created": w.NOW - 9 * 3600, "updated": w.iso(7 * 3600), "last_step": None, "status": "finished",
            "live": "ended", "holds_place": False, "card": None}
    room.update(fields)
    return closeplan.close_plan(room, {}, {"now": w.NOW, "grace_h": 6, "holder": {"cid": w.uid(2), "created": w.NOW - 2 * 3600}, "holder_since": w.NOW - 3600, "stop": None, "heirs": []})


def test_a_done_room_is_due_after_an_hour_and_a_superseded_or_orphan_one_after_the_grace():
    assert plan_of("done")["due_at"] == w.NOW - 6 * 3600 - 0 and closeplan.due_now(plan_of("done"), w.NOW)
    assert plan_of("superseded")["due_at"] == w.NOW - 3600 and closeplan.due_now(plan_of("superseded"), w.NOW)
    assert plan_of("orphan", updated=w.iso(3600))["due_at"] == w.NOW + 5 * 3600 and not closeplan.due_now(plan_of("orphan", updated=w.iso(3600)), w.NOW)
    assert plan_of("current") is None and plan_of("reviewer") is None and plan_of("superseded", kind="service") is None


def test_a_newer_attempt_and_the_owners_own_room_are_kept_never_due():
    newer = plan_of("superseded", created=w.NOW - 600, origin="rig", live="quiet", status="idle")
    assert (newer["rule"], newer["kept"], newer["due_at"]) == ("kept", "newer_attempt", None)
    assert plan_of("superseded", origin="owner")["kept"] == "owner_room"
    assert plan_of("superseded", created=w.NOW - 600, live="stuck", status="idle")["kept"] == ""             # a dead newer one is not kept


def test_a_close_is_blocked_by_a_place_a_stopped_project_a_card_a_person_and_a_step_in_flight():
    assert plan_of("superseded", holds_place=True)["blocked"] == ["holds_place"]
    assert plan_of("superseded", card={"open": True, "touched_at": w.NOW})["blocked"] == ["open_card"]
    assert plan_of("superseded", card={"open": True, "touched_at": w.NOW - 7200})["blocked"] == []           # a card from before the holder changed does not block
    assert plan_of("done", card={"open": True, "touched_at": w.NOW - 7200}, cid=w.uid(2))["blocked"] == ["open_card"]   # the holder's own card does


# ------------------------------------------------------------------------------------------------------ the snapshot


def test_the_snapshot_says_since_when_and_what_changed_between_two_builds():
    bundle = w.world([w.room(w.uid(1), T, status="running", ago=5, created_ago=600)], [T])
    first = model.build_state(bundle)
    assert first["changes"] == [] and first["tasks"][KEY]["since"] == w.NOW
    later = copy.deepcopy(bundle)
    later["at"] = w.NOW + 20
    same = model.build_state(later, first)
    assert same["tasks"][KEY]["since"] == w.NOW and same["changes"] == []
    later["rooms"][0].update(status="finished", merge_ok=True, reviewed=True, review_verdict="ok")
    later["goals"][w.uid(1)] = w.goal(task=T, review_verdict="ok", merge_ok=True, review_ok=True)
    moved = model.build_state(later, same)
    assert moved["tasks"][KEY]["since"] == w.NOW + 20 and moved["tasks"][KEY]["holder_since"] == w.NOW
    assert moved["changes"] == [{"key": KEY, "from": "working/room/00000001", "to": "mergeable/merge_ok/00000001", "at": w.NOW + 20}]


def test_the_counts_and_the_cards_are_the_inboxs_own_over_the_one_set_of_tasks():
    rooms = [w.room(w.uid(1), "t-ask", status="running", ago=5, created_ago=60), w.room(w.uid(2), "t-run", status="running", ago=5, created_ago=60)]
    ask = {"cid": w.uid(1), "question": "which one?", "options": ["a", "b"], "multi": False, "default": "", "wait_minutes": 0, "asked_at": 0, "chosen": []}
    bundle = w.world(rooms, ["t-ask", "t-run", "t-q"], asks={w.uid(1): ask})
    snapshot = model.build_state(bundle)
    assert snapshot["counts"] == {"count": 1, "gaveup": 0, "open": {"needs": 1, "working": 1, "queued": 1}}
    card = snapshot["tasks"]["proj/t-ask"]["card"]
    assert (card["kind"], card["group"], card["room"]) == ("ask", "ask", w.uid(1)) and [a["key"] for a in card["actions"]] == ["text"]
    assert snapshot["tasks"]["proj/t-q"]["card"] is None and snapshot["tasks"]["proj/t-q"]["next_actor"] == "rig"


def test_a_question_asked_by_a_room_that_is_not_a_holder_is_never_a_card():
    old, new = w.uid(1), w.uid(2)
    ask = {"cid": old, "question": "which one?", "options": ["a"], "multi": False, "default": "", "wait_minutes": 0, "asked_at": 0, "chosen": []}
    bundle = w.world([w.room(old, T, status="paused", ago=100, created_ago=9000), w.room(new, T, status="running", ago=5, created_ago=60)], [T], asks={old: ask})
    snapshot = model.build_state(bundle)
    assert snapshot["counts"]["count"] == 0 and [i["kind"] for i in snapshot["info"]] == ["ask_off_holder"]


def test_a_stage_is_listed_under_its_umbrella_and_a_stopped_project_is_not_the_rigs():
    umbrella = w.task_row("proj-2-big", blocked_on="split into proj-2-big-s1-a, proj-2-big-s2-b")
    bundle = w.world([], [umbrella, "proj-2-big-s1-a", "proj-2-big-s2-b"])
    bundle["projects"]["proj"]["stop"] = {"code": "project_paused", "who": "owner", "why": ""}
    snapshot = model.build_state(bundle)
    assert snapshot["tasks"]["proj/proj-2-big"]["stages"] == ["proj-2-big-s1-a", "proj-2-big-s2-b"]
    assert snapshot["tasks"]["proj/proj-2-big-s1-a"]["parent"] == "proj-2-big"
    assert {t["stop"] for t in snapshot["tasks"].values()} == {"project_paused"} and snapshot["counts"]["open"] == {"waiting": 1, "paused": 2}


def test_the_dispatchers_verdict_and_the_merge_time_are_on_the_task():
    bundle = w.world([], [T], dispatch={"at": w.NOW, "verdicts": {KEY: ["held", "blocked"]}, "ledger": [], "eligible": []})
    assert model.build_state(bundle)["tasks"][KEY]["dispatch"] == {"verdict": "held", "category": "held", "code": "blocked"}
    bundle["dispatch"]["verdicts"] = {KEY: ["eligible", ""]}
    assert model.build_state(bundle)["tasks"][KEY]["dispatch"]["verdict"] == "eligible"


# ------------------------------------------------------------------------------------------------------- invariants


def snap_of(bundle):
    return model.build_state(bundle)


def codes(bundle, snapshot=None):
    snapshot = snapshot or snap_of(bundle)
    return sorted((f["code"], f["key"]) for f in invariants.check_state(snapshot, bundle))


def test_a_clean_world_has_no_findings():
    assert codes(w.world([w.room(w.uid(1), T, status="running", ago=5, created_ago=60)], [T])) == []


def test_two_current_rooms_and_one_room_the_holder_of_two_tasks_are_found():
    bundle = w.world([w.room(w.uid(1), T, status="running", ago=5, created_ago=60), w.room(w.uid(2), T, status="paused", ago=5, created_ago=90)], [T])
    snapshot = snap_of(bundle)
    snapshot["rooms"][w.uid(2)]["role"] = "current"
    assert ("holder_unique", KEY) in codes(bundle, snapshot)
    snapshot = snap_of(w.world([w.room(w.uid(1), T, status="running", ago=5)], [T, "proj-2-other"]))
    snapshot["tasks"]["proj/proj-2-other"]["holder"] = w.uid(1)
    assert ("holder_unique", w.uid(1)) in [(f["code"], f["key"]) for f in invariants.check_state(snapshot, w.world([], []))]


def test_a_card_on_a_room_that_is_not_the_holder_is_found():
    bundle = w.world([w.room(w.uid(1), T, status="running", ago=5, created_ago=60), w.room(w.uid(2), T, status="finished", created_ago=9000)], [T],
                     cards={w.uid(2): {"kind": "merge", "at": w.NOW - 30, "touched_at": w.NOW - 30}})
    snapshot = snap_of(bundle)
    snapshot["tasks"][KEY]["holder_since"] = w.NOW - 3600                              # the holder changed an hour ago; the card was touched after
    assert codes(bundle, snapshot) == [("card_off_holder", w.uid(2))]
    bundle["cards"][w.uid(2)]["touched_at"] = w.NOW - 3 * 86400                        # before the holder changed: the old holder's card, resolved when it does
    assert codes(bundle, snap_of(bundle)) == []


def test_a_running_room_silent_past_its_limit_is_found():
    assert codes(w.world([w.room(w.uid(1), T, status="running", ago=30 * 60)], [T])) == [("working_silent", w.uid(1))]


def test_an_umbrella_with_no_stage_and_a_stage_with_no_umbrella_are_found():
    lonely = w.task_row("proj-2-big", blocked_on="split into proj-2-big-s1-a")
    assert codes(w.world([], [lonely])) == [("stage_orphan", "proj/proj-2-big")]
    bundle = w.world([], [w.task_row("proj-3-x-s1-a", parent_task="proj-3-x")])
    assert codes(bundle) == [("stage_orphan", "proj/proj-3-x-s1-a")]
    bundle["projects"]["proj"]["git"]["done"] = ["proj-3-x"]
    assert codes(bundle) == []


def test_the_totals_that_disagree_are_found():
    bundle = w.world([w.room(w.uid(1), T, status="running", ago=5)], [T])
    snapshot = snap_of(bundle)
    snapshot["counts"]["open"] = {"working": 2}
    assert codes(bundle, snapshot) == [("counts", "totals")]


def test_an_automerge_with_neither_a_time_nor_a_reason_is_found():
    bundle = outranked(regate=True)
    bundle["projects"]["proj"]["automerge"] = True
    snapshot = snap_of(bundle)
    assert snapshot["tasks"][KEY]["next_actor"] == "owner"                              # re-gated: never the rig's, whatever the project's setting
    snapshot["tasks"][KEY].update(state="mergeable", next_actor="rig", automerge_at=None, blocked_why="")
    assert ("automerge_untimed", KEY) in codes(bundle, snapshot)
    snapshot["tasks"][KEY]["automerge_at"] = w.NOW + 60
    assert ("automerge_untimed", KEY) not in codes(bundle, snapshot)


def outranked(regate=False):
    green, red = w.uid(1), w.uid(2)
    rooms = [w.room(green, T, status="finished", ago=2 * 86400, created_ago=3 * 86400, merge_ok=True, reviewed=True, review_verdict="ok"),
             w.room(red, T, status="finished", ago=3600, created_ago=7200, review_verdict="changes")]
    goals = {green: w.goal(task=T, review_verdict="ok", review_ok=True, merge_ok=True, test_green=True), red: w.goal(task=T, review_verdict="changes", test_green=False)}
    return w.world(rooms, [T], goals, regate={green: {"base": w.SHA, "green": True}} if regate else {})


def test_an_input_that_failed_or_is_older_than_five_minutes_is_found():
    bundle = w.world([], [T])
    bundle["inputs"]["cards"].update(ok=False, error="OSError: gone", at=w.NOW - 10)
    bundle["inputs"]["asks"]["at"] = w.NOW - 400
    assert codes(bundle) == [("input_stale", "asks"), ("input_stale", "cards")]


def test_the_hourly_cross_check_reads_the_raw_world_against_the_snapshot():
    bundle = outranked(regate=True)
    snapshot = snap_of(bundle)
    raw = {"now": w.NOW, "ahead": {w.uid(1): 0}, "park_kind": {KEY: "attempts"}, "verdicts": {}, "paths": {}}
    assert sorted(f["code"] for f in invariants.cross_check(snapshot, raw)) == ["card_no_work", "park_split"]
    queued = snap_of(w.world([], [T], project="proj"))
    found = invariants.cross_check(queued, {"now": w.NOW, "paths": {KEY: False}})
    assert [f["code"] for f in found] == ["rig_no_path"]
    queued["tasks"][KEY].update(stop="own_repo", next_actor="nobody", state="paused")
    assert [f["code"] for f in invariants.cross_check(queued, {"now": w.NOW, "verdicts": {KEY: ["eligible", ""]}})] == ["stopped_dispatched"]


def test_a_finding_must_stand_two_builds_before_it_counts():
    first = invariants.track_violations([{"code": "x", "key": "k", "detail": ""}], [], 7)
    assert first[0]["first_build"] == 7 and first[0]["builds"] == 1 and invariants.standing(first) == []
    second = invariants.track_violations([{"code": "x", "key": "k", "detail": ""}, {"code": "y", "key": "k", "detail": ""}], first, 8)
    assert [(v["code"], v["first_build"], v["builds"]) for v in second] == [("x", 7, 2), ("y", 8, 1)]
    assert [v["code"] for v in invariants.standing(second)] == ["x"] and invariants.track_violations([], second, 9) == []
