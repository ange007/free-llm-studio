"""`rigcore.dispatcher.picking` - the one call site of the scout and the splitter (`pick_after_split`: the first candidate that may be dispatched as
it is), the lane and budget gate each candidate's own lane must pass, and the two dry runs the script's arguments reach (`--split-dry`, `--scout-dry`).
"""
import io
import json
import os
import re
import time

import rigcore.common.parked as _parked
import rigcore.mechtrail as _mechtrail
import rigcore.common.taskfile as _taskfile
import rigcore.common.taxonomy as _taxonomy

# The durable run record (F2, rigcore.common.runstate): written at the split commit points below, at the
# same point the split's task files are committed - one commit per decision stays the rule. A release
# installed without the module keeps splitting working (I10, its knob defaults to `off`).
try:
    import rigcore.common.runstate as _runstate
except Exception:                                                    # noqa: BLE001 - a missing ledger is an absent feature, not a fault
    _runstate = None

import rigcore.dispatcher.eligibility as _eligibility
import rigcore.dispatcher.explain as _explain
import rigcore.dispatcher.knobs as _knobs
import rigcore.dispatcher.laneread as _laneread
import rigcore.dispatcher.optional as _optional
import rigcore.dispatcher.panelio as _panelio
import rigcore.dispatcher.scouting as _scouting
import rigcore.dispatcher.taskstate as _taskstate


