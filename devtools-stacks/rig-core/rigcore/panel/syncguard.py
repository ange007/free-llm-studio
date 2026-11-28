"""`rigcore.panel.syncguard` - the sync guard's PURE monitor/enforce decision (design 2026-11-27, project
base branch and sync health, "Pause only the affected project").

The guard's one question, answered without touching a host, a backend or a disk: given a FRESH TYPED Git
observation of a project's server checkout - the strict probe's result (`rigcore.common.basepin`, the Git
policy workstream of the same design) tagged with the time of the reading (`at`) and the policy revision it
was taken against (`revision`) - and the project's EXACT pin (the value the policy's own store,
`basepinstore`, holds for it), may the guard propose pausing the project's file sync, and for which of its
backends?

Only one reading of the world may lead to a proposal: a CONFIRMED DIFFERENT NAMED BRANCH - the probe's
`mismatch`, naming the branch the checkout is actually on - observed FRESH (typed and placeable, not older
than the bound), for THIS project (the observation names it) and against THIS policy (the observation's
revision is the pin's very revision: an observation taken before or after the pin's last change is not
against this pin). Everything else keeps the sync running and says so with its own word, each kept distinct:
an UNREADABLE pin (the store cannot be read - the design's contract: it is no absent pin and no basis to
act on), an UNPINNED one (the policy's receipt, or an explicitly empty record - nothing is configured), a
MALFORMED one (a pin the decision cannot use), a MISSING observation (no row at all - the design's contract:
a missing observation is not a mismatch), a MALFORMED one (a row the panel cannot place: a reason outside
the probe's vocabulary, no project, no integer revision, a time that is not a finite number or that runs
more than the clock skew ahead of the panel), a STALE one (typed and placeable but older than the bound -
its reason is carried and shown, but it cannot act), and the probe's own words for a fresh reading (`match`,
`detached` of a HEAD on no branch, `missing` of an absent ref, `stale` of a checkout behind its tip,
`unavailable` of an unreadable git, `unpinned` of a probe asked without a pin) - none of them confirms a
different named branch. The panel's `stale` is the observation's age; the probe's `stale` is the
checkout's position; the two never read as each other.

The decision reports detection and pause separately, in the design's own words, and only their pre-mutation
half (the pause itself and its ownership - `paused`, `partial`, `failed` - are the host's guard's report,
with the acknowledgment that identifies the very pair): in `monitor` mode (the rollout's initial state, and
every token but the exact `enforce`) a confirmed mismatch reads `would_pause` on every backend it could
pause and proposes nothing; in `enforce` mode it reads `pause_requested`. Per backend the decision is
EXPLICIT, in the host's guard's own registry-level words (`app-host-scripts/projguard` rechecks them, with
the same words, at its own mutation boundary, and adds the pair-level ones the panel's data cannot know): a
unit the project names that the registry does not hold is `unknown` (`unknown-unit`); a unit held by more
than one project, or a container's unit, which covers the container's projects, is `unsupported`
(`shared-pair`); a rig-owned unit is `unsupported` (`rig-owned`); a kind the guard's pause controls do not
run is `unsupported` (`unknown-backend`); a unit whose kind is not a sync backend (`none`) is not a backend
of the project at all and is not listed. `proposes_pause` holds only when the guard may actually pause
something: a confirmed mismatch, `enforce` mode, and at least one backend that carries the pause word - a
project whose backends are all unsupported, which the registry does not hold, or which names no backend, is
detected and listed, and not proposed.

This module is a DECISION and nothing else: it never calls a backend, a door or a host, never runs a
command, never reads or writes a file, never schedules itself, and is wired to nothing - no route reads it,
no timer runs it, and no rollout setting is registered here (the setting's owner passes the mode's word in,
initially `monitor`, and enables `enforce` only after the design's isolation and acknowledgment tests pass
for each backend). The browser never issues a pause.
"""
import time

import rigcore.common.basepin as _basepin          # the probe's vocabulary: the one reason that confirms a different named branch
import rigcore.common.projectsource as _ps         # the registry's own terms: its units, its containers


MODES = ("monitor", "enforce")
OBSERVATION_STATES = ("missing", "malformed", "stale", "ok")                 # the panel's placement of a row: each its own word
BACKEND_STATES = ("pause_requested", "would_pause", "unsupported", "unknown")   # the pre-mutation half of the design's pause report
BACKEND_REASONS = ("unknown-unit", "unknown-backend", "rig-owned", "shared-pair")   # the registry-level words, the host's guard's own
WHYS = ("unreadable-pin", "unpinned", "malformed-pin",
        "missing-observation", "malformed-observation", "stale-observation",
        "project-mismatch", "not-mismatch", "revision-mismatch", "confirmed-mismatch")
_BACKENDS = ("megacmd", "rclone")                       # the sync backends the guard's pause controls run


