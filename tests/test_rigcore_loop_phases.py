"""The events loop is named phases (bridge slim 3, docs/research/2026-10-18-bridge-slim-map.md): the order they run in is pinned here.

`events_loop` was one 514-line function. Split into `rigcore/loop.py`'s phases it was checked against the old text by running both with the
same stubs over 58 scenarios (3,544 calls, the log lines, the saved cursor, the in-flight set): identical. That differential run needed the old
source and is not kept; what is kept is the order one finished turn of a chat topic walks, the guard that keeps a failing pass from stopping
the cycle, and the rule that a pass nobody guards still stops the cycle and clears the in-flight mark.
"""
import types

import pytest

SINCE = "2026-01-01T00:00:00"
CID = "abcdef12-0000-0000-0000-000000000000"
MSG = {"kind": "MessageEvent", "source": "agent", "timestamp": "2026-01-01T00:00:05", "message": "hi"}


class Stop(BaseException):
    pass


@pytest.fixture
def loop(bridge, monkeypatch):
    """The bridge with every external call of the loop replaced by a recorder; `loop.calls` is the order they ran in."""
    import rigcore.loop as rigloop
    m = bridge.module
    calls, logs, raises = [], [], set()
    returns = {"fetch_events": [MSG], "conversation_status": "finished", "maybe_redrive_goal": None, "supervised_rooms": []}
    modules = [v for k, v in vars(rigloop).items() if k.startswith("_") and isinstance(v, types.ModuleType)]

    def recorder(name):
        def call(*args, **kwargs):
            if name == "log":
                logs.append(args)
                return None
            calls.append(name)
            if name in raises:
                raise RuntimeError("boom " + name)
            if name in ("outbox_has_files", "think_only"):
                return name == "outbox_has_files"
            if name == "collapse_tools":
                return list(args[0])
            return returns.get(name)
        return call

    names = ("""refresh_state take_reviews follow_reviewers collect_reviewer_verdicts maybe_sweep_stale_changes_verdicts maybe_sweep_unknown_dirt
        maybe_sweep_gave_up_early maybe_sweep_stale_runs maybe_sweep_parked_rooms reviewer_watchdog collect_conflict_resolutions drive_cards
        announce_orphans sweep_gone_records reap_stale_lane_waits outbox_has_files drain_outbox drain_spool budget_watch supervised_rooms
        use_backend fetch_events think_only render escalate_broken_tools nudge_language batching_hint tasks_apply progress_apply stream_apply
        collapse_tools find_conversation clean_title rename_topic stream_expire conversation_status track_run fail_closed nudge_announced
        handoff_ready relay_screenshots clear_retry _clear_lane_wait note_progress event_age tier_ladder push_unfinished nudge_silent_finish
        nudge_heavy_context nudge_stale_build nudge_missing_tests nudge_project_notes offer_confirmation offer_answer report_sandbox
        last_agent_text nudge_lost_call maybe_auto_handover maybe_reraise_merge_card note_test_result kick_watchdog capture_outcome
        maybe_redrive_goal maybe_offer_merge log""").split()
    for name in names:
        for owner in [m] + modules:
            if hasattr(owner, name):
                monkeypatch.setattr(owner, name, recorder(name))

    class Wake:
        waits = 0

        def wait(self, timeout=None):
            calls.append("wait")
            Wake.waits += 1
            if Wake.waits >= 2:
                raise Stop()

        def clear(self):
            pass

    import rigcore.common as common
    monkeypatch.setattr(common, "_WAKE", Wake())
    key = m.bkey("1", 7)
    m.STATE["bindings"] = {key: {"conversation_id": CID, "last_ts": SINCE, "named": True, "backend": "canvas"}}
    m.STATE["rooms"] = {}
    for table in (m._IN_FLIGHT, m._DUE, m._STATUS_SEEN):
        table.clear()
    return types.SimpleNamespace(m=m, key=key, calls=calls, logs=logs, raises=raises, returns=returns)


def run(loop):
    try:
        loop.m.events_loop()
    except Stop:
        pass


def test_one_finished_turn_walks_the_phases_in_order(loop):
    run(loop)
    fast = ["refresh_state", "take_reviews", "follow_reviewers", "collect_reviewer_verdicts", "maybe_sweep_stale_changes_verdicts",
            "maybe_sweep_unknown_dirt", "maybe_sweep_gave_up_early", "maybe_sweep_stale_runs", "maybe_sweep_parked_rooms",
            "reviewer_watchdog", "collect_conflict_resolutions", "drive_cards"]
    slow = ["announce_orphans", "sweep_gone_records", "reap_stale_lane_waits", "outbox_has_files", "drain_outbox", "drain_spool"]
    turn = [  # read, relay to the topic, status, the run guards, the finished-turn cascade, the offers, the watchdog kick, the close
        "budget_watch", "supervised_rooms", "use_backend", "fetch_events", "think_only", "render",
        "escalate_broken_tools", "nudge_language", "batching_hint", "tasks_apply", "progress_apply", "stream_apply", "collapse_tools",
        "stream_expire", "conversation_status", "track_run", "fail_closed", "nudge_announced", "handoff_ready", "relay_screenshots",
        "clear_retry", "_clear_lane_wait", "note_progress", "event_age", "escalate_broken_tools", "tier_ladder", "push_unfinished",
        "nudge_silent_finish", "nudge_heavy_context", "use_backend", "nudge_stale_build", "nudge_missing_tests", "use_backend",
        "nudge_project_notes", "offer_confirmation", "offer_answer", "report_sandbox", "last_agent_text", "nudge_lost_call",
        "maybe_auto_handover", "maybe_reraise_merge_card", "note_test_result", "kick_watchdog", "capture_outcome", "maybe_redrive_goal"]
    assert loop.calls == fast + ["wait"] + slow + turn + fast + ["wait"]
    assert not loop.logs


def test_a_pass_that_raises_is_logged_under_its_label_and_the_cycle_goes_on(loop):
    loop.raises.update({"take_reviews", "follow_reviewers", "drain_spool", "nudge_lost_call"})
    run(loop)
    assert ("рев'ю:", "boom take_reviews") in loop.logs
    assert ("рев'ю:", "трансляція: boom follow_reviewers") in loop.logs
    assert ("spool:", "boom drain_spool") in loop.logs
    assert ("виклик текстом:", "boom nudge_lost_call") in loop.logs
    assert loop.calls.count("drive_cards") == 2 and "note_test_result" in loop.calls, "the passes after a failing one still ran"


def test_a_pass_nobody_guards_stops_the_cycle_and_the_in_flight_mark_is_cleared(loop):
    loop.raises.add("tasks_apply")
    run(loop)
    assert "tasks_apply" in loop.calls and "conversation_status" not in loop.calls, "the binding's turn ended where the error was"
    assert any(entry[0] == "events loop:" and "boom tasks_apply" in entry[1] for entry in loop.logs)
    assert not loop.m._IN_FLIGHT, "the mark has to be cleared even after a failure, or the conversation is never polled again"


def test_a_binding_whose_events_cannot_be_read_is_skipped_and_stays_in_flight_until_the_cycle_ends(loop):
    loop.raises.add("fetch_events")
    run(loop)
    assert "conversation_status" not in loop.calls
    assert any(entry[0] == "events" for entry in loop.logs)
    assert not loop.m._IN_FLIGHT
