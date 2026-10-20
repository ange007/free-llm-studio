"""`rigcore.dispatcher.scouting` - the model-assisted steps before a room: the completions the splitter and the scout are given, whether the scout is
on, its reminders of a task that waits for a person, and the triage that puts tasks a room can start on as they are before tasks that still need a plan.
"""
import io
import os
import time
import urllib.error

import rigcore.common.config as _config
import rigcore.dispatcher.eligibility as _eligibility
import rigcore.dispatcher.explain as _explain
import rigcore.dispatcher.knobs as _knobs
import rigcore.dispatcher.optional as _optional
import rigcore.dispatcher.panelio as _panelio
import rigcore.dispatcher.taskstate as _taskstate


def split_complete_for(task):
    """The `complete(system, user)` the splitter is given: one completion on the `strong` lane."""
    def complete(system, user):
        return _optional.rig_split.gateway_complete(_config.rig_setting("LITELLM_URL", ""), _optional.rig_split.read_key(_knobs.SPLIT_KEY_FILE),
                                          system, user, task=task)
    return complete


def split_alt_complete_for(task):
    """The same ask on ANOTHER lane (`rigcore.split.FALLBACK_LANE`), for the splitter's last attempt after two unreadable
    answers from the first lane."""
    def complete(system, user):
        return _optional.rig_split.gateway_complete(_config.rig_setting("LITELLM_URL", ""), _optional.rig_split.read_key(_knobs.SPLIT_KEY_FILE),
                                          system, user, task=task, lane=_optional.rig_split.FALLBACK_LANE)
    return complete


def triage_ready():
    """Whether the installed rigcore.scout knows the triage rules (the rigcore half may be installed after this file)."""
    return _optional.rig_scout is not None and hasattr(_optional.rig_scout, "triage")


def scout_complete_for(task):
    """The `complete(system, user)` the scout is given: one completion on the `lead` lane, caller `lead-scout`. A lane
    set for the scout (`AUTODISPATCH_SCOUT_LANE`, or `lane` in the scout policy: a short-prompt fast lane once the
    gateway has one) is asked first; a gateway that does not know it (400/403/404) is asked again on the default."""
    def complete(system, user):
        url, key = _config.rig_setting("LITELLM_URL", ""), _optional.rig_split.read_key(_knobs.SPLIT_KEY_FILE)
        extra = {}
        lane = _optional.rig_scout.scout_lane(_optional.rig_scout.load_policy(_knobs.SCOUT_POLICY_FILE)) if triage_ready() else ""
        if lane and lane != _optional.rig_split.LANE:
            extra["lane"] = lane
        try:
            return _optional.rig_split.gateway_complete(url, key, system, user, task=task, caller=_optional.rig_scout.SCOUT_CALLER,
                                              max_tokens=4000, **extra)
        except urllib.error.HTTPError as exc:
            if not extra or exc.code not in (400, 403, 404):
                raise
            _explain.say_line("  scout lane %s is not available (%s) - asking %s" % (extra["lane"], exc.code, _optional.rig_split.LANE))
            return _optional.rig_split.gateway_complete(url, key, system, user, task=task, caller=_optional.rig_scout.SCOUT_CALLER,
                                              max_tokens=4000)
    return complete


def scout_on():
    return _optional.rig_split is not None and _optional.rig_scout is not None and _knobs.SCOUT_MODE != "off" \
        and _optional.rig_scout.load_policy(_knobs.SCOUT_POLICY_FILE)["enabled"]


def scout_reminders(state, policy):
    """A task that waits on `needs a person` (a contradiction the scout could not resolve) is told again after
    `clarify_days` - never a silent pile-up."""
    for task, kept in list((state.get("scout") or {}).items()):
        if kept.get("route") not in ("blocked", "unclear") or kept.get("status") != "scouted":
            continue
        told = float(kept.get("told_at") or kept.get("at") or 0)
        if time.time() - told < policy["clarify_days"] * 86400:
            continue
        fields, _text = _taskstate.front_matter(os.path.join(_knobs.PROJECTS_ROOT, kept.get("project", ""), "docs", "TASKS", task + ".md"))
        mine = str((fields or {}).get("blocked_on") or "")
        if not fields or not (_optional.rig_scout.NEEDS_PERSON in mine or _optional.rig_scout.OLD_CLARIFY_MARK in mine):
            continue                                                  # answered, or the file is gone
        kept["told_at"] = time.time()
        _explain.tell("*rig-autodispatch: %s/%s is still waiting for a person* (%s). %s"
             % (kept.get("project"), task, _optional.rig_scout.NEEDS_PERSON, mine[:300]),
             urgent=True, kind="scout-remind-%s" % task, state=state, category="rooms", every_h=policy["clarify_days"] * 24, task=task)


def kept_scout_why(state, task):
    return "the scout judged it large: %s" % str(((state.get("scout") or {}).get(task) or {}).get("why") or "")[:160]


