"""`rigcore.dispatcher.scouting` - the model-assisted steps before a room: the completions the splitter and the scout are given, whether the scout is
on, its reminders of a task that waits for a person, and the triage that puts tasks a room can start on as they are before tasks that still need a plan.
"""
import io
import os
import time
import urllib.error

import rigcore.common.config as _config
import rigcore.common.parked as _parked
import rigcore.mechtrail as _mechtrail
import rigcore.common.taskfile as _taskfile
import rigcore.dispatcher.eligibility as _eligibility
import rigcore.dispatcher.explain as _explain
import rigcore.dispatcher.knobs as _knobs
import rigcore.dispatcher.laneread as _laneread
import rigcore.dispatcher.optional as _optional
import rigcore.dispatcher.panelio as _panelio
import rigcore.dispatcher.taskstate as _taskstate

# The Task Assessment door's client (the gateway's model-free reading of a task). A release installed
# before this module (or a host without it) must keep scouting working: guarded, and `None` means the
# assessment simply does not run - its knob defaults to `off`, so nothing changes (I10). It is imported
# here (after `knobs`, which it reads at call time) and not via `_optional`, so the dispatcher's settings
# are fully loaded by the time it asks for them.
try:
    import rigcore.assessment as _assessment
except Exception:                                                    # noqa: BLE001 - a missing client is an absent feature, not a fault
    _assessment = None
else:
    # what the assessment (a lower level) needs of the dispatcher: its knobs, and a say_line looked up at call time
    import rigcore.common.hooks as _hooks
    _hooks.set_assessment_host(_knobs, lambda text: _explain.say_line(text))

# The durable run record (F2, rigcore.common.runstate): written at the two commit points below and read
# here, before a room opens, so a pass killed mid-run resumes where the ladder and the record stand. Same
# guard as the assessment client: a release without the module keeps scouting working (I10, its knob
# defaults to `off`).
try:
    import rigcore.common.runstate as _runstate
except Exception:                                                    # noqa: BLE001 - a missing ledger is an absent feature, not a fault
    _runstate = None

# The per-run usage ledger and spend ceiling (F4, rigcore.budget): the room-opening decision asks it,
# before the room's first paid call, whether the run's rooms (their own gateway keys, the spend log
# since the run's start) reached the run's budget - and parks it when they did (I2). Same guard as the
# run record: a release without the module keeps scouting working (I10, its knob defaults to unset,
# which is unbounded: no read at all).
try:
    import rigcore.budget as _budget
except Exception:                                                    # noqa: BLE001 - a missing ledger is an absent feature, not a fault
    _budget = None


# ------------------------------------------------------------------------------------------------ the tick's one time budget
# A tick is one process under its unit's `TimeoutStartSec` (read from the unit file: `knobs.unit_timeout_s`). Its steps (a scout, a split, a plan) each have a
# deadline of their own, and a tick can chain several: the sum passed the unit's timeout and systemd killed the tick mid-step 19 times in ~15 h (2026-10-23),
# the lead's answer lost. So the tick has ONE budget (`knobs.TICK_BUDGET_S`, the timeout less a margin), counted from `begin_tick`: a step starts only when the
# budget still holds its own deadline (else it is left for the next tick, said in one line), and a step that starts is given what is left, never more.

_TICK = {"start": None}        # when the running tick began; None outside a tick (a dry-run command, a test), where nothing is bounded


def begin_tick(now=None):
    """Start counting the tick's budget (`rig-autodispatch` main, before `run`)."""
    _GATED.clear()
    _TICK["start"] = time.time() if now is None else now


def end_tick():
    """Stop counting: a later call in the same process (a test) is not held to a tick that is over."""
    _GATED.clear()
    _TICK["start"] = None


def tick_left():
    """The seconds of the tick's budget left, or None when no tick is being counted."""
    if _TICK["start"] is None:
        return None
    return _knobs.TICK_BUDGET_S - (time.time() - _TICK["start"])