def _guard_number(value):
    """A placeable wall-clock number, or None: not a number, a bool, or not finite is no time."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = float(value)
        if value == value and value not in (float("inf"), float("-inf")):
            return value
    return None


def _observation_view(observation):
    """The placeable facts of a raw observation row, each on its own terms: what is not of this type is
    absent in the view, not an error and not a crash - a junk row is read as no facts, and the state below
    refuses it, not the panel."""
    view = {"project": None, "reason": None, "branch": None, "at": None, "revision": None}
    if isinstance(observation, dict):
        project = observation.get("project")
        if isinstance(project, str) and project:
            view["project"] = project
        reason = observation.get("reason")
        if isinstance(reason, str):
            view["reason"] = reason
        branch = observation.get("head_branch")
        if isinstance(branch, str) and branch:
            view["branch"] = branch
        at = _guard_number(observation.get("at"))
        if at is not None:
            view["at"] = at
        revision = observation.get("revision")
        if isinstance(revision, int) and not isinstance(revision, bool):
            view["revision"] = revision
    return view


def _observation_state(observation, view, now, fresh_after, clock_skew):
    """The panel's placement of the row (OBSERVATION_STATES): `missing` - no row at all (a missing
    observation is not a mismatch); `malformed` - a row the panel cannot place (not a mapping, a reason
    outside the probe's vocabulary, no project, no integer revision, a time that is not a finite number or
    runs more than `clock_skew` ahead of the panel); `stale` - typed and placeable but older than
    `fresh_after`; `ok` - a fresh typed reading whose reason is the probe's own word, kept as such."""
    if observation is None:
        return "missing"
    if not isinstance(observation, dict):
        return "malformed"
    if (view["reason"] not in _basepin.REASONS or view["project"] is None
            or view["revision"] is None or view["at"] is None):
        return "malformed"
    if view["at"] - now > clock_skew:
        return "malformed"                             # a time the panel cannot place is no observation
    return "stale" if now - view["at"] > fresh_after else "ok"


def _pin_view(pin, project):
    """(pin, state) - the project's EXACT pin as the policy's store holds it (`basepinstore.read_pin`'s
    value), on the store's own three-way:
    - None is the store's UNREADABLE: the decision fails closed - an unreadable projection is no absent pin
      (the design's contract) and no basis to act on;
    - an explicitly empty record, or the store's UNPINNED receipt (a record without a branch key: the
      policy says no base), is a confirmed unpinned project: nothing is configured;
    - a record that names a branch, an integer revision, and no other project, is the pinned pin itself;
    - anything else (a pin that is not a mapping, a record that claims a base but does not name one -
      the probe's own rule: a malformed record is never unpinned - no integer revision, a pin that
      belongs to another project) is MALFORMED: it is refused, never guessed at."""
    if pin is None:
        return None, "unreadable"
    if not isinstance(pin, dict):
        return None, "malformed"
    if pin == {}:
        return None, "unpinned"
    named = pin.get("project")
    if named is not None and named != project:
        return None, "malformed"
    if "branch" not in pin:
        return None, "unpinned"
    branch = pin.get("branch")
    if not isinstance(branch, str) or not branch:
        return None, "malformed"
    revision = pin.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int):
        return None, "malformed"
    return {"branch": branch, "revision": revision}, "pinned"


def _backends_of(reg, project):
    """The candidate backend units of one project, in the registry's own terms (the page's health section
    reads the same set, and adds nothing to it): the unit the project's row names - even one the registry
    does not hold, which is then the project's unknown backend - then the container's unit when the project
    sits under one (a project named `a/b` sits in the unit `a` when `a` is a unit: it carries the
    project's files). A project the registry does not hold, or that names no unit, contributes nothing."""
    if not isinstance(reg, dict):
        return []
    projects = reg.get("projects")
    projects = projects if isinstance(projects, dict) else {}
    row = projects.get(project)
    if not isinstance(row, dict):
        return []
    units = reg.get("units")
    units = units if isinstance(units, dict) else {}
    keys = []
    key = str(row.get("unit") or "")
    if key:
        keys.append(key)
    top = project.split("/", 1)[0]
    if "/" in project and top in units and top not in keys:
        keys.append(top)
    return keys


def _backend_decision(key, reg, word):
    """The EXPLICIT decision for one candidate backend unit - the registry-level half of the host's guard's
    scope, in its own words (`projguard.guarded_backend` and the pair-level refusals it is followed by, the
    panel's data cannot know them and the host rechecks at its own mutation boundary):
    - `unknown` / `unknown-unit` - the project names a unit the registry does not hold: the registry cannot
      say what it is, and no proposal goes on a row the panel cannot confirm;
    - a kind that is not a sync backend (`none`) is not a backend of the project at all: nothing is listed
      for it, and it pauses nothing;
    - `unsupported` / `shared-pair` - a unit held by more than one project, or a container's unit, which
      covers the container's projects: neither can be paused for one of them;
    - `unsupported` / `unknown-backend` - a kind the guard's pause controls do not run;
    - `unsupported` / `rig-owned` - the rig's own unit is the rig's to keep running;
    - otherwise the pause word itself."""
    units = reg.get("units") if isinstance(reg, dict) else None
    units = units if isinstance(units, dict) else {}
    unit = units.get(key)
    if not isinstance(unit, dict):
        return {"unit": key, "kind": "none", "state": "unknown", "reason": "unknown-unit"}
    kind = str(unit.get("kind") or "none").strip().lower()
    if kind in ("", "none"):
        return None
    projects = reg.get("projects") if isinstance(reg, dict) else None
    projects = projects if isinstance(projects, dict) else {}
    owners = [name for name, proj in projects.items()
              if isinstance(proj, dict) and str(proj.get("unit") or "") == key]
    if kind == "megacmd" and key in _ps.CONTAINERS:
        return {"unit": key, "kind": kind, "state": "unsupported", "reason": "shared-pair"}
    if kind not in _BACKENDS:
        return {"unit": key, "kind": kind, "state": "unsupported", "reason": "unknown-backend"}
    if unit.get("rig_owned"):
        return {"unit": key, "kind": kind, "state": "unsupported", "reason": "rig-owned"}
    if len(owners) > 1:
        return {"unit": key, "kind": kind, "state": "unsupported", "reason": "shared-pair"}
    return {"unit": key, "kind": kind, "state": word, "reason": None}


