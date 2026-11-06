"""`rigcore.common.holds` - a task somebody took by hand is not given to rooms. Host-safe, no model.

2026-10-18, the owner: "do we have a way to pause tasks via MCP, e.g. when you or another agent takes a task on yourselves?" There was none: an operator
or an agent that started a task by hand raced the dispatcher, which opened a room on the same file. A hold is that answer: `task-holds.json` beside
`task-parks.json` in the goal-records folder (the one directory the bridge, the dispatcher and the panel all read), `{"<project>/<task>": {project,
task, who, why, since, until}}`. It lapses by itself (`until`: default `holds.default_hours` = 4 h, never more than `MAX_HOURS`), so a forgotten hold
costs hours, not the task; an entry past its time is ignored by every reader and dropped by the next write (`hold`, `give_back`, `clean`). The owner's
own pause may instead be indefinite (`hold(..., indefinite=True)`, the panel's "until I resume"): the same entry, flagged, with an `until` ten years away, so
no reader and no sweep treats it as lapsed - only `give_back` ends it. It is a pause: the project's automation LEVEL stays what Settings says, but while the pause
stands nothing is merged by itself either (owner, 2026-10-22: `projectmode.merge_hold`, read by the merge pass); approved work waits for the owner's merge button
or for the end of the pause.

One rule, read everywhere: `parked.owner_hold_detail` answers `(HELD, sentence)` for a held task first of all, so the dispatcher (`judge_task`), the
bridge (`admission.task_hold_refusal`, `parked_hold`: every start, resume, heir, fix round) and the panel's card share it, and `review.parkhold`
pauses the rig's rooms already running on it. Nothing here lifts a park or a cap: a hold only adds a reason to wait.

A PROJECT hold is the same entry with task `*` (`PROJECT`): "stop a project" (the owner, 2026-10-18; there was only dry mode for the whole dispatcher,
or holding every open task by hand). It lives in the same store, expires and is cleaned the same way, and is read by the same `active`, which answers the
task's own hold first and else the project's - so every reader above (the dispatcher's `owner_hold`, `parked_hold`, `task_hold_refusal`, the card) is
already covered, with no second rule. `pause_rooms` (default false) says the parkhold sweep also pauses the rig's rooms already running in the project.
"""
import os
import time

import rigcore.common.config as _config
import rigcore.common.editsig as _editsig
import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.settings as _settings

FILE = "task-holds.json"
HELD = "held"                          # the `kind` `owner_hold_detail` answers with
PROJECT = "*"                          # the `task` of a hold on a whole project
DEFAULT_HOURS = 4                      # when the setting `holds.default_hours` is not readable
MAX_HOURS = 72
OPEN_S = 3650 * 86400                  # an indefinite hold's `until`: ten years, so every reader that asks "until > now" and every sweep that drops what lapsed leaves it be
MAX_WHO, MAX_WHY = 60, 300


def default_hours():
    """The setting `holds.default_hours`, else `DEFAULT_HOURS`; read when asked."""
    try:
        return max(1, min(MAX_HOURS, int(_settings.get("holds.default_hours"))))
    except Exception:                                          # noqa: BLE001 - an unreadable settings file is the default, not a refusal to hold
        return DEFAULT_HOURS


def hours_of(hours=None):
    """The length of a hold in hours: `hours` clamped to (0, `MAX_HOURS`], the setting's default when it is empty, zero or not a number."""
    try:
        value = float(hours)
    except (TypeError, ValueError):
        return float(default_hours())
    if value != value or value <= 0:                           # NaN or nothing asked
        return float(default_hours())
    return min(value, float(MAX_HOURS))


def _ref(project, task):
    return "%s/%s" % (project, task)


def _live(entry, now):
    return isinstance(entry, dict) and float(entry.get("until") or 0) > now


def _drop_expired(store, now):
    """Remove the entries of `store` that are no longer in force; the keys removed."""
    gone = [key for key, entry in store.items() if not _live(entry, now)]
    for key in gone:
        del store[key]
    return gone


def _fs_path(folder):
    return os.path.join(folder, FILE)


def read_holds(folder, now=None):
    """`{"<project>/<task>": entry}` of the holds still in force; {} when there is no file or it cannot be read. An expired entry is not listed."""
    now = time.time() if now is None else now
    store = _fs.read_status(_fs_path(folder), {}, dict)[0]
    return {key: dict(entry) for key, entry in store.items() if _live(entry, now)}


def active(folder, project, task, now=None):
    """The hold in force on the task: its own, else its project's (`PROJECT`); None when neither. The one question every gate asks."""
    if not folder or not project or not task:
        return None
    held = read_holds(folder, now)
    whole = held.get(_ref(project, PROJECT))
    if whole and exempt(whole, task):
        whole = None
    return held.get(_ref(project, task)) or whole


def exempt(entry, task):
    """True when a project hold lets `task` through: it names the task, or the task is one of its stages or follow-ups (`<id>-...`), in `except`.
    2026-11-06: the owner paused pie-js but for the engine-decision tasks; a hold per task let every new stage and follow-up id through."""
    task = str(task or "")
    return any(task == e or task.startswith(e + "-") for e in (entry or {}).get("except") or () if e)