def step_fits(what, own_s):
    """Whether a step with `own_s` seconds of its own may start now: yes outside a tick, and when the budget left holds `own_s` (or the whole budget, if
    `own_s` is more than a tick can ever give). Otherwise ONE said line, `left for the next tick`, and False: the caller starts nothing and leaves the step's state
    as it is."""
    left = tick_left()
    need = min(float(own_s), float(_knobs.TICK_BUDGET_S))
    if left is None or left >= need:
        return True
    _explain.say_line("  %s: %d s left of the tick's %d s budget, it needs up to %d s - left for the next tick"
                      % (what, max(0, left), _knobs.TICK_BUDGET_S, need))
    return False


def step_deadline(own_s):
    """The `time.time()` value a step starting now must end by: its own `own_s`, cut to what is left of the tick; None outside a tick."""
    left = tick_left()
    return None if left is None else time.time() + max(0.0, min(float(own_s), left))


def _bounded(deadline):
    """`gateway_complete`'s `deadline` argument as a dict: absent outside a tick, so a call there is exactly what it was."""
    return {} if deadline is None else {"deadline": deadline}


def split_complete_for(task):
    """The `complete(system, user)` the splitter is given: one completion on the `strong` lane, held to the split step's deadline inside a tick."""
    deadline = step_deadline(max(0.0, _knobs.SPLIT_DEADLINE_S - _knobs.SPLIT_ALT_RESERVE_S))     # the last `SPLIT_ALT_RESERVE_S` are the other lane's

    def complete(system, user, max_tokens=None):
        extra = {} if max_tokens is None else {"max_tokens": max_tokens}
        return _optional.rig_split.gateway_complete(_config.rig_setting("LITELLM_URL", ""), _optional.rig_split.read_key(_knobs.SPLIT_KEY_FILE),
                                          system, user, task=task, **extra, **_bounded(deadline))
    return complete


def split_alt_complete_for(task):
    """The same ask on ANOTHER lane (`rigcore.split.FALLBACK_LANE`), for the splitter's last attempt after two unreadable
    answers from the first lane. It shares the split step's one deadline."""
    deadline = step_deadline(_knobs.SPLIT_DEADLINE_S)

    def complete(system, user, max_tokens=None):
        extra = {} if max_tokens is None else {"max_tokens": max_tokens}
        return _optional.rig_split.gateway_complete(_config.rig_setting("LITELLM_URL", ""), _optional.rig_split.read_key(_knobs.SPLIT_KEY_FILE),
                                          system, user, task=task, lane=_optional.rig_split.FALLBACK_LANE, **extra, **_bounded(deadline))
    return complete


def triage_ready():
    """Whether the installed rigcore.scout knows the triage rules (the rigcore half may be installed after this file)."""
    return _optional.rig_scout is not None and hasattr(_optional.rig_scout, "triage")


def scout_complete_for(task):
    """The `complete(system, user)` the scout is given: one completion on the `lead` lane, caller `lead-scout`. A lane
    set for the scout (`AUTODISPATCH_SCOUT_LANE`, or `lane` in the scout policy: a short-prompt fast lane once the
    gateway has one) is asked first; a gateway that does not know it (400/403/404) is asked again on the default."""
    deadline = step_deadline(_knobs.SCOUT_DEADLINE_S)          # held to the scout step's deadline inside a tick
    def complete(system, user):
        url, key = _config.rig_setting("LITELLM_URL", ""), _optional.rig_split.read_key(_knobs.SPLIT_KEY_FILE)
        extra = {}
        lane = _optional.rig_scout.scout_lane(_optional.rig_scout.load_policy(_knobs.SCOUT_POLICY_FILE)) if triage_ready() else ""
        if lane and lane != _optional.rig_split.LANE:
            extra["lane"] = lane
        try:
            return _optional.rig_split.gateway_complete(url, key, system, user, task=task, caller=_optional.rig_scout.SCOUT_CALLER,
                                              max_tokens=4000, **extra, **_bounded(deadline))
        except urllib.error.HTTPError as exc:
            if not extra or exc.code not in (400, 403, 404):
                raise
            _explain.say_line("  scout lane %s is not available (%s) - asking %s" % (extra["lane"], exc.code, _optional.rig_split.LANE))
            return _optional.rig_split.gateway_complete(url, key, system, user, task=task, caller=_optional.rig_scout.SCOUT_CALLER,
                                              max_tokens=4000, **_bounded(deadline))
    return complete


