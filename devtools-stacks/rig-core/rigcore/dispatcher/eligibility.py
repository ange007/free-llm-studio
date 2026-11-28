"""`rigcore.dispatcher.eligibility` - may a machine open a room on this task, in this project: the order of questions `judge_task` asks (a room on it,
the owner's turn, what the audit read, the cool-off, overlap with a running room, the file's own shape, its check) and the project's own
(`project_usable`: denied, held, full, backed off, a broken base, a staged tree). The answer is a sentence and a category, never a guess.
"""
import os
import re
import subprocess
import time

import rigcore.common.mergetruth as _mergetruth
import rigcore.common.waits as _waits
import rigcore.common.basepingate as _basepingate
import rigcore.common.cause as _cause
import rigcore.common.basebranch as _basebranch
import rigcore.common.cooloff as _cooloff
import rigcore.common.editsig as _editsig
import rigcore.common.filestore as _fs
import rigcore.common.holds as _holds
import rigcore.mechtrail as _mechtrail
import rigcore.common.i18n as _i18n
import rigcore.common.mergedstage as _mergedstage
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.redgatedue as _redgatedue
import rigcore.common.settings as _settings
import rigcore.common.taskfile as _taskfile
import rigcore.common.taskready as _taskready
from rigcore import _legacy_dispatcher
import rigcore.dispatcher.branches as _branches
import rigcore.dispatcher.explain as _explain
import rigcore.dispatcher.knobs as _knobs
import rigcore.dispatcher.optional as _optional
import rigcore.dispatcher.rooms as _rooms
import rigcore.dispatcher.taskstate as _taskstate
import rigcore.dispatcher.warmup as _warmup


def attempt_moved(rows, project, task, since=None):
    """True when the task's newest real attempt FAILED on its rung - rejected by its own review, or cut at the step limit or the calls ceiling
    (`parked.failed_attempts`: the ladder credited its lane) - so the ladder's next step is another rung, a refreshed plan or a re-split, never a repeat."""
    real = _parked.real_attempts(rows, project, task, since)
    failed = _parked.failed_attempts(rows, project, task, since)
    return bool(real and failed and str(failed[-1].get("_cid") or "") == str(real[-1].get("_cid") or ""))


POLL_STALE_KIND = "red_gate_poll_stale"      # `explain.tell`'s kind for the notice that the bridge's place poll is not running (one notice per 24 h)