def is_project(entry):
    """True for the hold of a whole project."""
    return (entry or {}).get("task") == PROJECT


def pauses_rooms(entry):
    """True when the sweep pauses the rig's running rooms under this hold: a task hold always does, a project hold only with `pause_rooms`."""
    return not is_project(entry) or bool(entry.get("pause_rooms"))


def is_indefinite(entry):
    """True for a pause with no end of its own ("until I resume"): it is given back by `give_back`, never by the clock."""
    return bool((entry or {}).get("indefinite"))


def hold(folder, project, task, who, why="", hours=None, now=None, extra=None, indefinite=False):
    """Take the task (or, with task `PROJECT`, the whole project; `extra` is merged into the entry, e.g. `pause_rooms`). `(entry, refusal)`: the entry
    written (the same `who` again replaces its own hold: a new `until`), or `(None, sentence)` when somebody else holds it - that one's hold is
    released first, by name, and never overwritten. `indefinite`: no `hours`, no cap of `MAX_HOURS`: the entry is flagged and its `until` is `OPEN_S`
    away, so the hold stays until `give_back`; it changes nothing else (the project's automation level is the settings' own)."""
    now = time.time() if now is None else now
    who = " ".join(str(who or "").split())[:MAX_WHO]
    if not who:
        return None, "who is taking the task?"
    if not project or not task:
        return None, "which task, in which project?"
    entry = {"project": project, "task": task, "who": who, "why": " ".join(str(why or "").split())[:MAX_WHY],
             "since": now, "until": now + (OPEN_S if indefinite else hours_of(hours) * 3600.0)}
    if indefinite:
        entry["indefinite"] = True
    entry.update(extra or {})
    refused = []

    def put(store):
        expired = _drop_expired(store, now)                        # expired entries leave with this write
        mine = store.get(_ref(project, task))
        if mine and mine.get("who") != who:
            refused.append("%s/%s is held by %s: %s" % (project, task, mine.get("who"), sentence(mine, now)))
            return bool(expired)
        if mine:
            entry["since"] = float(mine.get("since") or now)       # one continuous hold keeps its first time
        store[_ref(project, task)] = entry
        return True
    _editsig.update_store(folder, FILE, put)
    return (None, refused[0]) if refused else (entry, "")


def give_back(folder, project, task, now=None):
    """Let the task go. True when a hold (or an expired leftover of one) was removed."""
    now = time.time() if now is None else now
    key = _ref(project, task)
    was = []

    def drop(store):
        expired = _drop_expired(store, now)
        was.append(key in store)
        store.pop(key, None)
        return bool(expired) or was[-1]
    _editsig.update_store(folder, FILE, drop)
    return bool(was and was[-1])


def clean(folder, now=None):
    """Drop the expired entries from the file. How many were dropped."""
    now = time.time() if now is None else now
    if all(_live(v, now) for v in _fs.read_status(_fs_path(folder), {}, dict)[0].values()):
        return 0                                                    # nothing to drop: no write, no lock
    gone = []
    _editsig.update_store(folder, FILE, lambda store: bool(gone.extend(_drop_expired(store, now))) or bool(gone))
    return len(gone)


def until_text(entry, now=None):
    """`HH:MM` (UTC) of the hold's end; with the date (`MM-DD HH:MM`) when it ends more than a day away. "" for an indefinite pause: it has no end."""
    if is_indefinite(entry):
        return ""
    now = time.time() if now is None else now
    until = float(entry.get("until") or 0)
    return time.strftime("%H:%M" if until - now < 86400 else "%m-%d %H:%M", time.gmtime(until))


def sentence(entry, now=None):
    """"taken by <who> until HH:MM UTC - <why>" (a project: "project held by ..."), worded in the language in effect (`common.holds.taken*`, `.project*`);
    an indefinite pause says it lasts until it is resumed (`common.holds.*_open*`)."""
    key = ("common.holds.project" if is_project(entry) else "common.holds.taken") + ("_open" if is_indefinite(entry) else "") + ("_why" if entry.get("why") else "")
    return _i18n.t(key, who=entry.get("who") or "?", until=until_text(entry, now), why=entry.get("why") or "")


def never_dispatched():
    """The projects no machine starts a room in (`AUTODISPATCH_DENY`, default the rig's own repository, `KIT_DIR` of rig.conf: a room there rewrites the rig,
    which a person starts). The one reading: the dispatcher refuses them (`dispatcher.knobs.DENY_PROJECTS`) and the panel says so on their tasks
    (`common.projectmode.why_no_room`)."""
    named = os.environ.get("AUTODISPATCH_DENY")
    if named is None:
        named = _config.kit_dir()
    return set(x for x in str(named).split(",") if x)


__all__ = ["DEFAULT_HOURS", "FILE", "HELD", "MAX_HOURS", "OPEN_S", "PROJECT", "active", "clean", "default_hours", "exempt", "give_back", "hold", "hours_of", "is_indefinite",
           "is_project", "never_dispatched", "pauses_rooms", "read_holds", "sentence", "until_text"]