def stage_lane_fn(root):
    """The `stage_lane(stage)` the splitter is given (`rigcore.scout.stage_lane_for`): the lane a planned stage starts on by the size of its work,
    or None when the installed scout does not have it."""
    if not triage_ready() or not hasattr(_optional.rig_scout, "stage_lane_for"):
        return None
    return _optional.rig_scout.stage_lane_for(root, _optional.rig_scout.load_policy(_knobs.SCOUT_POLICY_FILE))


def plan_complete_for(task, policy):
    """The `complete(system, user)` the planner is given (`rigcore.roomplan`): ONE completion on the first of the policy's `plan_lanes` that the router config
    says positively is free all the way down its chain (`laneread.router_lane_is_free`; a lane's name proves nothing), with the policy's generous client
    timeout (`plan_timeout_s`) inside ONE wall-time deadline over every lane, retry and re-ask (`plan_deadline_s`): a slow lane cannot hold the tick for
    the time of two lanes times two attempts. The answer must be the model's own text (`reasoning_ok=False`), never its reasoning. `complete.used` names
    the lane that answered."""
    lanes = _optional.rig_plan.plan_lanes_of(policy, lambda lane: _laneread.router_lane_is_free(lane)[0])
    deadline = step_deadline(int(policy["plan_deadline_s"]))                       # inside a tick: cut to what is left of its budget
    if deadline is None:
        deadline = time.time() + int(policy["plan_deadline_s"])

    def complete(system, user):
        failure = None
        for lane in lanes:
            for _attempt in (1, 2):
                left = deadline - time.time()
                if left < 30:
                    raise failure if failure is not None else TimeoutError("the plan step's %d s are spent" % int(policy["plan_deadline_s"]))
                try:
                    got = _optional.rig_split.gateway_complete(_config.rig_setting("LITELLM_URL", ""), _optional.rig_split.read_key(_knobs.SPLIT_KEY_FILE),
                                                               system, user, task=task, lane=lane, max_tokens=int(policy["plan_max_tokens"]),
                                                               timeout=int(min(int(policy["plan_timeout_s"]), left)), attempts=1,
                                                               caller=_optional.rig_plan.PLAN_CALLER, reasoning_ok=False)
                    complete.used = lane
                    return got
                except urllib.error.HTTPError as error:
                    failure = error
                    if error.code not in (408, 429, 500, 502, 503, 504):
                        break                                        # this lane refuses: the next one
                except Exception as error:                           # noqa: BLE001 - the next lane, then no plan
                    failure = error
                    break
        raise failure if failure is not None else RuntimeError("no lane of the scout policy's `plan_lanes` is free by the router config (a lane is free only when every deployment behind it says so)")
    complete.used = ""
    return complete


def _read_task(path):
    return _optional.rig_split._read(path)


_GATED = {}      # (project, task) -> the gate's answer, for the tick that is running (cleared at its start and end): the spend read is made once per task per tick


