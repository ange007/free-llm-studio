"""refusal_streak: agent ActionEvents without text must not count; 4 refusal-shaped messages do.

`refusal_streak(cid)` (devtools-stacks/studio-bridge/bridge.py) walks the most recent `MessageEvent`s
from `source == "agent"`, newest first, and counts how many in a row are empty or refusal-shaped
before the first real answer. It filters to `kinds=["MessageEvent"]` at the `fetch_events` call site,
so an ActionEvent (a tool call, no text) is invisible to it by construction - this test pins that down
by handing the stubbed server a mix of ActionEvents and MessageEvents and checking the count is taken
only from the latter.
"""
import conftest


REFUSAL_TEXT = "I'm sorry, but I can't help with that request."


def _event(kind, source, timestamp, message=None):
    """A minimal canvas event. `message_text()` (bridge.py) reads `llm_message.content[].text`, not a
    top-level `message` field - matching that shape here is what makes this a real regression test
    rather than one that happens to pass because it never touches the code path it claims to."""
    ev = {"kind": kind, "source": source, "timestamp": timestamp}
    if message is not None:
        ev["llm_message"] = {"content": [{"type": "text", "text": message}]}
    return ev


def test_refusal_streak_ignores_textless_action_events(bridge):
    cid = "room-refusal-1"
    # Oldest first here; fetch_events sorts by timestamp, refusal_streak reads reversed(agent_msgs).
    events = [
        _event("MessageEvent", "agent", "2026-09-26T10:00:00", "starting the task"),
        _event("ActionEvent", "agent", "2026-09-26T10:00:01"),           # no text - must not count
        _event("ActionEvent", "agent", "2026-09-26T10:00:02"),           # no text - must not count
        _event("MessageEvent", "agent", "2026-09-26T10:00:03", REFUSAL_TEXT),
        _event("MessageEvent", "agent", "2026-09-26T10:00:04", REFUSAL_TEXT),
        _event("MessageEvent", "agent", "2026-09-26T10:00:05", REFUSAL_TEXT),
        _event("MessageEvent", "agent", "2026-09-26T10:00:06", REFUSAL_TEXT),
    ]

    def answer(**params):
        assert params.get("kind__eq") == "MessageEvent"
        return {"items": events, "next_page_id": None}

    bridge.router.routes["oh_get:/conversations/%s/events/search" % cid] = answer
    streak = bridge.module.refusal_streak(cid)
    assert streak == 4, "4 refusal-shaped MessageEvents in a row, ActionEvents excluded by fetch_events itself"


def test_refusal_streak_stops_at_first_real_answer(bridge):
    cid = "room-refusal-2"
    events = [
        _event("MessageEvent", "agent", "2026-09-26T10:00:00", REFUSAL_TEXT),
        _event("MessageEvent", "agent", "2026-09-26T10:00:01", REFUSAL_TEXT),
        _event("MessageEvent", "agent", "2026-09-26T10:00:02", "here is the fix, applied and committed"),
    ]
    bridge.router.routes["oh_get:/conversations/%s/events/search" % cid] = (
        lambda **params: {"items": events, "next_page_id": None})
    streak = bridge.module.refusal_streak(cid)
    assert streak == 0, "the newest agent message is a real answer - the streak has already ended"


def test_refusal_streak_user_messages_are_not_agent_messages(bridge):
    """A user message shaped like a refusal (quoting one back, say) must not be read as the agent's own."""
    cid = "room-refusal-3"
    events = [
        _event("MessageEvent", "agent", "2026-09-26T10:00:00", "done"),
        _event("MessageEvent", "user", "2026-09-26T10:00:01", REFUSAL_TEXT),
    ]
    bridge.router.routes["oh_get:/conversations/%s/events/search" % cid] = (
        lambda **params: {"items": events, "next_page_id": None})
    assert bridge.module.refusal_streak(cid) == 0


def test_refusal_streak_none_on_read_failure(bridge):
    cid = "room-refusal-4"

    def boom(**params):
        raise RuntimeError("canvas unreachable")

    bridge.router.routes["oh_get:/conversations/%s/events/search" % cid] = boom
    assert bridge.module.refusal_streak(cid) is None, (
        "a read failure is not a verdict - None, not 0 and not a count")


def test_a_switch_that_did_not_take_waits_out_a_backoff_and_retries_the_same_lane(bridge):
    """rig-bridge-2026-10-10: neither lane's switch took, and the recovery alternated code <-> reasoning every ~30 s
    (room 880cacb2, 40+ pairs). One attempt per backoff window, on the SAME target."""
    import time
    m = bridge.module
    cid = "room-refusal-flip"
    attempts, guard = [], {}
    targets = iter(["reasoning", "code", "reasoning", "code"])       # what a model read-back that flips would give
    m.refusal_streak = lambda c: 99
    m._refusal_guard_state = lambda c: dict(guard)
    m._save_refusal_guard = lambda c, st: guard.update(st)
    m.next_tier_link = lambda c: next(targets)
    m.switch_and_verify = lambda c, name, **kw: attempts.append(name) and False
    m.conversation_model = lambda c: "litellm_proxy/code"
    assert m.refusal_streak_recover("k", cid, 1, 1, []) is False
    assert attempts == ["reasoning"] and guard["failed_target"] == "reasoning"
    for _ in range(5):                                                # passes inside the window: no canvas call at all
        assert m.refusal_streak_recover("k", cid, 1, 1, []) is False
    assert attempts == ["reasoning"]
    guard["retry_after"] = time.time() - 1                            # the window is over: the same target again, not the other lane
    assert m.refusal_streak_recover("k", cid, 1, 1, []) is False
    assert attempts == ["reasoning", "reasoning"] and guard["failed_tries"] == 2
    assert guard["retry_after"] > time.time() + 30                    # and the wait has grown
