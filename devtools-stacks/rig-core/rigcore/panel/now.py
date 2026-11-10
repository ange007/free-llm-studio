"""`rigcore.panel.now` - what `GET /api/now` answers (docs/research/panel-redesign-2026-10-04/design.md, 1.4):
"is the rig working, on what, and if not, why not", assembled in one place from sources that already exist.

`now_answer(sources, ...)` takes named callables, so the one that fails costs its own part of the page and nothing
else (`errors` says which). Every state in the answer is `rigcore.panel.states`' - the page never recomputes one -
and every sentence is a code plus numbers, because the page owns the wording in both languages.

Files the gateway owns reach this host the way `usage.json` and `guard.json` do, through `litellm-usage-push`,
into the litellm mirror directory: `quota-state.json` (every provider's allowance, quota-watch's one file), `quota-replan.json` and
`units-gateway.txt` (the gateway's `systemctl --failed`). `last.json` is rig-autodispatch's last decision, in its
own state directory on this host. `/var/lib/rig/health-daily.jsonl` is rig-health-daily's: one line a day, and
the Now page's "Last day" fold shows the newest line's `summary` (written there, not worded here).
"""
import json
import os
import subprocess
import time
from collections import Counter

import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.loadgov as _loadgov
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.places as _places
import rigcore.panel.allowance as _allowance
import rigcore.panel.carried_registry as _carried
import rigcore.panel.holds as _holds
import rigcore.panel.inbox as _inbox
import rigcore.common.scrub as _scrub
import rigcore.panel.states as _states

STEP_BUDGET = _config.TASK_ITERATIONS    # the steps one run may use (the rig's one step limit): the ring on a room means this and nothing else
LOW_SHARE = 0.3                      # a quota with less than this left is "low"
LAST_STALE_MIN = 15                  # rig-autodispatch ticks every few minutes; older than this is not "last"
RECENT_H = 2
DAY_FILE = os.environ.get("RIG_HEALTH_DAILY", "/var/lib/rig/health-daily.jsonl")
GUARD_BAD = ("dead", "prose", "garbage")
HEALTHY_ROOM_STATES = ("working",)


def _read_dict(path):
    return _fs.read_json(path, {}, dict)


def read_lines(path):
    return [line.strip() for line in _fs.read_text(path).splitlines() if line.strip()]


def last_day(path=None):
    """The newest daily health line: `{"day", "summary": [lines]}`, or {} when there is none (or it will not parse)."""
    for line in reversed(read_lines(path or DAY_FILE)):
        try:
            found = json.loads(line)
        except ValueError:
            continue
        if isinstance(found, dict) and isinstance(found.get("summary"), list):
            return {"day": str(found.get("day") or ""), "summary": [str(row) for row in found["summary"]]}
    return {}


def read_policy(mirror):
    """The gateway's `providers.yaml` as carried to the mirror; {} when it, or a YAML reader, is missing."""
    return _fs.read_yaml(os.path.join(mirror, "providers.yaml"), {})


def failed_units_here():
    """This host's `systemctl --failed`, unit names. [] on a host where it cannot be asked."""
    for binary in ("systemctl", "/usr/bin/systemctl", "/bin/systemctl"):
        try:
            done = subprocess.run([binary, "--failed", "--plain", "--no-legend", "--no-pager"],
                                  capture_output=True, text=True, timeout=8, check=False)
        except (OSError, subprocess.SubprocessError):
            continue
        return [line.split()[0] for line in done.stdout.splitlines() if line.strip()]
    return []


def _try(sources, name, errors, default):
    call = sources.get(name)
    if call is None:
        return default
    try:
        got = call()
        return default if got is None else got
    except Exception as error:                                     # noqa: BLE001 - one source down, not the page
        errors[name] = str(error)[:120]
        return default


def _level(left, limit, floor=0):
    if left is None:
        return "unk"
    if left <= floor:
        return "down"
    if limit and left / float(limit) < LOW_SHARE:
        return "warn"
    return "ok"


def _num(value):
    try:
        return None if value is None or isinstance(value, bool) else float(value)
    except (TypeError, ValueError):
        return None