def decide_sync_pause(project, observation, pin, reg, mode="monitor", now=None, fresh_after=600.0, clock_skew=300.0):
    """The guard's pure monitor/enforce decision for one project (see the module's docstring for the one
    reading that may propose, and the words it reports and why each is kept apart).

    `observation` is the typed reading of the project's server checkout - the strict probe's result, tagged
    with `at` (the wall time of the reading) and `revision` (the policy revision it was taken against) - or
    None for a project the observation of this pass does not hold. `pin` is the project's EXACT pin, exactly
    as the caller's own fresh read of the policy's store (`basepinstore.read_pin`) answered: the pinned pin,
    the unpinned receipt, or None for a store it could not read. `reg` is the registry (the
    `projectsource.registry()` shape), read as data. `mode` is the rollout's word: only the exact
    `enforce` may propose; `monitor` (the default, and every other token) reports and proposes nothing.
    `now` is the panel's clock, `fresh_after` the bound of a fresh observation, `clock_skew` the most a
    host clock may run ahead before its times stop being placeable; a value the decision cannot place is no
    value, and the panel's own clock is the one it keeps. Pure: the same data gives the same decision; no
    data is written, no command is run, nothing is scheduled.
    """
    now = _guard_number(now)
    if now is None:
        now = time.time()
    fresh_after = _guard_number(fresh_after)
    if fresh_after is None:
        fresh_after = 600.0
    clock_skew = _guard_number(clock_skew)
    if clock_skew is None:
        clock_skew = 300.0
    enforcing = str(mode) == "enforce"
    view = _observation_view(observation)
    state = _observation_state(observation, view, now, fresh_after, clock_skew)
    pin_view, pin_state = _pin_view(pin, project)
    out = {
        "project": project,
        "mode": "enforce" if enforcing else "monitor",
        "pin": pin_view,
        "pin_state": pin_state,
        "observation": {"state": state, "reason": view["reason"], "branch": view["branch"],
                        "at": view["at"], "revision": view["revision"]},
        "confirmed_mismatch": False,
        "proposes_pause": False,
        "backends": [],
        "why": "unpinned" if pin_state == "unpinned" else pin_state + "-pin",
    }
    # the ladder of refusal, each rung with its own word - a rung a reading fails keeps every later rung
    # unreachable: no rung below a missing or malformed observation is ever reached by one, and no rung
    # below a pin the decision cannot use is ever reached by any:
    if pin_state != "pinned":
        return out
    if state == "missing":
        out["why"] = "missing-observation"
        return out
    if state == "malformed":
        out["why"] = "malformed-observation"
        return out
    if state == "stale":
        out["why"] = "stale-observation"
        return out
    if view["project"] != project:
        out["why"] = "project-mismatch"
        return out
    if view["reason"] != _basepin.MISMATCH:
        out["why"] = "not-mismatch"                    # match, a detached HEAD, an absent ref, an unavailable git, a checkout behind its tip, a probe asked without a pin
        return out
    if view["revision"] != pin_view["revision"]:
        out["why"] = "revision-mismatch"               # the pin moved after the observation, or the observation was taken before it: not against THIS policy
        return out
    if view["branch"] is None:
        out["why"] = "malformed-observation"           # a mismatch that names no branch is no typed reading of a different named branch
        return out
    if view["branch"] == pin_view["branch"]:
        out["why"] = "not-mismatch"                    # a row that does not name a DIFFERENT branch confirms no mismatch
        return out
    word = "pause_requested" if enforcing else "would_pause"
    backends = [one for one in (_backend_decision(key, reg, word) for key in _backends_of(reg, project)) if one]
    out["confirmed_mismatch"] = True
    out["backends"] = backends
    out["proposes_pause"] = enforcing and any(one["state"] == "pause_requested" for one in backends)
    out["why"] = "confirmed-mismatch"
    return out


__all__ = ["MODES", "OBSERVATION_STATES", "BACKEND_STATES", "BACKEND_REASONS", "WHYS", "decide_sync_pause"]