def run_gate(project, task, root):
    """True when NO room may open on this task now: the run record's resume read (F2, rigcore.common.runstate) and the run's budget (F4, rigcore.budget).

    The resume read: where this task's run stands - the record against the same sources the ladder reads (the task's room rows, the task files in the
    tree, the task's own done fact: its file in `done/` or gone). The line is said only when it changed. It writes no route: the room still opens on the
    ladder's next rung. Runs under `AUTODISPATCH_RUNS` on.

    The budget, before the room's first paid call, whenever one is SET (`AUTODISPATCH_RUNS_BUDGET_USD`; independent of `AUTODISPATCH_RUNS`, B2): the run's
    record is started here if no route/plan/split commit made one (a `scout: skip` bypass, a stage that carries its `lane:`, a task run whole), then
    whether the run's rooms (their own gateway keys, the spend log since the run's start) reached the ceiling. A run at the ceiling parks (I2: the park
    asks nobody, the ladder is untouched) and no room opens; a read that did not stand holds a PAID next rung for this tick (B3). Called by every path that
    opens a room (`before_room`, and `picking.pick_with_lane_gate` for the paths that do not go through it), once per task per tick. Best effort - the
    record is evidence, not the door: an error here opens the room as before (I10)."""
    budget_on = _budget is not None and _budget.is_on()
    if _runstate is None or (_knobs.RUNS_MODE == "off" and not budget_on):
        return False
    key = (project, task)
    if _TICK["start"] is not None and key in _GATED:
        return _GATED[key]
    hold = False
    try:
        tasks_dir = os.path.join(root, "docs", "TASKS")
        task_done = not os.path.isfile(os.path.join(tasks_dir, task + ".md")) \
            or os.path.isfile(os.path.join(tasks_dir, "done", task + ".md"))
        rows = _taskstate.run_read("rows") or ()
        if budget_on and not task_done:
            _budget.ensure_budget_run(project, task, root=root)
        cur = _runstate.refresh_run(project, task, rows=rows, root=root,
                                task_done=task_done, depth=_parked.stage_depth(root, project, task))
        if budget_on and not task_done:
            tick_left_s = tick_left()
            deadline = time.time() + tick_left_s if tick_left_s is not None else None
            hold, why = _budget.admit_run(project, task, rows, cur, root=root, deadline=deadline, records_dir=_knobs.GOAL_DIR,
                                      lane_free=lambda lane: _laneread.router_lane_is_free(lane)[0])
            cur = _runstate.read_run(project, task)               # the ledger (or the park) just landed: the line says it
            if hold and why and (cur or {}).get("status") != "parked":      # B3: a read that did not stand is no licence to spend - held for this tick, nothing parked
                _explain.say_line("  %s/%s: %s" % (project, task, why))
        line = _runstate.say_once(project, task, cur)
        if line:
            _explain.say_line("  " + line)
    except Exception as error:                                   # noqa: BLE001 - the record is evidence, not the door - but with a budget set a failure proves no spend
        hold = False
        if budget_on:                                            # a paid next rung is held like an unread spend log; a free one goes on
            try:
                held = _budget.held_on_failure(project, task, error, lane_free=lambda lane: _laneread.router_lane_is_free(lane)[0],
                                                  text=_budget._budget_task_text(root, project, task))
                hold = bool(held)
                if held:
                    _explain.say_line("  %s/%s: %s" % (project, task, held))
            except Exception:                                    # noqa: BLE001
                hold = True
    if _TICK["start"] is not None:
        _GATED[key] = hold
    return hold


