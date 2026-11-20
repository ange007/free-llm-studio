"""`rigcore.panel.dash_tables` - the dashboard's task table, model queues, groups, routing policy and usage blocks
(`GET /api/dash/{tasks,queues,groups,policy,usage}`), each cached and fetched separately.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). Review-server's own
globals (`cached`, `tasks`, `fetch`, `LITELLM`, ...) are reached lazily through `_legacy_panel`, always inside a function body."""

import os
import re
import time

import rigcore.common.attemptrank as _attemptrank
import rigcore.common.clock as _clock
import rigcore.common.filestore as _fs
import rigcore.common.laneroles as _laneroles
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.places as _places
import rigcore.common.roomburn as _roomburn
import rigcore.common.scrub as _scrub
import rigcore.common.stateholders as _stateholders
import rigcore.common.taskfile as _taskfile
import rigcore.panel.models as _rigcore_models
import rigcore.panel.stores as _stores
import rigcore.panel.taskclose as _taskclose
from rigcore import _legacy_panel
import rigcore.panel.taskwrite as _taskwrite
import rigcore.panel.rooms as _rooms
import rigcore.panel.roomadmission as _roomadmission
import rigcore.panel.taskrelations as _taskrelations
import rigcore.panel.stages as _stages
import rigcore.panel.taskrows as _taskrows


# rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done: any of the shapes a room has
# actually used for its own closing note, measured across pie-js-18 ("## Closed"), pie-js-19
# ("## Verification log") and the agents project ("## Outcome", no date) - read only as a fallback,
# when `OUTCOME_HEAD_RE` (the rig's own dated section) is not in the file at all.
ROOM_CLOSING_HEAD_RE = re.compile(r"^## (Closed|Verification log|Outcome)\b.*$", re.M)


def _parse_done_task(path):
    """{"how", "merged_sha", "rooms", "summary"} out of a file already moved to `done/` - the rig's
    own `## Outcome (rig, <date>)` section when `move_task_file_committed()` wrote one, else the first
    lines of whichever closing heading the room itself used. Never raises: a file this can make no
    sense of still gets a row, with empty facts and no summary."""
    text = _fs.read_text(path, 20000)
    how, sha, rooms, summary = "?", "", [], ""
    head = _taskclose.OUTCOME_HEAD_RE.search(text)
    if head:
        section_lines = text[head.end():].splitlines()
        for line in section_lines[:12]:
            s = line.strip()
            if s.startswith("- how:"):
                how = s.split(":", 1)[1].strip()
            elif s.startswith("- merged commit:"):
                sha_hit = re.search(r"`([0-9a-f]+)`", s)
                if sha_hit:
                    sha = sha_hit.group(1)
            elif s.startswith("- rooms:"):
                rooms = re.findall(r"`([0-9a-f]{4,})`", s)
        body_lines = [ln for ln in section_lines if ln.strip()][:5]
        summary = "\n".join(body_lines)
    else:
        room_head = ROOM_CLOSING_HEAD_RE.search(text)
        if room_head:
            body_lines = [ln for ln in text[room_head.end():].splitlines() if ln.strip()][:5]
            summary = "\n".join(body_lines)
    return {"how": how, "merged_sha": sha, "rooms": rooms, "summary": summary}


def _done_recent_for(done_dir, limit=20):
    """The last `limit` tasks closed into `done_dir`, newest first, by mtime - `move_task_file_committed()`
    checks the file out fresh into a scratch worktree on every close, so its mtime is close enough to
    the actual close time to sort by, the same approximation `dash_tasks()`'s own `age` already makes
    for open files."""
    names = _fs.names(done_dir, ".md")
    rows = []
    for name in names:
        path = os.path.join(done_dir, name)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            mtime = 0
        rows.append((mtime, name, path))
    rows.sort(key=lambda row: row[0], reverse=True)
    out = []
    for mtime, name, path in rows[:limit]:
        facts = _parse_done_task(path)
        out.append({"id": name[:-3],
                    "closed_at": _clock.owner_day(mtime) if mtime else "",
                    "how": facts["how"], "merged_sha": facts["merged_sha"],
                    "rooms": facts["rooms"], "summary": facts["summary"]})
    return out


