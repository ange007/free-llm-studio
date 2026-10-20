"""Whether a room's `error` end was the gateway's fault or the project's - shared by `canvas-lane-follow`
(auto-resuming a room held on an infra fault) and `rig-autodispatch` (the item-3 failure breaker), so the
same room gets the same answer in both places. Installed to `/usr/local/lib/free-llm/infra_fault.py`,
imported the same way `room_keys`/`rig_origin` already are (`sys.path.insert(0, "/usr/local/lib/free-
llm")`) - see `review-server`'s own import of those for the pattern this copies.

rig-host-2026-09-28-a-gateway-restart-kills-the-rooms-it-was-serving. Measured 2026-09-28: room
40b95573 (vicus-web-50) ended `error` at 18:35:26 UTC on a `ConversationErrorEvent`
`LLMServiceUnavailableError` - "Litellm_proxyException - Connection error"; room 0f9df87c (poster-gen-01)
ended `error` at 17:18:03 UTC on `LLMServiceUnavailableError` (a Gemini 503, "high demand") after 3.7 h and
859 events. Both then held their whole project in `rig-autodispatch` ("room X there ended in error and
nothing has resolved it yet") until a person resumed them by hand via `/api/dash/room` `action: run` - and
both counted as "bad" toward `rig-autodispatch`'s failure breaker, which tripped on one real failure plus
these two false ones.

This makes its own call from the event's own `code`/`detail` fields, rather than trusting canvas's own
`classification.retryable` on the event - the mechanism `room-outcome-audit`'s `resume_transient()` already
uses. The two are independent on purpose: the codes named below are the operator's own list of infra
symptoms, and a caller that wants "is this a fault of the kind these two rooms were" should get the same
answer whether or not canvas's own classifier agrees.
"""
import calendar
import json
import re
import sys
import time
import urllib.request

if "/usr/local/lib/free-llm" not in sys.path:
    sys.path.append("/usr/local/lib/free-llm")                    # appended: a checkout's own rigcore still wins
from rigcore.common import lastevent as _last                       # the one reader of a room's last event

CANVAS = "http://localhost:8000"

# The operator's own list, 2026-09-28 - an error this specific is the gateway's fault, not the project's.
# Matched against the event's `code` (case-insensitively, so `LLMServiceUnavailableError` and a lowercase
# variant both hit) and, for the marker strings, against `code + " " + detail` together, since "503"/"429"
# and "connection error" show up in `detail` rather than in `code` on this canvas build.
# 2026-10-10: the rig's own plumbing too - a room key the gateway refused (minted, rotated or revoked by the rig),
# a call that timed out, a gateway 502/504, and a condenser whose summary call failed (the condenser ran with no
# key on 2026-10-07): 17 rooms ended `error` on these and none was resumed, because none was on this list.
INFRA_CODES = ("llmserviceunavailableerror", "llmtimeouterror", "apiconnectionerror", "ratelimit",
               "llmauthenticationerror", "timeouterror")
INFRA_MARKERS = ("connection error", "apiconnectionerror", "midstreamfallbackerror", "503", "429", "502", "504", "bad gateway", "summarization llm call failed")


# rig-host-2026-10-11-an-interrupted-room-with-no-error-event-is-never-resumed. A planned gateway restart can
# interrupt a room mid-step; the canvas then ends it `error` with an InterruptEvent and no error event (daa18ab8
# 22:53 UTC, gateway restarted 22:46:51). Such a room is the gateway's fault when the interrupt falls inside the
# window of a recorded restart. The record is `gateway-restarts.json` beside guard.json: `litellm-reload --publish`
# (the unit's ExecStartPre, so every start, whoever asked) appends the time, and it syncs to 109 with the guard.
RESTARTS_FILE = "/mnt/mega/free-llm/devtools-stacks/litellm/gateway-restarts.json"
RESTART_BEFORE = 600       # the stop (and the drain before it) comes a little before the start the record holds
RESTART_AFTER = 1800       # a room whose call was cut still has to fail its retries before it ends `error`
NOISE_KINDS = _last.NOISE_KINDS

# rig-host-2026-10-11-a-room-keeps-ending-on-a-lane-fault-nothing-moves. Two room ends measured 2026-10-11 on 109 are
# faults of ONE lane, which a resume on the same lane repeats:
#   daa18ab8 (on `strong`) `LLMRateLimitError: 429 "You exceeded your current quota, please check your plan and billing
#   details"` - a provider's allowance is spent, not a minute's limit (`INFRA_MARKERS` already said "429", but the resume went
#   back to the same exhausted head, up to INFRA_RESUME_LIMIT times);
#   c951260b `litellm.NotFoundError: 404 "Received Model Group=reasoning ... Nvidia_nimException 404"` - the model behind the
#   lane was removed upstream. No marker named it, so the room was never resumed at all.
# A gateway 404 names its model group (or a model that does not exist); a 404 for a missing conversation comes from the canvas
# and names neither, so it stays the project's.
GONE_RE = re.compile(r"notfounderror.{0,400}?(model group|model[_ ]not[_ ]found|model\b.{0,40}(does not exist|not found))|"
                     r"received model group.{0,400}?\b404\b", re.I | re.S)
