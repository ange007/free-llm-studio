"""`rigcore.common.stale` - when a refusal nobody will clear ends (2026-10-04: 40 open tasks, none eligible).

One rule in this module: an errored room holds its project only while something can still recover it. (The 72 h audit-mark wait is gone:
retry by cause, `tests/test_owner_hold_caps_by_cause.py`.)
"""
import time

import conftest  # noqa: F401  (puts the checkout's rigcore first on sys.path)
import rigcore.common.stale as stale

NOW = 1791138000.0


def stamp(hours_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(NOW - hours_ago * 3600)) + ".000000Z"


def test_a_stamp_is_read_and_an_unreadable_one_is_none():
    from rigcore.common import places
    assert places.epoch("2026-10-04T16:16:21.275383Z") == 1791130581.0
    assert places.epoch("") is None and places.epoch("yesterday") is None


def test_an_errored_room_holds_its_project_only_for_the_window():
    young = {"updated": stamp(2)}
    assert 3.9 < stale.error_hold_left_h(young, NOW) < 4.1
    assert stale.error_hold_left_h({"updated": stamp(stale.ERROR_HOLD_H + 3)}, NOW) == 0.0, "f63860d6 was 9 h old and still shut libs/@foundation"


def test_a_room_canvas_calls_not_retryable_holds_nothing_at_all():
    """461f2e75: `retryable: false` - room-outcome-audit reports it once and never resumes it, so nothing will ever resolve it."""
    assert stale.error_hold_left_h({"updated": stamp(0.1), "fail_retryable": False}, NOW) == 0.0
    assert stale.error_hold_left_h({"updated": stamp(0.1), "fail_retryable": True}, NOW) > 5
    assert stale.error_hold_left_h({"updated": stamp(0.1), "fail_retryable": None}, NOW) > 5, "unclassified: the window decides"


def test_a_room_the_rig_holds_for_a_lane_holds_until_the_hold_gives_up():
    assert stale.error_hold_left_h({"updated": stamp(30), "held": True}, NOW) == float("inf")
    assert stale.error_hold_left_h({"updated": stamp(1), "held": True, "held_gave_up": True}, NOW) == 0.0


def test_a_room_with_no_readable_stamp_holds_for_the_whole_window_not_forever():
    assert stale.error_hold_left_h({"updated": ""}, NOW) == stale.ERROR_HOLD_H


def _fell(cid, kind="timeout", mins=5, **extra):
    return dict({"cid": cid, "status": "error", "project": "p", "task": "t-" + cid, "fail_retryable": True, "fail_kind": kind,
                 "last_step": NOW - mins * 60}, **extra)


def test_a_room_that_fell_on_a_transient_error_is_waited_for():
    rows = [_fell("a", "timeout"), _fell("b", "rate_limit"), _fell("c", "provider_down")]
    assert [w["cid"] for w in stale.transient_waiting(rows, now=NOW)] == ["a", "b", "c"]
    assert stale.transient_waiting(rows, now=NOW)[0] == {"cid": "a", "task": "t-a", "projects": ["p"]}


def test_only_a_transient_recent_unheld_room_with_resumes_left_is_waited_for():
    rows = [_fell("auth", "auth"), _fell("fatal", fail_retryable=False), _fell("unread", fail_retryable=None),
            _fell("old", mins=stale.TRANSIENT_FIRST_MIN + 5), _fell("held", held=True), _fell("run", status="running"),
            _fell("tried")]
    resumed = {"tried": [NOW - 60] * stale.TRANSIENT_RESUMES}
    assert stale.transient_waiting(rows, resumed, now=NOW) == []
    assert [w["cid"] for w in stale.transient_waiting([_fell("tried")], {"tried": [NOW - 7200] * 5}, now=NOW)] == ["tried"]


def test_a_waiting_transient_room_keeps_the_free_lane_from_a_new_room():
    from rigcore.common import places
    rows = [{"cid": "r", "lane": True, "reviewer": False, "projects": ["p"], "holds": True, "task": "x"}]
    ahead = stale.transient_waiting([_fell("a")], now=NOW)
    assert places.admit(rows, ["q"], "new", {}, 2, waiting=ahead)["code"] == "fix_first"
    assert places.admit(rows, ["q"], "new", {}, 2) is None
    assert places.admit(rows, ["q"], "t-a", {}, 3, replaces="a", waiting=ahead) is None, "its own resume is never held back"


def test_the_gateway_restart_error_shapes_are_transient_and_waited_for():
    """2026-10-15..17: 58 `Connection error` ends and 13 `MidStreamFallbackError` ones, in rooms the gateway's restart cut off."""
    import rigcore.common.scrub as scrub
    shapes = ["LLMServiceUnavailableError litellm.InternalServerError: InternalServerError: Litellm_proxyException - Connection error.",
              "LLMServiceUnavailableError litellm.MidStreamFallbackError: litellm.APIConnectionError: APIConnectionError: OpenAIException - Timeout on reading data from socket",
              "LLMServiceUnavailableError litellm.MidStreamFallbackError: moving to the fallbacks",
              "litellm.APIConnectionError: OpenAIException - closed"]
    kinds = [scrub.fail_kind(text) for text in shapes]
    assert all(kind in stale.TRANSIENT_KINDS for kind in kinds), kinds
    rows = [dict(_fell("a"), fail_kind=kind) for kind in kinds]
    assert len(stale.transient_waiting(rows, now=NOW)) == len(shapes)