def pick_task_room(rooms_by_cid, recommended_cid):
    """The room `dash_tasks()` shows for a task: its current attempt's own (`taskrows.current_attempts`, the reading the decide door
    asks), when it is among `rooms_by_cid` (the rooms that may speak as the current attempt, listed this pass), else `None` - and then the
    task has no room on its row, never another attempt's (2026-10-31: the row named the predecessor 58150580 while the current attempt was
    its heir 5b803737, parked; the owner's fixes on rooms the cards named were refused 8 times).

    rig-panel-2026-09-27-a-folded-item-reads-the-wrong-attempts-status: measured on pie-js-15 -
    `dash_tasks()` let whichever room the canvas happened to answer with last for a task's own `task`
    tag win outright, so a legacy second attempt (0c6429f5, its own worktree broken) overwrote the
    recommended one's (902c23b8) status simply by sorting after it.
    """
    if not recommended_cid:
        return None
    return next((row for cid, row in rooms_by_cid.items() if _attemptrank.is_current(cid, recommended_cid)), None)


def dash_tasks():
    """Open and closed task files, per project, read from the files rather than from an index."""
    def produce():
        found = {}
        burn = _roomburn.of_task(_legacy_panel.SNAP_DIR)         # rooms opened / thrown away empty per task today (rigcore.common.roomburn)
        for project in _stores.project_dirs():
            root = os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS")
            if not os.path.isdir(root):
                continue
            entry = found.setdefault(project, {"open": [], "done": 0, "done_recent": []})
            for name in _fs.names(root, ".md"):
                path = os.path.join(root, name)
                try:
                    age = (time.time() - os.path.getmtime(path)) / 86400.0
                    head = _fs.read_text(path, 1200)
                except OSError:
                    head, age = "", 0
                # What is left to do, so the panel can offer to start work only where there is any. The
                # whole file is read for this (they run a few kilobytes); `head` above is only the front
                # matter and the boxes are spread through the body.
                body = _fs.read_text(path, 60000) or head
                # rig-panel-2026-09-27: the same relation fields the review list reads, so the tasks
                # tree page and the review list say one thing about one task, never two.
                facts = _taskrelations.task_file_facts(path)
                task_id = name[:-3]
                stated_parent = facts.get("parent") or ""
                inferred_parent = _taskrelations.infer_parent(project, task_id) if not stated_parent else ""
                entry["open"].append({"id": task_id,
                                      "severity": _taskfile.severity(facts.get("severity")) or facts.get("severity") or "?",
                                      "age": round(age, 1),
                                      # `boxes` distinguishes "a checklist with nothing left" from
                                      # "a file that never had a checklist" - only the first is finished.
                                      "todo": body.count("- [ ]"),
                                      "boxes": body.count("- ["),
                                      "words": len(body.split()),
                                      "about": facts.get("about") or "",
                                      "parent_task": stated_parent or inferred_parent,
                                      "parent_inferred": bool(inferred_parent and not stated_parent),
                                      "depends_on": facts.get("depends_on") or "",
                                      "carried_from": facts.get("carried_from") or "",
                                      "blocked_on": facts.get("blocked_on") or "",
                                      "kind": facts.get("kind") or "",
                                      "assumptions": facts.get("assumptions") or [],
                                      # rig-panel-2026-09-27-tasks-that-need-a-person: judge_task()'s
                                      # own "a room has already worked it and left the file untouched"
                                      # refusal, read the same way here, so it shows on this page and
                                      # not only in the scheduler's own stdout.
                                      "cleared_on": _taskfile.field(body, "cleared_on"),
                                      "rooms_opened": burn.get((project, task_id), {}).get("opened", 0),
                                      "empty_rooms": burn.get((project, task_id), {}).get("empty", 0)})
            done = os.path.join(root, "done")
            if os.path.isdir(done):
                entry["done"] = len(_fs.names(done, ".md"))
                # rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done: `done` stays
                # the bare count (compatibility - the tasks page, and anything reading it, kept
                # working the same as before this existed); `done_recent` is the new, richer answer.
                entry["done_recent"] = _done_recent_for(done, limit=20)

        # Which task each live conversation is on. A room in any state counts as "taken": a stuck room is
        # resumed, not duplicated, and two rooms in the same worktree fight over the same files.
        taken = {}
        # rig-panel-2026-09-27-a-folded-item-reads-the-wrong-attempts-status: every room tagged with
        # this task, keyed by its own cid - kept beside `taken` (which still holds whichever the loop
        # below saw last, the old fallback) so a recommended attempt can be picked out of them once
        # every room has been read, not decided room by room as the canvas happens to answer. Named
        # `room_candidates`, not `candidates` - this closure already has a nested `candidates()`
        # (above, the project-directory walk); a same-named local here shadowed it for the *whole*
        # function scope and broke that call with `UnboundLocalError`, caught live before this ever
        # reached production (see the commit message).
        room_candidates = {}
        speakers = {}                                              # the same, only the rooms that may speak for their task
        if_current = {}                                            # ... and those that speak when they are its current attempt
        by_tag_project = {}
        # rig-panel-34 (c): what this pass moved into `done/`, so the answer it returns is not the
        # list it read a moment before the move. Outside the `try` below, which rebinds `taken` on a
        # failure and would otherwise lose it.
        closed = set()
        # rig-autodispatch-2026-09-27-a-merged-or-superseded-room-still-reads-as-holding-it: hoisted
        # above the `try` (unlike its own inner try below) so a candidate task always gets a
        # `recommended_cid` field - "" rather than an AttributeError - even when the outer canvas call
        # itself fails and `taken` is thrown away below.
        recommended_cid = {}
        model = _stateholders.holders() or {}                            # the state model's holders, {} when it has not built lately
        bridge = _stores.bridge_state()                                # the stall guard's tries and give-ups (`stores.stall_of`)
        try:
            for room in _legacy_panel.canvas_rooms(timeout=45):
                tag = (room.get("tags") or {}).get("task")
                if tag:
                    # rig-panel-34: what the room itself said, beside - never instead of - the status
                    # this page infers from `execution_status` and the plan's boxes. The two disagree
                    # in exactly the interesting cases (a `finished` room that reported `blocked`), and
                    # the inferred half is the weaker one: `room-outcome-audit`'s own docstring says
                    # the canvas cannot tell "did the work" from "produced a closing sentence".
                    seen = _taskwrite.record_outcome(str(room.get("id") or ""), room.get("tags") or {})
                    # rig-panel-34 (c): the other half. The claim below is the room's own word;
                    # `room_gate()` carries `merge_allowed`'s, computed in `bridge.py` and published
                    # into the same tags. Shown beside each other because together, and only together,
                    # they move the file. rig-panel-49 moved the gate half into `room_gate()` so the
                    # task detail endpoint can return the identical answer instead of its own.
                    # rig-panel-2026-09-27-each-task-says-who-acts-next: the same fields the review
                    # list's card carries (`overlay_fix_loop_fields`), read off this room's own tags
                    # the same way - `taskStatus()` (panel.js) is the one classifier both pages use.
                    exec_status = room.get("execution_status") or ""
                    fail = (_rooms.room_fail(str(room.get("id") or "")) or {}) if exec_status in ("error", "stuck") else {}
                    fail_code = fail.get("code") or ""
                    cid = str(room.get("id") or "")
                    row = dict(_legacy_panel.room_gate(seen, cid),
                              cid=room["id"][:8],
                              room_id=cid,
                              status=exec_status,
                              outcome=seen.get("outcome") or "",
                              outcome_note=seen.get("outcomenote") or "",
                              outcome_quote=seen.get("outcomequote") or "",
                              fail_code=fail_code,
                              fail_kind=_scrub.fail_kind("%s %s" % (fail_code, fail.get("detail") or "")) if fail_code else "",
                              auto_fix_rounds=int(seen.get("autofixrounds") or 0)
                                              if str(seen.get("autofixrounds") or "").isdigit() else 0,
                              review_rounds=int(seen.get("reviewrounds") or 0)
                                            if str(seen.get("reviewrounds") or "").isdigit() else 0,
                              review_cid=seen.get("reviewcid") or "",
                              review_verdict=seen.get("reviewverdict") or "",
                              # rig-autodispatch-2026-09-27-a-merged-or-superseded-room-still-reads-as-
                              # holding-it: `merged` is the bridge's own tag (TAG_FIELDS -> `merged`),
                              # already in `seen` (record_outcome() returns the room's own tags,
                              # augmented, never replaced) - `room_gate()`'s GATE_EMPTY never carried it,
                              # so a merged room (pie-js-19: 0b043ca4) read as an ordinary open one to
                              # every reader of this row, judge_task() included.
                              merged=_mergetruth.tags_merged(seen),          # the flag, or git's answer (`mergedgit`)
                              updated=str(room.get("updated_at") or room.get("created_at") or ""),
                              last_step=(_roomadmission.room_last_step(cid, str(room.get("created_at") or ""))
                                         if exec_status in _places.SILENT_STATES else None),
                              paid_consent_open=_stores.paid_consent_open(cid),
                              **(_stores.stall_of(cid, bridge) if exec_status in ("running", "idle", "paused") else {}))
                    # silent past the hold: no place, the next room continues the branch (`places.released`, the dispatcher's and the model's rule)
                    row["released"] = (_places.released(exec_status, _stores.goal(cid), row["last_step"])
                                       if exec_status in _places.SILENT_STATES else False)
                    room_candidates.setdefault(tag, {})[cid] = row
                    if _places.speaks_for_task(room.get("tags") or {}, _stores.goal(cid)):     # never a reviewer, never a room whose task moved on
                        speakers.setdefault(tag, {})[cid] = row
                    if _places.speaks_for_task(room.get("tags") or {}, _stores.goal(cid), current=True):   # ... unless it is the current attempt, parked
                        if_current.setdefault(tag, {})[cid] = row
                    by_tag_project[tag] = str((room.get("tags") or {}).get("project") or "")
                    if _taskwrite.close_task_on_verdict(cid, seen):
                        closed.add((str((room.get("tags") or {}).get("project") or ""), tag))
            # The task's current attempt (`taskrows.current_attempts`: `tasks()`'s fold, `attemptrank`, the reading `/api/tasks` serves the
            # decide door) is the task's room, parked for the owner too (`places.speaks_for_task(current=True)`, owner decision 2026-10-31: the
            # card names it and offers what its doors accept); when the canvas does not list it the row has NO room - never another attempt's
            # (2026-10-31, 8 refused fixes). Only when nothing names a current attempt does the speaking room that worked last stand in.
            # The one state model's holder, while its snapshot is fresh, is that current attempt (`common.stateholders`); a task it names no room for has none.
            try:
                recommended_cid = _taskrows.current_attempts()
            except Exception:                                    # noqa: BLE001 - falls back to the room that worked last
                recommended_cid = {}
            for tag, rooms_by_cid in if_current.items():
                best = recommended_cid.get((by_tag_project.get(tag, ""), tag))
                picked = pick_task_room(rooms_by_cid, best)
                if picked is not None:
                    taken[tag] = picked
                elif (by_tag_project.get(tag, ""), tag) not in recommended_cid and speakers.get(tag):
                    taken[tag] = max(speakers[tag].values(), key=lambda r: str(r.get("updated") or ""))
        except Exception:                                          # noqa: BLE001 - the list is still useful
            taken = {}
        fix_recommended = {}                                       # {project: {task: cid}}: once per request, shared through remember_fix_inputs
        for (rec_project, rec_task), rec_cid in recommended_cid.items():
            fix_recommended.setdefault(rec_project, {})[rec_task] = rec_cid
        _rooms.remember_fix_inputs("tasks", fix_recommended)
        for project, entry in found.items():
            gone = [name for proj, name in closed if proj == project]
            if gone:
                entry["open"] = [item for item in entry["open"] if item["id"] not in gone]
                entry["done"] += len(gone)
            carriers = _stages.carriers(entry["open"])       # the later stages a stage 0's test is carried to (`carried_from:` of their files)
            stop = _rooms.project_stop(project)              # the rig opens no room here by itself (its own repository, a paused project): once per project
            for task in entry["open"]:
                task["stop"] = stop
                task["carried_by"] = carriers.get(task["id"], [])
                task["room"] = taken.get(task["id"]) or {}
                task["room_by"] = "state" if (project, task["id"]) in model else ""      # `states.task_room` takes it as it is then
                task["owner_hold"], task["cause"] = _rooms.task_cause_fields(project, task["id"], task.get("cleared_on"), task["room"],
                                                                         recommended=fix_recommended.get(project) or {})
                # the stages this one depends on whose stage-0 room is approved and carried: nothing to wait for, they are never merged alone
                task["carried_deps"] = [dep for dep in _taskfile.depends_ids(task.get("depends_on"))
                                        if (taken.get(dep) or {}).get("carried_ok")]
                # the dependencies the owner REJECTED (`taskfile.task_place`): the dispatcher holds the task on them for good (`dispatcher.eligibility`) and the row says so
                task["rejected_deps"] = _taskfile.rejected_deps(os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS"), task.get("depends_on"))
                # rig-autodispatch-2026-09-27-a-merged-or-superseded-room-still-reads-as-holding-it:
                # named independently of `task["room"]` - a recommended attempt can exist (a git branch,
                # `pick_recommended_attempt()`'s own ranking) even when no *live* room speaks for it any
                # more (pie-js-15's 902c23b8: its branch exists, its room does not), so this is not
                # simply "the recommended room's own cid" - it is "which cid, if any, is recommended",
                # read the same way whether or not `taken` above ever saw it.
                task["recommended_cid"] = str(recommended_cid.get((project, task["id"])) or "")[:8]
                # rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done, clause 3: which
                # other rooms already tried this task - out of `room_candidates`, already built above
                # from the one `/api/conversations/search` this pass already made, so this costs no
                # extra canvas call per row. "Earlier" means every candidate that is not the one this
                # row is already showing (`task["room"]`/`recommended_cid`).
                current_cid8 = (task["room"] or {}).get("cid") or task["recommended_cid"]
                others = [r for r in room_candidates.get(task["id"], {}).values()
                         if r.get("cid") != current_cid8]
                if others:
                    others.sort(key=lambda r: r.get("updated") or "", reverse=True)
                    last = others[0]
                    reason = last.get("fail_code") or last.get("outcome") or ""
                    last_status = last.get("status") or "?"
                    task["prior_attempts"] = {
                        "n": len(others),
                        "last_cid": last.get("cid") or "",
                        "last": last_status + (": %s" % reason if reason and reason != last_status else ""),
                    }
        return found
    return _legacy_panel.cached("dash_tasks", 120, produce)


def dash_queues():
    """The tier aliases, what each one leads to, and the chain behind it.

    Read from the mirrored `config.yaml`: it is what `model-plan` wrote, and the fallback chains are the
    answer to "which queues do we have". The mirror's age is reported with it - a dashboard that shows a
    stale chain as current is worse than one that admits the date.
    """
    def produce():
        path = os.path.join(_legacy_panel.MIRROR, "config.yaml")
        out = {"age_hours": None, "deployments": {}, "chains": [], "error": ""}
        text = _fs.read_text(path, None, None)
        if text is None:
            out["error"] = "config.yaml is not readable here"
            return out
        out["age_hours"] = round((time.time() - os.path.getmtime(path)) / 3600.0, 1)

        out["deployments"] = _rigcore_models.heads_of(_stores.gateway_deployments())     # the head of each lane: the gateway's own list
        # the fallback ORDER is router_settings, which the gateway does not list: read from the written config

        # `router_settings.fallbacks` is a list of one-key mappings: alias -> [next, next, …]
        inside, current = False, None
        for line in text.splitlines():
            if line.startswith("router_settings:"):
                inside = True
                continue
            if inside and line.startswith("  fallbacks:"):
                current = []
                continue
            if current is not None:
                hit = re.match(r"^  - (\S+):\s*$", line)
                if hit:
                    current.append({"alias": hit.group(1), "chain": []})
                    continue
                hit = re.match(r"^\s+- (\S+)\s*$", line)
                if hit and current:
                    current[-1]["chain"].append(hit.group(1))
                    continue
                if line and not line.startswith(" "):
                    break
                if re.match(r"^  [a-z_]+:", line):
                    break
        out["chains"] = current or []
        out["main"] = list(_laneroles.lanes("panel_main"))
        return out
    return _legacy_panel.cached("dash_queues", 300, produce)


def dash_groups():
    """What the gateway itself says it serves right now."""
    def produce():
        try:
            data = _legacy_panel.fetch(_legacy_panel.LITELLM + "/model_group/info", _legacy_panel.litellm_key(), timeout=30)
        except Exception as error:                                # noqa: BLE001
            return {"error": str(error)[:120], "rows": []}
        rows = []
        for row in data.get("data") or []:
            rows.append({"group": row.get("model_group"), "providers": row.get("providers") or [],
                         "context": row.get("max_input_tokens"),
                         "price_in": row.get("input_cost_per_token")})
        rows.sort(key=lambda row: str(row["group"]))
        return {"error": "", "rows": rows}
    return _legacy_panel.cached("dash_groups", _legacy_panel.DASH_TTL, produce)


def dash_policy():
    """What the policy currently forbids or pins, from the mirrored providers.yaml."""
    def comments_by_key(path):
        """The reason a model is denied, taken from the comments around its entry.

        The file writes many of them as `reason: # auto: daily limit (2026-09-07), spent 20/20` - the value
        is a comment, so a parser returns None and the page showed an empty cell for a whole family of
        entries. The comment on the line and the block above it are the reason; the date in them is when the
        decision was taken.
        """
        found, block = {}, []
        inside = False
        for line in _fs.read_text(path).splitlines():
            stripped = line.rstrip("\n")
            if re.match(r"^[a-z_]+:", stripped):
                inside = stripped.startswith("deny:")
                block = []
                continue
            if not inside:
                continue
            if re.match(r"^\s*#", stripped):
                block.append(stripped.strip("# ").strip())
                continue
            key = re.match(r"^  (\S+):", stripped)
            if key:
                current = key.group(1)
                found[current] = {"block": " ".join(block)[:200], "inline": ""}
                block = []
                continue
            inline = re.match(r"^    reason:\s*#\s*(.+)$", stripped)
            if inline and found:
                found[list(found)[-1]]["inline"] = inline.group(1).strip()[:160]
            note = re.match(r"^\s*#\s*(.+)$", stripped)
            if note and found:
                extra = found[list(found)[-1]]
                extra["block"] = (extra["block"] + " " + note.group(1).strip())[:240]
        return found

    def produce():
        path = os.path.join(_legacy_panel.MIRROR, "providers.yaml")
        out = {"deny": [], "pins": [], "paid": {}, "age_hours": None, "error": ""}
        try:
            data = _fs.read_yaml(path, None)
            if data is None:
                raise ValueError("providers.yaml is not readable here")
            out["age_hours"] = round((time.time() - os.path.getmtime(path)) / 3600.0, 1)
            notes = comments_by_key(path)
        except Exception as error:                                # noqa: BLE001
            out["error"] = str(error)[:120]
            return out
        for model, rule in (data.get("deny") or {}).items():
            # A key that starts with a dash is a **suffix** rule: the planner matches a deny key as a
            # substring of the model id, and the policy uses that on purpose (the `-contributor` family
            # names its data-collecting variants that way, so a version-by-version ban kept losing).
            shown = ("*" + model) if model.startswith("-") else model
            note = notes.get(model) or {}
            if isinstance(rule, dict):
                reason = str(rule.get("reason") or "") or note.get("inline") or note.get("block") or ""
                tiers = list(rule.get("tiers") or [])
                # rig-model-2026-09-16: every entry now carries a `kind` (or deliberately none), and its
                # own honest duration - `until` for a window a clock reopens, `recheck_after` for a date
                # worth a fresh look without the ban lapsing, `recheck` for what that last look found.
                # None of the four were reaching this page before; the panel had nothing but the reason's
                # own prose to render a duration from.
                kind = str(rule.get("kind") or "").strip() or None
                until = str(rule.get("until") or "").strip() or None
                recheck_after = str(rule.get("recheck_after") or "").strip() or None
                recheck = str(rule.get("recheck") or "").strip() or None
            else:
                reason = str(rule) or note.get("block") or ""
                tiers = []
                kind = until = recheck_after = recheck = None
            # The date in the reason is when somebody last looked. Kept for the entries that still carry
            # no `kind` at all - the only date-ish thing known about those two rows - and sent alongside
            # the honest fields above rather than in place of them.
            when = re.search(r"(20\d\d-\d\d-\d\d)", reason + " " + note.get("block", ""))
            days = None
            if when:
                try:
                    days = int((time.time() - time.mktime(
                        time.strptime(when.group(1), "%Y-%m-%d"))) / 86400)
                except Exception:                                 # noqa: BLE001
                    days = None
            out["deny"].append({"model": shown, "reason": reason[:160], "tiers": tiers,
                                "decided": when.group(1) if when else "", "age_days": days,
                                "kind": kind, "until": until,
                                "recheck_after": recheck_after, "recheck": recheck})
        for tier, rule in (data.get("pin_head") or {}).items():
            if isinstance(rule, dict):
                out["pins"].append({"tier": tier, "model": str(rule.get("model") or ""),
                                    "until": str(rule.get("until") or "")})
        out["paid"] = {name: bool(value) for name, value in (data.get("paid") or {}).items()
                       if isinstance(value, bool)}
        out["deny"].sort(key=lambda row: row["model"])
        return out
    return _legacy_panel.cached("dash_policy", 300, produce)


# ───────────────────── the gateway's usage snapshot, read in one place ─────────────────────
#
# Three functions used to open `usage.json` for themselves - `dash_usage`, `dash_providers` and
# `dash_accounts` - each with its own try/except and not one of them looking at `version`, while
# `dash_routes()` two thousand lines down has refused an unknown `health.json` since the day it was
# written. Five readers agreeing by coincidence is not agreement; this is the one door they go through.
#
# It is also the only place that can absorb the seam. `model-usage-json` runs on the gateway (104) and
# this runs on the panel host (109), with a carrier between them on a fifteen-minute cycle - so for the
# length of one cycle a freshly deployed panel reads a snapshot the previous writer left behind. The
# names version 1 used are translated into version 2's here, once, and every reader above sees version
# 2's shape whatever is actually on disk.
USAGE_VERSIONS = (1, 2)


def usage_forward(data):
    """Version 1's field names as version 2 spells them - the rename, applied on the way in.

    Version 1 had two fields called `enabled` in one file answering two different questions: on a
    `limits.rows[]` row it was the policy's `paid:` switch for that lane, on an `allowances[]` row it
    was membership of the policy's top-level `enabled:` list (free, auto-routed). One page showed both,
    one card each, and they read as a contradiction about the same working lane (rig-panel-81). The old
    key is removed rather than left beside the new one: a name that answers a different question is not
    a fallback, and leaving it is how the next reader picks it up again (rig-panel-83).
    """
    for row in data.get("allowances") or []:
        if not isinstance(row, dict):
            continue
        if "auto_routed" not in row:
            row["auto_routed"] = bool(row.get("enabled"))
        row.pop("enabled", None)
    for row in (data.get("limits") or {}).get("rows") or []:
        if not isinstance(row, dict):
            continue
        if "lane_on" not in row:
            row["lane_on"] = row.get("enabled")
        row.pop("enabled", None)
    return data


def usage_snapshot():
    """`usage.json` as this panel reads it: one read, one version check, one set of field names."""
    path = os.path.join(_legacy_panel.MIRROR, "usage.json")
    blank = {"models": [], "totals": {}, "allowances": [], "limits": {}, "age_minutes": None}
    data = _stores.mirror_json("usage.json", None)
    try:
        if data is None:
            raise OSError("not readable")
        data["age_minutes"] = round((time.time() - os.path.getmtime(path)) / 60.0, 1)
    except OSError as error:
        return dict(blank, error="the snapshot is not there yet (%s)" % str(error)[:80])
    data.setdefault("error", "")
    version = data.get("version")
    if version not in USAGE_VERSIONS:
        # docs/contract.md §6: a consumer that reads a version it does not know says so and stops. An
        # empty card with a sentence is honest; a card drawn out of a shape nobody promised is not.
        return dict(blank, version=version, age_minutes=data.get("age_minutes"),
                    error="usage.json is version %s and this panel reads %s - it refuses to guess"
                          % (version, " or ".join(str(known) for known in USAGE_VERSIONS)))
    # `version` stays the file's own: it says which snapshot was read, which is a fact about the
    # gateway and the carrier. The *shape* handed on from here is always the current one.
    return usage_forward(data)


def dash_usage():
    """Per-model usage, from the snapshot the gateway writes for itself.

    Not read live: `/spend/logs` needs the gateway's master key, and that key stays on the gateway. The
    snapshot is written there by `model-usage-json` and copied into the mirror, so this reports its age.
    """
    return _legacy_panel.cached("dash_usage", 60, usage_snapshot)


__all__ = ['ROOM_CLOSING_HEAD_RE', 'USAGE_VERSIONS', '_done_recent_for', '_parse_done_task', 'dash_groups', 'dash_policy', 'dash_queues', 'dash_tasks', 'dash_usage', 'pick_task_room', 'usage_forward', 'usage_snapshot']