def _window_row(basket, window, now):
    """The Now row of one window of the quota state (`quota-state.json`, quota-watch's one file), or None when it says nothing
    now: a window whose own reset is past describes a window that is over (a missing row says "no reader", a stale one would
    say a wrong number). A window given as a share used shows what is left of 100; a dollar credit shows its balance and floor."""
    reset = _num(window.get("reset"))
    if reset is not None and reset <= now:
        return None
    kind = str(window.get("kind") or "window")
    row = {"key": "%s:%s" % (basket, kind), "provider": basket, "kind": kind, "unit": window.get("unit"), "reset": reset}
    percent, left, limit = _num(window.get("percent")), _num(window.get("left")), _num(window.get("limit"))
    if window.get("unit") == "usd":
        if left is None and limit is not None:
            left = limit - (_num(window.get("used")) or 0)
        if left is None:
            return None
        floor = _num(window.get("floor_usd")) or _num((window.get("extra") or {}).get("floor_usd")) or 0.0
        used = _num(window.get("used"))
        used = used if used is not None else (limit - left if limit is not None else None)
        row = dict(row, left=round(left, 2), floor=floor, level=_level(left, None, floor))
        if limit:                                # the credit as granted and used, so the page can say "$10.20 of $10 used"
            row.update(limit=round(limit, 2), used=round(used, 2))
        return row
    # Real units: a window that states what is left of what limit shows exactly that, in its own unit (neurons, requests, magicubes). Only a
    # window that states a share used - nothing else - is shown as a share, in `%`: `percent` rides on every window and is NOT the count.
    if left is None or limit is None:
        if percent is None:
            return None
        left, limit, row["unit"] = max(0.0, 100.0 - percent), 100.0, "%"
    if reset is None:
        return None
    return dict(row, left=left, limit=limit, used=round(limit - left, 2), level=_level(left, limit))


def _day_of(window, now):
    """What the window says of today's share (a window that lasts longer than a day is paced: `day_budget` is the day's share, `day_used`
    what today has used, both in the row's own unit): `{day_used, day_budget}` when it has a budget, and `paced: True` while the window
    is held by that pace (its `hold_kind`, set where the watcher decides it) - the window itself is then NOT spent."""
    out = {}
    used, budget = _num(window.get("day_used")), _num(window.get("day_budget"))
    if budget and budget > 0:
        out.update(day_used=round(used or 0.0, 2), day_budget=round(budget, 2))
    if window.get("hold_kind") == "pace" and (_num(window.get("hold_until")) or 0) > now:
        out["paced"] = True
    return out


def quotas(files, now):
    """One row per window of every basket in the quota state, with what is left, of what, and when it comes back."""
    rows = []
    state = (files.get("quota") or {}).get("baskets") or {}
    for basket in sorted(state):
        for window in (state[basket] or {}).get("windows") or []:
            row = _window_row(basket, window, now) if isinstance(window, dict) else None
            if row:
                rows.append(dict(row, **_day_of(window, now)))
    for provider, row in sorted(((files.get("replan") or {}).get("waiting") or {}).items()):
        rows.append({"key": "waiting", "provider": provider, "reset": (row or {}).get("until"), "level": "warn"})
    return rows


def fallbacks(queues, guard):
    """Lanes short of fallbacks: a chain with one link, one provider carrying most of it, or a lane the guard
    measured dead. Healthy lanes are not listed."""
    rows = []
    heads = (queues or {}).get("deployments") or {}
    for entry in (queues or {}).get("chains") or []:
        alias, chain = entry.get("alias"), entry.get("chain") or []
        links = ([heads[alias]] if heads.get(alias) else []) + list(chain)
        providers = Counter(link.split("/")[0] for link in links)
        if not links:
            continue
        top, top_count = providers.most_common(1)[0]
        if len(links) < 2:
            rows.append({"lane": alias, "level": "down", "code": "single", "links": len(links)})
        elif len(providers) < 2 or (len(links) > 2 and top_count * 2 > len(links)):
            rows.append({"lane": alias, "level": "warn", "code": "concentrated", "links": len(links),
                         "independent": len(providers), "top": top, "top_count": top_count})
    for lane, row in sorted(((guard or {}).get("lanes") or {}).items()):
        if (row or {}).get("verdict") in GUARD_BAD:
            rows.append({"lane": lane, "level": "down", "code": "guard_" + row["verdict"],
                         "detail": str(row.get("detail") or "")[:100]})
    return rows


