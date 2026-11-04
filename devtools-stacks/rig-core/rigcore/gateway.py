"""`rigcore.gateway` - the litellm gateway client: `spend_metadata`, `litellm_tiers`,
`gateway_chat_completion`, `lane_missing`, `lane_in_router` (design section 3.1,
docs/research/2026-09-29-rig-core-module-design.md, step 07)."""
import json
import time

import requests

from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.ladder as _ladder


def spend_metadata(caller, room="", task="", project="", rung="", parent="", reader=None):  # a-room-speaks-with-its-own-voice
    """The header that tells the gateway's spend log which of us made a call.

    Measured 2026-09-10: 0 of 65293 rows in `LiteLLM_SpendLogs` said who made the request, and the
    bridge, the panel, the conversation MCP and every room shared one key alias. A room now gets a key
    of its own; the bridge's own calls cannot, so they say their name.

    `x-litellm-spend-logs-metadata` is read into the request's `spend_logs_metadata` by the proxy
    itself (`litellm/proxy/litellm_pre_call_utils.py:998`). Nothing in it is secret - it is a caller's
    name, a room uuid and a task id.
    """
    said = {"caller": str(caller), "via": "header"}
    if room:
        said["room"] = str(room)
    if task:
        said["task"] = str(task)
    # The same four fields a room key's own `spend_logs_metadata` carries, so a bridge room and a
    # panel-dispatched room produce the same row shape and one query answers for both.
    if project:
        said["project"] = str(project)
    # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: the rung of the ladder that put
    # the room on the pay-as-you-go lane (`code>strong>last-chance`), so a spend row says why it was spent.
    if rung:
        said["rung"] = str(rung)[:80]
    # A sub-agent's call names the room that spawned it (`caller: subagent`, `parent: <room>`), so its spend is the room's.
    if parent:
        said["parent"] = str(parent)
    # A reviewer room asks the gateway for a reader (core `reader_bar`): the author's models left out of its chain and the bar a reader must reach
    # (`review.independence.reader_ask`). The gateway reads it from here; a gateway without `reader_bar` only logs it.
    if isinstance(reader, dict) and (reader.get("exclude") or reader.get("min") is not None):
        said["reader"] = {"exclude": [str(m) for m in (reader.get("exclude") or ()) if m], "min": reader.get("min")}
    return {"x-litellm-spend-logs-metadata": json.dumps(said, sort_keys=True)}
def litellm_tiers(url=None, key=None):
    """Alias -> model, whether it is paid, and its daily cap, straight from the proxy. A host script that keeps the gateway key
    in a file of its own (the panel) names the address and the key; the bridge uses its own configuration."""
    key = key if key is not None else _config.LITELLM_KEY
    if not key:
        return []
    try:
        r = requests.get((url if url is not None else _config.LITELLM_URL) + "/model/info",
                         headers={"Authorization": "Bearer " + key}, timeout=25)
        data = (r.json() or {}).get("data") or []
    except Exception as e:
        _common.log("model/info:", str(e)[:140])
        return []
    rows = []
    for m in data:
        lp = m.get("litellm_params") or {}
        model = str(lp.get("model") or "")
        # what a call on this deployment may cost is the planner's word, stamped on the row (`model_info.price_class`, read by `ladder.deployment_class`):
        # never the name of its provider
        cls = _ladder.deployment_class(m.get("model_info"))
        # what the planner measured for this deployment (`model_info.adapt`, written by `model-plan --adapt`: p90 of the recent
        # successful calls) and the per-call timeout it derived - the strong rung's client timeout is built from them (`lane_timeout`)
        adapt = (m.get("model_info") or {}).get("adapt") or {}
        # `price_class`: free | included | priced | unknown. `free`: the class is `free`. `paid`: it is anything else - an included row is a subscription's purse
        # (not free for a money rule) and an unknown one counts as money. Every money guard (the ladder, the heir, the reviewer, an agent's switch, Telegram) reads these.
        rows.append({"alias": m.get("model_name"), "model": model, "price_class": cls, "paid": cls != _ladder.FREE, "free": cls == _ladder.FREE,
                     "budget": lp.get("max_budget"), "period": lp.get("budget_duration"),
                     "weight": lp.get("weight"), "timeout": lp.get("timeout"),
                     "p90": adapt.get("p90") if isinstance(adapt, dict) else None,
                     "p95": adapt.get("p95") if isinstance(adapt, dict) else None})
    rows.sort(key=lambda r: (not r["paid"], r["alias"] or ""))
    return rows
_TIMEOUTS = {}                       # lane -> (read at, seconds): the gateway is asked once a minute, not once per switch
TIMEOUT_CACHE_S = 60.0
def lane_timeout(lane, base=None, rows=None):
    """The client timeout of a call on `lane`, in seconds (`ladder.rung_timeout`): never below `base` (`SDK_LLM_TIMEOUT`), longer where the
    lane's own links are allowed longer (the planner writes a reasoning role's head at its role bound, 2026-10-22: a review or plan head may
    take 300 s, so a client that gave up at the usual 270 s abandoned it). Every lane is read the same way. Never raises."""
    base = float(_config.SDK_LLM_TIMEOUT if base is None else base)
    lane = _ladder.base_lane(lane)
    if not lane:
        return int(base)
    if rows is None:
        kept = _TIMEOUTS.get(lane)
        if kept and time.time() - kept[0] < TIMEOUT_CACHE_S:
            return kept[1]
        try:
            rows = litellm_tiers()
        except Exception:                                           # noqa: BLE001 - the usual timeout stands
            rows = []
        got = _ladder.rung_timeout(rows, lane, base)
        _TIMEOUTS[lane] = (time.time(), got)
        return got
    return _ladder.rung_timeout(rows, lane, base)
