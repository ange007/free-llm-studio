"""`rigcore.mechtrail` - every rig mechanism shipped 2026-11-19/20 leaves a measurable trail (owner, 2026-11-20).

A before/after measurement (2026-11-23, 2026-11-27) must tell "the mechanism did not fire" from "it fired and nothing recorded it". The first
measurement found no trace in the goal records, the notices or `actions.log` for the paid-consent cards, the same-end escalation, the rig-green
newest room held for merge, whole first, the front-matter auto-commit and the cut-depth-1 park. When one of them fires, `fire` does two things
and never changes what the mechanism does:

  * stamps the room's goal record, `mech_<name>`: `{at, detail, n}` (`n` counts the firings; `key` is the caller's `once` - what makes a repeated read
    of one fact a single firing, e.g. the head a held branch was measured on);
  * writes ONE line in the panel's actions log (`review-server.note_action`): `<time> mech <name> <room or project/task> -> <detail>`. The panel
    process sets `SINK` to its own writer; every other process (the bridge's container holds no actions log, rig-autodispatch is a separate process)
    asks the panel's door `POST /api/dash/mech`. A panel that does not answer leaves the line in the process's own journal (`_common.log`).

A mechanism with no room yet (whole first, decided before any room opens) is logged with `cid=""` and a `project/task` target: the report joins it to
the task's first room afterwards. A mechanism whose own fields already state its firing (`stuck_switch`, `outcome_quote_deferred`) passes
`stamp=False`: it adds only the line. `rig/rig-mech-report` (installed as `rig-mech-report` on CT 109) counts both sources."""
import json
import os
import time
import urllib.request
from datetime import datetime, timezone

from rigcore import common as _common
import rigcore.common.config as _config
from rigcore import records as _records

KEY = "mech_"
DOOR = "/api/dash/mech"
# the one list: a name the panel's door accepts, a field the report reads (`mech_<name>`)
PAID_CONSENT_RAISED, PAID_CONSENT_YES, PAID_CONSENT_NO = "paid_consent_raised", "paid_consent_yes", "paid_consent_no"
PAID_CONSENT_TIMEOUT, PAID_CONSENT_UNSENT = "paid_consent_timeout", "paid_consent_unsent"
SAME_END, READY_HELD, WHOLE_FIRST = "same_end", "ready_held", "whole_first"
FRONT_MATTER_COMMIT, CUT_DEPTH_PARK = "front_matter_commit", "cut_depth_park"
STUCK_SWITCH, EVIDENCE_DONE = "stuck_switch", "evidence_done"
NAMES = (PAID_CONSENT_RAISED, PAID_CONSENT_YES, PAID_CONSENT_NO, PAID_CONSENT_TIMEOUT, PAID_CONSENT_UNSENT, SAME_END, READY_HELD, WHOLE_FIRST,
         FRONT_MATTER_COMMIT, CUT_DEPTH_PARK, STUCK_SWITCH, EVIDENCE_DONE)
WHAT_PREFIX = "mech "
DETAIL_MAX = 200
SINK = None                        # `fn(what, target, result)`: the panel process's own `note_action`
DOOR_TIMEOUT_S = 3
HOST_TOKEN_FILE = "/var/lib/review-server/panel-token"
HOST_PANEL = "http://127.0.0.1:8099"       # where a host script finds the panel (rig-autodispatch's own default)


def mech_field(name):
    """The goal-record field of mechanism `name`."""
    return KEY + name


def _stamp_value(old, detail, once, now):
    old = old if isinstance(old, dict) else {}
    value = {"at": datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "detail": str(detail or "")[:DETAIL_MAX],
             "n": int(old.get("n") or 0) + 1}
    if once:
        value["key"] = str(once)[:80]
    return value


def stamp(cid, name, detail="", once="", now=None):
    """Put `mech_<name>` on the goal record of room `cid`. True when this is a new firing; False when `once` names the firing the record already holds;
    None when nothing could be written - the room has no record (none is created for it) or the write failed. Never raises."""
    now = time.time() if now is None else float(now)
    seen = {"new": False}
    try:
        if not cid or not os.path.exists(_records.goal_path(cid)):
            return None

        def put(row):
            old = row.get(mech_field(name))
            if once and isinstance(old, dict) and old.get("key") == str(once)[:80]:
                return row
            row[mech_field(name)] = _stamp_value(old, detail, once, now)
            seen["new"] = True
            return row
        if _records.update_goal(cid, put, light=True) is None:
            return None
    except Exception as error:                                       # noqa: BLE001 - a trail never stops the mechanism
        _common.log("mech:", "%s: %s not stamped: %s" % (str(cid)[:8], name, str(error)[:100]))
        return None
    return seen["new"]


