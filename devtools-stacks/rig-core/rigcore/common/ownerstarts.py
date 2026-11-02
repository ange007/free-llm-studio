"""`rigcore.common.ownerstarts` - the owner's starts that met a full rig: ONE queue, ONE door, served before the dispatcher's own picks.

An owner's start (continue / run a room, dispatch / start from scratch / run whole a task, from the panel, the task list or Telegram) that the
lanes refuse (`places.admit` code `full`) is not refused: it is recorded here, answered HTTP 202 `queued` ("queued: the next free lane is yours")
and the card says so. The dispatcher (`rig-autodispatch`, `dispatcher.panelio.serve_owner_starts`) reads the queue at the top of every pass and
POSTs each entry, in press order, back to the same panel door with `queued: <id>`; it opens no room of its own while one waits.

The door is the panel's `_json` hook for the start paths (`door_answer`): a person's 409 `full` becomes the queue's 202; a served entry that is
still full stays queued; served or refused otherwise, the entry is settled (a refusal stays on the card, `state: refused`, for `REFUSED_KEEP_S`).
A press while earlier entries wait goes behind them (`behind`), so the lanes go in press order. The rig's own timers (`roomstops.AUTOMATIC_AGENTS`)
are never queued: their 409 stands. The store is a file in the panel's state dir; nothing here imports a panel module."""
import json
import os
import time
import urllib.error
import urllib.request

import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.waits as _waits

FILE = "owner-starts.json"
FULL = "full"                                   # `places.admit`'s code for "every lane is taken"
FIX = "fix"                                     # an entry's `for`: the owner's fix note waits for the lane its room needs (the room is woken, the note goes out once it runs)
QUEUED_TEXT = "queued: the next free lane is yours"
PATHS = ("/api/dash/room", "/api/dash/task")     # the doors of an owner's start
STARTS = {"/api/dash/room": ("run", "continue"), "/api/dash/task": ("dispatch", "whole")}
REFUSED_KEEP_S = _waits.START_REFUSED_KEEP_S    # a served entry the door refused stays on its card this long
UA = "owner-start (telegram)"                   # the bridge's posts for a person's Telegram press: not one of the rig's timers


def path_of(folder):
    return os.path.join(folder, FILE)


def _start_key(body):
    """What one entry is about: the room for a room start, the task for a task start (a second press of the same thing replaces the first)."""
    if body.get("cid"):
        return "room:" + str(body["cid"])[:8]
    return "task:%s/%s" % (body.get("project") or "", body.get("task") or "")


def is_start(path, data):
    """True when `data` POSTed to `path` asks to start a room (`STARTS`)."""
    return str((data or {}).get("action") or "") in STARTS.get(path, ())


def load(folder, now=None):
    """`[entry]` in press order: the queued ones first, then the refused ones still kept. Refusals past `REFUSED_KEEP_S` are left out."""
    now = time.time() if now is None else now
    rows = _fs.read_json(path_of(folder), {}, dict).get("entries") or []
    return [e for e in rows if e.get("state") == "queued" or now - float(e.get("settled_at") or 0) < REFUSED_KEEP_S]


def queued(folder):
    """The entries waiting for a lane, in press order."""
    return [e for e in load(folder) if e.get("state") == "queued"]


def _update(folder, change):
    def apply(store):
        now = time.time()
        rows = [e for e in store.get("entries") or [] if e.get("state") == "queued" or now - float(e.get("settled_at") or 0) < REFUSED_KEEP_S]
        store["entries"] = change(rows) or rows
        return store
    return _fs.update_json(path_of(folder), apply, default={}, ensure_ascii=False, indent=1)["entries"]


