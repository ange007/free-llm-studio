"""The state model's corpus (design 2026-10-22 D): a world goes in, the model builds the snapshot, `invariants.check_state` is compared with what the world
is expected to violate, and the answers the case is about are pinned. Tier 1, no network.

Synthetic worlds (below) are written in code, one per case the design names: the fa6666f4 case, a task re-opened after its merge, a stale brief that blocks an
older green attempt, a shared-branch handover, the owner's second room, and an older green attempt outranking a newer red one. A live capture
(`tests/fixtures/state/*.json` with its `.expect.json` beside it) is replayed the same way: a bundle in, the findings and a few facts out."""
import json
import os

import pytest

import conftest  # noqa: F401  - puts this checkout's rigcore on the path
import rigcore.state.invariants as invariants
import rigcore.state.model as model
import state_world as w

T = "proj-1-the-task"
KEY = "%s/%s" % (w.PROJECT, T)
DAY = 86400
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "state")


def build(bundle, prev=None):
    snapshot = model.build_state(bundle, prev)
    return snapshot, sorted((f["code"], f["key"]) for f in invariants.check_state(snapshot, bundle))


def role_of(snapshot):
    return {cid: room["role"] for cid, room in snapshot["rooms"].items()}


# ---------------------------------------------------------------------------------------------------------- fa6666f4


def fa6666f4_world():
    """An empty branch idle for 47 h that a later attempt took over, and that attempt carries the task's merge-refused card."""
    quiet, heir = w.uid(2), w.uid(3)
    rooms = [w.room(quiet, T, status="idle", ago=47 * 3600, created_ago=50 * 3600, branch="task/x-fa"),
             w.room(heir, T, status="finished", ago=3600, created_ago=5 * 3600, branch="task/x-7d", reviewed=True, review_verdict="ok")]
    goals = {heir: w.goal(task=T, branch="task/x-7d", review_verdict="ok", review_ok=True, review_ok_head="h1", merge_ok=False, test_green=True,
                          merge_why="a refusal nobody has a pattern for", created=w.iso(5 * 3600)),
             quiet: w.goal(task=T, branch="task/x-fa", created=w.iso(50 * 3600))}
    return w.world(rooms, [T], goals)


def test_the_room_that_idles_does_not_speak_for_the_task_that_moved_on():
    bundle = fa6666f4_world()
    snapshot, found = build(bundle)
    task = snapshot["tasks"][KEY]
    assert found == []
    assert task["holder"] == w.uid(3) and task["holder_rule"] == "d"
    assert (task["state"], task["next_actor"], task["reason"]["code"]) == ("needs", "owner", "merge_refused")
    assert task["card"]["room"] == w.uid(3) and task["card"]["kind"] == "merge" and task["card"]["id"] == "merge:%s@00000003" % KEY
    assert role_of(snapshot) == {w.uid(2): "superseded", w.uid(3): "current"}
    assert snapshot["rooms"][w.uid(2)]["live"] == "stuck" and snapshot["rooms"][w.uid(2)]["holds_place"] is False
    plan = snapshot["rooms"][w.uid(2)]["close"]
    assert plan["rule"] == "superseded" and plan["blocked"] == [] and plan["due_at"] < w.NOW and snapshot["counts"]["count"] == 1
    assert [f["code"] for f in invariants.cross_check(snapshot, {"now": w.NOW})] == ["leftover"]       # 41 h past its time: the hourly check names it


# ------------------------------------------------------------------------------------------------------- a re-opened task


def reopen_world(reopened_ago, with_new_room=True):
    old, new = w.uid(1), w.uid(2)
    rooms = [w.room(old, T, status="finished", ago=10 * DAY, created_ago=11 * DAY, merged=True, branch="task/x-old")]
    if with_new_room:
        rooms.append(w.room(new, T, status="running", ago=60, created_ago=3600, branch="task/x-new"))
    goals = {old: w.goal(task=T, merged=True, merged_at=w.NOW - 10 * DAY), new: w.goal(task=T, created=w.iso(3600))}
    return w.world(rooms, [T], goals, git=w.git_entry([T], reopened={T: w.NOW - reopened_ago}))


def test_a_merge_older_than_the_reopening_is_history_and_the_new_room_holds():
    snapshot, found = build(reopen_world(5 * DAY))
    task = snapshot["tasks"][KEY]
    assert found == [] and task["holder"] == w.uid(2) and (task["state"], task["reason"]["code"]) == ("working", "room")
    assert role_of(snapshot) == {w.uid(1): "superseded", w.uid(2): "current"}


def test_a_merge_newer_than_the_reopening_reads_merged_until_the_file_leaves_the_open_folder():
    bundle = reopen_world(20 * DAY, with_new_room=False)
    snapshot, found = build(bundle)
    task = snapshot["tasks"][KEY]
    assert found == [] and task["holder"] == w.uid(1) and task["holder_rule"] == "a" and task["state"] == "merged"
    assert snapshot["rooms"][w.uid(1)]["role"] == "done" and snapshot["counts"]["open"] == {"merged": 1}
    assert sorted(f["code"] for f in invariants.cross_check(snapshot, {"now": w.NOW})) == ["leftover", "merged_open"]     # merged ten days ago, the file still open, the room long past its close


# ------------------------------------------------------------------------------------------------------ a stale brief