def why_line(last, pause, now):
    """The dispatcher's last decision in one line: a code, the numbers, and the rig's own sentence as detail.
    `held` is true while new rooms are not being opened for a reason; the page hides the line when it is false."""
    if (pause or {}).get("until"):
        return {"code": "lane_paused", "held": True, "until": pause["until"], "detail": str(pause.get("reason") or "")}
    if not last or not last.get("at"):
        return {"code": "unknown", "held": False}
    age = (now - float(last["at"])) / 60.0
    out = {"code": last.get("code") or "unknown", "held": last.get("decision") in ("refused", "dry"),
           "detail": str(last.get("why") or ""), "age_min": round(age, 1), "stale": age > LAST_STALE_MIN}
    out.update({key: last[key] for key in ("active", "max_active") if key in last})
    if out["code"] == "lane_held":
        out.update(lane=_scrub.scrub(last.get("lane"), 40), line=_holds.lane_line(last.get("lane"), last.get("links")))
    return out


def dispatch_queue(last, inbox=None):
    """What dispatches next, and the held tasks grouped by the rig's own reasons.

    `inbox` is the inbox's own answer (`inbox.inbox_answer`): the one source of what each open task is. A task is `ready` only
    when the dispatcher listed it as eligible AND the inbox calls it `queued`: a task that waits on the owner, was given up on, is
    held, paused or at work is never ready, whatever `last.json` (written a few minutes ago, from rules of its own) says. When the
    inbox knows no task at all (its source is down) the dispatcher's list stands. `open` is `inbox.counts`' own count of open
    tasks by state: the two pages cannot split the same tasks differently.

    `counted` is false when the dispatcher did not read the queue this time (its switch is off, or it wrote no pool): the page
    then says so, with `open`, instead of a queue that reads "empty" beside 45 open tasks. A held group carries `line` (the
    reason in Ukrainian, `rigcore.panel.holds`) and `raw` (the dispatcher's sentence, scrubbed, for the page to fold).
    """
    last, inbox = last or {}, inbox or {}
    state_of = {(c["project"], c["task"]): c["state"] for c in inbox.get("cards") or []}
    state_of.update({(r["project"], r["task"]): r["state"] for r in (inbox.get("rig") or []) + (inbox.get("stopped") or [])})
    groups = {}
    for row in last.get("held") or []:
        shown = _holds.group(row)
        group = groups.setdefault((shown["project"], shown["raw"]), dict(shown, count=0, tasks=[]))
        group["count"] += int(row.get("count") or 1)
        for name in list(row.get("tasks") or []) + ([row["task"]] if row.get("task") else []):
            if len(group["tasks"]) < 3 and name not in group["tasks"]:
                group["tasks"].append(name)
    held = sorted(groups.values(), key=lambda g: -g["count"])
    counted = "pool" in last and last.get("code") != "switch_off"
    listed = last.get("eligible") or []
    ready = [dict(e, note=_holds.CHECK_BASE_NOTE[e["check_base"]]) if e.get("check_base") in _holds.CHECK_BASE_NOTE else e
             for e in listed if not state_of or state_of.get((e.get("project"), e.get("task"))) == "queued"]
    pool = dict(last.get("pool") or {})
    if "eligible" in pool:
        pool["eligible"] = max(0, int(pool["eligible"] or 0) - (len(listed) - len(ready)))
    return {"ready": ready, "held": held[:14], "pool": pool, "counted": counted, "open": dict(inbox.get("open") or {})}


def lanes_agree(why, busy):
    """The dispatcher's `lanes_full` ("every lane is taken: N of M") against the rooms this snapshot says are live (`busy`, the
    service rooms too: they spend a lane). One snapshot: when the live rooms fill the lanes the dispatcher's own count stands (it
    counts only what spends a lane); when they do not, its count is from another moment and the page says nothing of lanes (the
    headline is then "the rig works", not "all lanes taken" beside "0 live rooms"), with `active` the snapshot's own number."""
    if why.get("code") != "lanes_full" or busy >= int(why.get("max_active") or 0):
        return why
    return dict(why, held=False, active=busy)


def run_ring(row):
    """`{run_steps, ring}`: the ring is the steps of THIS run against this run's budget, or nothing. A room's
    `events` count is its whole life (a continued room is far past one run's budget), so it is never the ring's
    numerator; `run_steps` is, when the room row carries it."""
    run = row.get("run_steps")
    if run is None:
        return {"run_steps": None, "ring": None}
    run = max(0, int(run))
    return {"run_steps": run, "ring": min(100, round(100.0 * run / STEP_BUDGET))}


def reviewed_task(row, rows):
    """What a reviewer room is called: the task it reviews (its `review_of` names the room, whole or by its first characters), else
    its own title scrubbed of the markdown the reviewer's first line left in it."""
    asked = str(row.get("review_of") or "")
    parent = next((r for c, r in rows.items() if asked and c.startswith(asked[:8])), None)
    return (parent or {}).get("task") or _scrub.plain(row.get("task"), 60).lstrip("-# ")