def gateway_chat_completion(lane, system_prompt, user_prompt, room=None, task=None,
                            max_tokens=2000, timeout=150, caller="bridge"):
    """ONE chat completion straight through the gateway, on the bridge's own key - the same direct-
    call shape `transcribe()` already uses for `/v1/audio/transcriptions` (`Authorization: Bearer
    LITELLM_KEY`, `spend_metadata`), never a canvas room: `review-static` and `arbiter` are plain
    completion lanes with no tool-calling requirement, so a canvas conversation (its own topic, its
    own tools, its own iteration budget) is not what either needs. Raises on any failure - callers
    decide what "the static reviewer did not answer" means for their own fallback.
    """
    if not _config.LITELLM_KEY or not _config.LITELLM_URL:
        raise RuntimeError("LITELLM_KEY/LITELLM_URL are not set - completion through the gateway is unavailable")
    body = {
        "model": lane,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": max_tokens,
        # no `temperature`: a model that allows only its own refuses the call (`rigcore.split._complete_once`, the head of `lead` 2026-10-26..31)
    }
    headers = dict({"Authorization": "Bearer " + _config.LITELLM_KEY, "Content-Type": "application/json"},
                   **spend_metadata(caller, room=room or "", task=task or ""))
    timeout = lane_timeout(lane, base=timeout)                   # never shorter than the lane's own links may take (a slow reasoning head)
    r = requests.post(_config.LITELLM_URL + "/v1/chat/completions", headers=headers, json=body, timeout=timeout)
    if not r.ok:
        raise RuntimeError("%s -> %s %s" % (lane, r.status_code, r.text[:200]))
    data = r.json() or {}
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("%s: no answer at all" % lane)
    content = ((choices[0].get("message") or {}).get("content") or "").strip()
    if not content:
        raise RuntimeError("%s: empty answer" % lane)
    return content
def lane_missing(detail):
    """Whether this error says the room's lane is absent from the running router right now."""
    low = str(detail or "").lower()
    return any(mark in low for mark in LANE_MISSING_MARKS)
def lane_gone(detail):
    """Whether this error says the MODEL behind the lane no longer exists upstream: a gateway 404 that names its model group
    (`litellm.NotFoundError ... Received Model Group=reasoning ... Nvidia_nimException 404`, room c951260b, 2026-10-11). Not a
    verdict on the conversation (canvas 404s name no model group): the room moves to another lane, the gateway repairs this one."""
    low = str(detail or "").lower()
    return "model group=" in low and "404" in low and "notfound" in low
def lane_in_router(alias):
    """True/False when the proxy answers, None when we cannot tell.

    "Cannot tell" is not "absent": a gateway that will not answer `/model/info` says nothing about
    the lane, and the wait must not end on it - the same rule `claim_stale` and `room_silence` keep.
    """
    if not alias:
        return None
    rows = litellm_tiers()
    if not rows:
        return None
    return any(str(row.get("alias") or "") == alias for row in rows)


SERVED_STALE_AFTER = 6 * 3600


def _served_section(path=None, now=None):
    """The `served` section of usage.json, or {} when the file, the section or a fresh enough copy is missing. Freshness is the snapshot's own
    `written` time, not the file's mtime: `litellm-usage-push` copies the file every 15 minutes, so an old figure would always look new. A snapshot
    with no `written` is no evidence. No evidence is not a match, so the ladder then behaves as it did before this existed."""
    path = path or _config.USAGE_JSON
    try:
        with open(path, encoding="utf-8") as fh:
            snap = json.load(fh)
        written = float(snap["written"])
    except (OSError, ValueError, TypeError, KeyError):
        return {}
    if (time.time() if now is None else now) - written > SERVED_STALE_AFTER:
        return {}
    section = snap.get("served")
    return section if isinstance(section, dict) else {}


def lane_served(path=None, now=None):
    """{lane: the model family that served most of its successful calls in the last 24 h}, from the `served` section of usage.json
    (`model-usage-json` writes it from the gateway's spend log, via `lane_served.py`). Only a lane that counts as served by that model (`serves`:
    the planner's own thresholds for enough calls and enough share, decided where the figure is made) is in it: a lane's top model over a handful
    of calls is not what serves it. {} without fresh evidence (`_served_section`)."""
    day = _served_section(path, now).get("day") or {}
    if not isinstance(day, dict):
        return {}
    return {str(lane): str(row.get("dominant")) for lane, row in day.items()
            if isinstance(row, dict) and row.get("dominant") and row.get("serves") is True}


def room_served_family(counts, path=None, now=None):
    """The family of the model that answered most of one room's calls (`counts`: {model: successful calls}, the room's own record), named with the
    snapshot's `families`, or '' when no model answered the share the snapshot calls dominant, or the name is not one it knows, or there is no
    fresh snapshot. The room's own record says which model it failed on better than a lane's 24 h figure does."""
    section = _served_section(path, now)
    try:
        share = float(section.get("min_share"))
    except (TypeError, ValueError):
        return ""
    families = section.get("families")
    return _ladder.room_family(counts, families if isinstance(families, dict) else {}, share)


# -- table this module reads, moved here from bridge.py
LANE_MISSING_MARKS = ("proxymodelnotfounderror", "invalid model name passed in model",
                      "there are no healthy deployments for this model")
__all__ = ['gateway_chat_completion', 'lane_gone', 'lane_in_router', 'lane_missing', 'lane_served', 'lane_timeout', 'litellm_tiers', 'room_served_family', 'spend_metadata', 'LANE_MISSING_MARKS']