def pick_after_split(candidates, state, live, called=False):
    """The one call site of the scout and the splitter. Walks `candidates` best-first and returns the first
    `(key, project, row)` that may be dispatched as it is.

    A task with no stages is first scouted (once per task per base commit, cached in `state["scout"]`): small and
    medium tasks carry the scout's plan (and its `assumptions:`) in their own front matter and are dispatched; one
    with a real contradiction is marked `blocked_on: needs a person: ...` and told to a person (there is no
    "unclear" route); a large one - or one with no runnable check, which gets a stage 0 "make the check" - goes to
    the splitter, forced. A task the
    scout could not plan falls back to the splitter's own rules. A large task with no stages is split (one planning
    call per tick, scout or split) and is not dispatched this tick: its stage 1 is the next tick's candidate. `live`
    False (dry run) says what would happen and calls nothing. Returns None when nothing may be dispatched now.
    With the splitter absent or `AUTODISPATCH_SPLIT=off` it returns candidates[0]; `AUTODISPATCH_SCOUT=off` (or no
    rigcore.scout) skips the scout only. `called`: this tick's one model call was already spent (by `recut_pass`).
    """
    if _optional.rig_split is None or _knobs.SPLIT_MODE == "off":
        if _optional.rig_split is None and _optional.SPLIT_WHY:
            _explain.say_line("split: rigcore.split not importable (%s) - dispatching without it" % _optional.SPLIT_WHY)
        return next((c for c in candidates if _eligibility.check_on_base(c, state, live)), None)
    kept = state.setdefault("split", {})
    scouting = _scouting.scout_on()
    if _optional.rig_scout is None and _optional.SCOUT_WHY:
        _explain.say_line("scout: rigcore.scout not importable (%s) - dispatching without it" % _optional.SCOUT_WHY)
    if scouting and live:
        _scouting.scout_reminders(state, _optional.rig_scout.load_policy(_knobs.SCOUT_POLICY_FILE))
    records = None
    _scouting._PROMOTED[0] = None
    _scouting._KIND.clear()
    candidates = _scouting.triage_order(candidates, state, live)
    promoted = _scouting._PROMOTED[0]
    for entry in candidates:
        _key, project, row = entry
        task = row["id"]
        root = os.path.join(_knobs.PROJECTS_ROOT, project)
        tasks_dir = os.path.join(root, "docs", "TASKS")
        try:
            with io.open(os.path.join(tasks_dir, task + ".md"), encoding="utf-8", errors="replace") as fh:
                text = fh.read(200000)
        except OSError:
            if _eligibility.check_on_base(entry, state, live):
                return entry
            continue
        if _taskstate.recut_due(project, task) or _taskstate.proof_due(project, task, state)[0]:
            continue        # a burned stage of a stage, or a stage whose check proved nothing: its parent is cut by `recut_pass` (before this), the stage is never dispatched
        if _optional.rig_split.has_stages(tasks_dir, task):
            if _eligibility.check_on_base(entry, state, live):
                return entry
            continue
        if _optional.rig_split.says_split(text):          # the file says it was split (a `cleared_on` lifted the block): never cut again
            _explain.hold_task(project, task, "the file says it is blocked: blocked_on: %s - already split, not split again"
                      % str(_taskfile.parse(text)[0].get("blocked_on"))[:90])
            continue
        if _optional.rig_split.owner_runs_whole(text):    # the owner pressed "whole": never scouted, sized or cut again
            if _eligibility.check_on_base(entry, state, live):
                return entry
            continue
        forced, extra, used, left = False, "", False, ""
        asked = _scouting._KIND.get((project, task), "")
        ladder = _taskstate.ladder_split_why(project, task, row)
        if ladder and _taxonomy.is_read_only(_taskfile.parse(text)[0] if text.lstrip().startswith("---") else {}):
            # a report-only task is one report and is never cut (the scout keeps it whole whatever `force_large` says): re-scouting it would dispatch the same
            # room again and loop through the ladder for ever, so it is held for the owner with the reason
            _explain.hold_task(project, task, "parked for the owner: a report-only task (writes: false) is not cut into stages, and %s" % ladder)
            continue
        if _scouting.triage_ready() and _optional.rig_scout.is_bypass(text):
            asked = _optional.rig_scout.TRIAGE_BYPASS
        if ladder:
            asked = _optional.rig_scout.TRIAGE_SCOUT if _scouting.triage_ready() else ""      # no shortcut past the split: its rooms were rejected
        if _scouting.triage_ready() and asked in (_optional.rig_scout.TRIAGE_BYPASS, _optional.rig_scout.TRIAGE_STAGED, _optional.rig_scout.TRIAGE_DIRECT):
            # a staged task, or one that is small with a measurable check, needs no plan: a room starts on it as it is
            # (the splitter's own `estimate` agrees: triage already applied the same rules); `scout: skip` is the owner's
            # own request for that
            if asked == _optional.rig_scout.TRIAGE_BYPASS:
                _explain.say_line("  %s/%s: `scout: skip` in the task file - dispatched as written, no scout, no split"
                    % (project, task))
            if _eligibility.check_on_base(entry, state, live):
                if asked != _optional.rig_scout.TRIAGE_BYPASS:
                    # the lane by the size and complexity of the work (rules, no model) and, for medium work, a strong plan (one model call a tick)
                    go, used = _scouting.before_room(project, task, root, state, live, called)
                    called = called or used
                    if not go:
                        continue
                return entry
            continue
        if scouting:
            action, extra, used = _scouting.scout_step(project, task, text, root, state, live, called, force_large=ladder)
            called = called or used
            if action == "dispatch":
                if _eligibility.check_on_base(entry, state, live):
                    go, used = _scouting.before_room(project, task, root, state, live, called)      # the scout wrote the lane; a medium task is planned
                    called = called or used
                    if not go:
                        continue
                    return entry
                continue
            if action == "skip":
                continue
            if action == "old" and entry is promoted and live:
                # its scout could not answer: it was put first only to be scouted, so it does not jump the queue of
                # tasks a room can start on - the next tick retries it in its own place, by the splitter's old rules
                _explain.say_line("  %s/%s: not scouted - it waits behind the tasks a room can start on" % (project, task))
                continue
            forced = action == "split"
        if ladder:
            forced = True                                        # also when the scout is off or could not answer: the ladder says split
            told, left = _taskstate.ladder_split_extra(project, task)     # `left`: what the burned rooms left, written into every new stage
            extra = (extra + "\n\n" if extra else "") + told
        if records is None:
            records = _panelio.read_room_failures()
        est = _optional.rig_split.estimate(text, records, task,
                                 exists=lambda p, r=root: os.path.isfile(os.path.join(r, *p.split("/"))))
        if est.get("size_log"):          # log mode: what sizing would have decided, kept for setting the threshold from measured diffs
            state.setdefault("size_log", {})[task] = dict(est["size_log"], at=time.time())
            _explain.say_line("  %s/%s: size log - %s (not split: SIZE_SPLIT is log-only)" % (project, task, est["size_log"]["reason"]))
        if not est["large"] and not forced:
            if _eligibility.check_on_base(entry, state, live):
                return entry
            continue
        whole = "" if forced else _optional.rig_split.whole_first_why(est, text, task)
        if whole:
            # whole first (owner, 2026-11-20): large only for mid-size reasons - one room on the strong lane (its `lane:`, laid on the file by
            # `before_room`), cut only when that room's ladder ends (`ladder_split_why`: forced above)
            _explain.say_line("  %s/%s: %s (%s)" % (project, task, whole, "; ".join(est["reasons"])))
            if live and kept.get(task, {}).get("status") != "whole_first":
                kept[task] = {"status": "whole_first", "at": time.time(), "why": whole[:300], "stages": []}
                _mechtrail.fire(_mechtrail.WHOLE_FIRST, target="%s/%s" % (project, task), detail="%s (%s)" % (whole, "; ".join(est["reasons"])))
                _optional.rig_split.save_plan_record(_knobs.PLAN_RECORDS_DIR, dict(_optional.rig_split.plan_record(
                    {"task": task, "project": project, "status": "whole_first", "why": whole, "reasons": est["reasons"], "named": est["files"], "role": "split"})))
            if _eligibility.check_on_base(entry, state, live):
                go, used = _scouting.before_room(project, task, root, state, live, called, lane=_optional.rig_split.WHOLE_FIRST_LANE)
                called = called or used
                if not go:
                    continue
                return entry
            continue
        why = ladder or "; ".join(est["reasons"]) or (_scouting.kept_scout_why(state, task) if forced else "")
        if not live:
            _explain.say_line("  DRY RUN: %s/%s is large (%s) - it would be split by one `strong` completion before dispatch"
                % (project, task, why))
            continue
        last = kept.get(task) or {}
        if last.get("status") in ("failed", "unavailable") \
                and time.time() - float(last.get("at") or 0) < _knobs.SPLIT_RETRY_H * 3600:
            _explain.say_line("  %s/%s: split %s at %s - retried after %.0f h" % (
                project, task, last["status"], time.strftime("%H:%M", time.gmtime(last["at"])), _knobs.SPLIT_RETRY_H))
            continue
        if last.get("status") == "rig_gap" and _optional.rig_measure is not None and _optional.rig_measure.gap_open(last.get("gap") or {}):
            _explain.hold_task(project, task, _optional.rig_measure.gap_sentence(last["gap"]), "rig_gap")      # asked again every pass: clears when the rig can
            continue
        if last.get("status") == "refused" and last.get("wait") == _parked.split_wait_key(text):
            _explain.hold_task(project, task, refused_sentence(last), "split_refused")      # the same rules on the same brief refuse the same form
            continue
        if called and not used:
            _explain.say_line("  %s/%s: large (%s) - its split waits for the next tick (one model call per tick)"
                % (project, task, why))
            continue
        if not _scouting.step_fits("%s/%s: its split" % (project, task), _knobs.SPLIT_DEADLINE_S):
            continue                                     # the tick's budget cannot hold it: nothing started, nothing written, the next tick splits it
        called = True
        _explain.say_line("splitting %s/%s before dispatch: %s" % (project, task, why))
        mine = (state.get("scout") or {}).get(task) or {} if forced else {}
        stage0 = mine.get("stage0") or None            # a task with no runnable check: stage 0 makes the check
        result = _optional.rig_split.run_split(root, project, task, _scouting.split_complete_for(task), _knobs.PROJECTS_ROOT, write=True,
        complete_alt=_scouting.split_alt_complete_for(task),
                                     records=records, force=forced, extra=extra,
                                     role="scout" if forced else "split", first_stage=stage0,
                                     min_stages=1 if stage0 else _optional.rig_split.MIN_STAGES,
                                     assumptions=mine.get("assumptions") or None, stage_lane=_scouting.stage_lane_fn(root), burned=left,
                                     ended=bool(ladder), form_waits=_parked.fixes_on())
        status = result["status"]
        kept[task] = {"status": status, "at": time.time(), "why": str(result.get("why") or "")[:300],
                      "stages": result.get("stages") or [], "gap": result.get("gap") or None}
        if status == "refused":
            kept[task]["wait"] = _parked.split_wait_key(text)
        # The plan as data, beside the panel's own state: the same record a later scout writes (rigcore.split.plan_record).
        record = _optional.rig_split.plan_record(result)
        if forced:
            mine = (state.get("scout") or {}).get(task) or {}
            record["route"] = "large"
            record["scout"] = {k: mine.get(k) for k in ("why", "base", "elapsed_s", "at")}
        saved = _optional.rig_split.save_plan_record(_knobs.PLAN_RECORDS_DIR, record)
        if saved:
            kept[task]["record"] = saved
        shadow = _optional.rig_split.partition_line(record) if hasattr(_optional.rig_split, "partition_line") else ""
        if shadow:
            _explain.say_line("  %s/%s %s" % (project, task, shadow))       # the shadow partition rule: logged, gates nothing
        _explain.say_line("  split result: %s%s" % (status, (" - " + result["why"][:300]) if result.get("why") else ""))
        if status == "split":
            _explain.say_line("  stages: %s" % ", ".join(result["stages"]))
            if _runstate is not None and _knobs.RUNS_MODE != "off" and result.get("commit"):
                # the split's commit is the fact (F2): the parent's run record names its stages at this
                # same point - a killed pass resumes at the first stage that is not yet a file in the tree
                _runstate.note_split(project, task, result.get("stages") or [], text=text)
        sentence = _optional.rig_split.notice(result)
        if status == "refused":
            _explain.hold_task(project, task, refused_sentence(kept[task]), "split_refused")      # the rig's wait (`lifecycle.who_fixes`), never a person
        elif status == "rig_gap" and result.get("gap") and _optional.rig_measure is not None:
            _eligibility.report_rig_gap(state, result["gap"], task)         # the rig's topic, once - never the task's "split by a person"
            _explain.hold_task(project, task, result["why"], "rig_gap")
        elif sentence:
            if status == "person":
                # the same answer is not paid for again: held (`parked.owner_hold`) until the task file is no longer this version
                # (the mark the splitter just committed is part of it)
                _parked.park(_knobs.GOAL_DIR, project, task, _parked.SPLIT_PERSON, result.get("why") or "", sig=_parked.task_sig(_knobs.PROJECTS_ROOT, project, task))
                _taskstate._RUN_READ.pop("parks", None)
            _explain.tell(sentence, urgent=(status == "person"), kind="split-%s" % task, state=state, category="rooms",
                 every_h=24 * 365, task=task)
        if status in ("small", "has-stages", "whole"):          # `whole`: the plan was one stage - the task runs as it is (`run_whole`)
            if _eligibility.check_on_base(entry, state, live):
                return entry
            continue
    return None