def attach_reviews(rows):
    """A live reviewer is a line on its task room's card (`reviews`), not a card of its own (`on_parent`), and a task room waiting on
    it is `waiting` for the review, not quiet or stuck: the rig is waiting for its own reviewer, nobody has stalled. A reviewer
    whose task room is not in the list is its own card; so is one whose task room is not live (an errored task folds away, and its
    working reviewer must not go with it): that card says which task it is for (`review_parent`). A reviewer that is itself stuck
    stays a card too (`shown_row`)."""
    parents = {r["cid"]: r for r in rows if not r["rig_owned"]}
    for row in rows:
        asked = str(row["review_of"] or "")[:8]
        parent = parents.get(asked) if asked else None
        if parent is None:
            continue
        row["review_parent"] = {"cid": parent["cid"], "task": parent["task"], "state": parent["state"]}
        if not row["live"] or not parent["live"]:
            continue
        row["on_parent"] = True
        parent["reviews"].append({"cid": row["cid"], "state": row["state"], "code": row["reason"]["code"], "silent_min": row["silent_min"]})
        if row["state"] != "gaveup" and parent["reason"]["code"] in ("quiet", "stuck", "room_stuck"):
            parent.update(state="waiting", reason={"code": "review_wait", "vars": {}}, next_actor="rig", stuck_in_min=None)


def shown_row(row):
    """Whether a room is a card on Now: a task room, a stuck or errored room, or a reviewer with no task card to sit on."""
    return not row["rig_owned"] or row["state"] == "gaveup" or (bool(row["review_of"]) and not row["on_parent"])


def room_rows(rooms, now, limits, tasks=None, asks=None, deciding=None, judged=None):
    """One row per room worth a card. With the open `tasks`, a room's state is its task's, so the inbox and this page say the same of
    the same task: `judged` is the inbox's own answer per task (`inbox.task_answers`) and is used as it is - judged again here, from the
    canvas's room row, a stage 0 carried to its last stage read "needs you: merge refused" (that row has no `carried_ok`) and a green
    branch of an auto-merge project read as the owner's merge, while the inbox said both were the rig's (2026-10-20, pie-js-32). Without
    `judged`, `states.room_state` asks `task_state`. A room that is not running and is not its task's latest is an old attempt and is left
    to the task."""
    asks, judged = asks or {}, judged or {}
    by_cid = {str(r.get("cid") or ""): r for r in rooms if not r.get("review_of")}
    live = _states.speaking_rooms_by_task(rooms)
    index = {}
    for project, entry in (tasks or {}).items():
        ids = [r.get("id") for r in (entry or {}).get("open") or []]
        for task in (entry or {}).get("open") or []:
            index[(project, task.get("id"))] = (task, ids)
    out = []
    for row in rooms:
        cid = str(row.get("cid") or "")
        task, ids = index.get((row.get("project") or "", row.get("task")), (None, ()))
        if task is not None and cid != str(_states.task_room(task, row.get("project") or "", live, rooms).get("room_id") or ""):
            continue
        got = _states.room_state(dict(row, deciding=(deciding or {}).get(cid)), now, limits, task, cid in asks, ids,
                                 answer=judged.get((row.get("project") or "", row.get("task"))) if task is not None else None)
        if got is None:
            continue
        detail = str(row.get("fail_detail") or "")
        out.append(dict({
            "cid": cid[:8], "task": reviewed_task(row, by_cid) if row.get("review_of") else row.get("task") or "", "project": row.get("project") or "",
            "queue": row.get("queue") or "", "model": row.get("model") or "", "status": str(row.get("status") or ""),
            "state": got["state"], "next_actor": got["next_actor"], "reason": got["reason"], "live": got["live"] and str(row.get("status") or "").lower() not in _places.ON_PAUSE, "dead": got["dead"],     # the Now page counts rooms running now: a paused room is live on the state pages, not here
            "silent_min": got["silent_min"], "stuck_in_min": got["stuck_in_min"],
            "steps": int(row.get("events") or 0), "budget": STEP_BUDGET, "calls": int(row.get("calls") or 0),
            "refusals": int(row.get("refusals") or 0),
            "tokens": int(row.get("prompt_tokens") or 0) + int(row.get("completion_tokens") or 0),
            "duration_s": row.get("duration_s"), "spend": row.get("spend"),
            "rig_owned": _states.is_rig_owned(row), "review_of": row.get("review_of") or "",
            "reviews": [], "on_parent": False, "review_parent": None,
            "note": _scrub.scrub(row.get("pending_action"), 160),
            "error": _scrub.error(detail)},
            **run_ring(row)))
    attach_reviews(out)
    order = {"needs": 0, "gaveup": 1, "deciding": 2, "waiting": 3, "paused": 4, "working": 5}
    out.sort(key=lambda r: (order.get(r["state"], 9), r["silent_min"] or 0))
    return out