def enqueue(folder, path, data, caller, project="", task="", now=None):
    """Record a person's start for the next free lane; a second press of the same room or task keeps its place and takes the newer request.
    Returns the entry with its `position` (1 = next)."""
    now = time.time() if now is None else now
    body = {k: v for k, v in (data or {}).items() if k not in ("queued", "token")}
    entry = {"id": "%d-%s" % (int(now * 1000), _start_key(body)[-12:].replace("/", "-")), "at": now, "path": path, "body": body,
             "project": project or str(body.get("project") or ""), "task": task or str(body.get("task") or ""), "cid": str(body.get("cid") or ""),
             "action": str(body.get("action") or ""), "caller": dict(caller or {}), "state": "queued", "for": str(body.get("for") or "")}
    out = {}

    def put(rows):
        same = next((e for e in rows if e.get("state") == "queued" and _start_key(e.get("body") or {}) == _start_key(body)), None)
        if same:
            same.update(body=body, action=entry["action"], caller=entry["caller"], project=entry["project"] or same.get("project"),
                        task=entry["task"] or same.get("task"), **{"for": entry["for"]})
            out.update(same)
        else:
            rows = [e for e in rows if _start_key(e.get("body") or {}) != _start_key(body)] + [entry]
            out.update(entry)
        waiting = [e for e in rows if e.get("state") == "queued"]
        out["position"] = next((i for i, e in enumerate(waiting, 1) if e["id"] == out["id"]), len(waiting))
        return rows
    _update(folder, put)
    return out


def settle(folder, qid, body, status, now=None):
    """The door's answer to a served entry: 2xx removes it, a refusal keeps it as `refused` with the door's sentence. Returns the state."""
    now = time.time() if now is None else now
    ok = 200 <= int(status) < 300 and (body or {}).get("ok") is not False
    said = {}

    def put(rows):
        for e in rows:
            if e.get("id") == qid and e.get("state") == "queued":
                said["state"] = "served" if ok else "refused"
                if ok:
                    rows.remove(e)
                else:
                    e.update(state="refused", settled_at=now, text=str((body or {}).get("error") or "")[:400],
                             code=str((body or {}).get("code") or ""))
                break
        return rows
    _update(folder, put)
    return said.get("state", "")


def entry_of(folder, qid):
    return next((e for e in queued(folder) if e.get("id") == qid), None) if qid else None


def door_caller(folder, path, data, caller):
    """The caller a request is judged as: for a queued entry the dispatcher serves (`queued: <id>` naming a waiting entry of this path), the
    person who pressed - so the door is the owner's (an operator stop or an over card does not hold it), and the lanes go before the fix rounds."""
    entry = entry_of(folder, str((data or {}).get("queued") or ""))
    if entry and entry.get("path") == path:
        return dict(entry.get("caller") or {}, served_by=str((caller or {}).get("ua") or ""))
    return caller


def answer_queued(entry, status=202):
    """The 202 a person's press gets when it waits: `queued`, its id and place, and the card's sentence."""
    return {"ok": True, "queued": True, "state": "queued", "id": entry["id"], "position": entry.get("position") or 1,
            "text": QUEUED_TEXT, "code": FULL}, status


def door_answer(folder, path, data, caller, body, status, automatic, project="", task=""):
    """THE door of an owner's start, applied to whatever the start path answered (`body`, `status`): `(body, status)` to send. A person's 409
    `full` is queued (202); a served entry (`queued: <id>`) still full stays queued (409 `full`, `queued` true), any other answer settles it. The
    rig's own timers' answers pass unchanged. `whole` that already cleared its split mark waits as a plain dispatch."""
    qid = str((data or {}).get("queued") or "")
    full = int(status) == 409 and str((body or {}).get("code") or "") == FULL
    if qid and entry_of(folder, qid):
        if full:
            return dict(body, queued=True), status
        settle(folder, qid, body, status)
        return body, status
    if not full or automatic or not is_start(path, data):
        return body, status
    wanted = dict(data)
    if wanted.get("action") == "whole" and (body or {}).get("cleared"):
        wanted["action"] = "dispatch"
    if wanted.get("override") == "clear" and (body or {}).get("cleared_on"):
        wanted.pop("override", None)
    entry = enqueue(folder, path, wanted, caller, project, task)
    return answer_queued(entry)


def noop_answer(data, status, busy):
    """`(body, 200)` when a served queued start (`queued: <id>`) of `run` / `continue` finds its room already working (`status` in `busy`): the room
    resumed while the press waited, so there is nothing to start and the entry settles as done. The canvas would refuse a resume of a running room
    (HTTP 422) and the card kept that refusal for hours (2026-11-02, fac0a94c). Else None."""
    data = data or {}
    if data.get("queued") and str(data.get("action") or "") in STARTS["/api/dash/room"] and str(status or "") in tuple(busy or ()):
        return {"ok": True, "noop": True, "text": "already running"}, 200
    return None