RECUT_FINAL = ("split", "person", "rig_gap", "not-split", "not-found")     # a re-cut answered for good: recorded, never asked again for the same brief


def recut_pass(entries, state, live):
    """The one place a due parent re-cut is made, once per pass, BEFORE and independent of any seat or lane gate: a re-cut is one model call and
    takes no room seat, so a stage whose project has its seats full (held `project_busy`) is re-cut like any other (2026-11-04: eight burned
    depth-2 stages waited behind components/pie-js 2/2). `entries` is `[(project, task)]`, best first; the first due one is cut, the others wait for
    the next tick (`recut_parent`'s own one-call rule). Returns whether this tick's model call is spent."""
    called = False
    entries = list(entries)
    if live:                       # the gate's `check_unmeasurable` of a stage the rig wrote: the same finding as a base run that proved nothing
        for name, found in _parked.take_gate_proofs(_knobs.GOAL_DIR).items():
            state.setdefault("proof", {})[name] = found
    # a stage whose check proved nothing is held before the pool (`judge_task` reads the kept base answer): its finding names it (`state["proof"]`)
    entries += [tuple(k.rsplit("/", 1)) for k in sorted((state.get("proof") or {})) if tuple(k.rsplit("/", 1)) not in entries]
    for project, task in entries:
        parent, proof = _taskstate.recut_due(project, task), {}
        if not parent:
            parent, proof = _taskstate.proof_due(project, task, state)
        if parent:
            called = recut_parent(project, task, parent, state, live, called, proof=proof)
    return called


