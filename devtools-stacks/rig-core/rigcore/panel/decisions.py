"""`rigcore.panel.decisions` - the owner's decision (merge, send back, overrule ...) while the rig carries it out.

The panel leaves `reviews/<cid>.decision.json` (`POST /api/decide`); the bridge picks it up on its next tick, does the work
(the gate, the validate run, the push: minutes) and only then removes the file and writes `reviews/<cid>.decision.result`.
So a decision file that is still there IS the decision being carried out, whatever page asks and however often it reloads:
this is the one place that reads it, for the task page's status row (`/api/decide/result`) and for `states.task_state`
(the transient state `deciding` that Now, Needs me, Projects and the task page all show).

A decision is "slow" after SLOW_S: the bridge has not answered in five minutes. It is still pending (never shown as lost); the
page says so and offers to check again. A finished outcome is `fresh` for FRESH_S: older, it is history, not news.

No I/O of its own beyond reading those two files.
"""
import os
import time

import rigcore.common.filestore as _fs

SLOW_S = 300
FRESH_S = 6 * 3600
SUFFIX = ".decision.json"
CLAIMED = SUFFIX + _fs.CLAIMED         # the bridge renames the file while it carries the decision out (rigcore.common.mailbox)


def _file_json(path):
    return _fs.read_json(path, None, dict)


def _pending(path, now):
    body = _file_json(path) or {}
    try:
        since = os.path.getmtime(path)
    except OSError:
        return None
    return {"id": str(body.get("id") or ""), "action": str(body.get("action") or ""), "since": int(since),
            "age_s": max(0, int(now - since)), "slow": now - since >= SLOW_S}


def pending(review_dir, cid, now=None):
    """The decision being carried out for room `cid`, `{id, action, since, age_s, slow}`, or None."""
    now = time.time() if now is None else now
    return (_pending(os.path.join(review_dir, str(cid) + SUFFIX), now)
            or _pending(os.path.join(review_dir, str(cid) + CLAIMED), now))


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
