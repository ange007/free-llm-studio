"""`rigcore.common.parkclose` - a park ends with its task. Host-safe, no model.

A park (`parked.park`, `task-parks.json`) says "this task waits for the owner". When the task is finished another way - merged by an heir, closed
by the owner, moved to `docs/TASKS/done/`, or its file removed - nothing ended the park: measured 2026-10-18 on the live rig, 5 of 6 parks
were on tasks in `done/` or with no file at all (parked 10-07 to 10-18), so the parks list and the MCP `parks` counted 6 where the inbox, which
builds its cards from open task files, showed 1.

The rule is the inbox's own (`taskfile.place_of`): a task is OPEN while its file is in `<root>/<project>/docs/TASKS/` (or `proposed/`), REJECTED when it is in `rejected/`, DONE when it is in `done/`
and nowhere else open, GONE when it is in none of them. A directory that cannot be listed says nothing (`UNKNOWN`): an unreadable mount is
never a finished task.

- `close_dead_parks` is the sweep (`rig-stale-holds --lift` runs it hourly): a park of a DONE task is closed at once (`closed_at`,
  `closed_why` "task done"); a GONE one is closed when two looks `GONE_CONFIRM_S` apart both found the file missing (a file replaced by a sync
  is absent for a moment; one in `done/` is positive evidence and needs no second look). A closed park stays in the store as a record for
  `KEEP_CLOSED_S`, held by nobody: `parked.read_parks` leaves it out.
- `list_parks` is what `/api/dash/task-parks` and the MCP `parks` read: the closed ones (and the ones the sweep has not reached yet, judged
  from the files at read time) are left out unless `include_closed`.
"""
import copy
import os
import subprocess
import time

import rigcore.common.editsig as _editsig
import rigcore.common.parked as _parked
import rigcore.common.taskdone as _taskdone
import rigcore.common.taskfile as _taskfile

OPEN, DONE, GONE, UNKNOWN, REJECTED = "open", "done", "gone", "unknown", "rejected"
WHY_DONE, WHY_GONE, WHY_REJECTED = "task done", "task gone", "task rejected"
GONE_CONFIRM_S = 1800.0                # a missing file is "gone" only when it was still missing this long after the first look
KEEP_CLOSED_S = 30 * 86400.0           # how long a closed park stays in the store as a record
SEEN = "gone_seen"                     # the epoch of the first look that found the task file missing


def _listing(path):
    """The file names in `path` (a missing directory is the empty set), or None when it cannot be listed."""
    try:
        return set(os.listdir(path))
    except FileNotFoundError:
        return set()
    except OSError:
        return None


def file_state(root, project, task):
    """`OPEN`, `DONE`, `GONE` or `UNKNOWN` for `task` of `project` under the projects root `root`, read from the files."""
    if not root or not project or not _taskdone.is_task_slug(task):
        return UNKNOWN
    tasks = os.path.join(root, project, "docs", "TASKS")
    top = _listing(tasks)
    if not top and not os.path.isdir(tasks):
        return UNKNOWN                                          # no task directory here: this host does not hold the project's files
    done, proposed = _listing(os.path.join(tasks, "done")), _listing(os.path.join(tasks, "proposed"))
    rejected = _listing(os.path.join(tasks, "rejected"))
    if top is None or done is None or proposed is None or rejected is None:
        return UNKNOWN
    name = task + ".md"
    # `taskfile.place_of` over the listings (the folders only: a park closes on either end, so a `status:` would change nothing): a rejected
    # task is closed at once and says so, it is not "gone"; an open copy beside a closed one is open; a proposal beside a closed copy is stale
    place = _taskfile.place_of({place: "" for place, found in ((_taskfile.OPEN, top), (_taskfile.PROPOSED, proposed), (_taskfile.DONE, done),
                                                               (_taskfile.REJECTED, rejected)) if name in found})
    if place in (_taskfile.OPEN, _taskfile.PROPOSED, _taskfile.BOTH):
        return OPEN
    return {_taskfile.DONE: DONE, _taskfile.REJECTED: REJECTED}.get(place, GONE)


def _closed_stamp(entry):
    return float(entry.get(_parked.CLOSED) or 0) if isinstance(entry, dict) else 0.0


