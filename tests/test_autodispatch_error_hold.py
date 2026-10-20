"""rig-autodispatch: an errored room holds its project only while something can still recover it (rigcore.common.stale).

2026-10-04 21:20: `libs/@foundation` (5 tasks) was shut by room 461f2e75, `retryable: false`, which room-outcome-audit reports once
and never resumes - "nothing has resolved it yet" was true for ever. A second errored room in the same project (f63860d6, 9 h old)
would have shut it again the moment the first was gone.
"""
import time

import conftest


def _iso(hours_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - hours_ago * 3600)) + ".000000Z"


def _room(cid, status, project="p", hours_ago=1.0, **extra):
    return dict({"cid": cid, "status": status, "project": project, "task": "t-" + cid[:4], "updated": _iso(hours_ago)}, **extra)


def test_a_room_canvas_calls_not_retryable_does_not_hold_the_project(autodispatch):
    busy, troubled, _pauses, released = autodispatch.project_locks(
        [_room("461f2e75aaaa", "error", fail_retryable=False)])
    assert troubled == {} and busy == {} and released == ["461f2e75 on p"]


def test_a_transient_error_holds_for_the_rest_of_the_window_and_says_how_long(autodispatch):
    ad = autodispatch
    _busy, troubled, _pauses, released = ad.project_locks([_room("dd910a25aaaa", "error", hours_ago=2.0, fail_retryable=True)])
    assert released == [] and troubled["p"]["cid"] == "dd910a25" and 3.9 < troubled["p"]["left"] < 4.1
    usable, why, category = ad.project_usable("p", {}, troubled, {})
    assert (usable, category) == (False, "held")
    assert "dd910a25 there ended in error and may still be recovered" in why and "stops holding the project in 4." in why
    assert ad.hold_code(why) == "project_error"


def test_an_errored_room_older_than_the_window_is_released_and_a_second_one_does_not_take_its_place(autodispatch):
    ad = autodispatch
    rows = [_room("f63860d6aaaa", "error", hours_ago=9.0), _room("88ab4049aaaa", "error", hours_ago=10.0)]
    _busy, troubled, _pauses, released = ad.project_locks(rows)
    assert troubled == {} and released == ["f63860d6 on p", "88ab4049 on p"]


def test_a_room_the_rig_holds_for_a_lane_keeps_the_project_and_the_sentence_still_parses(autodispatch):
    ad = autodispatch
    _busy, troubled, _pauses, _released = ad.project_locks([_room("dd910a25aaaa", "error", hours_ago=3.0, held=True)])
    assert troubled["p"]["left"] == 6
    usable, why, _category = ad.project_usable("p", {}, troubled, {})
    assert usable is False and "stops holding the project in 6.0 h" in why


def test_the_first_holding_room_names_the_project_and_released_ones_do_not_hide_it(autodispatch):
    ad = autodispatch
    rows = [_room("aaaaaaaa1111", "error", hours_ago=20.0), _room("bbbbbbbb2222", "error", hours_ago=0.5)]
    _busy, troubled, _pauses, released = ad.project_locks(rows)
    assert troubled["p"]["cid"] == "bbbbbbbb" and released == ["aaaaaaaa on p"]


def test_running_rooms_still_hold_whatever_else_is_true(autodispatch):
    busy, troubled, _pauses, released = autodispatch.project_locks(
        [_room("cccccccc3333", "running"), _room("dddddddd4444", "error", fail_retryable=False)])
    assert [r["cid"] for r in busy["p"]] == ["cccccccc"] and troubled == {} and released == ["dddddddd on p"]


def test_the_panel_dictionary_words_the_new_sentence_and_names_what_unblocks_it():
    import rigcore.panel.holds as holds
    raw = ("room dd910a25 there ended in error and may still be recovered by the rig; it stops holding the project in 4.0 h "
           "(rigcore.common.stale), after which its task is a card for a person")
    got = holds.group({"project": "p", "code": "project_error", "category": "held", "why": raw})
    assert "dd910a25" in got["line"] and "4.0 h" in got["raw"], got
    assert "Потребує мене" in got["unblock"]
    unread = holds.group({"project": "kontrl", "code": "audit_unknown", "category": "audit",
                          "why": "what room c0c54265 left cannot be read yet (the bridge's look at its tree is not recorded or unreadable) - it is read again every pass"})
    assert unread["line"] and "c0c54265" in unread["raw"], unread
    assert unread["unblock"]


def test_every_hold_code_the_dispatcher_writes_has_a_line_and_an_action(autodispatch):
    import rigcore.panel.holds as holds
    codes = {code for _needle, code in autodispatch.HOLD_CODES}
    assert not (codes - set(holds.HOLD)), "a code without a Ukrainian line: %s" % sorted(codes - set(holds.HOLD))
    assert not (codes - set(holds.UNBLOCK)), "a hold with no action for the owner: %s" % sorted(codes - set(holds.UNBLOCK))
