"""`rigcore.audit.canvasapi` - The audit's calls: to the canvas (a room, its events, its deletion) and to the panel (the one gate every start and resume obeys), and what they answer.

`room_error_event` and `error_classification` read what canvas already wrote on a room's last event, `room_errors` every error of the room, grouped; `settled` watches a room a moment after it was told to run, because
the panel's `ok` means canvas accepted the call, not that the room runs."""
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request

import rigcore.common.lastevent as _last
import rigcore.common.roomerrors as _errors
import rigcore.audit.config as _config
import rigcore.audit.notices as _notices


def panel_headers():
    """Content type plus the panel's token. An empty token is left empty: the panel says what is wrong."""
    headers = {"Content-Type": "application/json"}
    try:
        said = io.open(_config.PANEL_TOKEN_FILE, encoding="utf-8").read().strip()
    except OSError as error:
        _notices.say("  [!!] cannot read %s (%s) - the panel will refuse this write"
            % (_config.PANEL_TOKEN_FILE, error.__class__.__name__))
        said = ""
    if said:
        headers["X-Panel-Token"] = said
    return headers


def call(url, method="GET", body=None, timeout=120):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method,
                                     headers=(panel_headers() if url.startswith(_config.PANEL)
                                              else {"Content-Type": "application/json"}))
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read().decode()
    return json.loads(raw) if raw.strip() else {}


def delete_room(cid):
    """DELETE a conversation, stopping it first (stop-before-remove, 2026-10-14): a room that is deleted while it still runs loses its
    directory under it. The interrupt is best effort - a finished or unreachable room has nothing to stop."""
    try:
        call(_config.CANVAS + "/api/conversations/%s/interrupt" % cid, "POST", {}, timeout=60)
    except Exception:                                             # noqa: BLE001
        pass
    return call(_config.CANVAS + "/api/conversations/" + cid, "DELETE")


def fetch_room(cid):
    """One room's own record, or `None` if canvas no longer has it - a 404 here is data, not a fault.

    Re-raises anything else: an outage or a bad response should not be read as "this room is gone".
    """
    try:
        return call(_config.CANVAS + "/api/conversations/" + cid)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def settled(cid, seconds=20, step=2):
    """What the room's status really is a moment after it was told to run.

    The panel answering `ok` means canvas accepted `POST /api/conversations/<cid>/run`, not that the
    room is running. Measured 2026-09-15 on `7e5d05e0`: `running` at 18:00:18.704, `error` again at
    18:00:19.012 - 308 ms - and the "resumed off hold" line had already been printed and announced.
    So: watch it until it leaves `error`/`stuck`, and if it goes straight back, return that instead.
    A read that fails is skipped rather than treated as a verdict; `"gone"` means canvas 404ed the room.
    """
    deadline = time.time() + seconds
    status, started = None, False
    while time.time() < deadline:
        time.sleep(step)
        try:
            room = fetch_room(cid)
        except Exception:                                          # noqa: BLE001 - one bad read is not an answer
            continue
        if room is None:
            return "gone"
        status = room.get("execution_status")
        if status in ("error", "stuck"):
            if started:
                return status                                      # it started and fell straight back
        else:
            started = True
    return status


def panel_reason(error):
    """What the panel actually said - `str()` on an `HTTPError` is only the status line.

    `review-server`'s `run` handler has four separate refusals that all answer 409 (review-server:8205,
    8209, 8211, 8214) and the body is the only thing that tells them apart. Measured 2026-09-15 18:00:19
    UTC, this file logged `[!!] 7e5d05e0 not resumed: HTTP Error 409: Conflict` for a refusal whose body
    read `a room in state 'running' is not resumed` - the one fact that would have explained it.
    """
    if isinstance(error, urllib.error.HTTPError):
        try:
            said = json.loads(error.read().decode() or "{}")
        except Exception:                                          # noqa: BLE001 - not every body is json
            said = {}
        why = str(said.get("error") or "").strip() if isinstance(said, dict) else ""
        return ("%s - %s" % (error, why)) if why else str(error)
    return str(error)


def panel_admits(cid):
    """(True, "") when the panel's gate - the one every start and resume obeys (`admit_room` in review-server) - lets
    this room work now, else (False, why). Asked before waking a room straight through the canvas."""
    body = json.dumps({"action": "admit", "cid": cid}).encode()
    request = urllib.request.Request(_config.PANEL + "/api/dash/room", data=body, method="POST", headers=panel_headers())
    try:
        with urllib.request.urlopen(request, timeout=60):
            return True, ""
    except Exception as error:                                    # noqa: BLE001
        return False, panel_reason(error)[:160]