def test_a_green_attempt_made_before_the_owner_edited_the_brief_does_not_hold():
    green = w.uid(1)
    rooms = [w.room(green, T, status="finished", ago=3 * DAY, created_ago=4 * DAY, merge_ok=True, reviewed=True, review_verdict="ok", branch="task/x-g")]
    goals = {green: w.goal(task=T, branch="task/x-g", review_verdict="ok", review_ok=True, merge_ok=True, test_green=True, created=w.iso(4 * DAY))}
    snapshot, found = build(w.world(rooms, [T], goals, edits={KEY: w.NOW - DAY}))
    task = snapshot["tasks"][KEY]
    assert found == [] and task["holder"] == "" and (task["state"], task["next_actor"], task["reason"]["code"]) == ("queued", "rig", "queued")
    assert role_of(snapshot) == {green: "superseded"} and task["card"] is None


# ------------------------------------------------------------------------------------------ a handover on a shared branch


def test_a_handover_shares_the_branch_and_the_heir_holds_the_place():
    first, heir = w.uid(1), w.uid(2)
    rooms = [w.room(first, T, status="paused", ago=300, created_ago=7200, branch="task/x-s"),
             w.room(heir, T, status="running", ago=20, created_ago=300, branch="task/x-s", inherit_of=first)]
    goals = {first: w.goal(task=T, branch="task/x-s", handed_over=heir[:8]), heir: w.goal(task=T, branch="task/x-s", inherit_of=first)}
    snapshot, found = build(w.world(rooms, [T], goals))
    assert found == [] and snapshot["tasks"][KEY]["holder"] == heir
    assert role_of(snapshot) == {first: "superseded", heir: "current"}
    assert snapshot["rooms"][first]["branch_shared_with"] == [heir] and snapshot["rooms"][heir]["branch_shared_with"] == [first]
    assert (snapshot["rooms"][first]["holds_place"], snapshot["rooms"][heir]["holds_place"]) == (False, True)
    plan = snapshot["rooms"][first]["close"]
    assert plan["rule"] == "superseded" and plan["due_at"] > w.NOW                                      # not due, and the heir does not block a handed-over room


# ----------------------------------------------------------------------------------------------- the owner's second room


def owner_world(second_origin):
    first, second = w.uid(1), w.uid(2)
    rooms = [w.room(first, T, status="running", ago=30, created_ago=2 * 3600, branch="task/x-1"),
             w.room(second, T, status="running", ago=10, created_ago=600, branch="task/x-2", origin=second_origin)]
    return w.world(rooms, [T], {first: w.goal(task=T), second: w.goal(task=T, owner_started=second_origin == "owner")})


def test_the_owners_second_room_is_a_place_and_no_violation():
    snapshot, found = build(owner_world("owner"))
    assert found == [] and snapshot["tasks"][KEY]["holder"] == w.uid(2)
    assert (snapshot["rooms"][w.uid(1)]["holds_place"], snapshot["rooms"][w.uid(2)]["holds_place"]) == (True, True)


def test_two_working_rooms_the_owner_did_not_ask_for_are_a_violation():
    snapshot, found = build(owner_world("rig"))
    assert found == [("two_working", w.uid(1))]


# --------------------------------------------------------------------------- an older green attempt outranks a newer red one


def outranked_world(**extra):
    green, red = w.uid(1), w.uid(2)
    rooms = [w.room(green, T, status="finished", ago=2 * DAY, created_ago=3 * DAY, merge_ok=True, reviewed=True, review_verdict="ok", branch="task/x-g"),
             w.room(red, T, status="finished", ago=3600, created_ago=7200, review_verdict="changes", branch="task/x-r")]
    goals = {green: w.goal(task=T, branch="task/x-g", review_verdict="ok", review_ok=True, review_ok_head="h1", merge_ok=True, test_green=True, created=w.iso(3 * DAY)),
             red: w.goal(task=T, branch="task/x-r", review_verdict="changes", test_green=False, created=w.iso(7200))}
    return w.world(rooms, [T], goals, **extra)


def test_an_older_green_attempt_is_not_mergeable_until_it_is_re_gated_on_the_base():
    snapshot, found = build(outranked_world())
    task = snapshot["tasks"][KEY]
    assert found == [] and task["holder"] == w.uid(1) and task["outranked_newer"] is True
    assert (task["state"], task["next_actor"], task["reason"]["code"], task["card"]) == ("waiting", "rig", "regate_on_base", None)


def test_once_re_gated_on_the_current_base_it_is_the_owners_to_merge_never_the_rigs():
    snapshot, found = build(outranked_world(regate={w.uid(1): {"base": w.SHA, "green": True}}))
    task = snapshot["tasks"][KEY]
    assert found == [] and (task["state"], task["next_actor"], task["reason"]["code"]) == ("mergeable", "owner", "merge_ok")
    assert task["card"]["kind"] == "merge" and task["card"]["room"] == w.uid(1)


# ------------------------------------------------------------------------------------------------------------- live fixtures


def _live_fixtures():
    return sorted(n for n in os.listdir(FIXTURES) if n.endswith(".json") and not n.endswith(".expect.json") and os.path.exists(os.path.join(FIXTURES, n[:-5] + ".expect.json")))


@pytest.mark.parametrize("name", _live_fixtures())
def test_a_live_capture_builds_to_what_was_recorded(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
        bundle = json.load(handle)
    with open(os.path.join(FIXTURES, name[:-5] + ".expect.json"), encoding="utf-8") as handle:
        expect = json.load(handle)
    snapshot, found = build(bundle)
    assert [list(f) for f in found] == expect["violations"], expect["note"]
    assert {k: [t["state"], t["next_actor"], t["holder"][:8]] for k, t in snapshot["tasks"].items()} == expect["tasks"]
    assert snapshot["counts"] == expect["counts"]