def same_task_cooloff(project, task, ago_h, row, judged=None, state=None):
    """The sentence that holds `task` after a room was sent for it `ago_h` hours ago, or "" (rigcore.common.cooloff decides by how
    the newest room ended, and gives way to the cause rules: what the audit READ the room to have left, `cause_step`). There is no clock when the ladder
    moves on (`attempt_moved`: the attempt failed, so the next one is on another rung with a refreshed plan) - only a short guard for a repeat of the same
    rung on the same brief, and a plain "on review" / "waiting for its merge" while somebody else acts on the room's result. The owner's levers re-admit
    it: a `cleared_on:` first seen on or after the dispatch, or an edit of what the room is briefed with (`editsig`: a brief hash no rig writer registered).
    A file mtime is not a lever - a MEGA sync or the rig's own split commit touches the file too, and that would re-send in a loop.
    `state`: the dispatcher's state, for the one owner notice when the bridge's place poll is stale (`redgatedue.poll_stale`): the hold then falls back to the
    3 h net from the dispatch instead of waiting for ever for a stamp nobody writes."""
    sent = time.time() - ago_h * 3600.0
    cleared = _taskstate.cleared_used_of(project, task, row)
    if cleared is not None and cleared >= sent:
        return ""
    if _taskstate.owner_edit_at(project, task) >= sent:
        return ""                                                  # the owner changed the brief since: it starts fresh
    rows = _taskstate.run_read("rows")
    rooms = _parked.task_rooms(rows, project, task)
    # the newest room that said how it ended: an heir that left nothing behind (no outcome, no review) would otherwise read as
    # "unknown" and hide the verdict of the room it inherited from (kontrl-e2e-61-s0, 2026-10-12: four rooms, the last one empty)
    said = [r for r in rooms if r.get("outcome") or r.get("review_verdict")]
    room = (said or rooms or [None])[-1]
    released = False
    verdict = (judged or {}).get(task) or {}
    if rooms and verdict.get("cid") and str(rooms[-1].get("_cid") or "")[:8] == str(verdict["cid"])[:8]:
        step = _taskstate.cause_step(project, task, rooms[-1], verdict)
        if step["action"] == _cause.OWNER:         # the owner decides (a park, or a merge refused for a reason that is theirs): no new room meanwhile
            return ("parked for the owner (%s): %s" % (step["park_kind"], step["why"])) if step["park_kind"] else (
                "waits for the owner's merge decision: %s" % step["why"])
        if step["action"] == _cause.FIX_ROUND:       # the room's own fix round comes first: a hold - unless that round will never start (then the cause rules go on)
            if _rooms.fix_round_will_start(project, task, rooms[-1]):
                return _cooloff.FIX_FIRST
            released = True
        released = released or step["action"] in (_cause.NEXT_RUNG, _cause.RETRY_RUNG) or verdict.get("kind") == "superseded"
    bad = False
    if room and str(room.get("outcome") or "") != "done":
        try:
            bad = _rooms.room_ended_badly(project, room)[0]
        except Exception:                                          # noqa: BLE001 - unread: not judged bad
            bad = False
    # a red gate's round: whether the rig owes it and when the bridge first found it a place are on the record this pass already holds
    # (`common.redgatedue`) - the canvas is never asked from here (the review of 072572fb: a hung canvas cost up to 160 s per red task per pass)
    startable, due, place_h, stale = True, False, None, False
    red = bool(room) and not released and _cause.gate_of(room) in (_cause.RED, _cause.NAMED_TEST_MISSING)
    if red:
        startable = _rooms.fix_round_will_start(project, task, rooms[-1] if rooms else room)
        due = startable and _redgatedue.round_waits(room)
        place_h = _redgatedue.place_h(room) if due else None
        stale = bool(due) and place_h is None and _redgatedue.poll_stale(room)
        if stale and state is not None:
            _explain.tell("*rig-autodispatch: the red-gate place poll is stale.* The bridge has not confirmed for over %d min that a fix round waits for a place "
                          "(e.g. %s/%s), so the hold \"waits for a free place\" has no end of its own: such tasks fall back to the %.0f h net from the dispatch. "
                          "Check that the bridge runs and that `sweep_red_gate_places` does not fail (see the bridge log, `fixes:`)."
                          % (_redgatedue.POLL_STALE_S // 60, project, task, _cooloff.FIX_FIRST_MAX_H),
                          kind=POLL_STALE_KIND, state=state, every_h=24.0, category="rooms")
    held = _cooloff.cooloff_hold(room, ago_h, base_broken=bool(_parked.read_base_broken(_knobs.GOAL_DIR, project)),
                                 bad_start=bad,
                                 review_wait_h=_knobs.TASK_REVIEW_WAIT_H, same_rung_min=_knobs.TASK_COOLOFF_SAME_RUNG_MIN, released=released,
                                 fix_startable=startable, moved=attempt_moved(rows, project, task, cleared), round_due=due, place_h=place_h,
                                 poll_stale=stale)
    if held == _cooloff.FIX_WAITS_PLACE and ago_h >= _cooloff.FIX_FIRST_MAX_H:
        _explain.say_line("  %s/%s: the red gate's fix round has waited for a place for %.1f h (no free place for it yet) - "
                          "no new room is opened, the work is not dropped" % (project, task, ago_h))
    elif due and place_h is not None and not held:
        _explain.say_line("  %s/%s: the red gate's fix round had a free place %.1f h ago and did not go - the hold is lifted, "
                          "a new room continues the unmerged branch" % (project, task, place_h))
    elif red and startable and not held and ago_h >= _cooloff.FIX_FIRST_MAX_H:
        if due:                                                    # a round owed whose place poll is stale: the old net, nothing was sent
            _explain.say_line("  %s/%s: the place poll for the red gate's fix round is not confirmed - the hold counted from the dispatch is lifted after %.1f h, "
                              "a new room may go" % (project, task, ago_h))
        elif room.get("red_gate_told") == _redgatedue.red_gate_key(room):
            _explain.say_line("  %s/%s: the red gate's fix round was already sent and the gate did not turn green in %.1f h - the hold is lifted, a new room may go"
                              % (project, task, ago_h))
        else:                                                      # no round is owed and none was sent for this state: its budget is spent (or nothing is red any more)
            _explain.say_line("  %s/%s: the red gate's fix-round budget is spent (no further round) - no hold, on down the ladder, "
                              "a new room may go" % (project, task))
    return held


def _reopened_at(tasks_dir, task):
    """The epoch the OPEN file of `task` was last committed (added, edited or moved back from `done/`); its mtime when git has no commit for it (a file
    written and not yet committed); 0.0 when neither can be read."""
    path = os.path.join(tasks_dir, task + ".md")
    root = os.path.dirname(os.path.dirname(os.path.dirname(tasks_dir)))
    said = _branches._git_quiet(root, "log", "-1", "--format=%ct", "--", os.path.relpath(path, root)).strip()
    try:
        return float(said) if said else os.path.getmtime(path)
    except (ValueError, OSError):
        return 0.0


def merged_stage_hold(project, task):
    """The one line that holds `task` because an earlier attempt of it already merged (`common.mergedstage`), "" when nothing does: no second room for a
    stage the base already has (2026-11-08: two stages merged twice)."""
    tasks_dir = os.path.join(_knobs.PROJECTS_ROOT, project, "docs", "TASKS")
    return _mergedstage.merged_stage_hold_of(_taskstate.run_read("rows"), project, task, _taskfile.task_place(tasks_dir, task),
                             lambda: _reopened_at(tasks_dir, task))


def judge_task(project, row, audit, recent, state, holding=None):
    """(True, "", "") if a machine may pick this task, else (False, the sentence that says why not, a
    category).

    `holding`: rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel - the other rooms already
    working in this project (each `{"cid": ..., "branch": ...}`), when `project_usable()` has already
    said the project's own limit and parallel-safe flag allow one more. Empty (the default, and every
    project at the default limit of 1) means this check never runs at all - unchanged from today.

    The category is one of "held" (a busy/cooling-off state that clears on its own - a room already on
    the task, a project busy or in cool-off), "audit" (room-outcome-audit marked it and nobody has cleared
    that mark), or "other" (everything else: the file's own shape, a dependency, a policy). It exists so
    run() can report the shape of the pool rather than just its size - see
    docs/TASKS/proposed/rig-autodispatch-2026-09-21-the-eligible-pool-only-ever-shrinks.md, which measured
    that the eligible set only ever shrank and there was no way even to see it happening.

    Ordered cheapest-and-most-decisive first so the printed reason is the most useful one."""
    task = row["id"]

    room_row = row.get("room") or {}
    if _rooms.room_still_holds(room_row, str(row.get("recommended_cid") or "")):
        return False, "room %s is on it" % (str(room_row.get("cid") or room_row.get("room_id") or "")[:8]
                                            or "?"), "held"

    already = merged_stage_hold(project, task)
    if already:
        return False, already, "other"

    # The owner's turn, not a room's: a parked task (a failing branch is not handed on) and a branch already green, reviewed and
    # unmerged. Both cost rooms and tokens for nothing (2026-10-06: 538M prompt tokens in 48 h, no merge).
    kind, owner = _taskstate.task_owner_hold(project, task, row, detail=True)
    if owner:
        fix_shadow(state, project, task, kind, owner)
        note_ready_held(project, task, kind)
        return False, owner, "other"

    # Retry by cause, not by timer (docs/research/2026-10-15): a room that ended and left the task file alone is read by room-outcome-audit, and what
    # happens next is `cause.decide_end`'s. The only mark that still holds a task is `unknown` - what the room left cannot be read yet, so it is read
    # again every pass and the owner is asked after a day it could have been read (`unread` park). An `empty` mark holds nothing: the retry is the next
    # rung, the owner after a second empty (parks and caps are `parked.owner_hold`'s, above); `committed` and `superseded` leave no mark at all.
    seen = ((audit or {}).get("marks") or {}).get(task)
    park = (_taskstate.run_read("parks") or {}).get("%s/%s" % (project, task)) or {}
    unread_lifted = park.get("kind") == _cause.PARK_UNREAD and str(park.get("cid") or "") == str(seen and seen["cid"] or "")[:8]
    if seen and seen["kind"] == "unknown" and not unread_lifted:           # an `unread` park of THIS room that `owner_hold` no longer holds was lifted by the owner: it stays lifted
        return False, ("what room %s left cannot be read yet (the bridge's look at its tree is not recorded or unreadable) - it is read again every pass"
                       % (seen["cid"][:8] or "?")), "audit"
    if seen and seen["kind"] == "empty":
        # an empty room: one retry on the next rung - or the owner (a second empty, the top rung, the same links on both lanes): written as a park and held now
        rooms = _parked.task_rooms(_taskstate.run_read("rows"), project, task)
        step = _taskstate.cause_step(project, task, rooms[-1] if rooms else {}, ((audit or {}).get("judged") or {}).get(task) or {"cid": seen["cid"], "kind": "empty"})
        if step["action"] == _cause.OWNER and step["park_kind"]:
            return False, "parked for the owner (%s): %s" % (step["park_kind"], step["why"]), "other"

    # `deferred`: the newest room has ended and room-outcome-audit has not read it yet (the bridge's look at its tree comes first) - no new room on a branch
    # whose look is pending, bounded by LOOK_GRACE_S after the room ended (then the audit reads it `unknown`)
    room_row = row.get("room") or {}
    if str(room_row.get("status") or "") == "finished" and not _mergetruth.is_merged(room_row) and room_row.get("cid"):
        judged_cid = str((((audit or {}).get("judged") or {}).get(task) or {}).get("cid") or "")[:8]
        last = room_row.get("last_step")           # the room's last AGENT step: `updated` is bumped by the rig's own tag writes
        ended_at = last if last is not None else _places.epoch(room_row.get("updated"))
        if judged_cid != str(room_row["cid"])[:8] and ended_at and time.time() - ended_at < _cause.LOOK_GRACE_S:
            return False, ("the bridge has not yet looked at what room %s left - room-outcome-audit reads it after that look" % str(room_row["cid"])[:8]), "held"

    if task in recent and not _taskstate.ladder_split_why(project, task, row):
        # a task whose ladder ended in `split` is cut into stages by pick_after_split, not made to wait out a cool-off (its rooms
        # were rejected or cut by design: a fresh room is not what comes next)
        why = same_task_cooloff(project, task, recent[task], row, (audit or {}).get("judged"), state=state)
        if why:
            return False, why, "held"

    refusal = _branches.holding_overlap(project, task, holding)
    if refusal:
        return False, refusal, "held"

    if row.get("boxes") and not row.get("todo"):
        return False, "every box in the file is ticked - it wants a verdict, not a room", "other"

    if _taskready.too_long(row.get("words")):                       # the readiness check's own rules (`taskready.too_long`, `taskready.queue_gaps`), said here in the hold's words
        return False, ("%d words - a survey, not a unit of work; it wants splitting first"
                       % row["words"]), "other"

    if "bad_severity" in _taskready.queue_gaps({"severity": row.get("severity"), "acceptance": "x"}):
        return False, "severity is %r, which this does not know how to rank" % str(row.get("severity") or ""), "other"

    path = os.path.join(_knobs.PROJECTS_ROOT, project, "docs", "TASKS", task + ".md")
    fields, text = _taskstate.front_matter(path)
    if fields is None:
        return False, "the file has no front matter this can read", "other"

    blocked = _parked.file_hold(fields, parent_done=_taskfile.parent_in_done(os.path.join(_knobs.PROJECTS_ROOT, project, "docs", "TASKS"), fields, task))
    if blocked:
        # an umbrella (a split parent) is not blocked by anything a person can lift: it waits for its stages and closes itself when they merge
        said = str(fields.get("blocked_on") or "")
        stages = (_taskfile.umbrella_stages(os.path.join(_knobs.PROJECTS_ROOT, project, "docs", "TASKS"), task, said)
                  if said.strip().startswith(_taskfile.SPLIT_INTO) else [])
        return False, _parked.umbrella_wait(task, blocked, fields, stages) or blocked, "other"

    if "no_acceptance" in _taskready.queue_gaps({"acceptance": fields.get("acceptance"), "severity": "major"}):
        return False, "no acceptance criterion - a room would have no way to know it had finished", "other"

    person = _taskfile.person_hold(fields, text)
    if person:
        return False, person, "other"

    # `depends_on`: the ONE reading the panel's row uses too (`taskfile.depends_ids`; the regex that stood here ignored an id of fewer than 7
    # characters, `pf-04`, while the panel showed "waits for pf-04"), and the one place a task is (`taskfile.task_place`): a dependency still open
    # is waited for, and one that was REJECTED is never released - the dependent says so instead of being dispatched as if it were done.
    tasks_dir = os.path.join(_knobs.PROJECTS_ROOT, project, "docs", "TASKS")
    for dep in _taskfile.depends_ids(fields.get("depends_on")):
        if not _taskfile.is_task_id(dep):
            continue
        place = _taskfile.task_place(tasks_dir, dep)
        if place == _taskfile.REJECTED:
            return False, "it depends on %s, which was rejected - it is never released; take the dependency out of the file or bring that task back" % dep, "other"
        if place in (_taskfile.OPEN, _taskfile.BOTH):
            if _parked.carried_room(_taskstate.run_read("rows"), project, dep, _knobs.PROJECTS_ROOT):
                continue                  # its stage-0 room is approved and carried: nothing to wait for (the last stage merges its head, review-server `carried_base`)
            return False, "it waits for %s, which is still open" % dep, "other"

    unready = not_ready_hold(project, task, text, state)
    if unready:
        fix_shadow(state, project, task, "not_ready", unready, text)
        return False, unready, "other"

    # The static half of the check rule (can it be measured at all): no ServerKit run here, this runs for every open
    # task. The run on the base is `check_on_base`, for the one task about to be dispatched.
    code, why, mark = check_verdict(project, text, state, run=False, task=task)
    if code:
        # a base answer kept for this head (`once`): what follows it is decided here too, never only on the pass that measured it
        why = door_fix(project, task, text, code, why, state, not _taskstate._DRY["on"])
        fix_shadow(state, project, task, code, why, text)
        return False, why, "other"
    row["_check_mark"] = mark
    return True, "", ""


def not_ready_hold(project, task, text, state):
    """The sentence that holds a queued task the readiness check refuses (`rigcore.common.taskready`, the one door of the queue), or "". The setting
    `tasks.queue_check`: `off` asks nothing; `shadow` holds nothing - it says the first reason in one journal line each time the task's findings change and counts
    the tasks per project in `last.json` `ready_shadow`; `on` holds with the first reason, in the language in effect (hold code `not_ready`)."""
    mode = _settings.get(_taskready.QUEUE_SETTING)
    key = "%s/%s" % (project, task)
    said = state.get("ready_shadow") or {}
    if mode == "off" or not text:
        state.pop("ready_shadow", None)
        return ""
    try:
        found = _taskready.refusals(_taskready.check_ready_text(os.path.join(_knobs.PROJECTS_ROOT, project), text))
    except Exception as error:                                         # noqa: BLE001 - a check that cannot read holds nothing
        _explain.say_line("  readiness check: %s not judged (%s)" % (key, str(error)[:100]))
        return ""
    if not found:
        said.pop(key, None)
        return ""
    why = _i18n.t("panel.taskready." + found[0]["code"], **found[0]["detail"])
    if mode == "on":
        return "not ready for the queue: " + why
    group = _explain._LAST.setdefault("ready_shadow", {}).setdefault(project, {"count": 0, "tasks": []})
    group["count"] += 1
    if len(group["tasks"]) < 3:
        group["tasks"].append({"task": task, "code": found[0]["code"]})
    codes = ",".join(item["code"] for item in found)
    if said.get(key) != codes:
        state.setdefault("ready_shadow", {})[key] = codes
        _explain.say_line("  %s: shadow - the readiness check would hold it: %s" % (key, why[:200]))
    return ""


def check_verdict(project, text, state, run, task="?"):
    """(code, sentence, mark) from rigcore.onbase for a task file's text: "" code when nothing holds it. `mark` is
    `regression` for a bare suite or build, which is green on the base by nature and shown as regression only. A task a room was already cut
    for is classified on that room's base (`parked.dispatch_base`): whether its test file existed when the work started, not today."""
    if _optional.rig_onbase is None or not text:
        return "", "", ""
    try:
        base = _parked.dispatch_base(_taskstate.run_read("rows") or [], project, task) if task != "?" else ""
    except Exception:                                                  # noqa: BLE001 - rooms that cannot be read: today's checkout, as before
        base = ""
    try:
        # a whole e2e measurement takes 10-16 min and this unit ends at 420 s: it runs as a job (`rigcore.common.measurejob`), the task is held
        # as "measuring on base" until a later tick reads the result
        got = _optional.rig_onbase.dispatch_verdict(project, os.path.join(_knobs.PROJECTS_ROOT, project), text,
                                          state.setdefault("check_base", {}), run, jobs=_knobs.MEASURE_JOBS, base=base, once=_parked.fixes_on())
        return got
    except Exception as error:                                         # noqa: BLE001 - a guard that cannot read says nothing
        _explain.say_line("  check rule: %s/%s not judged (%s)" % (project, task, str(error)[:100]))
        return "", "", ""


def base_pin_hold(project):
    """The sentence that holds `project` for this pass while its base pin policy does not confirm its base (design
    2026-11-27, project base branch and sync health), else "". The policy's own question, asked read-only -
    `rigcore.common.basepingate.gate`, the same gate the review's start and the merge's landing ask at their own
    doors, not a copy of the dispatch's: the store read fresh (a damaged store is never read as unpinned), and a
    pinned project's canonical repository probed at its exact top level (the pinned branch a ref there, HEAD not
    asked - the room-time check of the dispatch itself asks the room's own tree).

    Asked only on a host that opted in (`config.base_pin_enforce`, off by default: the gate answers before the
    store is read, as it does for every other door). A confirmed UNPINNED project dispatches exactly as before.
    A pinned project is held while the gate is refused - the store reads neither clean nor absent (the pin state
    cannot be claimed), or the pinned branch is not a ref of the project's canonical repository: a room opened
    there would be cut, measured and merged against a base the policy does not confirm, and that is a room spent
    on a refusal. Fail-closed: every answer but a confirmed pinned match (and off, and a confirmed unpinned) is
    a hold. Asked afresh every pass, so the hold ends the moment the gate confirms again - the checkout is back
    on the pinned base, or the pin is lifted (which bumps the revision and is detected at every door)."""
    ok, why, _pin = _basepingate.gate(project, os.path.join(_knobs.PROJECTS_ROOT, project))
    if ok:
        return ""
    return "its base pin does not confirm its base (%s): no room is opened until it does" % str(why)[:200]


BASE_BROKEN_RECHECK_S = _waits.MEASURE_AGAIN_S         # a held project's base is measured again after this long (one suite run, within the tick's budget)


def base_broken_hold(project):
    """The sentence that holds `project` while its base does not LOAD its suite (the gate measured it and noted it: `parked.note_base_broken`),
    else "". A room cannot be measured against such a base - every run dies before its first test - and cannot be told to repair
    it (out of scope), so no new room is opened until a measurement of the base loads again; the note is then forgotten."""
    entry = _parked.read_base_broken(_knobs.GOAL_DIR, project)
    if not entry:
        return ""
    if _optional.rig_onbase is not None and time.time() - float(entry.get("at") or 0) >= BASE_BROKEN_RECHECK_S:
        try:
            run_state, broken = _optional.rig_onbase.recheck_broken(project, entry.get("runner") or "")
        except Exception as error:                                     # noqa: BLE001 - a guard that cannot read keeps its hold
            _explain.say_line("  base check: %s not re-measured (%s)" % (project, str(error)[:100]))
            run_state, broken = None, ""
        if run_state in ("green", "red") and not broken:
            _parked.clear_base_broken(_knobs.GOAL_DIR, project)
            _explain.say_line("  %s: its base loads its suite again - the hold is lifted" % project)
            return ""
        if run_state is not None:
            _parked.note_base_broken(_knobs.GOAL_DIR, project, entry.get("head") or "", broken or entry.get("line") or "", entry.get("runner") or "")
            entry = _parked.read_base_broken(_knobs.GOAL_DIR, project) or entry
    return ("its base is broken (%s): every run there dies before its first test, so no room is opened until the base loads its suite again"
            % str(entry.get("line") or "no detail")[:160])


CATCH_UP_FILE = "canon-catch-up.json"         # beside the goal records: per project, what `basebranch.catch_up` saw of its canonical tree on earlier passes


def _forget_catch_up(project):
    """Drop what `basebranch.catch_up` saw of `project`'s tree (`CATCH_UP_FILE`), so a later stale state gets its own settle time."""
    store = os.path.join(_knobs.GOAL_DIR, CATCH_UP_FILE)
    kept = _fs.read_json(store, {}, dict) or {}
    if project in kept:
        kept.pop(project)
        _fs.write_json(store, kept, indent=1)


def canon_dirty_hold(project):
    """The sentence that holds `project` for this pass while its canonical tree's index differs from HEAD (`git diff --cached --quiet
    HEAD` exits 1), else "". Never legitimate - a room's `git checkout` was cut short and left stale files staged (2026-10-14) - and
    a room opened there would be cut from, and measured against, that. Asked afresh every pass, so the hold ends the moment the index
    equals HEAD. The rig resets one case itself: a checkout its base moved away from by ref, which holds only an older commit of that base
    (`basebranch.catch_up`, 2026-11-08); any other staged difference is a person's and stays, told by `shared-checkout-write-watch`. Any other non-zero exit is a git
    error, not a staged index: one line in the log and the project is read as before. Unstaged edits and new files are not staged."""
    folder = os.path.join(_knobs.PROJECTS_ROOT, project)
    if not os.path.exists(os.path.join(folder, ".git")):
        return ""
    try:
        code = subprocess.run(["git", "-c", "safe.directory=" + folder, "-C", folder, "diff", "--cached", "--quiet", "HEAD"],
                              capture_output=True, text=True, timeout=60).returncode
    except Exception as error:                                         # noqa: BLE001 - a read that fails holds nothing
        _explain.say_line("  canonical index: %s not read (%s)" % (project, str(error)[:100]))
        return ""
    if code not in (0, 1):
        _explain.say_line("  canonical index: %s not read (git diff --cached exited %d) - not held" % (project, code))
        return ""
    if code == 0:
        _forget_catch_up(project)                                      # a clean index: what was seen of a stale one before no longer counts
        return ""
    # the one case the rig resets itself: the checkout holds an older commit of its own base, which moved by ref under it (`basebranch.catch_up`)
    # what it saw of this tree on earlier passes (`seen`: HEAD, index tree, since when, the matched commit or "none") is kept beside the goal records
    store = os.path.join(_knobs.GOAL_DIR, CATCH_UP_FILE)
    kept = _fs.read_json(store, {}, dict) or {}
    seen = dict(kept.get(project) or {})
    try:
        caught, words = _basebranch.catch_up(folder, seen=seen)
    except Exception as error:                                         # noqa: BLE001 - a catch-up that cannot run leaves the hold
        caught, words = False, "not tried (%s)" % str(error)[:100]
    if seen != (kept.get(project) or {}):
        kept[project] = seen
        _fs.write_json(store, {name: entry for name, entry in kept.items() if entry}, indent=1)
    if caught:
        _explain.say_line("  canonical index: %s - %s" % (project, words))
        return ""
    return ("its canonical tree has staged changes that HEAD does not: no room is opened until the index equals HEAD again "
            "- a person resets it")


def canon_off_base_hold(project):
    """The sentence that holds `project` for this pass while its canonical tree stands on a branch other than the base it declares in
    `.freellm/branch`, else "". 2026-11-06: an agent checked out `spike/fabric-objects-agent` in pie-js's canonical tree for ~30 min; with no
    declared base the base rule followed the checkout, and readers that read the tree's files read the spike's. Asked afresh every pass;
    nothing switches the tree back (it may be a person's work); a project that declares no base is not held here."""
    folder = os.path.join(_knobs.PROJECTS_ROOT, project)
    if not os.path.exists(os.path.join(folder, ".git")):
        return ""
    declared = _basebranch.declared_branch(folder)
    if not declared:
        return ""
    try:
        got = subprocess.run(["git", "-c", "safe.directory=" + folder, "-C", folder, "branch", "--show-current"],
                             capture_output=True, text=True, timeout=60)
    except Exception as error:                                         # noqa: BLE001 - a read that fails holds nothing
        _explain.say_line("  canonical branch: %s not read (%s)" % (project, str(error)[:100]))
        return ""
    here = (got.stdout or "").strip()
    if got.returncode != 0 or not here or here == declared:
        return ""
    return ("its canonical tree is on branch %s, not on its base %s: no room is opened until a person checks the base out again "
            "(other branches belong in their own worktree)" % (here, declared))


def report_rig_gap(state, gap, task=""):
    """Record a rig capability gap once per (project, verb) in `state["rig_gaps"]` and tell the RIG topic once (a stable
    `kind`, so every later task and pass folds onto the same notice). A gap whose verb the rig can run now is dropped."""
    store = state.setdefault("rig_gaps", {})
    for key in [k for k, g in store.items() if not _optional.rig_measure.gap_open(g)]:
        del store[key]
    key = "%s|%s" % (gap["project"], gap["verb"])
    if key not in store:
        store[key] = dict(gap, since=time.time(), first_task=task)
    _explain.tell("*rig gap: %s.* Tasks of that project whose check needs it are held until the rig can (the hold clears by itself); "
         "this is the rig's problem, not the task's. First seen on %s." % (_optional.rig_measure.gap_sentence(gap), task or "?"),
         urgent=True, kind="rig-gap-%s-%s" % (gap["project"], gap["verb"]), state=state, every_h=24 * 365)


FIX_SHADOW_KEEP = 2000              # tasks whose last who-fixes answer the state remembers (one journal line per change)
PROOF_KEEP = 200                    # "proved nothing" findings kept for their stages' re-cut; the oldest go first


def note_ready_held(project, task, kind):
    """The room of `task` the hold `kind` waits on, when it is the rig-green newest room held for the owner's merge (`parked.green_by_rig` through
    `parked.ready_unmerged`, not yet reviewed and approved): stamped `mech_ready_held` on its record, with one line in the actions log, once for the head the
    rig measured (`rigcore.mechtrail`; the hold is read every pass). A dry run writes nothing; nothing here changes the hold."""
    if kind != _parked.READY or _taskstate._DRY["on"]:
        return
    try:
        held = _parked.ready_unmerged(_taskstate.run_read("rows"), project, task)
        if not held or _parked.waits_for_merge(held) or not str(held.get("_cid") or ""):
            return
        head = str(held.get("check_head") or "")
        _mechtrail.fire(_mechtrail.READY_HELD, str(held["_cid"]), "%s/%s: branch %s green by the rig's own check at %s, held for review and merge" % (
            project, task, held.get("branch"), head[:12]), once=head)
    except Exception as error:                                         # noqa: BLE001 - a trail never changes the hold
        _explain.say_line("  ready hold of %s/%s not traced: %s" % (project, task, str(error)[:80]))


def fix_shadow(state, project, task, kind, why, text=None):
    """Task lifecycle D1, shadow: who fixes the hold `kind` of `task` (`parked.hold_fix` -> `cause.who_fixes`), said in ONE journal line each time the
    answer changes and counted per actor in `last.json` `fix_shadow`. It acts on nothing: what acts is D2 (`lifecycle.who_fixes`), on its own paths."""
    if not kind or state is None:
        return
    try:
        fix = _parked.hold_fix(kind, why, project, task, _knobs.PROJECTS_ROOT, _knobs.GOAL_DIR, text=text)
    except Exception as error:                                         # noqa: BLE001 - a shadow that cannot read says so and holds nothing
        _explain.say_line("  who fixes %s/%s: not judged (%s)" % (project, task, str(error)[:100]))
        return
    if not fix["actor"]:
        return
    counts = _explain._LAST.setdefault("fix_shadow", {})
    counts[fix["actor"]] = counts.get(fix["actor"], 0) + 1
    seen = state.setdefault("fix_shadow", {})
    key, said = "%s/%s" % (project, task), "%s|%s|%s" % (kind, fix["actor"], fix["key"])
    if seen.get(key) != said:
        if len(seen) >= FIX_SHADOW_KEEP:
            seen.clear()
        seen[key] = said
        _explain.say_line("  %s: shadow - who fixes it: %s (%s, key %s) - %s" % (key, fix["actor"], kind, fix["key"] or "-", fix["why"]))


def door_fix(project, task, text, code, why, state, live):
    """`why` with what the rig does about a base answer before any room (`lifecycle.who_fixes`, live passes only), else `why` as it is: a file the rig
    wrote whose check is green on the base is closed as done (`rig_file_done`); a check that proved nothing goes to `proved_nothing` (the owner's file:
    one card; a stage the rig wrote: its parent is re-cut). Asked where the answer is first measured (`check_on_base`) AND where a kept answer holds the
    task on later passes (`judge_task`), so neither depends on the pass that measured it."""
    if not live or not _parked.fixes_on():
        return why
    if code == _parked.CHECK_GREEN and _taskfile.is_rig_written(text):
        return rig_file_done(project, task, text, why)
    if code == "check_base_unmeasured":
        return "%s - %s" % (why, proved_nothing(project, task, text, why, state))
    return why


def rig_file_done(project, task, text, why):
    """(`lifecycle.who_fixes`) a file the rig wrote (a stage, an improvement) whose check is green on the base before any work is done: it is closed as done
    (`split.close_measured` with `CLOSED_GREEN`: moved to `done/` with the measured line, one commit) - never the owner's card. Returns `why` with the
    outcome; a close that could not be committed holds the task for this pass only and is tried again next pass."""
    if _optional.rig_split is None:
        return why
    sha, bad = _optional.rig_split.close_measured(os.path.join(_knobs.PROJECTS_ROOT, project), _knobs.PROJECTS_ROOT, task, text,
                                                  why.split("(", 1)[-1].rstrip(")"), time.strftime("%Y-%m-%d", time.gmtime()),
                                                  said=_optional.rig_split.CLOSED_GREEN)
    return "%s - %s" % (why, "the rig wrote this file: closed as done (commit %s)" % sha[:8] if sha else "not closed: %s" % bad)


def proved_nothing(project, task, text, why, state):
    """(`lifecycle.who_fixes`) what follows a check that ran on the base and proved nothing - measured once per base head (`onbase.dispatch_verdict(once=)`),
    never re-run every RETRY_S - as the clause its hold line ends with. A file the owner wrote: ONE owner card (a `check_unmeasurable` park of the file's
    version; an edit lifts it, nothing measures it meanwhile). A stage the splitter wrote: the finding is kept (`state["proof"]`) and its parent is cut again
    with it by `picking.recut_pass`, once per (parent brief, base head). Any other file the rig wrote: it waits for the next base head."""
    if not _taskfile.is_rig_written(text):
        entry = _editsig.observe(_knobs.GOAL_DIR, project, task, _editsig.file_sig(_knobs.PROJECTS_ROOT, project, task))
        _parked.park(_knobs.GOAL_DIR, project, task, _cause.PARK_CHECK_UNMEASURABLE, why, sig=_editsig.version_tag(entry))
        _taskstate._RUN_READ.pop("parks", None)
        return "the owner's file: parked for the owner (one card), not measured again until the file changes"
    base = _optional.rig_onbase.checkout_head(os.path.join(_knobs.PROJECTS_ROOT, project)) if _optional.rig_onbase is not None else ""
    found = state.setdefault("proof", {})
    for old in sorted(found, key=lambda k: float((found[k] or {}).get("at") or 0))[:-PROOF_KEEP]:
        found.pop(old, None)
    found["%s/%s" % (project, task)] = {"base": base[:12], "line": why[:300], "at": time.time()}
    parent = _parked.proof_recut_due(_knobs.GOAL_DIR, _knobs.PROJECTS_ROOT, project, task, base)
    if parent:
        return "measured once on this base head; its parent %s is cut again with that finding" % parent
    return "measured once on this base head: the rig's file waits for the next base head"


def check_on_base(entry, state, live):
    """True when the task about to be dispatched may go. One ServerKit run on the base when its check names a test
    that already exists (cached per base commit); a hold goes to the panel's held list like every other one, and the
    task leaves this pass's eligible list. `live` False (a dry run) asks no run."""
    _key, project, row = entry
    # first: a start whose toolchain is still being prepared on the app host waits for it (`dispatcher.warmup`, owner 2026-11-25) - before the base run
    # below, which would meet the same missing image
    warming = _warmup.warm_hold(project, row["id"], state, live)
    if warming:
        _explain.hold_task(project, row["id"], warming)
        return False
    path = os.path.join(_knobs.PROJECTS_ROOT, project, "docs", "TASKS", row["id"] + ".md")
    _fields, text = _taskstate.front_matter(path)
    code, why, _mark = check_verdict(project, text, state, run=live, task=row["id"])
    if live:
        _legacy_dispatcher.write_state(state)       # the base run may have taken minutes: its answer is kept now, not at the end of a tick the unit may kill
    if not code:
        return True
    if code == "check_holds_on_base" and live and _optional.rig_split is not None:
        # the acceptance is a measurement and the base already gives it: the task is closed with the measured line, no room opened
        sha, bad = _optional.rig_split.close_measured(os.path.join(_knobs.PROJECTS_ROOT, project), _knobs.PROJECTS_ROOT, row["id"], text,
                                            why.split("(", 1)[-1].rstrip(")"), time.strftime("%Y-%m-%d", time.gmtime()))
        why = "%s - %s" % (why, "closed (commit %s)" % sha[:8] if sha else "not closed: %s" % bad)
    fixed = door_fix(project, row["id"], text, code, why, state, live)
    if code == _parked.CHECK_GREEN and live and fixed == why:
        # the same base gives the same answer on every pass: the owner's turn (close it, or make the check stricter), parked so every page says so;
        # the park is tied to the file's content, an edit lifts it and the next pass measures again
        _parked.park(_knobs.GOAL_DIR, project, row["id"], _parked.CHECK_GREEN, why, sig=_parked.task_sig(_knobs.PROJECTS_ROOT, project, row["id"]))
    why = fixed
    if code == "check_verb_refused" and _optional.rig_measure is not None and live:
        gap = _optional.rig_measure.gap_of(_optional._checkplan.field(text, "check"), project)
        if gap:
            report_rig_gap(state, gap, row["id"])
    fix_shadow(state, project, row["id"], _explain.hold_code(why), why, text)
    _explain.say_line("  %s/%s: held before dispatch - %s" % (project, row["id"], why))
    _explain._LAST.setdefault("held", []).append({"project": project, "why": why[:160], "category": "other", "code": _explain.hold_code(why),
                                         "count": 1, "tasks": [row["id"]]})
    _explain._LAST["eligible"] = [e for e in _explain._LAST.get("eligible") or [] if e.get("task") != row["id"]]
    pool = _explain._LAST.get("pool")
    if isinstance(pool, dict):
        pool["eligible"] = max(0, int(pool.get("eligible") or 0) - 1)
        pool["other"] = int(pool.get("other") or 0) + 1
    return False


def project_usable(project, busy_rooms, troubled_projects, state, policy=None):
    """(True, "", "") when a machine may dispatch into this project at all, else (False, why, category) -
    the category means what it means in judge_task()'s own docstring.

    rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel: `busy_rooms` is no longer one room
    holding the project shut - it is `{project: [{"cid", "branch"}, ...]}`, a count against that
    project's own limit (1-3, default 1, set on /tasks). A limit above 1 only ever applies once the
    project is also marked parallel-safe. Whether a *candidate* task may still go in under that limit is
    answered per task, by judge_task()'s own overlap check, because it depends on which files the task
    names, not on the project alone - this function only says "usable, and here is who else is there"."""
    if project in _knobs.DENY_PROJECTS:
        return (False, "this rig's own repository - a room here rewrites the rig, which a person starts",
                "other")
    taken = _holds.active(_knobs.GOAL_DIR, project, _holds.PROJECT)       # "project held by <who> until HH:MM UTC - <why>": the owner stopped the project (`common.holds`)
    if taken and not taken.get("except"):   # a hold that lets some tasks through is asked per task (`holds.exempt`); English like every sentence here (`hold_code` matches its text); the gates and the panel word the same hold in the language in effect
        until = "released" if _holds.is_indefinite(taken) else "%s UTC" % _holds.until_text(taken)       # an indefinite pause (the owner's "until I resume") has no end of its own
        return False, "project held by %s until %s%s" % (taken.get("who") or "?", until, " - " + taken["why"] if taken.get("why") else ""), "held"
    holding = busy_rooms.get(project) or []
    policy = _settings.projects() if policy is None else policy
    if [h for h in holding if not h.get("reviewer")]:
        # rigcore.common.places.admit counts a task's attempts (a paused room and its heir) as one place and decides
        # against the limit - the same rule the dispatch endpoint, the panel's resumes and the bridge's fix rounds use.
        # The sentence names one room per place, so the panel's "N of limit" is the number of places, never of rooms.
        # `max_running=None`: this asks about the project only; the lanes are counted once, below, by the same function.
        limit, safe = _places.parallel_of(policy.get(project))
        refusal = _places.admit(_rooms.place_rows({project: holding}), [project], "", policy, None)
        if refusal and refusal["code"] == "limit":
            return False, "room(s) %s working there (limit %d)" % (_places.named(refusal), limit), "held"
        if refusal:
            return False, "room(s) %s working there (not marked parallel-safe)" % _places.named(refusal), "held"
        # under the limit and parallel-safe: judge_task() still has to clear each candidate task's own
        # evidence paths against `holding`'s branches before it is actually eligible.
    if project in troubled_projects:
        hold = troubled_projects[project]
        return False, ("room %s there ended in error and may still be recovered by the rig; it stops holding the project in "
                       "%.1f h (rigcore.common.stale), after which its task is a card for a person"
                       % (hold["cid"], hold["left"])), "held"
    backoff = (state.get("project_backoff") or {}).get(project) or {}
    minutes = float(backoff.get("minutes") or 0)
    since = float(backoff.get("at") or 0)
    if since and minutes and (time.time() - since) < minutes * 60:
        return False, ("a dispatch there was project-caused-refused %.1f h ago, backed off %.0f min "
                       "(step %d of escalating 30/60/120/240, capped %.0f h) - %.0f min left"
                       % ((time.time() - since) / 3600.0, minutes, int(backoff.get("level") or 0),
                          _knobs.PROJECT_BACKOFF_CAP_H, minutes - (time.time() - since) / 60.0)), "held"
    # the base pin's policy, asked before the tree checks that are more expensive than its store read: a pinned
    # project whose base the fresh probe does not confirm (or whose pin the store cannot read) gets no new room
    off_pin = base_pin_hold(project)
    if off_pin:
        return False, off_pin, "held"
    broken_base = base_broken_hold(project)
    if broken_base:
        return False, broken_base, "held"
    dirty_canon = canon_dirty_hold(project)
    if dirty_canon:
        return False, dirty_canon, "held"
    off_base = canon_off_base_hold(project)
    if off_base:
        return False, off_base, "held"
    folder = os.path.join(_knobs.PROJECTS_ROOT, project)
    if not os.path.isdir(os.path.join(folder, ".git")):
        return False, "not a git repository, so a room cannot get its own branch", "other"
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + folder, "-C", folder,
                               "rev-parse", "--verify", "--quiet", "HEAD"],
                              capture_output=True, text=True, timeout=30)
    except Exception as error:                                         # noqa: BLE001
        return False, "git will not answer here (%s)" % str(error)[:80], "other"
    if done.returncode != 0:
        return False, "no commit to branch from - a room needs its own worktree", "other"
    # Owner projects only: a project nobody listed is `off` (rigcore.common.settings, `project.level`), and rooms are not opened in
    # it by themselves. components/poster-gen got 8 rooms nobody asked for while the default was `auto-review`.
    if _settings.dispatch_level(project, policy) == "off":
        return False, "automation is off for it (project.level) - only a person starts a room here", "other"
    return True, "", ""


