"""`rigcore.dispatcher.knobs` - the dispatcher's settings: where it reads and writes, the numbers its rules compare with, the states that hold a project.

Every number is env-overridable from the unit file and every one is a refusal when it does not hold; they are written down in one place so that
reading this file tells the whole story. The script and the other modules read them by these names (`ad.PROJECTS_ROOT`, `_knobs.GOAL_DIR`), and a
test that patches one on the script's module patches it here (`_legacy_dispatcher.install`).

How many rooms may be working at once is not a number here: it is the registry's `rooms.max_running` (`rigcore.common.settings`), the one limit the
bridge's Telegram dispatch and the dashboard obey too. With three or four rooms the agent server's own API went from 0.04 s to 60 s per read, which
is why its range stops at 4.
"""
import os
import re

import rigcore.common.config as _config
import rigcore.common.holds as _holds
import rigcore.common.places as _places
import rigcore.common.waits as _waits
import rigcore.dispatcher.optional  # noqa: F401  - sets AUTODISPATCH_SPLIT=off when the splitter cannot be imported, before SPLIT_MODE reads it


PANEL = _config.rig_setting("PANEL_URL", "http://127.0.0.1:8099")

PANEL_STATE = os.environ.get("PANEL_STATE", "/var/lib/review-server")

ACTIONS_LOG = os.path.join(PANEL_STATE, "actions.log")

ROOM_AUDIT = os.path.join(PANEL_STATE, "room-audit.json")

LANE_PAUSE = os.path.join(PANEL_STATE, "lane-pause.json")

# The split-before-dispatch step. `off` skips it. Records of rooms that ended badly come from room-failures; the
# gateway key is read from the bridge's own .env (never printed), the URL from /etc/rig.conf.
SPLIT_MODE = os.environ.get("AUTODISPATCH_SPLIT", "on").strip().lower()

ROOM_FAILURES = os.environ.get("ROOM_FAILURES_OUT", os.path.join(PANEL_STATE, "room-failures.jsonl"))

SPLIT_KEY_FILE = os.environ.get("LITELLM_KEY_FILE", _config.bridge_dir(".env"))

SPLIT_RETRY_H = float(os.environ.get("AUTODISPATCH_SPLIT_RETRY_H", "6"))

PLAN_RECORDS_DIR = os.environ.get("AUTODISPATCH_PLAN_DIR", os.path.join(PANEL_STATE, "plans"))

# The scout: `off` skips it. Its thresholds (files, lines, lanes, reminder of a contradiction) are the `scout` object of
# this policy file; absent, rigcore.scout.DEFAULT_POLICY stands.
SCOUT_MODE = os.environ.get("AUTODISPATCH_SCOUT", "on").strip().lower()

SCOUT_POLICY_FILE = os.environ.get("AUTODISPATCH_SCOUT_POLICY", os.path.join(PANEL_STATE, "scout-policy.json"))

# `off` keeps the pool's own order instead of putting staged / checked tasks before those that still need the scout.
PREFER_DIRECT = os.environ.get("AUTODISPATCH_PREFER_DIRECT", "on").strip().lower()

# The Task Assessment door (the gateway's model-free reading of a task: complexity, risk, stages).
# `off` is the default (I10): flipped to `on` only after acceptance. One `heuristic` call per task version
# (cached by the task's brief signature), NO model call (the door's `heuristic` mode never calls one, I4),
# the door's own 5 s deadline and a bounded client timeout. It is evidence laid on the scout's model step,
# never a lane and never a route (I3). The rig-api route and the door's bearer live on the gateway; this
# host sends the brief and reads the document (devtools-stacks/litellm/rig-api: POST /task-assessment,
# rigcore.assessment).
ASSESS_MODE = os.environ.get("AUTODISPATCH_ASSESS", "off").strip().lower()

# The client's bound on the forward: shorter than the door's heuristic deadline is wrong (the door would
# 504 first), so it sits just past it, and it is cut to the tick's remaining budget at the call site so it
# never holds a tick (the door answers its own 504, and a silent door must never hold the caller).
ASSESS_TIMEOUT_S = float(os.environ.get("AUTODISPATCH_ASSESS_TIMEOUT_S", "8"))