GROUP_RE = re.compile(r"model group=([\w.\-]+)", re.I)
# The wording providers use for an allowance that is spent (no window named): the per-minute form of the same sentence names
# a window ("per minute", "retry in 12s"), which is a wait and not a spent allowance. Same rule as quota_gate.learn_balance.
SPENT_RE = re.compile(r"exceeded your current quota|insufficient[ _]quota|insufficient[ _](balance|credit|funds)|out of credits", re.I)
WAIT_RE = re.compile(r"per[ _-]?min(ute)?\b|retry[ _-]?(in|after|delay)|try again in|PerMinute", re.I)


def restart_times(path=None):
    """Epoch seconds of the recorded gateway restarts; `[]` when the record is missing or unreadable - which must
    read as "no restart known", never as "one happened"."""
    try:
        with open(path or RESTARTS_FILE, encoding="utf-8") as fh:
            got = json.load(fh)
        return [float(t) for t in (got.get("at") if isinstance(got, dict) else got) or []]
    except Exception:                                              # noqa: BLE001
        return []


def _epoch(stamp):
    """A canvas event timestamp (naive, UTC) as epoch seconds; `None` when unreadable."""
    try:
        return calendar.timegm(time.strptime(str(stamp).split(".")[0].replace("Z", ""), "%Y-%m-%dT%H:%M:%S"))
    except Exception:                                              # noqa: BLE001
        return None


def interrupted_by_restart(events, restarts):
    """True when the room's newest events (newest first) end on an InterruptEvent - or on nothing but state noise -
    that falls inside the window of one of `restarts`. A person's stop is also an InterruptEvent; the caller
    checks that separately (canvas-lane-follow's `_person_stopped_around`)."""
    meaningful = [e for e in events or [] if isinstance(e, dict)
                  and str(e.get("kind") or "").lower() not in NOISE_KINDS]
    if meaningful and str(meaningful[0].get("kind")) != "InterruptEvent":
        return False                                               # the room moved on after it
    at = _epoch((meaningful or events or [{}])[0].get("timestamp"))
    if at is None:
        return False
    return any(when - RESTART_BEFORE <= at <= when + RESTART_AFTER for when in restarts or [])


def recent_events(cid, canvas=CANVAS, timeout=25):
    """The room's newest 30 events, newest first; `[]` on any read failure."""
    try:
        request = urllib.request.Request(
            canvas + "/api/conversations/%s/events/search?limit=30&sort_order=TIMESTAMP_DESC" % cid)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            got = json.loads(response.read().decode() or "{}")
    except Exception:                                              # noqa: BLE001 - unread, not "not a fault"
        return []
    items = got.get("items") if isinstance(got, dict) else got
    return [e for e in items or [] if isinstance(e, dict)]


def last_error_event(cid, canvas=CANVAS, timeout=25):
    """The room's last meaningful event (`rigcore.common.lastevent`) when it *is* a `ConversationErrorEvent`; `None` on any
    read failure or when the room did not end on an error. Every caller here must treat that as "not a known infra fault",
    never as "is one" - an unread cause must not be the thing that lets an auto-resume, or a breaker exemption fire."""
    return _last.last_error_event(recent_events(cid, canvas=canvas, timeout=timeout))


def classify(event):
    """(is_infra_fault, code) for a `ConversationErrorEvent` already in hand - never fetches anything
    itself, so a caller that already has the event (or a test building one) never pays for, or has to
    fake, a second read."""
    if not isinstance(event, dict):
        return False, ""
    code = str(event.get("code") or "")
    detail = str(event.get("detail") or "")
    haystack = (code + " " + detail).lower()
    if any(marker in code.lower() for marker in INFRA_CODES):
        return True, code
    if any(marker in haystack for marker in INFRA_MARKERS):
        return True, code
    if GONE_RE.search(code + " " + detail):
        return True, code or "model-gone"                      # the lane's model was removed: repaired, then resumed
    return False, code


def lane_fault(event):
    """`"spent"` (a provider's allowance is exhausted), `"gone"` (the model behind the lane no longer exists) or `""` for a
    `ConversationErrorEvent` that is neither - the two faults a resume on the SAME lane cannot cure, so the caller waits for the
    lane's head to change (or moves the room) instead of resuming into it."""
    if not isinstance(event, dict):
        return ""
    text = "%s %s" % (event.get("code") or "", event.get("detail") or "")
    if GONE_RE.search(text):
        return "gone"
    if SPENT_RE.search(text) and not WAIT_RE.search(text):
        return "spent"
    return ""


def lane_of_fault(event):
    """The lane a gateway 404 names (`Model Group=<lane>`), else `""`."""
    found = GROUP_RE.search("%s %s" % ((event or {}).get("code") or "", (event or {}).get("detail") or ""))
    return found.group(1) if found else ""


def infra_fault(cid, canvas=CANVAS, timeout=25, restarts=None):
    """(is_infra_fault, code) for `cid`'s last event, fetching it. `False` on any read failure or a room
    that did not end on an error - see `last_error_event()`. A room that ended on an interrupt inside a
    recorded gateway restart's window answers `(True, "interrupted-by-restart")`."""
    events = recent_events(cid, canvas=canvas, timeout=timeout)
    error = _last.last_error_event(events)
    if error:
        return classify(error)
    if interrupted_by_restart(events, restart_times() if restarts is None else restarts):
        return True, "interrupted-by-restart"
    return False, ""