PROOF_WHY = "had a check that proved nothing on the base"


def refused_sentence(kept):
    """The hold line of a split (or re-cut) the rules refused for its form (`lifecycle.who_fixes`): the rig's wait, asked again for the next rig version or brief."""
    return ("its split was refused for its form after every mend (%s): the rig's own limit, asked again when the rig or the brief changes"
            % str((kept or {}).get("why") or "")[:160])


def recut_parent(project, stage, parent, state, live, called, proof=None):
    """Cut `parent` once more because its stage of a stage `stage` burned its rooms (owner, 2026-11-03; `parked.recut_state`): one strong completion,
    under the tick's one-model-call and time budget like any split, told what is done and what the stage found (`split.recut_note`, the burned rooms'
    sections in every new stage). A final answer is recorded per (parent, brief hash) (`parked.note_recut`): `split` retires the open stages and the
    burned stage with them; anything else makes the burned stage the owner's one card. A transient answer is tried again after `SPLIT_RETRY_H`.
    `proof` (`lifecycle.who_fixes`, `{base, line}`: the stage's check proved nothing on that base head): the same cut, told that finding, recorded per
    (parent brief, base head) (`parked.note_proof_recut`) beside the burned-stage one, and never an owner card. A plan the rules refuse for its form
    (`refused`) waits for the next rig version or brief, never a person. Returns whether this tick's model call is spent."""
    kept = state.setdefault("split", {})
    key = ("proof:%s" if proof else "recut:%s") % stage
    root = os.path.join(_knobs.PROJECTS_ROOT, project)
    tasks_dir = os.path.join(root, "docs", "TASKS")
    if not live:
        _explain.say_line("  DRY RUN: %s/%s %s - its parent %s would be cut once more" % (project, stage, PROOF_WHY if proof else "burned its rooms", parent))
        return called
    last = kept.get(key) or {}
    if last.get("status") in ("failed", "unavailable") and time.time() - float(last.get("at") or 0) < _knobs.SPLIT_RETRY_H * 3600:
        _explain.say_line("  %s/%s: the re-cut of %s %s at %s - retried after %.0f h" % (
            project, stage, parent, last["status"], time.strftime("%H:%M", time.gmtime(last["at"])), _knobs.SPLIT_RETRY_H))
        return called
    if last.get("status") == "refused" and last.get("wait") == _parked.split_wait_key(_taskfile.read_flat(os.path.join(tasks_dir, parent + ".md"))[1] or ""):
        _explain.hold_task(project, stage, refused_sentence(last), "split_refused")
        return called
    if called:
        _explain.say_line("  %s/%s: the re-cut of its parent %s waits for the next tick (one model call per tick)" % (project, stage, parent))
        return called
    if not _scouting.step_fits("%s/%s: the re-cut of %s" % (project, stage, parent), _knobs.SPLIT_DEADLINE_S):
        return called
    try:
        with io.open(os.path.join(tasks_dir, parent + ".md"), encoding="utf-8", errors="replace") as fh:
            parent_text = fh.read(200000)
    except OSError:
        return called
    sig = _taskfile.brief_sig(parent_text)
    if proof:
        told, left, why = ("Its check ran on the base %s and proved nothing: %s. Give the work that is left checks the project's runner collects and that "
                           "report their tests." % (proof.get("base") or "?", str(proof.get("line") or "")[:300])), "", PROOF_WHY
    else:
        (told, left), why = _taskstate.ladder_split_extra(project, stage), ""
    _explain.say_line("re-cutting %s/%s: its stage %s %s" % (project, parent, stage, why or "burned its rooms"))
    result = _optional.rig_split.run_split(root, project, parent, _scouting.split_complete_for(parent), _knobs.PROJECTS_ROOT, write=True,
                                           complete_alt=_scouting.split_alt_complete_for(parent), records=_panelio.read_room_failures(),
                                           force=True, extra=_optional.rig_split.recut_note(tasks_dir, parent, stage, told, why=why), role="recut",
                                           stage_lane=_scouting.stage_lane_fn(root), burned=left, ended=True,
                                           recut=dict({"stage": stage}, **({"why": why} if why else {})), form_waits=_parked.fixes_on())
    status = str(result.get("status") or "")
    kept[key] = {"status": status, "at": time.time(), "why": str(result.get("why") or "")[:300], "stages": result.get("stages") or []}
    _explain.say_line("  re-cut result: %s%s" % (status, (" - " + str(result["why"])[:300]) if result.get("why") else ""))
    if status == "refused":                  # the rules refused its form: the rig's wait for its next version, never the owner's card
        kept[key]["wait"] = _parked.split_wait_key(parent_text)
        _explain.hold_task(project, stage, refused_sentence(kept[key]), "split_refused")
    if proof:
        if status in RECUT_FINAL or status == "refused":     # once per (parent brief, base head); the stage waits for the next head, never the owner
            _parked.note_proof_recut(_knobs.GOAL_DIR, project, parent, _parked.proof_key(_knobs.PROJECTS_ROOT, project, parent, proof.get("base")),
                                     stage, status, result.get("stages") or [])
        if status == "split":
            _explain.tell("*rig-autodispatch: re-cut %s/%s.* Its stage %s %s; the parent is cut once more into %s (the open stages %s are retired)."
                          % (project, parent, stage, PROOF_WHY, ", ".join(result.get("stages") or []), ", ".join(result.get("retired") or []) or "-"),
                          kind="recut-%s" % parent, state=state, category="rooms", every_h=24 * 365, task=parent)
            if _runstate is not None and _knobs.RUNS_MODE != "off" and result.get("commit"):
                # the re-cut's commit is the fact (F2): the retired stages go to the run's history with it
                _runstate.note_split(project, parent, result.get("stages") or [], text=parent_text, recut=True)
        return True
    if status in RECUT_FINAL:
        _parked.note_recut(_knobs.GOAL_DIR, project, parent, sig, stage, status, result.get("stages") or [], result.get("why") or "")
        _taskstate._RUN_READ.pop("parks", None)
    if status == "split":
        _explain.tell("*rig-autodispatch: re-cut %s/%s.* Its stage %s burned its rooms; the parent is cut once more into %s (the open stages %s are "
                      "retired)." % (project, parent, stage, ", ".join(result.get("stages") or []), ", ".join(result.get("retired") or []) or "-"),
                      kind="recut-%s" % parent, state=state, category="rooms", every_h=24 * 365, task=parent)
        if _runstate is not None and _knobs.RUNS_MODE != "off" and result.get("commit"):
            _runstate.note_split(project, parent, result.get("stages") or [], text=parent_text, recut=True)
    elif status in RECUT_FINAL:
        _explain.tell("*rig-autodispatch: %s/%s needs you.* Its stage %s burned its rooms and the re-cut of the parent did not work (%s): %s. The stage "
                      "is your card." % (project, parent, stage, status, str(result.get("why") or "")[:300]), urgent=True,
                      kind="recut-%s" % parent, state=state, category="rooms", every_h=24 * 365, task=stage)
    return True