# How long a refused or timed-out door keeps the task's next assessment from being asked - the SPLIT_RETRY_H
# pattern: a door that does not answer is not retried every tick, and never twice inside one tick.
ASSESS_RETRY_H = float(os.environ.get("AUTODISPATCH_ASSESS_RETRY_H", "1"))

# The last assessed task versions kept in the state (I6, the `dispatched[-60:]` pattern): the cache is
# rewritten whole each pass, so the rest of an unbounded per-task ledger is what 109 (78% disk, swap nearly
# out) cannot carry.
ASSESS_KEEP = int(os.environ.get("AUTODISPATCH_ASSESS_KEEP", "200"))

# The durable run record (F2, rigcore.common.runstate): one file per (project, task) - the task's version,
# its plan (stages, lane, the ladder's lanes), the rungs spent so far, the resume point, the status, a
# `usage` slot F4 fills and per-stage status/result/errors. `off` is the default (I10); on, the record is
# written at the two points the dispatcher already commits a task file (the route/plan commit, the split
# commit - one commit per decision stays the rule) and the resume report is said before a room opens.
# Retention is bounded by the runstate's own settings (AUTODISPATCH_RUNS_DIR/_KEEP/_HISTORY).
RUNS_MODE = os.environ.get("AUTODISPATCH_RUNS", "off").strip().lower()

# The lane auto-react (F5, rigcore.dispatcher.lanereact): a sustained gateway hold asks the planner
# for a run between the scheduled ones. `off` is the default (I10); on, the step is one read of the
# carried snapshot per tick and a write of `plan-ask.json` only when the rules fire (the reverse leg
# of litellm-usage-push carries it to the gateway; the gateway's watcher turns it into the plan run).
# A hold is sustained when its (alias, model) is seen in SEEN_N of the last SEEN_M distinct carried snapshots
# (the carry is every 15 min: 4 of 8 = 4 sightings inside 2 h); the re-ask is the least between two asks of one signature.
LANE_REACT_MODE = os.environ.get("AUTODISPATCH_LANE_REACT", "off").strip().lower()

LANE_REACT_SEEN_M = int(os.environ.get("AUTODISPATCH_LANE_REACT_SEEN_M", "8"))

LANE_REACT_SEEN_N = int(os.environ.get("AUTODISPATCH_LANE_REACT_SEEN_N", "4"))

LANE_REACT_REASK_H = float(os.environ.get("AUTODISPATCH_LANE_REACT_REASK_H", "6"))

LANE_REACT_ASK_FILE = os.environ.get("AUTODISPATCH_LANE_REACT_ASK", os.path.join(PANEL_STATE, "plan-ask.json"))

PROJECTS_ROOT = _config.projects_root()

USAGE_MIRROR = os.environ.get("LITELLM_USAGE_MIRROR", os.path.join(_config.litellm_mirror(), "usage.json"))

NOTIFY = os.environ.get("RIG_NOTIFY", "/usr/local/bin/rig-notify")

# rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round, Phase 4: the observation-
# trim + read-cache pilot (obs-cap-guard.py / dedupe-reads.py) is opt-in per conversation, read fresh off
# hooks-state/pilot-<cid>.json - nothing else needs to change for a room to get it. This is the
# automatic attach point the research doc named: this scheduler already learns a fresh room's cid the
# moment `dispatch()` succeeds (see `cid = str(answer.get("cid") or "")` below), on the same host
# `pilot-room-flag` is installed on - no bridge.py/review-server change, no new watcher process, no
# ssh. Empty string disables the canary outright without touching this file (see
# `maybe_enable_pilot_canary()`'s own docstring for the one-command rollback).
PILOT_CANARY_PROJECTS = {p.strip() for p in
                         os.environ.get("PILOT_CANARY_PROJECTS", "components/pie-js").split(",")
                         if p.strip()}

PILOT_ROOM_FLAG_BIN = os.environ.get("PILOT_ROOM_FLAG_BIN", "/usr/local/bin/pilot-room-flag")