def project_priority(project):
    """The owner's development priority of a project (settings.json `projects`), 0 when none: higher is dispatched first."""
    return _places.priority_of(_settings.projects().get(project))


def rank(project, row):
    """Sort key, smallest first: the project's development priority (higher first, negated; the owner's setting, 0 when none),
    then how bad it is, how checkable its acceptance tends to be, how long it has waited. Age last and negated, so that among
    equals the oldest task goes first. A project below another is reached only when the pick loop finds nothing dispatchable
    above it: a held, full or backed-off project never reaches the candidates, so its priority holds nothing back."""
    return (-project_priority(project),
            _taskfile.severity_rank(row.get("severity"), 9),
            _taskfile.SOURCE_RANK.get(str(row.get("source") or ""), 5),
            -float(row.get("age") or 0))


__all__ = ['BASE_BROKEN_RECHECK_S', 'FIX_SHADOW_KEEP', 'PROOF_KEEP', 'door_fix', 'fix_shadow', 'proved_nothing', 'rig_file_done', 'attempt_moved', 'base_broken_hold', 'base_pin_hold', 'canon_dirty_hold', 'canon_off_base_hold', 'check_on_base', 'check_verdict', 'judge_task', 'not_ready_hold', 'project_priority', 'project_usable', 'rank', 'report_rig_gap', 'same_task_cooloff']