def split_dry_run(project, task):
    """`rig-autodispatch --split-dry <project> <task>`: ask the model, validate, print the stage files that would
    be written. Writes nothing and marks nothing."""
    if _optional.rig_split is None:
        _explain.say_line("rigcore.split is not importable: %s" % _optional.SPLIT_WHY)
        return 1
    root = os.path.join(_knobs.PROJECTS_ROOT, project)
    result = _optional.rig_split.run_split(root, project, task, _scouting.split_complete_for(task), _knobs.PROJECTS_ROOT, write=False,
        complete_alt=_scouting.split_alt_complete_for(task),
                                 records=_panelio.read_room_failures())
    _explain.say_line("status: %s" % result["status"])
    _explain.say_line("reasons: %s" % "; ".join(result.get("reasons") or []))
    if result.get("why"):
        _explain.say_line("why: %s" % result["why"])
    for rel, body in (result.get("files") or {}).items():
        _explain.say_line("")
        _explain.say_line("=== %s" % rel)
        _explain.say_line(body.rstrip())
    return 0 if result["status"] in ("split", "small", "has-stages", "person") else 1


def scout_dry_run(project, task, with_split=False):
    """`rig-autodispatch --scout-dry <project> <task>`: scout one task (the model IS asked), print the plan, the
    route and the time; writes nothing, marks nothing, keeps no cache. `--with-split` also asks the splitter, for a
    task the scout calls large."""
    if _optional.rig_scout is None or _optional.rig_split is None:
        _explain.say_line("rigcore.scout is not importable: %s" % (_optional.SCOUT_WHY or _optional.SPLIT_WHY))
        return 1
    root = os.path.join(_knobs.PROJECTS_ROOT, project)
    policy = _optional.rig_scout.load_policy(_knobs.SCOUT_POLICY_FILE)
    started = time.time()
    res = _optional.rig_scout.run_scout(root, project, task, _scouting.scout_complete_for(task), _knobs.PROJECTS_ROOT, write=False, policy=policy)
    _explain.say_line("status: %s   route: %s (%s)   lane: %s   attempts: %s   %.1f s"
        % (res["status"], res.get("route") or "-", res.get("why") or "-", res.get("lane") or "-",
           res.get("attempts"), res.get("elapsed_s", time.time() - started)))
    _explain.say_line(json.dumps(res.get("plan"), ensure_ascii=False, indent=1, sort_keys=True))
    if res.get("assumptions"):
        _explain.say_line(_optional.rig_scout.assumptions_text(res["assumptions"], 2000))
    if res.get("stage0"):
        _explain.say_line("stage 0 (make the check): %s" % json.dumps(res["stage0"], ensure_ascii=False, indent=1, sort_keys=True))
    if res["status"] == "scouted" and res["route"] == "large" and with_split:
        t0 = time.time()
        got = _optional.rig_split.run_split(root, project, task, _scouting.split_complete_for(task), _knobs.PROJECTS_ROOT, write=False,
        complete_alt=_scouting.split_alt_complete_for(task),
                                  records=_panelio.read_room_failures(), force=True, extra=_optional.rig_scout.split_extra(res),
                                  role="scout", first_stage=res.get("stage0"),
                                  min_stages=1 if res.get("stage0") else _optional.rig_split.MIN_STAGES,
                                  assumptions=res.get("assumptions") or None)
        _explain.say_line("split of the large task: %s in %.1f s%s" % (got["status"], time.time() - t0,
                                                         (" - " + got["why"][:300]) if got.get("why") else ""))
        for sid in got.get("stages") or []:
            _explain.say_line("  stage %s" % sid)
        for rel, body in (got.get("files") or {}).items():
            if re.search(r"-s\d+-", rel):
                _explain.say_line("=== %s" % rel)
                _explain.say_line(body.rstrip())
    return 0 if res["status"] == "scouted" else 1