# The router's own config, as the mirror already carries it (byte-identical to the gateway's
# /etc/litellm/config.yaml, checked 2026-09-22). It is the only place that says which deployments
# a lane may reach - the usage snapshot counts services, it does not map them to lanes.
ROUTER_CONFIG = os.environ.get("AUTODISPATCH_ROUTER_CONFIG", os.path.join(_config.litellm_mirror(), "config.yaml"))

# Names the lane instead of asking the canvas. For verifying this gate against a doctored snapshot
# without touching the canvas's live active profile - the same role `LITELLM_USAGE_MIRROR` plays
# for the snapshot itself. Absent in every real run.
LANE_OVERRIDE = os.environ.get("AUTODISPATCH_LANE", "").strip()

LANE_GATE_TRIES = 4        # candidates tried in one tick when the top one's own lane fails the lane or budget gate

# A caller this rig can tell apart from a person's dispatch in `actions.log`, forever, without parsing
# anything else. The five-day incident was only reconstructable because that log records the caller.
USER_AGENT = "rig-autodispatch/1 (+scheduled dispatch; free-llm)"

# The most rooms this may open in one UTC day - now only an absurdity ceiling, not a throttle. Owner
# decision 2026-09-27: tasks on this rig can be tiny and number in the tens or hundreds, and "four" was
# never a safety limit, it was 2026-09-15's own busiest day of dispatches that produced work - a fixed
# daily cap just throttled real work once `rooms.max_running` (concurrency), the project lock (BUSY_STATES /
# TROUBLED_STATES), the ladder's own end, TASK_COOLOFF_SAME_RUNG_MIN and the failure breaker below already bound a runaway between them.
# 200 is a number nothing sane reaches in a day even at one dispatch per 3-minute tick (480 ticks/day):
# it exists only so a bug that somehow silenced every other guard still could not spend an unattended day
# unbounded.
MAX_PER_DAY = int(os.environ.get("AUTODISPATCH_MAX_PER_DAY", "200"))

# How long a refused or failed dispatch attempt keeps this scheduler from trying again on the next tick -
# the only gap between dispatches (a plain gap between good ones was removed 2026-09-27, owner). A successful dispatch clears state["last_attempt"] at
# once (see run()), so this only ever fires after a refusal, an exception in dispatch(), or this process
# dying mid-call (the mark is written *before* the POST, not after, on purpose - see the comment at that
# write): a failure cannot loop every tick, however short the tick is.
FAILURE_RETRY_COOLOFF_MIN = float(os.environ.get("AUTODISPATCH_FAILURE_RETRY_COOLOFF_MIN", "10"))

# item 3 - the failure breaker, replacing what MAX_PER_DAY was really defending against. "A room ended
# badly" means: the canvas called it `error`, or it reached `finished` with no commit on its own branch,
# or it barely started - fewer than FAILURE_MIN_CALLS calls - and still made no commit. 50 is not invented
# for this: it is bridge.py's own NO_COMMIT_RUNG1, the call count past which that ladder already treats
# "no commit yet" as worth intervening on rather than normal reading-before-writing. Reusing it means the
# two guards on this rig agree on what "barely started" means instead of each picking its own number.
FAILURE_MIN_CALLS = int(os.environ.get("AUTODISPATCH_FAILURE_MIN_CALLS", "50"))

# A tripped breaker is re-judged every tick (it clears itself the moment the streak is no longer all bad), but while NOTHING dispatches no room
# can end well and a streak that is still all bad would hold for ever: 2026-10-21 it refused 278 passes over 14 h until the operator dropped it by
# hand. So after this many hours tripped - and again every this many hours - one pass is let through as a probe (a normal dispatch, every other
# guard applying); the probe's room is judged like any other, and its good end clears the breaker, its bad end keeps it for another interval.
BREAKER_PROBE_H = float(os.environ.get("AUTODISPATCH_BREAKER_PROBE_H", "3"))

