"""`rigcore.state.invariants` - the states that cannot be (design D). Pure.

`check_state(snapshot, bundle)` runs in every build and names what it finds as `{code, key, detail}`:

    holder_unique       a task with two `current` rooms, or a room that is the holder of two tasks
    two_working         a non-holder attempt is working and nobody of the task is the owner's own (the owner's second room is allowed)
    card_off_holder     an owner card whose room is not the holder, or an open card on a non-holder touched after the holder changed
    working_silent      a `running` room silent past its lane's stuck limit
    counts              the badge differs from the owner cards, or `open` by state does not sum to the open tasks
    stage_orphan        an open stage whose umbrella is neither open nor done, or an open umbrella with no open stage
    automerge_untimed   mergeable, the rig's, with no merge time and no blocked reason
    input_stale         any input older than INPUT_STALE_S, or one that failed

`cross_check(snapshot, raw)` is the hourly one: it compares the snapshot with raw readings the caller took just now (`raw`: `now`, `ahead` {cid: commits
ahead of the base}, `park_kind` {"p/t": the dispatcher's park reading}, `verdicts` {"p/t": [category, code]}, `paths` {"p/t": true when the rig has a way
to move the task}):

    card_no_work, rig_no_path, park_split, stopped_dispatched, leftover (a room LEFTOVER_S past its close plan), merged_open (the holder merged and the
    file still open after MERGED_OPEN_S)

`track_violations` gives each finding the build it began in and how many builds in a row it has stood; only one that stands for TOLD_BUILDS is told.
"""
import rigcore.panel.stages as _stages
import rigcore.state.roles as _roles

INPUT_STALE_S = 300
LEFTOVER_S = 24 * 3600
MERGED_OPEN_S = 2 * 3600
TOLD_BUILDS = 2                         # a finding must stand this many builds in a row before it is told or captured: handovers and stage moves pass


def _found(code, key, detail=""):
    return {"code": code, "key": key, "detail": detail}


def check_state(snapshot, bundle):
    """Every impossible state of one build, `[{code, key, detail}]`."""
    out, tasks, rooms = [], snapshot["tasks"], snapshot["rooms"]
    now, queue = snapshot["at"], {r["cid"]: r for r in bundle.get("rooms") or []}
    holders = {}
    for key, task in tasks.items():
        if task["holder"]:
            holders.setdefault(task["holder"], []).append(key)
        current = [cid for cid in task["rooms"] if rooms[cid]["role"] == "current"]
        if len(current) > 1:
            out.append(_found("holder_unique", key, "current: %s" % ", ".join(c[:8] for c in current)))
        owned = any(rooms[cid]["origin"] == "owner" for cid in task["rooms"] if rooms[cid]["kind"] == "attempt")
        for cid in task["rooms"]:
            room = rooms[cid]
            if room["kind"] == "attempt" and cid != task["holder"] and room["live"] == "working" and not owned:
                out.append(_found("two_working", cid, "%s also works %s" % (task["holder"][:8], key)))
            if room["card"] and cid != task["holder"] and room["card"]["touched_at"] > (task.get("holder_since") or 0):
                out.append(_found("card_off_holder", cid, "an open card touched after the holder changed on %s" % key))
        if task["card"] and task["card"]["room"] != task["holder"]:
            out.append(_found("card_off_holder", key, "card on %s, holder %s" % (task["card"]["room"][:8], task["holder"][:8])))
        out += _stage_findings(key, task, tasks, bundle)
        if task["state"] == "mergeable" and task["next_actor"] == "rig" and not task.get("automerge_at") and not task.get("blocked_why"):
            out.append(_found("automerge_untimed", key, "auto-merge has neither a time nor a reason"))
    out += [_found("holder_unique", cid, "the holder of %s" % ", ".join(keys)) for cid, keys in holders.items() if len(keys) > 1]
    for cid, room in rooms.items():
        row = queue.get(cid) or {}
        limit = _roles.stuck_limit(row, bundle.get("limits"))
        if room["status"] == "running" and room["silent_min"] is not None and room["silent_min"] >= limit:
            out.append(_found("working_silent", cid, "running, silent %.0f min (limit %.0f)" % (room["silent_min"], limit)))
    out += _count_findings(snapshot)
    for name, stamp in (snapshot["inputs"] or {}).items():
        if not stamp.get("ok") or now - float(stamp.get("at") or 0) > INPUT_STALE_S:
            out.append(_found("input_stale", name, stamp.get("error") or "older than %d s" % INPUT_STALE_S))
    return out