def room_error_event(cid):
    """The room's last meaningful event (state updates and hooks skipped, `rigcore.common.lastevent`) when it *is* the error.

    A later event (an `ActionEvent`, say) means the room moved past it on its own and there is nothing left to read.
    `None` when the read failed, which every caller treats as "no verdict" rather than as a verdict of its own.
    """
    try:
        got = call(_config.CANVAS + "/api/conversations/%s/events/search?limit=20&sort_order=TIMESTAMP_DESC"
                   % cid, timeout=60)
    except Exception as error:                                    # noqa: BLE001
        _notices.say("  [!!] %s: could not read its error classification: %s" % (cid[:8], str(error)[:80]))
        return None
    return _last.last_error_event(got.get("items") if isinstance(got, dict) else got)


ERROR_PAGES = 60                                                   # 100 events a page: a room past 6000 events is read to there and reported as `truncated`


def room_errors(cid, pages=None):
    """Every error of the room (the first `pages` pages of its log, `ERROR_PAGES` by default), grouped and counted (`rigcore.common.roomerrors.summarise`);
    `None` when it could not be read.

    `room_error_event` above answers how the room ENDED and is what every decision reads; this answers what went wrong along the way (the five rejected
    tool calls before a step limit). The canvas ignores `kind__eq` (measured: tests/test_fetch_events.py), so the whole log is paged oldest first and the two
    error kinds are kept as it goes - a 2700-event room is 28 calls. A read that fails part way is `None`, never a partial count passed off as the whole;
    a log longer than the cap is `truncated: true`."""
    cap = ERROR_PAGES if pages is None else pages
    events, page, truncated = [], None, False
    for number in range(cap):
        query = "/api/conversations/%s/events/search?sort_order=TIMESTAMP&limit=100" % cid
        if page:
            query += "&page_id=" + urllib.parse.quote(str(page))
        try:
            got = call(_config.CANVAS + query, timeout=60)
        except Exception as error:                                # noqa: BLE001
            _notices.say("  [!!] %s: could not read its errors: %s" % (cid[:8], str(error)[:80]))
            return None
        events += [event for event in (got.get("items") or []) if isinstance(event, dict) and event.get("kind") in _errors.ERROR_KINDS]
        page = got.get("next_page_id")
        if not page:
            break
        truncated = number == cap - 1
    summary = _errors.summarise(events)
    summary["truncated"] = truncated
    return summary


def error_classification(cid):
    """The verdict canvas already wrote on its own last event, if that event is a `ConversationErrorEvent`.

    Canvas classifies every error it raises - `classification: {kind, retryable, user_action}` - and
    nothing in this file read that field before this (grep for `retryable`/`classification` here was
    zero hits: overseer-opus-2026-09-13). Read the same way `studio-bridge/bridge.py`'s
    `resume_hopeless`/`fatal_stop` already do: the most recent event, and only if that event *is* the
    error - a later event (an `ActionEvent`, say) means the room moved past it on its own and there is
    nothing left to classify.

    Returns the `classification` dict, or `None` when the room did not end on an error, or when the
    read itself failed - both cases fall back to the caller's pre-existing behaviour.
    """
    event = room_error_event(cid)
    mark = event.get("classification") if isinstance(event, dict) else None
    return mark if isinstance(mark, dict) else None


def final_words(cid):
    """The room's own closing text, from the endpoint the canvas has for it."""
    try:
        answer = call(_config.CANVAS + "/api/conversations/%s/agent_final_response" % cid, timeout=60)
        return str(answer.get("response") or "")[:600]
    except Exception:                                             # noqa: BLE001
        return ""


# The gateway's "this lane is not in the router" texts, copied from `studio-bridge/bridge.py`'s
# `LANE_MISSING_MARKS` rather than invented - they were calibrated there against real failures. Note
# what is deliberately absent: "no deployments available for selected model" is an `LLMRateLimitError`,
# a provider-set cooldown that can run for days, and bridge.py sends it to `QUOTA_MARKS` because the
# answer there is to change model, not to wait. A room that fell on that keeps today's behaviour.
LANE_MISSING_MARKS = ("proxymodelnotfounderror", "invalid model name passed in model",
                      "there are no healthy deployments for this model")


def lane_outage_error(cid):
    """True when the room's last error was the router being short of a lane, rather than the room's own.

    One extra read of the same event `error_classification()` looks at, and only for rooms canvas has
    already called `retryable: false` - a small set, and the cost of not asking is a room nothing ever
    retries.
    """
    event = room_error_event(cid)
    detail = str((event or {}).get("detail") or "").lower()
    return any(mark in detail for mark in LANE_MISSING_MARKS)


__all__ = ['ERROR_PAGES', 'LANE_MISSING_MARKS', 'call', 'delete_room', 'error_classification', 'fetch_room', 'final_words', 'lane_outage_error', 'room_error_event', 'room_errors', 'panel_admits', 'panel_headers', 'panel_reason', 'settled']