def _mech_panel_door():
    """`(url, token)` of the panel's door for this process: the bridge's `PANEL_BASE_URL` and mounted token, or the host's own."""
    url = (_config.PANEL_BASE_URL or _config.rig_setting("PANEL_URL", "") or HOST_PANEL).rstrip("/")
    for path in (_config.PANEL_TOKEN_FILE, HOST_TOKEN_FILE):
        try:
            with open(path, encoding="utf-8") as handle:
                token = handle.read().strip()
        except OSError:
            continue
        if token:
            return url, token
    return url, ""


def _mech_post(body):
    if os.environ.get("PYTEST_CURRENT_TEST"):
        raise OSError("a test run never writes the live panel's actions log")
    url, token = _mech_panel_door()
    if not (url and token):
        raise OSError("no panel address or token")
    request = urllib.request.Request(url + DOOR, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "X-Panel-Token": token, "User-Agent": "rigcore-mechtrail"})
    with urllib.request.urlopen(request, timeout=DOOR_TIMEOUT_S) as answer:
        if answer.status >= 300:
            raise OSError("the panel answered %s" % answer.status)


def mech_line(name, target, detail="", post=None):
    """The one actions-log line of a firing. In the panel process the sink writes it; elsewhere the panel's door does (`post`, for a test); when neither
    can, it is in this process's journal. Never raises."""
    target, detail = str(target or "-")[:80], " ".join(str(detail or "").split())[:DETAIL_MAX]
    try:
        if SINK is not None:
            SINK(WHAT_PREFIX + name, target, detail)
        else:
            (post or _mech_post)({"name": name, "target": target, "detail": detail})
        return True
    except Exception as error:                                       # noqa: BLE001 - the stamp stands; the journal keeps the line
        _common.log("mech:", "%s %s -> %s (the panel's actions log was not written: %s)" % (name, target, detail, str(error)[:80]))
        return False


def fire(name, cid="", detail="", target="", once="", stamp_record=True, log=True, now=None, post=None):
    """A mechanism fired: stamp room `cid`'s record (unless `stamp_record` is False: its own fields say so already) and write the actions-log line (unless
    `log` is False: the line was written where the decision was made). `target` names what the line is about when there is no room (`project/task`).
    `once`: a key that makes a repeated reading of one fact one firing - a second call with the same key writes neither. A room with no record still gets
    its line. True when a firing was recorded."""
    if name not in NAMES:
        raise ValueError("unknown mechanism %r" % name)
    if cid and stamp_record and stamp(cid, name, detail, once, now) is False:
        return False
    if log:
        mech_line(name, str(cid)[:8] if cid else target, detail, post=post)
    return True


def plan_says_whole_first(directory, task):
    """The sentence of the plan record `<directory>/<task>.plan.json` when it routes the task whole first (the dispatcher's own record, `status` whole_first,
    or a scout's, whose `why` names it), else "": what a room's start reads to record that it opened on a whole-first decision."""
    try:
        with open(os.path.join(directory, "%s.plan.json" % "".join(c if c.isalnum() or c in "_.-" else "_" for c in str(task))), encoding="utf-8") as handle:
            record = json.load(handle)
    except (OSError, ValueError):
        return ""
    if not isinstance(record, dict):
        return ""
    why = str(record.get("why") or record.get("route_why") or "")
    return why[:160] if record.get("status") == WHOLE_FIRST or "whole first:" in why else ""


__all__ = ["CUT_DEPTH_PARK", "DOOR", "EVIDENCE_DONE", "FRONT_MATTER_COMMIT", "KEY", "NAMES", "PAID_CONSENT_NO", "PAID_CONSENT_RAISED", "PAID_CONSENT_TIMEOUT",
           "PAID_CONSENT_UNSENT", "PAID_CONSENT_YES", "READY_HELD", "SAME_END", "SINK", "STUCK_SWITCH", "WHAT_PREFIX", "WHOLE_FIRST", "fire", "mech_field", "mech_line", "plan_says_whole_first", "stamp"]