# What keeps the machine off a task it already sent a room for. There is no "same day" rule any more (owner, 2026-10-22: a 24 h pause makes no
# sense when the ladder has stronger lanes and agents to go to): the runaway guard is the ladder's own end (split, park), the failure breaker and the
# per-task caps in `rigcore.common.cause`. The room's own record says what is next (rigcore.common.cooloff.cooloff_hold, one pure function):
#   - the attempt FAILED (its own review rejected it, or it was cut at the step limit / the calls ceiling: the ladder credited its lane): no clock - the next
#     attempt goes at once on its rung (a higher lane, a refreshed plan, a re-split, the second free strong-class attempt of a stage);
#   - the owner changed the task file since (a brief edit, a `cleared_on:` first seen on or after the dispatch, FILES widened): no clock either;
#   - a room that blamed a red base, or ran on a base that does not load its suite, is re-sent as soon as the base record is gone;
#   - the room finished and somebody else acts on its result - its review runs, its approved branch waits for the merge: the task is held with the real
#     reason ("on review" / "waiting for its merge"), at most TASK_REVIEW_WAIT_H, so a review that never comes back cannot hold it for ever;
#   - anything else is a repeat of the SAME attempt (same rung, same brief: an infra end that credited nothing, a room with no commit, partial work nobody
#     reviewed): only the short guard TASK_COOLOFF_SAME_RUNG_MIN keeps a tick that sees it again from opening a room every three minutes.
# recently_dispatched_tasks() reads its window from the actions log, so it spans the longer of the two numbers.
TASK_COOLOFF_SAME_RUNG_MIN = float(os.environ.get("AUTODISPATCH_TASK_COOLOFF_SAME_RUNG_MIN", "45"))

TASK_REVIEW_WAIT_H = float(os.environ.get("AUTODISPATCH_TASK_REVIEW_WAIT_H", "6"))

# rig-autodispatch-2026-09-27-a-refused-dispatch-should-not-hold-back-a-task-nothing-was-wrong-with:
# measured 2026-09-27 ~06:40 UTC - a canvas hiccup ([Errno 104] Connection reset by peer, surfaced as
# "no profile to start with") put components/pie-js into a flat twelve-hour project cool-off and
# pie-js-13 into a same-task cool-off, although no room was ever created and nothing about that
# project or that task was actually wrong. A dispatch failure is now classified first
# (classify_dispatch_failure(), below): an infra-transient one - no HTTP response at all, or a 5xx from
# the endpoint's own side - sets no cool-off of any kind and is simply retried the next tick. Only a
# genuine preflight refusal (a 4xx: "room already on it", the project over its parallel limit, "no open
# task file", ...) backs the *project* off, and it now escalates - 30 min, 1 h, 2 h, 4 h - rather than
# jumping straight to a flat number; PROJECT_BACKOFF_CAP_H is only the ceiling that escalation cannot
# pass, and it resets the moment a dispatch into that project actually succeeds. There is no separate
# same-task cool-off here any more (the old `state["refused"]` dict) - a project-caused refusal is about
# the project, and the real same-task protection is TASK_COOLOFF_SAME_RUNG_MIN above (and the ladder's end), which only ever counts a task
# actually dispatched (a room created for it), now that review-server logs a refused attempt distinctly
# (rig-panel-2026-09-27-a-refused-dispatch-must-not-log-as-a-dispatch).
PROJECT_BACKOFF_STEPS_MIN = (30.0, 60.0, 120.0, 240.0)

PROJECT_BACKOFF_CAP_H = float(os.environ.get("AUTODISPATCH_PROJECT_BACKOFF_CAP_H", "6"))

# How long a hold may still run for its link to count as free. `lane_wait` (the gateway) sleeps a request to the earliest
# return of its chain when that is inside CHAIN_DEADLINE_SECONDS (240) minus a link's minimum (20): a hold shorter than that
# is waited out inside the room's own call. A per-day hold or a provider spent until its reset is far past it.
SHORT_HOLD_S = float(os.environ.get("AUTODISPATCH_SHORT_HOLD_S", str(_waits.SHORT_HOLD_S)))

# How old the carried usage snapshot may be. `litellm-usage-push.timer` runs every 15 minutes, so an hour
# is four missed cycles: by then the number is not "today's spend", it is a guess.
SNAPSHOT_MAX_MIN = float(os.environ.get("AUTODISPATCH_SNAPSHOT_MAX_MIN", "60"))