def scheduled_merges(goals, now):
    """`[{at, task, project}]`: the automatic merges the bridge has scheduled (`decide.auto_merge_pass`: `automerge_at`, set when every
    condition passed, the merge `AUTOMERGE_DELAY_MINUTES` later) out of the goal records, soonest first. The panel said "the rig merges it
    itself" and never when: the owner read a branch waiting its 30 minutes as one nothing happens to (2026-10-20, pie-js-32-s3)."""
    out = []
    for row in goals or []:
        if not isinstance(row, dict) or not row.get("automerge_at") or row.get("automerge_stopped") or _mergetruth.is_merged(row):
            continue
        try:
            at = float(row["automerge_at"])
        except (TypeError, ValueError):
            continue
        if at < now - RECENT_H * 3600:                           # a schedule nobody kept is not a plan
            continue
        projects = row.get("projects") or [row.get("project")]
        out.append({"at": at, "code": "automerge", "vars": {"task": str(row.get("task") or row.get("title") or "")[:160],
                                                               "project": str((projects or [""])[0] or "")}})
    return sorted(out, key=lambda r: r["at"])


def plan_events(files, last, pause, dispatches, marks, now, merges=()):
    """"\"Next, as planned\" (what the rig will do by its own clock) and \"Just now\" (what it did in the last hours). `merges` are the
    automatic merges scheduled (`scheduled_merges`)."""
    ahead, recent = list(merges or ()), []
    for row in quotas(dict(files, replan={}), now):               # a window that is low or spent is what the rig is waiting on
        if row.get("reset") and float(row["reset"]) > now and row.get("level") in ("warn", "down"):
            ahead.append({"at": float(row["reset"]), "code": "quota_reset", "vars": {"quota": "%s · %s" % (row["provider"], row["kind"])}})
    for provider, row in ((files.get("replan") or {}).get("waiting") or {}).items():
        if (row or {}).get("until") and float(row["until"]) > now:
            ahead.append({"at": float(row["until"]), "code": "replan", "vars": {"provider": provider}})
    if (pause or {}).get("until"):
        ahead.append({"at": float(pause["until"]), "code": "lane_resumes", "vars": {}})
    floor = now - RECENT_H * 3600
    for row in dispatches or []:
        if row.get("at", 0) >= floor:
            recent.append({"at": row["at"], "code": "dispatched", "vars": {"task": row.get("task"), "project": row.get("project")}})
    for row in marks or []:
        if row.get("at", 0) >= floor:
            recent.append({"at": row["at"], "code": "audit_" + str(row.get("field")), "vars": {"task": row.get("task")}})
    if last and last.get("at") and last.get("decision") == "refused":
        recent.append({"at": float(last["at"]), "code": "refused", "vars": {"why_code": last.get("code")}})
    ahead.sort(key=lambda r: r["at"])
    recent.sort(key=lambda r: -r["at"])
    return {"ahead": ahead[:6], "recent": recent[:8]}


def health_rows(data, last, why, units, now):
    gateway = (data.get("gateway") or {})
    canvas = (data.get("canvas") or {})
    rows = [{"key": "gateway", "level": "ok" if gateway.get("ok") else "down"}]
    if not canvas.get("off"):
        rows.append({"key": "canvas", "level": "ok" if canvas.get("ok") else "down"})
    if why["code"] == "unknown":
        rows.append({"key": "dispatch", "level": "unk"})
    else:
        rows.append({"key": "dispatch", "level": "down" if why.get("stale") else ("warn" if why["held"] else "ok"),
                     "age_min": why.get("age_min")})
    snap = data.get("snapshot_minutes")
    if snap is not None:
        rows.append({"key": "snapshot", "level": "warn" if snap > 45 else "ok", "age_min": round(snap)})
    mirror = data.get("mirror_minutes")
    if mirror is not None:
        rows.append({"key": "mirror", "level": "warn" if mirror > 60 else "ok", "age_min": round(mirror)})
    count = sum(len(v) for v in units.values())
    rows.append({"key": "units", "level": "down" if count else "ok", "count": count})
    return rows


