"""The panel's one state vocabulary (design.md 1.2): `rigcore.panel.states` maps a rig record to one of nine states.

Each rule of the mapping table has a case, and so does each precedence the design argues for: needs-me before
given-up, and paused before working. A page never recomputes a state, so this is the only place it is tested.
"""
import calendar
import time

import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
from rigcore.panel import states as st

NOW = calendar.timegm(time.strptime("2026-10-04 12:00:00", "%Y-%m-%d %H:%M:%S"))


def iso(minutes_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - minutes_ago * 60))


def task(room=None, **fields):
    return dict({"id": "t-1", "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None},
                room=room or {}, **fields)


def state_of(row, open_ids=(), automerge=False):
    return st.task_state(row, None, open_ids, automerge)


# ------------------------------------------------------------------ the nine states of a task

def test_the_vocabulary_is_nine_states_and_one_transient_and_each_has_a_next_actor():
    assert len(st.STATES) == 10 and set(st.NEXT_ACTOR) == set(st.STATES)
    assert st.STATES[-1] == "deciding", "the transient one: the owner's decision being carried out, not a stage of the work"


def test_merged_room_is_merged_and_nobody_acts():
    got = state_of(task({"merged": True, "status": "finished"}))
    assert (got["state"], got["next_actor"]) == ("merged", "nobody")


def test_a_room_waiting_for_confirmation_needs_the_owner():
    got = state_of(task({"status": "waiting_for_confirmation", "pending_action": "composer require x"}))
    assert got["state"] == "needs" and got["next_actor"] == "owner"
    assert got["reason"] == {"code": "confirm", "vars": {"what": "composer require x"}}


def test_a_task_that_wants_a_split_by_a_person_needs_the_owner():
    assert state_of(task(blocked_on="wants a split by a person: too big"))["reason"]["code"] == "split"


def test_every_box_ticked_asks_for_a_verdict():
    got = state_of(task(todo=0))
    assert got["state"] == "needs" and got["reason"]["code"] == "verdict"


def test_a_file_that_never_had_a_checklist_is_not_a_verdict_task():
    assert state_of(task(boxes=0, todo=0))["state"] == "queued"


def test_any_park_means_the_rig_gave_up_and_it_is_the_owners_turn():
    for kind in ("empty", "check_unmeasurable", "unread", "attempts", "attempts_day", "same_red", "split_person", "ladder", "rejected"):
        got = state_of(task(owner_hold={"kind": kind, "reason": "why it stopped"}))
        assert got["state"] == "gaveup" and got["next_actor"] == "owner", kind
        assert got["reason"] == {"code": "owner_park", "vars": {"kind": kind, "reason": "why it stopped"}}


def test_a_carried_stage_or_an_unmerged_green_branch_is_not_a_park():
    for kind in ("carried", "ready_unmerged"):
        assert state_of(task(owner_hold={"kind": kind, "reason": "waits"}))["state"] != "gaveup", kind


def test_out_of_steps_is_given_up():
    assert state_of(task({"status": "error", "fail_code": "MaxIterationsReached"}))["reason"]["code"] == "out_of_steps"


def test_an_exhausted_review_loop_is_given_up():
    row = task({"status": "finished", "review_verdict": "changes", "auto_fix_rounds": 2})
    assert state_of(row)["reason"]["code"] == "review_exhausted"


def test_an_errored_room_nobody_retries_is_given_up_but_a_held_one_is_working():
    assert state_of(task({"status": "error"}))["state"] == "gaveup"
    assert state_of(task({"status": "error", "held": True}))["state"] == "working"


def test_a_paused_room_is_paused():
    assert state_of(task({"status": "paused"}))["state"] == "paused"


def test_a_running_room_is_working_and_a_fix_round_says_so():
    assert state_of(task({"status": "running"}))["reason"]["code"] == "room"
    assert state_of(task({"status": "running", "auto_fix_rounds": 1}))["reason"]["code"] == "fix_round"


def test_a_finished_room_with_a_review_running_is_reviewing():
    assert state_of(task({"status": "finished", "review_cid": "ab12"}))["state"] == "reviewing"


def test_a_green_gate_is_mergeable_and_auto_merge_decides_who_acts():
    room = {"status": "finished", "merge_ok": True}
    assert state_of(task(room))["next_actor"] == "owner"
    assert state_of(task(room), automerge=True)["next_actor"] == "rig"


def test_a_dependency_on_an_open_task_waits_and_one_on_a_merged_task_does_not():
    assert state_of(task(depends_on="t-0"), open_ids=["t-0"])["reason"]["vars"] == {"on": "t-0"}
    assert state_of(task(depends_on="t-0"), open_ids=[])["state"] == "queued"


def test_a_non_owner_block_waits_and_an_open_file_with_no_room_is_queued():
    assert state_of(task(blocked_on="needs the gateway to be back"))["state"] == "waiting"
    assert state_of(task())["state"] == "queued"


# ------------------------------------------------------------------ precedence

def test_needs_me_comes_before_given_up():
    # a failing room that asks a question is unblocked by the answer
    row = task({"status": "waiting_for_confirmation"}, owner_hold={"kind": "empty", "reason": "mark"})
    assert state_of(row)["state"] == "needs"


def test_paused_comes_before_working_and_merged_before_everything():
    assert state_of(task({"status": "paused", "held": True}))["state"] == "paused"
    assert state_of(task({"merged": True, "status": "waiting_for_confirmation"}))["state"] == "merged"


# ------------------------------------------------------------------ a live room, and how long it has been quiet

def room(status="running", silent=0.5, **fields):
    return dict({"status": status, "updated": iso(silent), "queue": "reasoning", "kind": "task"}, **fields)


def test_a_room_with_a_recent_event_is_alive():
    got = st.room_state(room(silent=0.5), NOW)
    assert (got["state"], got["reason"]["code"]) == ("working", "alive")


def test_two_minutes_of_silence_is_quiet_and_says_how_long_is_left():
    got = st.room_state(room(silent=11), NOW)
    assert (got["state"], got["reason"]["code"]) == ("waiting", "quiet")
    assert got["reason"]["vars"] == {"minutes": 11, "left": 4} and got["stuck_in_min"] == 4.0


def test_fifteen_minutes_of_silence_is_stuck():
    got = st.room_state(room(silent=16), NOW)
    assert (got["state"], got["reason"]["code"]) == ("gaveup", "stuck")


def test_a_lane_may_override_the_thresholds():
    limits = st.room_limits({"panel": {"room_lanes": {"lead": {"quiet_min": 5, "stuck_min": 40}}}})
    assert st.room_state(room(silent=30, queue="lead"), NOW, limits)["reason"]["code"] == "quiet"
    assert st.room_state(room(silent=30, queue="reasoning"), NOW, limits)["reason"]["code"] == "stuck"


def test_a_nonsense_threshold_is_ignored_rather_than_hiding_a_stuck_room():
    limits = st.room_limits({"panel": {"room_quiet_min": "soon", "room_stuck_min": -3}})
    assert (limits["quiet_min"], limits["stuck_min"]) == (st.QUIET_MIN, st.STUCK_MIN)


def test_the_canvas_saying_stuck_is_stuck_whatever_the_clock_says():
    assert st.room_state(room("stuck", silent=0.1), NOW)["reason"]["code"] == "stuck"


def test_a_room_waiting_for_confirmation_asks_and_a_paused_room_is_paused():
    assert st.room_state(room("waiting_for_confirmation"), NOW)["reason"]["code"] == "asks"
    assert st.room_state(room("paused"), NOW)["state"] == "paused"


def test_an_errored_room_is_retried_given_up_or_plainly_errored_and_old_errors_drop_off():
    assert st.room_state(room("error", held=True, held_attempts=2), NOW)["reason"]["vars"] == {"attempts": 2}
    assert st.room_state(room("error", held_gave_up=True), NOW)["reason"]["code"] == "gave_up"
    assert st.room_state(room("error", silent=30), NOW)["reason"]["code"] == "error"
    assert st.room_state(room("error", silent=60 * 7), NOW) is None


def test_a_finished_room_is_not_live():
    assert st.room_state(room("finished"), NOW) is None


def test_reviewers_are_rig_owned_and_task_rooms_are_not():
    assert st.is_rig_owned({"review_of": "abc"}) and st.is_rig_owned({"lane": "machinery"})
    assert not st.is_rig_owned({"kind": "task", "lane": "work"})


# ------------------------------------------------------------------ the owner's items the inbox adds (slice 2)

def test_a_room_with_an_open_question_needs_the_owner_even_while_it_is_failing():
    got = state_of(task({"status": "error", "ask_open": True, "fail_code": "x"}, owner_hold={"kind": "empty", "reason": "gave up"}))
    assert got["state"] == "needs" and got["reason"]["code"] == "ask", "the answer is what unblocks it"


def test_a_scouts_contradiction_needs_the_owner_and_carries_what_contradicts_what():
    got = state_of(task(blocked_on="needs a person: step 2 contradicts the acceptance"))
    assert got["state"] == "needs" and got["next_actor"] == "owner"
    assert got["reason"] == {"code": "contradiction", "vars": {"what": "step 2 contradicts the acceptance"}}


def test_a_decision_task_is_the_owners_by_its_kind_or_by_naming_the_owner_in_blocked_on():
    assert state_of(task(kind="decision"))["reason"]["code"] == "decision"
    assert state_of(task(blocked_on="owner: pick one of B and C"))["reason"]["code"] == "decision"
    assert state_of(task(blocked_on="needs a maintenance window that only the owner can schedule"))["state"] == "needs"
    assert state_of(task(blocked_on="waiting for the vendor"))["state"] == "waiting", "a stranger's block is not the owner's"


def test_a_verdict_comes_before_a_decision_and_a_decision_before_the_rigs_own_work():
    assert state_of(task(todo=0, kind="decision"))["reason"]["code"] == "verdict"
    got = state_of(task({"status": "running"}, kind="decision"))
    assert got["state"] == "needs", "a decision task is the owner's whatever a room is doing"


# ------------------------------------------------------------------ one answer per task, on every page (live review 1)

def test_a_room_running_now_beats_a_park_but_a_paused_one_does_not():
    hold = {"kind": "empty", "reason": "two rooms left nothing"}
    assert state_of(task({"status": "running"}, owner_hold=hold))["state"] == "working"
    got = state_of(task({"status": "paused"}, owner_hold=hold))
    assert got["state"] == "gaveup" and got["reason"] == {"code": "owner_park", "vars": {"kind": "empty", "reason": "two rooms left nothing"}}


def test_task_room_is_the_room_running_now_else_the_latest():
    live = st.speaking_rooms_by_task([{"cid": "new", "project": "p", "task": "t", "status": "running", "updated": "2026-10-04T10:00:00Z"},
                                      {"cid": "old", "project": "p", "task": "t", "status": "running", "updated": "2026-10-04T09:00:00Z"},
                                      {"cid": "x", "project": "p", "task": "u", "status": "error", "updated": "2026-10-04T08:00:00Z"}])
    assert st.task_room({"id": "t", "room": {"room_id": "latest"}}, "p", live)["room_id"] == "new"
    assert st.task_room({"id": "u", "room": {"room_id": "latest", "updated": "2026-10-04T09:00:00Z"}}, "p", live)["room_id"] == "latest", \
        "a failed room older than the recommended attempt does not speak for the task"


def test_a_room_waiting_for_the_owners_yes_or_no_speaks_for_its_task_over_an_older_attempt():
    """70993e8b waited 6 h on `rm -rf vendor`, holding php-foundation, and the task read as given up on a paused earlier room."""
    rooms = [{"cid": "waiting", "project": "p", "task": "t", "status": "waiting_for_confirmation", "updated": "2026-10-04T12:00:00Z"},
             {"cid": "paused", "project": "p", "task": "t", "status": "paused", "updated": "2026-10-04T13:00:00Z"}]
    speaking = st.speaking_rooms_by_task(rooms)
    chosen = st.task_room({"id": "t", "room": {"room_id": "paused", "status": "paused"}}, "p", speaking)
    assert chosen["room_id"] == "waiting"
    assert st.task_state(task(chosen, owner_hold={"kind": "empty", "reason": "(told as 1)"}), None)["reason"]["code"] == "confirm"


def test_a_failed_room_newer_than_the_recommended_attempt_speaks_for_its_task():
    """461f2e75 (error, not retryable) was the newest room of foundation-i18n-15, but the task read `paused` on b803a76e."""
    rooms = [{"cid": "heir", "project": "p", "task": "t", "status": "error", "updated": "2026-10-04T16:16:21Z"},
             {"cid": "old", "project": "p", "task": "t", "status": "paused", "updated": "2026-10-04T11:08:20Z"}]
    chosen = st.task_room({"id": "t", "room": {"room_id": "old", "status": "paused", "updated": "2026-10-04T11:08:20Z"}}, "p",
                          st.speaking_rooms_by_task(rooms))
    assert chosen["room_id"] == "heir"
    assert st.task_state(task(chosen), None)["reason"]["code"] == "room_error"


def test_a_held_errored_room_is_read_from_the_rooms_list_so_the_card_and_the_now_page_agree():
    """dd910a25 is `held` for a lane retry: the Now page said `retry` while the inbox said the rig does not retry it."""
    stamp = "2026-10-04T16:01:41Z"
    rooms = [{"cid": "dd910a25", "project": "p", "task": "t", "status": "error", "updated": stamp, "held": True}]
    chosen = st.task_room({"id": "t", "room": {"room_id": "dd910a25", "status": "error", "updated": stamp}}, "p",
                          st.speaking_rooms_by_task(rooms))
    assert st.task_state(task(chosen), None)["state"] == "working"


def test_a_running_room_beats_a_newer_failed_one():
    rooms = [{"cid": "run", "project": "p", "task": "t", "status": "running", "updated": "2026-10-04T10:00:00Z"},
             {"cid": "err", "project": "p", "task": "t", "status": "error", "updated": "2026-10-04T11:00:00Z"}]
    assert st.task_room({"id": "t", "room": {}}, "p", st.speaking_rooms_by_task(rooms))["room_id"] == "run"


def test_a_task_the_cause_rules_have_not_parked_says_what_the_rig_does_next_and_asks_nobody():
    refused = state_of(task({"status": "finished"}, cause={"gate": "merge_refused_other", "why": "junk files in the diff"}))
    assert (refused["state"], refused["next_actor"], refused["reason"]["code"]) == ("needs", "owner", "merge_refused"), "stays in needs you"
    unmeasured = state_of(task({"status": "finished"}, cause={"gate": "rig_unmeasured", "why": "serverkit unreachable"}))
    assert (unmeasured["state"], unmeasured["next_actor"], unmeasured["reason"]["code"]) == ("waiting", "rig", "check_unmeasured")
    retry = state_of(task({"status": "finished"}, cause={"kind": "empty", "next": "retry_rung", "claim": "updated x"}))
    assert (retry["state"], retry["next_actor"], retry["reason"]["code"]) == ("queued", "rig", "retry_rung")
    assert state_of(task({"status": "finished"}, cause={"kind": "unknown"}))["reason"]["code"] == "unread"
    assert state_of(task({"status": "finished"}, cause={"pending": True}))["reason"]["code"] == "look_pending"
    assert state_of(task({"status": "finished"}, cause={"kind": "superseded"}))["state"] == "queued", "superseded is not shown for this subject"
    assert state_of(task({"status": "running"}, cause={"gate": "merge_refused_other"}))["state"] == "working"


def test_the_nowpage_window_for_an_errored_room_is_the_one_the_dispatcher_holds_by():
    import rigcore.common.stale as stale
    assert st.ERROR_WINDOW_H == stale.ERROR_HOLD_H


def test_a_room_judged_with_its_task_gives_the_tasks_state_and_adds_only_liveness():
    row = {"cid": "c" * 8, "status": "paused", "updated": iso(1)}
    own = st.room_state(row, NOW, None, task(owner_hold={"kind": "empty", "reason": "(told as 1)"}))
    assert (own["state"], own["live"]) == ("gaveup", True)       # paused is live on the state pages too (owner, 2026-11-10)
    quiet = {"cid": "c" * 8, "status": "running", "updated": iso(5)}
    got = st.room_state(quiet, NOW, None, task())
    assert (got["state"], got["reason"]["code"], got["live"]) == ("waiting", "quiet", True)
    assert st.room_state(dict(quiet, status="waiting_for_confirmation"), NOW, None, None)["live"] is True
    assert st.room_state({"status": "error", "updated": iso(5), "held": True}, NOW)["live"] is False


# ------------------------------------------------------------------ the stall guard's ladder (2026-10-24, reviewer room 6b7cf896)

def test_a_silent_room_the_stall_guard_is_still_reviving_is_the_rigs_work_not_given_up():
    """6b7cf896 timeline: the canvas said `running`, no event for 33 min; revive 1/2 at 12:16, revive 2/2 at 12:28, stopped at 12:44.
    The card said given up and the owner's turn for the minutes the guard was acting."""
    silent = room(silent=33, cid="6b7cf896", stall_tries=0, stall_of=2)
    assert st.room_state(silent, NOW)["state"] == "gaveup"                       # before the guard's first try nothing acts yet
    for tries in (1, 2):
        row = dict(silent, stall_tries=tries)
        got = st.room_state(row, NOW)
        assert (got["state"], got["next_actor"], got["reason"]["code"], got["reason"]["vars"]) == ("waiting", "rig", "reviving", {"tries": tries, "of": 2})
        assert got["dead"] is False and got["live"] is True
        judged = st.task_state(task(dict(row, room_id="6b7cf896")))
        assert (judged["state"], judged["next_actor"], judged["reason"]["code"]) == ("waiting", "rig", "reviving")
        assert st.room_state(row, NOW, None, task())["reason"]["code"] == "reviving"        # judged with its task: the same word
    stopped = room(status="paused", silent=33, cid="6b7cf896", stall_tries=2, stall_of=2, stall_gave_up=True)
    got = st.room_state(stopped, NOW)
    assert (got["state"], got["next_actor"], got["reason"]["code"], got["reason"]["vars"]) == ("gaveup", "owner", "stall_gave_up", {"tries": 2})
    assert st.task_state(task(dict(stopped, room_id="6b7cf896")))["reason"]["code"] == "stall_gave_up"


def test_a_room_that_works_again_after_the_guard_gave_up_is_judged_by_the_clock_again():
    row = room(silent=0.5, stall_tries=2, stall_of=2, stall_gave_up=True)
    assert st.room_state(row, NOW)["reason"]["code"] == "alive"
    assert st.reviving(dict(row, status="paused")) is None and st.reviving(dict(row, stall_gave_up=False, status="error")) is None


def test_the_panels_one_reader_of_the_stall_state_takes_the_tries_from_the_bridge_and_the_give_up_from_either_record(monkeypatch):
    from rigcore.panel import stores
    monkeypatch.setattr(stores, "goal", lambda cid: {"stall_gave_up": 1.0} if cid == "gone" else {})
    bridge = {"stall_guard": {"6b7cf896": {"tries": 2, "revived_at": 1.0}, "other": {"tries": 2, "gave_up": True}}}
    got = stores.stall_of("6b7cf896", bridge)
    assert (got["stall_tries"], got["stall_gave_up"]) == (2, False) and got["stall_of"] >= 1
    assert stores.stall_of("other", bridge)["stall_gave_up"] is True and stores.stall_of("gone", bridge)["stall_gave_up"] is True
    assert stores.stall_of("nobody", {}) == dict(got, stall_tries=0, stall_gave_up=False)


# ------------------------------------------------------------------ the paid-rung card (2026-11-20): the owner's turn until it is answered

def test_an_open_paid_consent_card_is_the_owners_turn_and_an_answered_one_is_not():
    got = state_of(task({"status": "running", "paid_consent_open": True}))
    assert (got["state"], got["next_actor"], got["reason"]["code"]) == ("needs", "owner", "paid_consent")
    assert state_of(task({"status": "running", "paid_consent_open": False}))["state"] != "needs"
    assert state_of(task({"merged": True, "paid_consent_open": True}))["state"] == "merged"
    live = st.room_state(room("running", paid_consent_open=True), NOW)
    assert (live["state"], live["reason"]["code"]) == ("needs", "paid_consent")


def test_the_panel_reads_the_cards_openness_off_the_goal_record():
    from rigcore.panel import stores
    assert stores.paid_consent_open("x", {"paid_consent": {"asked_at": 5.0, "why": "w"}}) is True
    assert stores.paid_consent_open("x", {"paid_consent": {"asked_at": 5.0, "answer": "yes"}}) is False
    assert stores.paid_consent_open("x", {"paid_consent": {"asked_at": 5.0, "answer": "none"}}) is False
    assert stores.paid_consent_open("x", {}) is False and stores.paid_consent_open("x", {"paid_consent": "junk"}) is False


def test_a_paid_consent_card_has_its_kind_its_actions_and_its_words():
    import os
    from rigcore.panel import inbox
    assert inbox.KIND_OF["paid_consent"] == ("paid_consent", "ask")
    assert [a[0] for a in inbox.ACTIONS["paid_consent"]] == ["paid_yes", "paid_no"]
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "devtools-stacks", "review-panel", "cards.js")
    js = open(path, encoding="utf-8").read()
    for key in ("i_k_paid_consent", "r_paid_consent", "a_paid_yes", "a_paid_no"):
        assert js.count(key + ":") == 2, key + " in uk and en"
