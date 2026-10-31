"""`rigcore.dispatcher.panelio` - what the dispatcher asks the panel and reads from the panel's own records: its API, the dispatch and run POSTs and
how a refusal is classified, the actions log (when something was last dispatched, which tasks a room was just made for), the room audit, the
gateway's lane pause and the room-failure log.
"""
import calendar
import io
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request

import rigcore.common.lanepause as _lanepause
import rigcore.dispatcher.explain as _explain
import rigcore.dispatcher.knobs as _knobs


def recommended_attempts():
    """`{task: cid}` of the attempt the panel recommends per task (`/api/tasks`), the bridge's own source; {} when the panel does not
    answer: the check then disqualifies nothing, as in the bridge."""
    try:
        return {c["task"]: c["cid"] for c in panel_get("/api/tasks", timeout=60) if c.get("task") and c.get("cid")}
    except Exception as error:                                       # noqa: BLE001
        _explain.say_line("  the panel's recommended attempts not read: %s" % str(error)[:80])
        return {}


def panel_get(path, timeout=90):
    request = urllib.request.Request(_knobs.PANEL + path, headers={"User-Agent": _knobs.USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        return json.loads(answer.read().decode("utf-8"))


def dispatch(project, task, token, timeout=180):
    """POST the panel's own dispatch action. Returns (ok, payload_or_reason, http_status) - `http_status`
    is the endpoint's own answer (whatever shape the body took) or None when the failure happened
    before any response came back at all (a dropped connection, a timeout). `classify_dispatch_failure()`
    reads that status first, because it is the one fact about a failed attempt that cannot be reworded
    by whatever error text happened to come back with it."""
    body = json.dumps({"action": "dispatch", "task": task, "project": project}).encode("utf-8")
    request = urllib.request.Request(
        _knobs.PANEL + "/api/dash/task", data=body, method="POST",
        headers={"Content-Type": "application/json", "X-Panel-Token": token,
                 "User-Agent": _knobs.USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return True, json.loads(answer.read().decode("utf-8")), answer.status
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", "replace")[:400]
        try:
            said = json.loads(raw)
            reason = Refusal(str(said.get("error") or raw))
            reason.code = str(said.get("code") or "")
            return False, reason, error.code
        except ValueError:
            return False, "HTTP %s: %s" % (error.code, raw), error.code
    except Exception as error:                                         # noqa: BLE001
        return False, str(error)[:200], None


def panel_run(cid, token, timeout=240):
    """POST the panel's `run` of an existing room: (ok, payload_or_reason, http_status) like `dispatch`. The panel asks the
    start gate (`places.admit`, the room as `replaces`), so a refusal for full lanes arrives here as a reason."""
    request = urllib.request.Request(
        _knobs.PANEL + "/api/dash/room", data=json.dumps({"action": "run", "cid": cid}).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "X-Panel-Token": token, "User-Agent": _knobs.USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            said = json.loads(answer.read().decode("utf-8") or "{}")
            return bool(said.get("ok")), said.get("error") or said, answer.status
    except urllib.error.HTTPError as error:
        return False, error.read().decode("utf-8", "replace")[:300], error.code
    except Exception as error:                                         # noqa: BLE001
        return False, str(error)[:200], None


def serve_owner_starts(token, timeout=240):
    """The owner's starts that met a full rig (`common.ownerstarts`), served first, in press order: each is POSTed back to its own door with
    `queued: <id>` (the door judges it as the person who pressed). Stops at the first one the lanes still refuse (`full`): the rest wait behind
    it. `(served, waiting, lines)`: how many started or were settled, how many still wait, one journal line each. The queue unread is `(0, 0, [why])`
    - the dispatcher's own picks are not held back by a panel that does not answer."""
    try:
        entries = panel_get("/api/dash/owner-starts", timeout=60).get("queued") or []
    except Exception as error:                                       # noqa: BLE001
        return 0, 0, ["owner starts not read: %s" % str(error)[:120]]
    served, lines = 0, []
    if entries and not token:
        return 0, len(entries), ["owner starts: %d waiting, but there is no panel token to serve them with" % len(entries)]
    for left, entry in enumerate(entries):
        what = "%s %s" % (entry.get("action") or "?", str(entry.get("cid") or "")[:8] or "%s/%s" % (entry.get("project"), entry.get("task")))
        body = dict(entry.get("body") or {}, queued=entry.get("id"))
        if str(body.get("action") or "") in ("dispatch",) and not body.get("override"):
            body["override"] = "owner"                               # the owner's start goes ahead of the fix rounds waiting for a lane (`places.admit` `owner`)
        request = urllib.request.Request(_knobs.PANEL + str(entry.get("path") or ""), data=json.dumps(body).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json", "X-Panel-Token": token, "User-Agent": _knobs.USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as answer:
                said, status = json.loads(answer.read().decode("utf-8") or "{}"), answer.status
        except urllib.error.HTTPError as error:
            try:
                said = json.loads(error.read().decode("utf-8", "replace") or "{}")
            except ValueError:
                said = {}
            status = error.code
        except Exception as error:                                   # noqa: BLE001 - not answered: it stays queued, tried next pass
            return served, len(entries) - left, lines + ["owner start %s: the panel did not answer (%s) - it stays first" % (what, str(error)[:100])]
        if said.get("queued") and status == 409:
            return served, len(entries) - left, lines + ["owner start %s: every lane still taken - it is next (%d waiting)" % (what, len(entries) - left)]
        if status in (401, 403) or status >= 500:                     # the door never saw it (a token, a panel error): it stays queued
            return served, len(entries) - left, lines + ["owner start %s: the panel did not take it (HTTP %s) - it stays first" % (what, status)]
        served += 1
        lines.append("owner start %s: %s" % (what, "started" if said.get("ok") else "refused by its door: %s" % str(said.get("error") or status)[:160]))
    return served, 0, lines


def maybe_enable_pilot_canary(project, cid):
    """Best-effort `pilot-room-flag <cid> on --trim --cache` for a freshly dispatched canary room.

    Returns a one-line status string to `say_line()`, or "" when `project` is not in
    `PILOT_CANARY_PROJECTS` (the ordinary case for every project but the canary). Never raises: a
    missing or broken flag binary must not turn an already-successful dispatch into a failed run - the
    room still opens either way, just without the pilot flag, and the next tick tries the next room.

    Rollback, one command, no redeploy: `mv /usr/local/bin/rig-autodispatch.bak-pie-js-pilot-canary
    /usr/local/bin/rig-autodispatch` restores the file this function was added to. A lighter-weight
    toggle that needs no file restore at all: set `PILOT_CANARY_PROJECTS=` (empty) in this service's
    environment and it stops flagging any project, next tick - the flag it already wrote on earlier
    rooms is untouched either way, since `pilot-room-flag <cid> off` is what undoes one room, not this.
    """
    if not cid or project not in _knobs.PILOT_CANARY_PROJECTS:
        return ""
    try:
        result = subprocess.run([_knobs.PILOT_ROOM_FLAG_BIN, cid, "on", "--trim", "--cache"],
                                capture_output=True, text=True, timeout=15)
    except Exception as error:                                         # noqa: BLE001
        return "pilot canary: could not run %s: %s" % (_knobs.PILOT_ROOM_FLAG_BIN, str(error)[:200])
    if result.returncode != 0:
        return "pilot canary: %s exited %d: %s" % (
            _knobs.PILOT_ROOM_FLAG_BIN, result.returncode, (result.stderr or result.stdout or "").strip()[:200])
    return "pilot canary: trim+cache on for room %s (%s)" % (cid[:8], project)


# The panel's words for a project whose places are taken (`admit_room`, review-server): transient occupancy, not a fault of the project.
OCCUPIED_REFUSAL = re.compile(r"already working in")

# The machine codes the panel's start gate answers with (`places.admit`) when the places are taken: `fix_first` (the lane is kept for a
# waiting fix round), `full`, `limit`, `unsafe`, `on_it`, and `working` (`rigcore.panel.working`: a room is working on this very task). Each
# clears by itself and says nothing about the project: `working` used to back the whole project off 30 min (2026-10-20 22:17, pie-js).
OCCUPIED_CODES = ("fix_first", "full", "limit", "unsafe", "on_it", "working")


class Refusal(str):
    """The endpoint's `error` text, carrying its machine `code` (empty when it gave none): the text may be reworded, the code may not."""
    code = ""


def classify_dispatch_failure(http_status, reason, code=""):
    """("infra", why) when a failed dispatch says nothing about this project or task, else
    ("project", why). See PROJECT_BACKOFF_STEPS_MIN's own comment for the incident this exists to stop
    repeating: `dispatch_task()` (review-server) answers a preflight refusal about a specific project
    or task with a 4xx (`dispatch_project_guard()`'s "room already on it", "no open task file", the
    parallel limit, ...) - that is project-caused. Anything else - no HTTP response at all (a dropped
    connection, a timeout: `http_status` is None), or a 5xx (the endpoint's *own* side failed, e.g.
    `dispatch_agent_profile()`'s "the canvas would not say which agent profiles exist") - is the world
    glitching, not this project's fault, whatever words happen to be in `reason`.
    """
    if http_status is not None and http_status < 500 and (code in OCCUPIED_CODES or OCCUPIED_REFUSAL.search(str(reason))):
        return "occupied", "HTTP %d - a room already holds the project: that clears when the room ends, it says nothing about the project" % http_status
    if http_status is None:
        return "infra", "no HTTP response at all - a connection-level failure before the endpoint answered"
    if http_status >= 500:
        return "infra", "HTTP %d from the endpoint - its own side failed, not this project's" % http_status
    return "project", "HTTP %d - a preflight refusal naming this project or task" % http_status


def apply_dispatch_refusal(state, project, http_status, reason, code=""):
    """Mutates `state["project_backoff"]` for one failed dispatch attempt and returns (kind, why) -
    `classify_dispatch_failure()`'s own pair. An "infra" failure changes nothing at all (no project or
    task is held responsible for the world glitching); a "project" one escalates that project's own
    entry one step (30/60/120/240 min, capped at PROJECT_BACKOFF_CAP_H). Split out of run() so this -
    the actual state change the 2026-09-27 ~06:40 UTC incident got wrong - is directly testable without
    replaying the whole run()."""
    kind, why = classify_dispatch_failure(http_status, reason, code or getattr(reason, "code", ""))
    if kind == "occupied":
        state.pop("last_attempt", None)             # the places were taken: no failure of this scheduler, so no failure cool-off (69 a day)
    if kind != "project":
        return kind, why
    entry = (state.setdefault("project_backoff", {})).get(project) or {}
    level = min(int(entry.get("level") or 0) + 1, len(_knobs.PROJECT_BACKOFF_STEPS_MIN))
    minutes = min(_knobs.PROJECT_BACKOFF_STEPS_MIN[level - 1], _knobs.PROJECT_BACKOFF_CAP_H * 60)
    state["project_backoff"][project] = {"level": level, "at": time.time(), "minutes": minutes}
    return kind, why


def last_dispatch_age_min():
    """Minutes since the last `dispatch` line in the panel's action log, or None if there is none.

    Counts a person's dispatch as well as this scheduler's: the gap rule is about how much is starting on
    the rig, not about who started it."""
    try:
        with open(_knobs.ACTIONS_LOG, "rb") as fh:
            try:
                fh.seek(-200000, os.SEEK_END)
            except OSError:
                fh.seek(0)
            tail = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    for line in reversed(tail):
        if " dispatch " not in line:
            continue
        # The panel writes these stamps in UTC (verified: the 15:23:48 dispatch line against the room's
        # own `created: ...15:23:47Z`), so they are read as UTC rather than through `mktime`, which would
        # read them as local and quietly shift by the offset on any host that is not this one.
        try:
            when = calendar.timegm(time.strptime(line[:19], "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            continue
        return (time.time() - when) / 60.0
    return None


def _dispatch_line_made_a_room(line):
    """True when a ` dispatch ... -> {...}` actions.log line names a room actually created - `'ok':
    True` and a `'cid'` in the same dict, not merely the same shape of line.

    rig-autodispatch-2026-09-27-a-refused-dispatch-should-not-hold-back-a-task-nothing-was-wrong-with
    fixed review-server to log a refused attempt distinctly going forward, but a line from before that
    fix still reads ` dispatch <path> -> {...}` - measured live, 2026-09-27 06:51:27: `dispatch
    components/pie-js/pie-js-13-svg-is-an-envelope-not-vectors -> {'ok': False, 'error': 'no profile to
    start with: the canvas would not say which agent profiles exist ([Errno 104] Connection reset by
    peer)'}`, a canvas hiccup that created no room and held `pie-js-13` in the same-task cool-off for the
    rest of the day regardless. Checked on the segment before ` caller=` only, so a `workdir` or `error`
    string that happened to contain either literal substring cannot forge a match."""
    segment = line.split(" caller=", 1)[0]
    return "'ok': True" in segment and "'cid':" in segment


def recently_dispatched_tasks(hours):
    """{task id: hours ago} for every task a dispatch actually *created a room* for inside the window,
    whoever sent it. A refused attempt - no room, no cid - does not count; see
    `_dispatch_line_made_a_room()`."""
    out = {}
    try:
        with open(_knobs.ACTIONS_LOG, "rb") as fh:
            try:
                fh.seek(-400000, os.SEEK_END)
            except OSError:
                fh.seek(0)
            tail = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return out
    now = time.time()
    for line in tail:
        if " dispatch " not in line:
            continue
        if not _dispatch_line_made_a_room(line):
            continue
        try:
            when = calendar.timegm(time.strptime(line[:19], "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            continue
        ago = (now - when) / 3600.0
        if ago > hours:
            continue
        match = re.search(r" dispatch (\S+) ->", line)
        if not match:
            continue
        task = match.group(1).rsplit("/", 1)[-1]
        if task not in out or ago < out[task]:
            out[task] = ago
    return out


def audit_verdicts():
    """`{"marks": {task: mark}, "judged": {task: {"cid", "at", "kind"}}}` - what room-outcome-audit recorded, or None when the file cannot be read (the
    caller refuses, it does not guess).

    Retry by cause, not by timer (docs/research/2026-10-15): a mark is no longer a pause. `marks` holds the tasks whose newest ended room left nothing
    (`empty`) or could not be read (`unknown`), each as `{"cid", "at", "kind", "paused_s", "lane"}`; `judged` is the last room the audit has READ for each task,
    whatever it found (work, an owner's reset, nothing, `wrote` into the file). The dispatcher holds a task while its newest ended room is not in `judged`:
    the audit has not looked yet. What happens to a judged room is `rigcore.common.cause`'s, not a clock's."""
    try:
        with io.open(_knobs.ROOM_AUDIT, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    marks = {}
    for task, value in (data.get("told") or {}).items():
        if isinstance(value, dict) and value.get("kind") in ("empty", "unknown"):
            marks[task] = {"cid": str(value.get("cid") or ""), "at": float(value.get("at") or 0), "kind": value["kind"],
                           "paused_s": float(value.get("paused_s") or 0), "lane": str(value.get("lane") or "")}
    judged = {task: v for task, v in (data.get("judged") or {}).items() if isinstance(v, dict)}
    return {"marks": marks, "judged": judged, "retries": {str(cid)[:8] for cid in (data.get("retries") or {})}}


def lane_paused():
    """(True, reason) while the gateway has no lane that answers. Same file the panel reads."""
    held = _lanepause.current(_knobs.LANE_PAUSE)
    if held:
        return True, "no lane answers for another %d min (%s)" % (
            (held["until"] - time.time()) // 60, str(held.get("reason") or "")[:100])
    return False, ""


def read_room_failures(limit=3000):
    """The tail of room-failures.jsonl as dicts; a torn line is skipped, an unreadable file is []."""
    out = []
    try:
        with io.open(_knobs.ROOM_FAILURES, encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()[-limit:]
    except OSError:
        return out
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


__all__ = ['OCCUPIED_CODES', 'OCCUPIED_REFUSAL', 'Refusal', '_dispatch_line_made_a_room', 'apply_dispatch_refusal', 'audit_verdicts', 'classify_dispatch_failure', 'dispatch', 'lane_paused', 'last_dispatch_age_min', 'maybe_enable_pilot_canary', 'panel_get', 'panel_run', 'read_room_failures', 'recently_dispatched_tasks', 'recommended_attempts', 'serve_owner_starts']