def _stage_findings(key, task, tasks, bundle):
    """An open stage whose stated umbrella is neither open nor done on the base, and an open umbrella that no open stage belongs to."""
    out, project = [], task["project"]
    entry = (bundle.get("projects") or {}).get(project) or {}
    row = next((r for r in entry.get("tasks") or [] if r["id"] == task["task"]), {})
    stated = str(row.get("parent_task") or "")
    if stated and not row.get("parent_inferred") and "%s/%s" % (project, stated) not in tasks and stated not in ((entry.get("git") or {}).get("done") or []):
        out.append(_found("stage_orphan", key, "its umbrella %s is neither open nor done" % stated))
    if task["reason"]["code"] in ("umbrella", "umbrella_stuck") and not task["stages"] and _stages.is_umbrella(row.get("blocked_on")):
        out.append(_found("stage_orphan", key, "an umbrella with no open stage"))
    return out


def _count_findings(snapshot):
    tasks, counts = snapshot["tasks"], snapshot["counts"]
    cards = [t["card"] for t in tasks.values() if t["card"]]
    gave = [c for c in cards if c["group"] == "gaveup"]
    if counts["count"] != len(cards) - len(gave) or counts["gaveup"] != len(gave) or sum(counts["open"].values()) != len(tasks):
        return [_found("counts", "totals", "badge %s, given up %s, open %s: %d cards, %d given up, %d tasks" % (
            counts["count"], counts["gaveup"], sum(counts["open"].values()), len(cards), len(gave), len(tasks)))]
    return []


def cross_check(snapshot, raw):
    """The hourly findings against raw readings taken now (see the module text)."""
    out, now = [], raw.get("now") or snapshot["at"]
    verdicts, paths = raw.get("verdicts") or {}, raw.get("paths") or {}
    for key, task in snapshot["tasks"].items():
        card = task["card"]
        if card and card["kind"] == "merge" and raw.get("ahead", {}).get(task["holder"]) == 0:
            out.append(_found("card_no_work", key, "a merge card on a branch with no commit ahead of its base"))
        if task["next_actor"] == "rig" and task["state"] in ("queued", "waiting") and key in paths and not paths[key]:
            out.append(_found("rig_no_path", key, "the rig's, and nothing it does can move it"))
        if key in (raw.get("park_kind") or {}) and bool(raw["park_kind"][key]) != bool(task.get("owner_hold")):
            out.append(_found("park_split", key, "dispatcher reads %r, the model %r" % (raw["park_kind"][key], task.get("owner_hold"))))
        if task["stop"] and (verdicts.get(key) or [""])[0] == "eligible":
            out.append(_found("stopped_dispatched", key, "stopped (%s) and eligible for the dispatcher" % task["stop"]))
        if task["holder_rule"] == "a" and now - float(task.get("merged_at") or now) > MERGED_OPEN_S:
            out.append(_found("merged_open", key, "merged, and the task file is still open"))
    for cid, room in snapshot["rooms"].items():
        plan = room.get("close")
        if plan and plan.get("due_at") and now - plan["due_at"] > LEFTOVER_S:
            out.append(_found("leftover", cid, "%s room %.0f h past its close time" % (plan["rule"], (now - plan["due_at"]) / 3600.0)))
    return out


def track_violations(found, previous, build):
    """`[{code, key, first_build, builds}]` of this build: a finding that stood in the previous one keeps its `first_build` and counts one more."""
    before = {(v["code"], v["key"]): v for v in previous or []}
    out = []
    for item in found:
        old = before.get((item["code"], item["key"]))
        out.append({"code": item["code"], "key": item["key"], "detail": item["detail"], "first_build": old["first_build"] if old else build,
                    "builds": old["builds"] + 1 if old else 1})
    return out


def standing(violations, builds=TOLD_BUILDS):
    """The tracked findings that have stood `builds` builds in a row."""
    return [v for v in violations if v["builds"] >= builds]