def wait_behind(folder, path, data, caller, automatic, project="", task=""):
    """`(body, 202)` when a person's start must wait behind earlier presses (another room or task already queued), else None: the lanes go in
    press order. Not for a served entry, the rig's timers, or a press of something already queued (it keeps its place and is tried now)."""
    if automatic or (data or {}).get("queued") or not is_start(path, data):
        return None
    mine = _start_key(data)
    waiting = queued(folder)
    if not waiting or any(_start_key(e.get("body") or {}) == mine for e in waiting):
        return None
    return answer_queued(enqueue(folder, path, data, caller, project, task))


def by_target(folder):
    """`{"room:<cid8>" | "task:<project>/<task>": {state, action, at, position, text}}` for the cards: what the owner pressed and where it stands."""
    out, place = {}, 0
    for e in load(folder):
        if e.get("state") == "queued":
            place += 1
        stamp = float(e.get("settled_at") or e.get("at") or 0)
        fix = e.get("for") == FIX and e.get("state") == "queued"       # the owner's fix note: the card says it, with the live place
        item = {"state": e.get("state"), "action": e.get("action"), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stamp)) if stamp else "",
                "position": place if e.get("state") == "queued" else 0, "kind": FIX if fix else "",
                "text": _i18n.t("ownerstarts.fix_waiting", ahead=place - 1) if fix else
                QUEUED_TEXT if e.get("state") == "queued" else str(e.get("text") or "")}
        out["task:%s/%s" % (e.get("project") or "", e.get("task") or "")] = item
        if e.get("cid"):
            out["room:" + str(e["cid"])[:8]] = item
    return out


def _panel_token(panel_url, token_file):
    try:
        with open(token_file, encoding="utf-8") as handle:
            token = handle.read().strip()
    except OSError:
        return ""
    return token if panel_url else ""


def waiting_from_panel(panel_url, token_file, timeout=5):
    """`[entry]` the panel's queue holds now (`GET /api/dash/owner-starts`), for a process that does not share the panel's state folder; [] when
    the panel cannot be reached - the rig's own resumes are never held back by a panel that does not answer."""
    token = _panel_token(panel_url, token_file)
    if not token:
        return []
    request = urllib.request.Request(panel_url.rstrip("/") + "/api/dash/owner-starts", headers={"X-Panel-Token": token, "User-Agent": UA})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            got = json.loads(response.read().decode("utf-8") or "{}")
    except Exception:                                               # noqa: BLE001
        return []
    rows = got.get("queued") if isinstance(got, dict) else None
    return [e for e in rows if isinstance(e, dict)] if isinstance(rows, list) else []


def post_room_start(panel_url, token_file, cid, action="run", timeout=30, reason=""):
    """A person's resume that the lanes refused, handed to the panel's door: the door's answer (`queued`, `position`, or `ok` /
    `error`), or {} when the panel cannot be reached (the caller says its own refusal). `reason` is the entry's `for` (`FIX`: the owner's fix note)."""
    token = _panel_token(panel_url, token_file)
    if not token:
        return {}
    body = {"action": action, "cid": cid}
    if reason:
        body["for"] = reason
    request = urllib.request.Request(panel_url.rstrip("/") + "/api/dash/room", data=json.dumps(body).encode("utf-8"),
                                     method="POST", headers={"Content-Type": "application/json", "X-Panel-Token": token, "User-Agent": UA})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            got = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as error:
        try:
            got = json.loads(error.read().decode("utf-8") or "{}")
        except Exception:                                           # noqa: BLE001
            return {}
    except Exception:                                               # noqa: BLE001 - no panel: the caller's own refusal stands
        return {}
    return got if isinstance(got, dict) else {}


__all__ = ["FILE", "FIX", "FULL", "PATHS", "QUEUED_TEXT", "REFUSED_KEEP_S", "STARTS", "UA", "answer_queued", "by_target", "door_answer", "door_caller", "noop_answer",
           "enqueue", "entry_of", "is_start", "load", "path_of", "post_room_start", "queued", "settle", "wait_behind", "waiting_from_panel"]