# The paid purse, as the gateway's own snapshot reports it. Free lanes carry the work, so this is a
# backstop rather than the main gate, and it is set where it stops a genuine emergency only.
PURSE_MAX_PCT = float(os.environ.get("AUTODISPATCH_PURSE_MAX_PCT", "95"))


# Projects a machine may not dispatch into. `free-llm` is this rig's own repository: a room there rewrites
# the gateway, the panel, the bridge - and this scheduler. That is a change a person starts.
DENY_PROJECTS = _holds.never_dispatched()

# A room in any of these states holds its project: two branches off one project still have to be merged
# past each other. The same list the dispatch endpoint enforces with.
#
# `waiting_for_confirmation` joined this set 2026-09-27: measured the same day, room 61d5eee1
# (components/pie-js) sat in that execution_status after its security analyzer flagged a risky command
# (`rm -rf packs/* examples/*`) - a state neither BUSY_STATES nor TROUBLED_STATES caught before, so the
# project lock could miss it and let a second machine-dispatched room straight into the same project
# while the first was still waiting on a person's yes/no. It is not in LANE_STATES (below), so it never
# counted as a running lane either before or after this - only the project lock changes.
BUSY_STATES = _places.BUSY_FOR_DISPATCH

# And these hold it for a machine, though not for a person. An `error` room is a project whose last
# attempt failed and which nothing has looked at yet: `room-outcome-audit` may still be about to retry it,
# replace it or hold it, and a scheduler that opened a second room there would be racing that recovery for
# the one lane the project has. Measured while this was being written - `ec726fc7` on `vicus` went from
# `running` to `error` between two runs of this script, and the endpoint's own rule (which counts only
# BUSY_STATES) would have let a second vicus room straight in. A person can still dispatch there from the
# panel; this is the "a project whose last room ended badly cools off" rule. The cool-off used to end only when
# the audit or a person resolved that room - and for a room canvas calls not retryable the audit only reports once, so on
# 2026-10-04 one such room shut libs/@foundation (5 tasks) for good. It now ends by rigcore.common.stale: while the rig can
# still recover the room, and at most ERROR_HOLD_H hours after its last event.
TROUBLED_STATES = _places.TROUBLED_FOR_DISPATCH

GOAL_DIR = _config.goal_dir()                          # RIG_GOAL_DIR (the old AUTODISPATCH_GOAL_DIR still read)

MEASURE_JOBS = os.environ.get("RIG_MEASURE_JOBS", "/var/lib/rig-autodispatch/measure-jobs")   # long base measurements (`rigcore.common.measurejob`)

# One time budget for a tick, under its unit's timeout (2026-10-23: 19 ticks in ~15 h were killed by systemd at 420 s in the middle of a scout, a split or a
# plan, the lead's answer lost). The number lives in ONE place - the unit's own `TimeoutStartSec=` (devtools-stacks/systemd/rig-autodispatch.service, installed
# as /etc/systemd/system/rig-autodispatch.service) - and is read from the file, never copied here; a host without the file (a test, a bare checkout) reads the
# unit next to the code, and with none at all the fallback is SHORTER than the unit's value, so a missing file never lets a tick run past it.
UNIT_NAME = "rig-autodispatch.service"

UNIT_FILES = tuple(p for p in (os.environ.get("RIG_AUTODISPATCH_UNIT", ""), "/etc/systemd/system/" + UNIT_NAME,
                               os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "systemd", UNIT_NAME)) if p)

UNIT_TIMEOUT_FALLBACK_S = 300.0

TICK_MARGIN_S = float(os.environ.get("AUTODISPATCH_TICK_MARGIN_S", "20"))        # left for what follows the last step: the dispatch POST, the state write

# What a step may take at most, and what a tick must still have to start it (a tick with less left leaves it for the next one). A scout is one `lead`
# completion, a split one `strong` completion on two lanes at most; a plan's own `plan_deadline_s` (900 s in the policy) is cut to the tick's budget.
SCOUT_DEADLINE_S = float(os.environ.get("AUTODISPATCH_SCOUT_DEADLINE_S", "240"))

SPLIT_DEADLINE_S = float(os.environ.get("AUTODISPATCH_SPLIT_DEADLINE_S", "300"))
SPLIT_ALT_RESERVE_S = float(os.environ.get("AUTODISPATCH_SPLIT_ALT_RESERVE_S", "60"))        # of the split's deadline the first lane never takes: the other lane can still answer once when the first one hung (rigcore.split.run_split)