def pick_with_lane_gate(candidates, state, live, lane, called=False):
    """((key, project, row) or None, [(kind, why)]): the first candidate `pick_after_split` allows whose OWN lane passes the lane and the
    budget gate, and the refusals met on the way.

    The gate above `run` priced the default lane `lane`. The room a task gets runs on its own spec's lane (a scout's routing or `strong` for
    a large task, else its agent profile's) - asked of the panel, which builds that spec - so that lane is priced too before anything is
    sent. The gate is per task: a task whose own lane cannot be priced, or is over its allowance, does not stop the tick while a task behind
    it runs on a lane that is fine - the next candidate is tried, `LANE_GATE_TRIES` at most."""
    remaining, refused = list(candidates), []
    for _attempt in range(_knobs.LANE_GATE_TRIES):
        picked = pick_after_split(remaining, state, live, called)
        if picked is None:
            return None, refused
        _key, project, row = picked
        task = row["id"]
        # The run's budget (B2): `before_room` asks it for the tasks that go through it, but a `scout: skip` bypass, a task run whole, a task with stages
        # and the splitter-off path never do - and every room this pick opens must have been asked. The answer is kept for the tick, so no read is made twice.
        if _scouting.run_gate(project, task, os.path.join(_knobs.PROJECTS_ROOT, project)):
            remaining = [c for c in remaining if c[2] is not row]
            if not remaining:
                break
            _explain.say_line("trying the next eligible task (%d left)" % len(remaining))
            continue
        task_lane, task_why = _laneread.dispatch_lane(project, task)
        why, kind = "", ""
        if not task_lane:
            _explain.say_line("refusing: %s" % task_why)
            why, kind = task_why, "lane"
        elif task_lane != lane:
            task_links, why_chain = _laneread.lane_chain(task_lane)
            if not task_links:
                _explain.say_line("refusing: %s" % why_chain)
                why, kind = why_chain, "lane"
            else:
                fine, line = _laneread.budget_ok(task_lane, task_links)
                _explain.say_line("lane of %s/%s: %s - %s (%s)" % (project, task, task_lane, task_why, line if fine else "refusing: %s" % line))
                if not fine:
                    why, kind = line, "budget"
        if not why:
            return picked, refused
        refused.append((kind, why))
        remaining = [c for c in remaining if c[2] is not row]
        if not remaining:
            break
        _explain.say_line("trying the next eligible task (%d left)" % len(remaining))
    return None, refused


__all__ = ['PROOF_WHY', 'RECUT_FINAL', 'refused_sentence', 'pick_after_split', 'pick_with_lane_gate', 'recut_parent', 'recut_pass', 'scout_dry_run', 'split_dry_run']