def scout_step(project, task, text, root, state, live, called, force_large=""):
    """The scout for one candidate. Returns `(action, extra, used_call)`; `action` is `dispatch` (small or
    medium: the plan is in the task file), `skip` (blocked by a contradiction, or waiting for the tick's one planning
    call), `split` (large - including a task with no runnable check, whose stage 0 is `make the check`: the splitter is
    forced, `extra` is the scout's reading) or `old` (not scouted: the splitter's own rules decide, as before the scout
    existed). Whatever the route, the scout's assumptions are told once (`Припущення: ...`). `force_large` (why, from `ladder_split_why`) makes
    the route `large` whatever the plan says - a plan that called the task small is not kept: its rooms were rejected on every rung."""
    policy = _optional.rig_scout.load_policy(_knobs.SCOUT_POLICY_FILE)
    kept = state.setdefault("scout", {})
    entry = kept.get(task)
    if force_large and isinstance(entry, dict) and entry.get("route") in ("small", "medium"):
        kept.pop(task, None)
        entry = None
    if _optional.rig_scout.still_valid(entry, root, text):
        if entry["route"] in ("small", "medium"):
            return "dispatch", "", False
        if entry["route"] == "large":
            return "split", entry.get("extra") or "", False
        _explain.say_line("  %s/%s: scouted as blocked - waiting for a person to settle the contradiction in the task file"
            % (project, task))
        return "skip", "", False
    if not live:
        _explain.say_line("  DRY RUN: %s/%s has no valid scout plan - one `lead` completion would plan it before dispatch"
            % (project, task))
        return "old", "", False
    if isinstance(entry, dict) and entry.get("status") in ("unavailable", "invalid") \
            and time.time() - float(entry.get("at") or 0) < _knobs.SPLIT_RETRY_H * 3600:
        _explain.say_line("  %s/%s: scout %s at %s - dispatching by the splitter's rules for %.0f h"
            % (project, task, entry["status"], time.strftime("%H:%M", time.gmtime(entry["at"])), _knobs.SPLIT_RETRY_H))
        return "old", "", False
    if called:
        _explain.say_line("  %s/%s: unscouted - its scout waits for the next tick (one planning call per tick)" % (project, task))
        return "skip", "", False
    _explain.say_line("scouting %s/%s before dispatch" % (project, task))
    res = _optional.rig_scout.run_scout(root, project, task, scout_complete_for(task), _knobs.PROJECTS_ROOT, write=True, policy=policy,
                              force_large=force_large)
    status = res["status"]
    if status in ("not-found", "has-stages"):
        return "old", "", False
    if status != "scouted":
        _explain.say_line("  scout result: %s - %s (%.0f s)" % (status, str(res.get("why"))[:300], res.get("elapsed_s", 0)))
        kept[task] = {"status": status, "at": time.time(), "why": str(res.get("why") or "")[:300], "project": project}
        return "old", "", False          # a scout that could not plan does not use up the tick's splitter call
    plan = res["plan"]
    saved = _optional.rig_split.save_plan_record(_knobs.PLAN_RECORDS_DIR, _optional.rig_scout.record(res))
    kept[task] = {"status": "scouted", "route": res["route"], "at": time.time(), "project": project,
                  "base": res["base"], "text_sha": res.get("text_sha") or "", "why": res["why"][:300],
                  "files": list(plan["files"]), "lane": res["lane"], "elapsed_s": res["elapsed_s"],
                  "extra": _optional.rig_scout.split_extra(res)[:3000] if res["route"] == "large" else "", "record": saved,
                  "assumptions": list(res.get("assumptions") or []), "stage0": res.get("stage0") or None,
                  "size": res.get("size")}
    _explain.say_line("  scout result: %s (%s) in %.0f s%s%s" % (res["route"], res["why"], res["elapsed_s"],
                                                    ", lane %s" % res["lane"] if res["lane"] else "",
                                                    " - NOT written: %s" % res["commit_error"]
                                                    if res.get("commit_error") else ""))
    if res["route"] == "blocked":
        _explain.tell(_optional.rig_scout.blocked_notice(res), urgent=True, kind="scout-blocked-%s" % task, state=state,
             category="rooms", every_h=24 * 365, task=task)
        return "skip", "", True
    if res["route"] != "large" and _optional.rig_scout.assumptions_notice(res):
        # a large task's assumptions ride on the split's own notice (rigcore.split.notice)
        _explain.tell(_optional.rig_scout.assumptions_notice(res), urgent=False, kind="scout-assumed-%s" % task, state=state,
             category="rooms", every_h=24 * 365, task=task)
    if res["route"] == "large":
        return "split", kept[task]["extra"], True
    return "dispatch", "", True


_PROMOTED = [None]          # the entry triage_order() moved to the front to be scouted this tick, or None

_KIND = {}                  # (project, task) -> the class triage_order() gave it this tick


