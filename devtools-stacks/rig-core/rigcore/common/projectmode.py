"""`rigcore.common.projectmode` - what a project IS to the rig, one answer for the dispatcher, the merge pass, the panel and the state model (audit
2026-10-22, F9). Host-safe, no model.

Three facts about a project were each read by some readers and not by others:

  * its LEVEL (`project.level`: off / auto-review / auto-merge), which Settings stores only for the projects somebody LISTED. The dispatcher read an unlisted
    project as `off` (`settings.dispatch_level`), the panel as the default `auto-review`, so the panel called an unlisted project's tasks `queued` while the
    dispatcher held them. Now the panel's `project_stop` asks here, and an unlisted project reads `off` to both. (A room somebody starts by hand in it still
    gets the default level for its review loop, `records.project_policy`: the level says who may START rooms, the loop is about a room that exists.)
  * its PAUSE (`holds`, a hold on task `*`): read by the dispatcher, admission, the parks and the panel, but NOT by the merge pass - a project the owner
    stopped still merged green work by itself. Owner decision 2026-10-22: a paused or held project stops AUTO-MERGE too. `merge_hold` is what the pass asks;
    approved work waits for the owner's merge button (the ordinary merge card is still asked) or for the end of the pause. A hold on one task stops that
    task's automatic merge in the same way: somebody took it by hand.
  * its LIST: which projects are "listed" is `settings.projects()` and nothing else (`at_level`, `listed`).

`project_mode(project)` is the whole answer; `why_no_room` and `merge_hold` are the two questions most readers ask.
"""
import rigcore.common.holds as _holds
import rigcore.common.scrub as _scrub
import rigcore.common.settings as _settings

AUTOMERGE = "auto-merge"
OFF = "off"


def listed(project, policy=None):
    """Whether somebody put the project in Settings' project list (a project nobody listed reads `off` to everything that starts rooms)."""
    return project in (_settings.projects() if policy is None else policy)


def at_level(policy, level):
    """The projects of `policy` (the raw `projects` store: a level string, or a dict with a `level`) whose level is `level`."""
    return {project for project, raw in (policy or {}).items() if (raw.get("level") if isinstance(raw, dict) else raw) == level}


def why_no_room(project, folder, policy=None, now=None):
    """`{"code", "who", "why"}` when the rig starts no room in `project` by itself, else None. The code says why: `own_repo` (the rig's own repository: a
    person starts a room there), `project_paused` (the owner stopped the project until they resume it), `project_held` (stopped until a time) or
    `project_off` (nobody listed it, or its level is `off`: the dispatcher's own `project_off` refusal). The first that holds wins."""
    if project in _holds.never_dispatched():
        return {"code": "own_repo", "who": "", "why": ""}
    try:
        taken = _holds.active(folder, project, _holds.PROJECT, now)
    except Exception:                                              # noqa: BLE001 - a store that cannot be read stops nothing
        taken = None
    if taken and _holds.is_project(taken) and not taken.get("except"):     # a hold that lets some tasks through stops the rest per task
        return {"code": "project_paused" if _holds.is_indefinite(taken) else "project_held", "who": str(taken.get("who") or "")[:60],
                "why": _scrub.scrub(taken.get("why"), 200)}
    if _settings.dispatch_level(project, _settings.projects() if policy is None else policy) == OFF:
        return {"code": "project_off", "who": "", "why": ""}
    return None


def merge_hold(folder, projects, task=None, now=None):
    """The hold that stops an AUTOMATIC merge of a room on `projects` (and `task`): the task's own hold, else a project's. None when nothing holds it.
    Only the automatic merge asks: the owner's own merge button is not stopped by a pause, it is what a paused project waits for."""
    for project in (projects or []):
        taken = _holds.active(folder, project, task or _holds.PROJECT, now)
        if taken:
            return taken
    return None


def automerging(policy=None, folder=None, now=None):
    """The projects that merge green work by themselves right now: level `auto-merge` and not paused or held (a project hold stops it)."""
    policy = _settings.projects() if policy is None else policy
    return {project for project in at_level(policy, AUTOMERGE) if not merge_hold(folder, [project], None, now)}


def project_mode(project, folder, policy=None, now=None):
    """`{project, listed, level, dispatch, stop, held, merge_allowed}`: `level` what Settings says (the default for an unlisted project: what a room
    started by hand is judged by), `dispatch` what the dispatcher goes by (`off` when unlisted), `stop` the reason the rig opens no room (`why_no_room`),
    `held` the project's own pause or hold entry (None when none), `merge_allowed` whether the merge pass may merge by itself: level `auto-merge`, not held."""
    policy = _settings.projects() if policy is None else policy
    held = merge_hold(folder, [project], None, now)
    level = _settings.project_entry(project, policy)[0]
    return {"project": project, "listed": project in policy, "level": level, "dispatch": _settings.dispatch_level(project, policy),
            "stop": why_no_room(project, folder, policy, now), "held": held, "merge_allowed": level == AUTOMERGE and not held}