def before_room(project, task, root, state, live, called, lane=""):
    """Everything a task needs before a room opens on it as it is (a stage, a direct task, a scouted one): the lane by the size and the complexity of
    its work (owner, 2026-10-21/22: `rigcore.scout.text_route`, rules only) and, for medium or high-complexity work, a strong plan (`rigcore.roomplan`:
    ONE completion, once per failed rung). Both are written into the task file in ONE commit.

    The plan call can take minutes, so the file is read AGAIN after it and lane and plan are laid on the text as it is then - never over a value an
    author or the owner put there meanwhile (a `lane:`, a `## Plan`, an edit); a file that is gone is not written. A plan made and not committed is kept in
    the state (`uncommitted`) and committed next tick without asking again; a plan step that made none (`FAILED_STATUSES`) is not repeated for `SPLIT_RETRY_H`.
    After a commit the scout's cached `text_sha` is renewed, or the next tick would scout the task again. Returns `(go, used)`: `go` False when the plan
    must wait for the tick's one model call (`called`); `used` True when this made the call. Best effort - a lane that cannot answer, or a commit that is
    refused, is said and the room starts without it."""
    if run_gate(project, task, root):
        return False, False
    if not triage_ready() or not hasattr(_optional.rig_scout, "text_route") or _optional.rig_split is None:
        return True, False
    path = os.path.join(root, "docs", "TASKS", task + ".md")
    plans = _optional.rig_plan
    try:
        text = _read_task(path)
        policy = _optional.rig_scout.load_policy(_knobs.SCOUT_POLICY_FILE)
        if text is None:
            return True, False
        made, used, kept = None, False, (state.setdefault("plan", {})).get(task) or {}
        rows = _taskstate.run_read("rows") or []
        failed = len(_parked.failed_attempts(rows, project, task)) if plans is not None else 0
        if plans is not None:
            wanted, plan_why = plans.wanted(root, text, policy, failed)
            recent = kept.get("failed") == failed and time.time() - float(kept.get("at") or 0) < _knobs.SPLIT_RETRY_H * 3600
            if wanted and recent and kept.get("status") == "uncommitted" and kept.get("plan"):
                made = {"plan": kept["plan"], "lane": kept.get("lane") or ""}                  # made, its commit refused: commit again, ask nothing
            elif wanted and recent and kept.get("status") in plans.FAILED_STATUSES:
                _explain.say_line("  %s/%s: no plan (%s at %s); the room starts without one" % (project, task, kept["status"], time.strftime("%H:%M", time.gmtime(kept["at"]))))
            elif wanted and not live:
                _explain.say_line("  DRY RUN: %s/%s would be planned by one completion on a free lane of %s (%s)" % (project, task, "/".join(policy["plan_lanes"]), plan_why))
            elif wanted and called:
                _explain.say_line("  %s/%s: its plan waits for the next tick (one model call per tick)" % (project, task))
                return False, False
            elif wanted and not step_fits("%s/%s: its plan" % (project, task), min(int(policy["plan_deadline_s"]), _knobs.PLAN_START_S)):
                return False, False                                      # not enough of the tick left: its plan waits for the next one, nothing was changed
            elif wanted:
                newest = _parked.newest_rejected(rows, project, task) if failed else None
                findings = _parked.carried_findings(rows, project, task, since=_parked.brief_since(_knobs.GOAL_DIR, project, task))[0] if failed else []
                _explain.say_line("planning %s/%s before its room (%s)" % (project, task, plan_why))
                res = plans.run_plan(root, project, task, plan_complete_for(task, policy), policy, failed=failed, failure=plans.failure_text(newest, findings))
                used = res["status"] in ("planned",) + tuple(plans.FAILED_STATUSES)
                state["plan"][task] = {"status": res["status"], "at": time.time(), "failed": failed, "lane": res["lane"], "elapsed_s": res["elapsed_s"]}
                if res["status"] == "planned":
                    made = {"plan": res["plan"], "lane": res["lane"], "elapsed_s": res["elapsed_s"]}
                elif res["status"] in plans.FAILED_STATUSES:
                    _explain.say_line("  %s/%s: no plan - %s; the room starts without one" % (project, task, res["why"]))

        def compose(base):
            """`base` with the lane and, where it is still wanted, the plan laid on it; `(text, what was written)`."""
            out, said = base, []
            # `lane`: the caller's route (whole first: the strong lane, `split.WHOLE_FIRST_LANE`); else the size and complexity of the work
            route, why = (lane, "whole first") if lane else _optional.rig_scout.text_route(root, out, policy)
            if route:
                out = _taskfile.set_fields(out, {"lane": route}, overwrite=False) or out
                said.append("starts on %s (%s)" % (route, why[:90]))
            if made and plans.wanted(root, out, policy, failed)[0]:
                out = plans.plan_into(out, made["plan"], failed, made["lane"], time.strftime("%Y-%m-%d", time.gmtime())) or out
                said.append("planned on %s" % (made["lane"] or "a strong lane"))
            return out, said
        if compose(text)[0] == text:
            return True, used
        fresh = _read_task(path)                                     # the plan call took minutes: lay the work on the file as it is NOW
        if fresh is None:
            _explain.say_line("  %s/%s: its task file is gone (done, or moved) - nothing written" % (project, task))
            return True, used
        out, said = compose(fresh)
        if out == fresh:
            return True, used
        if not live:
            _explain.say_line("  DRY RUN: %s/%s would be written: %s" % (project, task, "; ".join(said)))
            return True, used
        sha, bad = _optional.rig_split.commit_files(root, _knobs.PROJECTS_ROOT, "route-" + task, {"docs/TASKS/%s.md" % task: out},
                                                    "route: %s %s" % (task, "; ".join(said)[:150]), rig=True)
        _explain.say_line("  %s/%s %s%s" % (project, task, "; ".join(said), "" if sha else " - NOT written: %s" % bad))
        if sha:
            entry = (state.get("scout") or {}).get(task)
            if isinstance(entry, dict) and entry.get("status") == "scouted":
                entry["text_sha"] = _optional.rig_scout.text_sha(_read_task(path))          # the scout's own cache must still stand
            if made:
                state["plan"][task] = {"status": "planned", "at": time.time(), "failed": failed, "lane": made["lane"], "elapsed_s": made.get("elapsed_s", 0)}
            if _runstate is not None and _knobs.RUNS_MODE != "off":
                # the commit is the fact (F2): the run record is written at this same point, never a third
                # commit. The lane is read back from the committed text - what the room will start on.
                _runstate.note_route(project, task, out, lane=_taskfile.field(out, "lane"))
        elif made:
            state["plan"][task] = {"status": "uncommitted", "at": time.time(), "failed": failed, "lane": made["lane"], "plan": made["plan"]}
        return True, used
    except Exception as error:                                       # noqa: BLE001 - a room that is not routed or planned starts on the first rung
        _explain.say_line("  %s/%s: not routed or planned (%s)" % (project, task, str(error)[:100]))
        return True, False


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
    if not step_fits("%s/%s: its scout" % (project, task), _knobs.SCOUT_DEADLINE_S):
        return "skip", "", False
    _explain.say_line("scouting %s/%s before dispatch" % (project, task))
    # The assessment's model-free reading, laid on the scout's model step as evidence - BEFORE the step,
    # and never in its place: it makes no model call (the door's heuristic mode, I4) and it changes no
    # route (I3: the route still passes through `scout.route()` unchanged). Cached per brief signature, so
    # an unchanged task is not re-asked; a door that is out backs off (never twice in one tick). It is cut
    # to the tick's remaining budget so it never holds a tick (I4's one call is the scout's, not this).
    assessment_note = ""
    if _assessment is not None and _assessment.enabled():
        left = tick_left()
        timeout = _knobs.ASSESS_TIMEOUT_S if left is None else max(0.0, min(_knobs.ASSESS_TIMEOUT_S, left))
        if timeout >= 1:
            document, why = _assessment.assess_task(task, text, state, timeout, project=project, root=root, base=_optional.rig_scout.base_commit(root))
            if document is not None:
                assessment_note = _assessment.note_for(document)
                _explain.say_line("  %s/%s: assessed - %s" % (project, task, _assessment.brief_read(document)))
            else:
                _explain.say_line("  %s/%s: no assessment (%s)" % (project, task, why))
        else:
            _explain.say_line("  %s/%s: no assessment this tick (%d s left of the budget, it needs up to %d s)"
                              % (project, task, max(0, left), _knobs.ASSESS_TIMEOUT_S))
    left_now = tick_left()
    facts = {} if left_now is None else {"facts_budget_s": max(0.0, min(float(_knobs.SCOUT_DEADLINE_S), left_now))}      # the project facts read inside the step's own time (I4)
    res = _optional.rig_scout.run_scout(root, project, task, scout_complete_for(task), _knobs.PROJECTS_ROOT, write=True, policy=policy,
                              force_large=force_large, assessment_note=assessment_note, **facts)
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
    if "whole first:" in str(res.get("why") or ""):                    # the scout routed it whole first (`scout.route`): one line per scouted plan, the room's start records it
        _mechtrail.fire(_mechtrail.WHOLE_FIRST, target="%s/%s" % (project, task), detail=str(res["why"])[:160])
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


__all__ = ['_KIND', '_PROMOTED', '_TICK', 'begin_tick', 'end_tick', 'step_deadline', 'step_fits', 'tick_left', 'before_room', 'run_gate', 'kept_scout_why', 'plan_complete_for', 'scout_complete_for', 'scout_on', 'scout_reminders', 'scout_step', 'split_alt_complete_for', 'split_complete_for', 'stage_lane_fn', 'triage_order', 'triage_ready']