def triage_order(candidates, state, live):
    """`candidates` (best first) reordered so that tasks a room can start on as they are come before tasks that still
    need the scout (rig-bridge-2026-10-06-the-dispatcher-prefers-staged-tasks-with-a-check). `rigcore.scout.triage`
    classes each one by rules, no model: `bypass`/`staged` (a stage with a measurable check, or the owner's
    `scout: skip`), `direct` (a measurable check, at most 3 files, a short acceptance - or already planned by the
    scout), `scout` (anything else). The order inside a class is the pool's own rank. So that a task that needs the
    scout is never starved by a full queue of direct ones, the best-ranked one that still has no plan is scouted first
    in a live tick (its call is the tick's one planning call; a small result is dispatched at once, a large one is
    split and its stage 1 is the next tick's staged candidate). `AUTODISPATCH_PREFER_DIRECT=off`, or `prefer_direct:
    false` in the scout policy, keeps the pool's order."""
    if not triage_ready() or _knobs.PREFER_DIRECT == "off":
        return candidates
    policy = _optional.rig_scout.load_policy(_knobs.SCOUT_POLICY_FILE)
    if not policy["prefer_direct"]:
        return candidates
    records = _panelio.read_room_failures()
    scouting = scout_on()
    tagged, counts, pending = [], {}, None
    top = max((_eligibility.project_priority(c[1]) for c in candidates), default=0)
    for index, entry in enumerate(candidates):
        _key, project, row = entry
        task = row["id"]
        root = os.path.join(_knobs.PROJECTS_ROOT, project)
        tasks_dir = os.path.join(root, "docs", "TASKS")
        kind, why, planned, cached = _optional.rig_scout.TRIAGE_DIRECT, "unchanged: the task file cannot be read", False, None
        try:
            with io.open(os.path.join(tasks_dir, task + ".md"), encoding="utf-8", errors="replace") as fh:
                text = fh.read(200000)
            cached = (state.get("scout") or {}).get(task)
            valid = _optional.rig_scout.still_valid(cached, root, text)
            ladder = _taskstate.ladder_split_why(project, task, row)
            if ladder:                                           # rejected on every rung: it goes to the scout and the splitter, never to a room
                kind, why = _optional.rig_scout.TRIAGE_SCOUT, ladder
            elif _optional.rig_split is not None and _optional.rig_split.has_stages(tasks_dir, task):
                kind, why = _optional.rig_scout.TRIAGE_DIRECT, "its stages exist"
            elif valid and cached.get("route") in ("small", "medium"):
                kind, why = _optional.rig_scout.TRIAGE_DIRECT, "the scout planned it (%s)" % cached["route"]
            elif isinstance(cached, dict) and cached.get("status") == "scouted" and not valid:
                kind, why = _optional.rig_scout.TRIAGE_SCOUT, "its scout plan is stale (the task or a planned file changed)"
            else:
                got = _optional.rig_scout.triage(project, root, task, text, records, policy)
                kind, why = got["kind"], got["why"]
                planned = valid
        except Exception as error:                                       # noqa: BLE001 - a rule that cannot read keeps the order
            why = "triage not judged (%s)" % str(error)[:80]
        counts[kind] = counts.get(kind, 0) + 1
        _KIND[(project, task)] = kind
        tagged.append((-_eligibility.project_priority(project), _optional.rig_scout.TRIAGE_ORDER[kind], index, entry, kind, why))
        failed = isinstance(cached, dict) and cached.get("status") in ("unavailable", "invalid") \
            and time.time() - float(cached.get("at") or 0) < _knobs.SPLIT_RETRY_H * 3600      # its scout is retried later
        if kind == _optional.rig_scout.TRIAGE_SCOUT and not planned and not failed and pending is None \
                and _eligibility.project_priority(project) == top:   # only inside the top priority: a lower project never jumps the queue
            pending = entry
    tagged.sort(key=lambda item: item[:3])           # priority first, then the triage class, then the pool's own rank
    ordered = [item[3] for item in tagged]
    _explain.say_line("triage: %s" % ", ".join("%d %s" % (counts[k], k) for k in sorted(counts)))
    for _p, _o, _i, entry, kind, why in tagged[:8]:
        _explain.say_line("  %-6s %-28s %-62s %s" % (kind, entry[1], entry[2]["id"][:62], why[:120]))
    if live and scouting and pending is not None and ordered and ordered[0] is not pending:
        ordered.remove(pending)
        ordered.insert(0, pending)
        _PROMOTED[0] = pending
        _explain.say_line("  %s/%s needs the scout and is asked first, so a full queue of direct tasks never starves it"
            % (pending[1], pending[2]["id"]))
    return ordered


__all__ = ['_KIND', '_PROMOTED', 'kept_scout_why', 'scout_complete_for', 'scout_on', 'scout_reminders', 'scout_step', 'split_alt_complete_for', 'split_complete_for', 'triage_order', 'triage_ready']