def closed_why(root, project, task):
    """"" while the task is open or cannot be told, else `WHY_DONE` / `WHY_GONE`: the park's end judged from the files now."""
    return {DONE: WHY_DONE, GONE: WHY_GONE, REJECTED: WHY_REJECTED}.get(file_state(root, project, task), "")


class BaseFacts:
    """What the base of one project's checkout (`<root>/<project>`, the dispatch base: its HEAD) says, for `parked.park_over`: a file exists, a commit
    after an epoch names the task, files were added or changed since. Read with git at most once per question; anything unreadable says nothing."""

    def __init__(self, root, project):
        self.repo = os.path.join(root, project)
        self.tasks = os.path.join(self.repo, "docs", "TASKS")
        self._logs = {}

    def _git(self, *args):
        try:
            done = subprocess.run(["git", "-c", "safe.directory=*", "-C", self.repo] + list(args), capture_output=True, text=True, timeout=60)
            return done.stdout if done.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None

    def exists(self, path):
        return bool(path) and os.path.exists(os.path.join(self.repo, path))

    def text(self, task):
        for where in (self.tasks, os.path.join(self.tasks, "proposed")):
            try:
                with open(os.path.join(where, task + ".md"), encoding="utf-8", errors="replace") as fh:
                    return fh.read(200000)
            except OSError:
                continue
        return ""

    def named(self, task, since):
        """`(sha, subject)` of the oldest base commit after `since` (no merge, not only task files) whose subject names `task`, else None."""
        key = int(since)
        if key not in self._logs:
            out = self._git("log", "--no-merges", "--since=@%d" % key, "--format=%H%x1f%s", "HEAD", "--", ".", ":(exclude)docs/TASKS")
            self._logs[key] = [ln.split("\x1f", 1) for ln in (out or "").splitlines() if "\x1f" in ln]
        hits = [c for c in self._logs[key] if _parked.names_task(c[1], task)]
        return tuple(hits[-1]) if hits else None

    def added_since(self, paths, since):
        out = self._git("log", "--diff-filter=A", "--since=@%d" % int(since), "--format=%H", "HEAD", "--", *paths)
        return (out or "").split()[0] if (out or "").split() else ""

    def changed_since(self, path, since):
        out = self._git("log", "--since=@%d" % int(since), "--format=%H", "-n", "1", "HEAD", "--", path)
        return bool((out or "").strip())


def _sweep(store, root, now, rows=None, sigs=None, facts=None):
    """Apply the rule to `store` in place; returns `[{key, project, task, action, why}]` (`closed`, `confirming`, `pruned`). With `rows` (the goal
    records) a park of an OPEN task whose cause is gone (`parked.park_over`, the base's git through `facts(project)`) is closed too, `code` and `landed`
    (`parked.LANDED`: the work is on the base, the task file itself is the caller's to close as done) in its line."""
    report = []
    for key in sorted(store):
        entry = store[key]
        if not isinstance(entry, dict):
            continue
        project, _, task = key.rpartition("/")
        if entry.get(_parked.CLOSED):
            if now - _closed_stamp(entry) > KEEP_CLOSED_S:
                del store[key]
                report.append({"key": key, "project": project, "task": task, "action": "pruned", "why": str(entry.get("closed_why") or "")})
            continue
        state = file_state(root, project, task)
        if state == GONE and entry.get(SEEN) is None:
            entry[SEEN] = now
            report.append({"key": key, "project": project, "task": task, "action": "confirming", "why": WHY_GONE})
        elif state in (DONE, REJECTED) or (state == GONE and now - float(entry.get(SEEN) or now) >= GONE_CONFIRM_S):
            entry[_parked.CLOSED], entry["closed_why"] = now, {DONE: WHY_DONE, REJECTED: WHY_REJECTED}.get(state, WHY_GONE)
            entry.pop(SEEN, None)
            report.append({"key": key, "project": project, "task": task, "action": "closed", "why": entry["closed_why"]})
        elif state == OPEN and SEEN in entry:
            del entry[SEEN]                                     # the file is back: the first look was a blip
            report.append({"key": key, "project": project, "task": task, "action": "seen-again", "why": ""})
        elif state == OPEN and rows is not None:
            code, why = _parked.park_over(entry, rows, project, task, (sigs or {}).get(key), facts(project) if facts else None)
            if code:
                entry[_parked.CLOSED], entry["closed_why"], entry["closed_code"] = now, why[:300], code
                report.append({"key": key, "project": project, "task": task, "action": "closed", "why": why, "code": code,
                               "landed": code in _parked.LANDED})
    return report


