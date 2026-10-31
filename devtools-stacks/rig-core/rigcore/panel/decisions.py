"""`rigcore.panel.decisions` - the owner's decision (merge, send back, overrule ...) while the rig carries it out.

The panel leaves `reviews/<cid>.decision.json` (`POST /api/decide`); the bridge takes it within seconds (`rigcore.presses`), does the work
(the gate, the validate run, the push: minutes) and only then removes the file and writes `reviews/<cid>.decision.result`.
So a decision file that is still there IS the decision being carried out, whatever page asks and however often it reloads:
this is the one place that reads it, for the task page's status row (`/api/decide/result`) and for `states.task_state`
(the transient state `deciding` that Now, Needs me, Projects and the task page all show).

A decision is "slow" after SLOW_S: the bridge has not answered in five minutes. It is still pending (never shown as lost); the
page says so and offers to check again. A finished outcome is `fresh` for FRESH_S: older, it is history, not news.

A refused or failed outcome stays on the room's card, in red, until the card's state moves on (`last_refusal`, `common.cardkey`): the inbox
and the task page read it here, the toast says it once (2026-10-31: refused merges came back as the same mergeable card with no word said).

No I/O of its own beyond reading those files.
"""
import calendar
import os
import time

import rigcore.common.cardkey as _cardkey
import rigcore.common.filestore as _fs

SLOW_S = 300
FRESH_S = 6 * 3600
SUFFIX = ".decision.json"
RESULT = ".decision.result"
CLAIMED = SUFFIX + _fs.CLAIMED         # the bridge renames the file while it carries the decision out (rigcore.common.mailbox)
DONE_STATES = ("merged", "parked", "done", "confirmed", "queued")     # an answer that is not a refusal (`decide.card_act`): never shown in red
TEXT_LIMIT = 400


def _file_json(path):
    return _fs.read_json(path, None, dict)


def _pending(path, now):
    body = _file_json(path) or {}
    try:
        since = os.path.getmtime(path)
    except OSError:
        return None
    return {"id": str(body.get("id") or ""), "action": str(body.get("action") or ""), "since": int(since),
            "age_s": max(0, int(now - since)), "slow": now - since >= SLOW_S, "taken": path.endswith(CLAIMED)}


def pending(review_dir, cid, now=None):
    """The decision being carried out for room `cid`, `{id, action, since, age_s, slow, taken}`, or None. `taken`: the bridge has claimed
    the file and is carrying it out (`rigcore.presses`); before that it is posted and waiting for a lane."""
    now = time.time() if now is None else now
    return (_pending(os.path.join(review_dir, str(cid) + CLAIMED), now)            # the one being carried out first, as `pending_all`
            or _pending(os.path.join(review_dir, str(cid) + SUFFIX), now))


def pending_all(review_dir, now=None):
    """`{room id: pending decision}` for every room with one."""
    now = time.time() if now is None else now
    names = _fs.names(review_dir, (SUFFIX, CLAIMED))
    out = {}
    for name in names:
        got = _pending(os.path.join(review_dir, name), now)
        if got:
            out[name[:name.index(SUFFIX)]] = got
    return out


def answer(review_dir, cid, now=None):
    """`GET /api/decide/result`: `{ok, result, pending}`. `result` is the bridge's last outcome for the room (`state`, `text`,
    `id`, `at`) with `age_s` and `fresh` added, or None; `pending` is `pending()`."""
    now = time.time() if now is None else now
    result = _file_json(os.path.join(review_dir, "%s.decision.result" % cid))
    if result:
        try:
            age = max(0, int(now - os.path.getmtime(os.path.join(review_dir, "%s.decision.result" % cid))))
        except OSError:
            age = 0
        result = dict(result, age_s=age, fresh=age < FRESH_S)
    wait = pending(review_dir, cid, now)
    if wait and result and result.get("id") == wait["id"]:        # the outcome is written before the file goes: it is over
        wait = None
    return {"ok": True, "result": result, "pending": wait}


def _stamp_epoch(stamp):
    try:
        return calendar.timegm(time.strptime(str(stamp or "").split(".")[0].rstrip("Z"), "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return None


def card_refusal(result, goal, now=None):
    """`{action, state, text, at}` when `result` (a `.decision.result` body) is a refused or failed owner's action that is still the news on
    the card: the card's state is the one it was answered in (`common.cardkey`, written beside the result). A result from before the key was
    written counts while it is fresh (`FRESH_S`). Else None. Pure."""
    if not result or str(result.get("state") or "") in DONE_STATES or not result.get("action"):
        return None
    now = time.time() if now is None else now
    at = _stamp_epoch(result.get("at"))
    if result.get("card_key") is None:
        if at is None or now - at >= FRESH_S:
            return None
    elif result["card_key"] != _cardkey.of(goal):
        return None
    text = " ".join(str(result.get("text") or "").replace("`", "").replace("*", "").split())
    return {"action": str(result["action"]), "state": str(result.get("state") or ""), "text": text[:TEXT_LIMIT], "at": str(result.get("at") or "")}


def last_refusal(review_dir, cid, goal, now=None):
    """The refusal of the owner's last action on room `cid` that its card still shows (`card_refusal`), or None. THE reader of the decision
    results for a card: the inbox (`refusals_all`) and the task page ask it."""
    if not cid:
        return None
    return card_refusal(_file_json(os.path.join(review_dir, str(cid) + RESULT)), goal, now)


def refusals_all(review_dir, goal_of, now=None):
    """`{room id: refusal}` for every room whose card still shows a refused action (`last_refusal`); `goal_of(cid)` reads a goal record."""
    out = {}
    for name in _fs.names(review_dir, RESULT):
        cid = name[: -len(RESULT)]
        got = last_refusal(review_dir, cid, goal_of(cid), now)
        if got:
            out[cid] = got
    return out