PLAN_START_S = float(os.environ.get("AUTODISPATCH_PLAN_START_S", "300"))        # the least a tick must have left to start a plan (its own deadline, the policy's `plan_deadline_s`, is cut to what is left)


def unit_timeout_s(paths=None):
    """The seconds of `TimeoutStartSec=` (or `TimeoutSec=`) in the first readable unit file of `paths`, or None: a file that sets none, sets `infinity` or 0, or
    cannot be read. The last assignment wins, as in systemd; a value is `420`, `7min`, `1h 30s` (the units systemd writes: us, ms, s, min, h, d)."""
    units = {"us": 1e-6, "ms": 1e-3, "s": 1.0, "sec": 1.0, "m": 60.0, "min": 60.0, "h": 3600.0, "hr": 3600.0, "d": 86400.0}
    for path in (paths if paths is not None else UNIT_FILES):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
        except OSError:
            continue
        value = None
        for line in lines:
            key, _eq, rest = line.partition("=")
            if key.strip() in ("TimeoutStartSec", "TimeoutSec"):
                value = rest.strip()
        parts = re.findall(r"(\d+(?:\.\d+)?)\s*([a-z]*)", (value or "").lower())
        if not parts or any(unit and unit not in units for _n, unit in parts):
            return None
        seconds = sum(float(number) * units[unit or "s"] for number, unit in parts)
        return seconds if seconds > 0 else None
    return None


UNIT_TIMEOUT_S = unit_timeout_s() or UNIT_TIMEOUT_FALLBACK_S

TICK_BUDGET_S = float(os.environ.get("AUTODISPATCH_TICK_BUDGET_S", "0") or 0) or max(60.0, UNIT_TIMEOUT_S - TICK_MARGIN_S)

__all__ = ['PLAN_START_S', 'SCOUT_DEADLINE_S', 'SPLIT_ALT_RESERVE_S', 'SPLIT_DEADLINE_S', 'TICK_BUDGET_S', 'TICK_MARGIN_S', 'UNIT_FILES', 'UNIT_NAME', 'UNIT_TIMEOUT_FALLBACK_S', 'UNIT_TIMEOUT_S', 'unit_timeout_s', 'ACTIONS_LOG', 'ASSESS_KEEP', 'ASSESS_MODE', 'ASSESS_RETRY_H', 'ASSESS_TIMEOUT_S', 'BREAKER_PROBE_H', 'BUSY_STATES', 'DENY_PROJECTS', 'FAILURE_MIN_CALLS', 'FAILURE_RETRY_COOLOFF_MIN', 'GOAL_DIR', 'LANE_GATE_TRIES', 'LANE_OVERRIDE', 'LANE_PAUSE', 'LANE_REACT_ASK_FILE', 'LANE_REACT_MODE', 'LANE_REACT_REASK_H', 'LANE_REACT_SEEN_M', 'LANE_REACT_SEEN_N', 'MAX_PER_DAY', 'MEASURE_JOBS', 'NOTIFY', 'PANEL', 'PANEL_STATE', 'PILOT_CANARY_PROJECTS', 'PILOT_ROOM_FLAG_BIN', 'PLAN_RECORDS_DIR', 'PREFER_DIRECT', 'PROJECTS_ROOT', 'PROJECT_BACKOFF_CAP_H', 'PROJECT_BACKOFF_STEPS_MIN', 'PURSE_MAX_PCT', 'ROOM_AUDIT', 'ROOM_FAILURES', 'ROUTER_CONFIG', 'RUNS_MODE', 'SCOUT_MODE', 'SCOUT_POLICY_FILE', 'SHORT_HOLD_S', 'SNAPSHOT_MAX_MIN', 'SPLIT_KEY_FILE', 'SPLIT_MODE', 'SPLIT_RETRY_H', 'TASK_COOLOFF_SAME_RUNG_MIN', 'TASK_REVIEW_WAIT_H', 'TROUBLED_STATES', 'USAGE_MIRROR', 'USER_AGENT']