def close_dead_parks(folder, root, now=None, write=True, causes=True):
    """Close the parks whose task is done or gone, and (`causes`) those of an open task whose cause is gone (`parked.park_over`, read with the goal
    records, the file versions and the base's git). `folder` is the goal-records folder, `root` the projects root. Returns what was done (`_sweep`'s
    report); with `write=False` it only says what would be, and nothing is written."""
    now = time.time() if now is None else now
    rows = sigs = facts = None
    if causes:
        rows, sigs, seen = _parked.load_rows(folder), _editsig.read_sig_store(folder), {}
        facts = lambda project: seen.setdefault(project, BaseFacts(root, project))    # noqa: E731 - one reader per project a sweep
    if not write:
        return _sweep(copy.deepcopy(_parked.read_parks(folder, include_closed=True)), root, now, rows, sigs, facts)
    report = []

    def change(store):
        report.extend(_sweep(store, root, now, rows, sigs, facts))
        return bool(report)
    _editsig.update_store(folder, _parked.FILE, change)
    return report


def list_parks(folder, root, include_closed=False, rows=None):
    """`[{project, task, kind, why, cid, branch, at, active, holds, reason, closed, closed_why, closed_at}]`, newest park first: what the panel's
    `/api/dash/task-parks` and the MCP tool `parks` read. `active` is true while the park is what holds the task (`holds` is the kind that holds it
    now, `reason` its sentence): a park that no longer holds (lifted by `cleared_on`, an edit of the brief, a later approval; outranked; a cap that is a
    wait now) is listed only with `include_closed` (`parked.caps_wait`; with that setting off it stays in the list as `active: false`, as before).
    A park whose task is done or gone is `closed` (by the sweep, or judged from the files now) and listed only with `include_closed`.
    Read-only: nothing is written. `rows` are the goal records (`parked.load_rows`) when the caller has them."""
    every = _parked.read_parks(folder, include_closed=True)
    parks = {key: entry for key, entry in every.items() if isinstance(entry, dict) and not entry.get(_parked.CLOSED)}
    rows = _parked.load_rows(folder) if rows is None else rows
    out = []
    for key, entry in sorted(every.items(), key=lambda kv: -float(kv[1].get("at") or 0) if isinstance(kv[1], dict) else 0.0):
        project, _, task = key.rpartition("/")
        entry = entry if isinstance(entry, dict) else {}
        shut = str(entry.get("closed_why") or WHY_DONE) if entry.get(_parked.CLOSED) else closed_why(root, project, task)
        if shut and not include_closed:
            continue
        kind, why = "", ""
        if not shut:
            try:
                cleared = _parked.cleared_since(folder, root, project, task)
                kind, why = _parked.owner_hold_detail(rows, parks, project, task, cleared, root, folder=folder, write=False)
            except Exception:                                  # noqa: BLE001 - a store that cannot be read says nothing about this park
                kind, why = "", ""
        own = str(entry.get("kind") or "parked")
        if not shut and kind != own and not include_closed and _parked.caps_wait():
            continue                                           # it no longer holds the task (lifted, outranked, a cap that is a wait now): not a park to list
        out.append({"project": project, "task": task, "kind": own, "why": str(entry.get("why") or "")[:400], "cid": str(entry.get("cid") or ""),
                    "branch": str(entry.get("branch") or ""), "at": entry.get("at"), "active": bool(not shut and kind == own), "holds": kind,
                    "reason": (why or shut)[:300], "closed": bool(shut), "closed_why": shut, "closed_at": entry.get(_parked.CLOSED)})
    return out


__all__ = ["BaseFacts", "OPEN", "DONE", "GONE", "UNKNOWN", "WHY_DONE", "WHY_GONE", "GONE_CONFIRM_S", "KEEP_CLOSED_S", "file_state", "closed_why", "close_dead_parks", "list_parks"]
