"""A paused holder past the hold limit holds no place - one rule for the dispatcher, the state model and the card (2026-10-27).

docs/TASKS/done/rig-state-2026-10-27-a-stale-current-room-would-hold-its-place-forever.md. On CT 109 (rig-state build 21955) 15 open tasks were
held by their `current` attempt paused 30-100 h; the model gave every current attempt a project place while the dispatcher had let them go after
`places.HOLD_SILENT_MIN` (6 h), so step 8 (the dispatcher reading `holds_place`) would have shut those places for good. The rule now lives once in
`places.released` / `places.holds_place`: `roles.holds_a_place`, `dispatcher.rooms.room_still_holds` and the pages' room rows read it, and a
released holder's task reads `queued` / `released` (the next room continues its branch). Tier 1, no network."""
import os
import time

import conftest
import rigcore.common.places as places
import rigcore.panel.states as states
import rigcore.state.model as model
import rigcore.state.roles as roles
import state_world as w

T = "pie-js-background-removal-hook-s2-apply-image-processor-command"
KEY = "%s/%s" % (w.PROJECT, T)
CID = "e953d752-1c0b-458d-93d4-6eb777b82b92"
H = 3600


def _e953d752(silent_h, **goal):
    """Room e953d752 as CT 109 had it: a task attempt paused by the rig, the only room of its task, silent `silent_h` hours."""
    room = w.room(CID, T, status="paused", ago=silent_h * H, last_step=w.NOW - silent_h * H, queue="code",
                  branch="task/components-pie-js-pie-js-background-removal-ho-e953d752", origin="panel")
    return w.world([room], [T], goals={CID: w.goal(task=T, branch=room["branch"], **goal)})


# ------------------------------------------------------------------------------------------------ the rule


def test_a_silent_room_is_released_past_the_hold_and_holds_its_place_before():
    old, fresh = w.NOW - 39 * H, w.NOW - 1 * H
    assert places.released("paused", {}, old, w.NOW) is True
    assert places.holds_place("paused", {}, old, w.NOW) is False
    assert places.released("paused", {}, fresh, w.NOW) is False
    assert places.holds_place("paused", {}, fresh, w.NOW) is True
    assert places.holds_place("idle", {}, old, w.NOW) is False and places.holds_place("stuck", {}, fresh, w.NOW) is False      # stuck releases its place at once (owner, 2026-11-10)


def test_an_unknown_age_holds_a_working_room_holds_and_an_ended_one_never_does():
    assert places.holds_place("paused", {}, None, w.NOW) is True              # nobody can read its age: it holds
    for status in ("running", "starting", "waiting_for_confirmation"):
        assert places.holds_place(status, {}, w.NOW - 99 * H, w.NOW) is True
        assert places.released(status, {}, w.NOW - 99 * H, w.NOW) is False   # only a silent room is ever released
    for status in ("error", "finished", ""):
        assert places.holds_place(status, {}, w.NOW, w.NOW) is False


def test_the_rigs_own_ending_releases_at_once_and_a_step_in_flight_or_an_heirs_hour_count():
    ended = {"ceiling_cut": True, "ladder_state": {"rung": "split", "told": True}}
    assert places.released("paused", ended, w.NOW - 60, w.NOW) is True
    in_flight = {"rig_step": {"measure": {"at": w.NOW - 60, "until": w.NOW + 600}}}
    assert places.released("paused", in_flight, w.NOW - 39 * H, w.NOW) is False
    assert places.released("paused", {"inherit_of": "a483c5e0"}, w.NOW - 2 * H, w.NOW) is True


# ------------------------------------------------------------------------------------------------ the model


def test_e953d752_paused_39_hours_stays_the_holder_but_holds_no_place_and_the_card_says_the_next_room_continues():
    snap = model.build_state(_e953d752(39), {}, w.NOW)
    room, task = snap["rooms"][CID], snap["tasks"][KEY]
    assert room["role"] == "current" and task["holder"] == CID
    assert room["released"] is True and room["holds_place"] is False
    assert (task["state"], task["reason"]["code"], task["next_actor"]) == ("queued", "released", "rig")
    assert task["card"] is None                                               # nothing is asked of the owner


def test_the_same_room_paused_one_hour_holds_its_place_and_reads_paused():
    snap = model.build_state(_e953d752(1), {}, w.NOW)
    assert snap["rooms"][CID]["holds_place"] is True and snap["rooms"][CID]["released"] is False
    assert (snap["tasks"][KEY]["state"], snap["tasks"][KEY]["reason"]["code"]) == ("paused", "paused")


def test_a_released_holder_of_a_stopped_project_is_not_the_rigs_work():
    bundle = _e953d752(39)
    bundle["projects"][w.PROJECT]["stop"] = {"code": "project_paused", "who": "owner", "why": "kontrl is done by hand"}
    task = model.build_state(bundle, {}, w.NOW)["tasks"][KEY]
    assert (task["state"], task["reason"]["code"], task["next_actor"]) == ("paused", "project_paused", "nobody")


def test_roles_read_the_one_rule():
    rooms, holders, _ = roles.classify_rooms(_e953d752(39), {}, w.NOW)
    assert holders[KEY]["cid"] == CID and rooms[CID]["holds_place"] is False


# ------------------------------------------------------------------------------------------------ the pages and the dispatcher


def test_the_pages_card_reads_the_rows_released_flag():
    paused = {"status": "paused", "released": False}
    assert states.task_state({"id": T}, paused)["reason"]["code"] == "paused"
    answer = states.task_state({"id": T}, dict(paused, released=True))
    assert (answer["state"], answer["reason"]["code"]) == ("queued", "released")
    gave_up = states.task_state({"id": T}, dict(paused, released=True, stall_gave_up=True, stall_tries=2))
    assert answer["next_actor"] == "rig" and gave_up["reason"]["code"] == "stall_gave_up"     # the guard's own end still wins


def test_the_dispatcher_lets_the_same_room_go_by_the_same_rule(tmp_path):
    ad = conftest.load_autodispatch(tmp_path)
    old = {"cid": CID[:8], "room_id": CID, "status": "paused", "merged": False, "last_step": time.time() - 39 * H}
    assert ad.room_still_holds(old) is False
    assert ad.room_still_holds(dict(old, last_step=time.time() - 60)) is True
    assert ad.room_still_holds(dict(old, status="starting")) is True


def test_the_card_has_words_for_released_in_both_languages():
    with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "cards.js"), encoding="utf-8") as handle:
        text = handle.read()
    assert text.count("tr_released:") == 2
