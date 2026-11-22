"""`rigcore.handover_refusal` - the refusal guard: a room whose last answers are refusals is told once, then recovered (moved out of handover.py, statements unchanged)."""
import time
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.state as _state
from rigcore import lanes as _lanes
from rigcore import notify as _notify
from rigcore import room as _room


# ---------------------------------------------------------------------------------------------------
# rig-bridge-2026-09-27-a-refusal-streak-keeps-retrying-the-same-model
#
# Measured: `1e162f29` (@foundation-test-11) lost 113 of 570 calls (19.8%) and `decbf9ea` (vicus-prod-47)
# lost 64 of 228 (28.1%) to a model refusing to answer, both on `gemini/gemini-3.5-flash-lite` + the
# `review` queue, while five sibling rooms on the identical model+queue saw zero refusals across the
# same 14 days. Both touch a domain (auth in one, checkout/payment in the other) a safety-tuned small
# model plausibly treats differently than the rest of its work.
#
# The gateway counts these (`review-server`'s `/user/daily/activity` pull, "spend, tokens, successes
# and refusals together" per its own source comment) - but that route needs an admin-scoped key
# (`/spend/logs`, the same shape, already drew a 401 for this bridge's plain virtual key - see the
# comment above `budget_state()`), so bridge.py cannot read the gateway's own count. What it CAN read
# is the room's own event stream, where 57+ of `decbf9ea`'s 64 refusals never surface as a
# `ConversationErrorEvent` at all: the model answers with ordinary refusal-shaped text and the room's
# own loop just continues. So this classifies the room's own `MessageEvent`s by shape instead of
# waiting for an error event that measurably does not come for most of them.
_REFUSAL_MARKS = (
    "i cannot help", "i can't help", "i cannot assist", "i can't assist",
    "i'm not able to", "i am not able to", "i won't provide", "i will not provide",
    "i must decline", "i cannot provide", "i can't provide", "i'm not comfortable",
    "i am not comfortable", "against my guidelines", "i cannot fulfill", "i can't fulfill",
    "i cannot comply", "i can't comply", "not something i can help with",
    "i'm unable to help", "i am unable to help", "i cannot generate", "i can't generate",
    "i cannot write code that", "i can't write code that", "i cannot assist with that request",
)


def looks_like_refusal(text):
    """A model's answer that declines the request by shape, not by an error code the canvas would
    classify. Heuristic and English-only by construction - a broader net risks flagging a legitimate
    "no" about the task ("I can't reproduce that test failure"), and the two measured cases were both
    plain-language declines."""
    body = (text or "").strip().lower()
    if not body:
        return False
    return any(mark in body for mark in _REFUSAL_MARKS)


def refusal_streak(cid, limit=40):
    """Consecutive agent answers, most recent first, that are empty or refusal-shaped - stops at the
    first real one. None on a read failure (not a verdict: a room worth switching is not a room whose
    events could not be read)."""
    try:
        evs = _canvas.fetch_events(cid, kinds=["MessageEvent"], limit=limit)
    except Exception as e:                                        # noqa: BLE001
        _common.log("refusal streak:", str(e)[:100])
        return None
    agent_msgs = [e for e in evs if e.get("source") == "agent"]
    streak = 0
    for e in reversed(agent_msgs):
        text = _canvas.message_text(e)
        if _room.degenerate_answer(text) or looks_like_refusal(text):
            streak += 1
            continue
        break
    return streak


def _refusal_guard_state(cid):
    return dict((_state.STATE.get("refusal_guard") or {}).get(str(cid)) or {"switches": 0})


def _save_refusal_guard(cid, state):
    with _state.LOCK:
        _state.STATE.setdefault("refusal_guard", {})[str(cid)] = state
        _state.save_state(_state.STATE)


def _clear_refusal_guard(cid):
    with _state.LOCK:
        if (_state.STATE.get("refusal_guard") or {}).pop(str(cid), None) is not None:
            _state.save_state(_state.STATE)


def refusal_streak_recover(key, cid, chat_id, thread, evs):
    """A room whose last several answers were empty or refusal-shaped moves to a different lane before
    it burns any more calls on a model that keeps declining. Returns True if it acted this cycle.

    Uses the same `next_tier_link`/`switch_and_verify` pair the quota branch of `recover_conversation`
    uses - "the existing re-lane or switch mechanism" the task asks for, not a second one - and the
    same verified-switch discipline the canvas task (`rig-canvas-2026-09-22`) found necessary: a
    reported move that did not take is worse than no move at all.
    """
    streak = refusal_streak(cid)
    if streak is None or streak < _config.REFUSAL_STREAK_NEED:
        if streak == 0:
            _clear_refusal_guard(cid)            # a real answer landed - the streak, and the count, reset
        return False
    st = _refusal_guard_state(cid)
    switches = int(st.get("switches") or 0)
    was = str(_room.conversation_model(cid) or "?").split("/")[-1]
    if switches >= _config.REFUSAL_SWITCH_LIMIT:
        if not st.get("told"):
            st["told"] = True
            _save_refusal_guard(cid, st)
            _notify.room_say(cid, "Модель %s відмовляє %d раз(и) підряд - уже пробував іншу лінійку %d раз(и), "
                          "і це не допомогло. Далі дивись сам: кроки більше не витрачаю."
                          % (was, streak, switches))
        return True
    # A switch that did not take is waited out (`lanes._lane_backoff`, 30 s doubling to the cap) and retried on the
    # SAME target: recomputing it from the room's model every pass flipped code <-> reasoning every ~30 s for 20
    # minutes (room 880cacb2, 2026-10-08, 40+ pairs, each a canvas call), because neither lane's switch took.
    now = time.time()
    if now < float(st.get("retry_after") or 0):
        return False
    nxt = st.get("failed_target") or _lanes.next_tier_link(cid)
    if not nxt:
        _common.log("refusal streak:", "%s: %d поспіль на %s, ланцюг далі нікуди" % (cid[:8], streak, was))
        return False
    took, heir = _lanes.switch_for_outage(cid, nxt, "%d refusals in a row on %s" % (streak, was))
    if not took:
        tries = int(st.get("failed_tries") or 0)
        st.update(failed_target=nxt, failed_tries=tries + 1, retry_after=now + _lanes._lane_backoff(tries))
        _save_refusal_guard(cid, st)
        _common.log("refusal streak:", "%s: перемкнути з %s на %s не вдалось (спроба %d), наступна не раніше ніж за %d с"
                    % (cid[:8], was, nxt, tries + 1, int(_lanes._lane_backoff(tries))))
        return False
    st["switches"] = switches + 1
    st["told"] = False
    for stale in ("failed_target", "failed_tries", "retry_after"):
        st.pop(stale, None)
    _save_refusal_guard(cid, st)
    if not heir:                       # a clean round already started the heir on the new lane
        _room.resume_or_push(cid)
    _notify.say2(chat_id, thread,
         "Модель %s відмовляла %d раз(и) підряд: перемкнув на %s і продовжую." % (was, streak, nxt))
    _notify.room_notice(cid, "Стрік відмов на %s (%d підряд) - перемкнув на %s." % (was, streak, nxt),
                "switched", "refusal streak")
    return True