def now_answer(sources, mirror, autodispatch_dir, now=None):
    now = time.time() if now is None else now
    errors = {}
    rooms = (_try(sources, "rooms", errors, {}) or {}).get("rows") or []
    tasks = _try(sources, "tasks", errors, {})
    queues = _try(sources, "queues", errors, {})
    data = _try(sources, "health", errors, {})
    files = {"quota": _read_dict(os.path.join(mirror, "quota-state.json")),
             "replan": _read_dict(os.path.join(mirror, "quota-replan.json"))}
    last = _read_dict(os.path.join(autodispatch_dir, "last.json"))
    pause = data.get("lane_pause") or {}
    units = {"gateway": read_lines(os.path.join(mirror, "units-gateway.txt")),
             "devtools": _try(sources, "units", errors, [])}
    limits = _states.room_limits(read_policy(mirror))
    asks = _try(sources, "asks", errors, {})
    deciding = _try(sources, "deciding", errors, {})
    # the inbox first: it is the one judgement of every open task, and the room cards below say what it says
    inbox = _inbox.inbox_answer(tasks, asks, rooms, automerge=_try(sources, "automerge", errors, ()), now=now, deciding=deciding, limits=limits,
                                extra=_try(sources, "packcards", errors, []))
    rows = room_rows(rooms, now, limits, tasks, asks, deciding, judged=_inbox.task_answers(inbox))
    why = lanes_agree(why_line(last, pause, now), sum(1 for r in rows if r["live"]))
    shown = [r for r in rows if shown_row(r)]
    alive = [r for r in shown if r["live"]]
    # a stuck room is stuck whether it is still marked running or the canvas already says `stuck`, and a reviewer room
    # stuck for hours is the rig's own work not being done: it counts, and the page links to each
    stuck = [r for r in shown if r["reason"]["code"] != "review_wait" and (r["status"] == "stuck" or r["dead"] or r["reason"]["code"] in ("stuck", "room_stuck"))]
    # the header's "working": a reviewer on a task card counts, the task room waiting on it and a stuck room do not
    doing = [r for r in rows if r["live"] and (shown_row(r) or r["on_parent"]) and r["state"] != "gaveup" and r["reason"]["code"] != "review_wait"]
    return {
        "at": int(now), "errors": errors, "why": why,
        # "live" is the rooms running now and nothing else: the heading, the weather and the badge all read it.
        # An errored, paused or retried room is `other`, counted by its own status.
        "weather": {"live": len(alive), "asks": sum(r["state"] == "needs" for r in alive),
                    "quiet": sum(r["reason"]["code"] == "quiet" for r in alive),
                    "service": sum(1 for r in rows if r["live"] and not shown_row(r) and not r["on_parent"]),
                    "working": len(doing), "reviews": sum(1 for r in doing if r["review_of"]),
                    "review_wait": sum(r["reason"]["code"] == "review_wait" for r in alive),
                    "stuck": len(stuck), "stuck_rooms": [{"cid": r["cid"], "task": r["task"], "review": bool(r["review_of"])} for r in stuck[:4]],
                    "held": why["held"], "other": dict(Counter(r["status"] or "error" for r in shown if not r["live"]))},
        "health": health_rows(data, last, why, units, now), "rooms": rows,
        "rig_owned_hidden": sum(1 for r in rows if not shown_row(r)),
        "thresholds": {"quiet_min": limits["quiet_min"], "stuck_min": limits["stuck_min"], "lanes": limits["lanes"]},
        "plan": plan_events(files, last, pause, _try(sources, "dispatches", errors, []), _try(sources, "marks", errors, []), now,
                            merges=scheduled_merges(_try(sources, "goals", errors, []), now)),
        "queue": dispatch_queue(last, inbox),
        # one entry per provider, the spent ones first (rigcore.panel.allowance: the /providers card reads the same function)
        "quotas": _allowance.blocks(quotas(dict(files, replan={}), now), _read_dict(os.path.join(mirror, "providers-state.json")).get("providers"),
                                    _read_dict(os.path.join(mirror, "usage.json")), files["replan"], now,
                                    _carried.read_carried(_carried.carried_path(mirror))[0]),
        "fallbacks": fallbacks(queues, data.get("guard")), "units": units,
        "inbox": inbox["count"], "inbox_gaveup": inbox["gaveup"],
        "day": last_day(),
        "load": _loadgov.governor_now(now),      # the load governor's one line (rigcore.common.loadgov)
    }
