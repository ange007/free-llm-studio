"""`rigcore.common.runstate` - the durable run ledger: one record per task, across rooms, across ticks, across restarts.

The fl-orchestrate integration, phase F2 (docs/plans/PLAN-fl-orchestrate-integration.md). The dispatcher has
always held the per-ROOM goal record (which survives a restart and carries the ladder), the task files in
git, and the parks - but no per-RUN record of where one task's passage through the rig stands, and no
resumed run to resume at when a pass dies mid-way (audit R6: `state.json` is rewritten on every pass and
carries no per-run facts). This module is that record.

What it is and is not:

* It is ONE FILE per (project, task), `runs/<project>/<task>.run.json`, and the file is written only through
  `filestore.update_json` - lock, read, mutate, atomic replace. A crash mid-write leaves the last valid
  version on disk (never a torn file), and a file that is damaged anyway is kept aside by the filestore and
  read as empty. There is no second writer for this file (the dispatcher's two commit points below, and the
  refresh, all go through the same door).
* It is a DERIVED view of the facts the rig already has, not a second source of truth. The spent rungs and
  the next attempt come from the task's own room rows (their `ladder_state` / `model_failures`, read by the
  same `ladder.state_of` the panel and the dispatcher act on); a park comes from the row's `task_parked`
  mark; a stage whose file sits in `docs/TASKS/done/` is done - the git tree is the fact. This module owns the
  bookkeeping and the resume report, and nothing it says may route a room: the ladder still decides the
  rung (I3 holds for the run record exactly as for the assessment).
* The record keeps what a resumed run must be able to say without re-asking (the fl-orchestrate reference
  keeps `status` / `result` / `errors` per stage): the task's version (its brief signature), the plan (its
  stages, its lane, the ladder's lanes), the rungs spent so far, the resume point, the status
  (`running` / `parked` / `done`), a `usage` slot F4 fills (the run's spend by its rooms' own keys,
  its ceiling, `rigcore.budget`), and per-stage status / result / errors. `since` is the run's start
  (its creation), never refreshed - the budget reader's window opens there, so a re-briefed task
  budgets its new run from its new start, not the old rooms' spend.
* It is written ONLY at the points the dispatcher already commits a task file (one commit per decision
  stays the rule): the route/plan commit (`dispatcher.scouting.before_room`) and the split commit
  (`dispatcher.picking`, the split and the re-cut) - plus, F4, the room-opening decision's budget
  commit (`rigcore.budget.check`: the usage slot, and a park made outside the rooms). Everything
  else is derived on read.
* Retention is bounded (I6, the `dispatched[-60:]` pattern): the last N files per project by mtime, and a
  run superseded by a new brief signature is kept in the record's own `history`, bounded.

Nothing here ever raises into the dispatcher: a run record that cannot be written or read is an absent
feature, and the pass goes on exactly as if it were not there (I10).
"""
import os
import time

from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.ladder as _ladder
import rigcore.common.taskfile as _taskfile

# `parked` is the one reader of "the task's own rooms" and of the cut depth - reused, not re-derived. It
# is the only import here that is not importable on a host whose Python is under 3.11 (its `checkplan`
# chain takes `tomllib`): there the run record still stands, with the simple filter and the depth it was
# given (109 runs 3.13, where this import is the one that counts).
try:
    import rigcore.common.parked as _parked
except Exception:                                                    # noqa: BLE001 - a missing reader is an absent refinement
    _parked = None

SCHEMA_VERSION = 1


def runs_dir():
    """The root of the run records: its own setting (environment, then /etc/rig.conf), else the panel
    state dir's `runs/` - beside the plan records, the dispatcher's artifact home."""
    value = str(_config.rig_setting("AUTODISPATCH_RUNS_DIR", "") or "").strip()
    if value:
        return value
    return os.path.join(os.environ.get("PANEL_STATE", "/var/lib/review-server"), "runs")


def run_path(project, task):
    """The record file of one task of one project: `runs/<project>/<task>.run.json`."""
    return os.path.join(runs_dir(), str(project), str(task) + ".run.json")


def _int_setting(name, default):
    try:
        return int(float(_config.rig_setting(name, "") or default))
    except (TypeError, ValueError):
        return int(default)


def _history_keep():
    """How many superseded runs the record keeps of its own (its `history`)."""
    return _int_setting("AUTODISPATCH_RUNS_HISTORY", 5)


def _dir_keep():
    """How many run files one project keeps (the `dispatched[-60:]` pattern)."""
    return _int_setting("AUTODISPATCH_RUNS_KEEP", 200)


_WARNED = set()      # (project, task, version) already said in this process: an unknown version is said once, not every tick


def _known(cur, project="", task=""):
    """`cur` when it is a record of a schema version this module writes (`SCHEMA_VERSION`; a record without `v` is the first one's), else {} - a record of
    another version is NOT trusted (its fields may mean something else), read as absent, and said once per process. Never raises."""
    if not isinstance(cur, dict):
        return {}
    version = cur.get("v", SCHEMA_VERSION)
    if version == SCHEMA_VERSION:
        return cur
    key = (str(project), str(task), str(version))
    if key not in _WARNED:
        _WARNED.add(key)
        try:
            _common.log("runs:", "%s/%s: its run record is schema version %r, this rig reads %d - read as empty, not trusted" % (project, task, version, SCHEMA_VERSION))
        except Exception:                                           # noqa: BLE001 - the warning is a courtesy
            pass
    return {}


def read_run(project, task):
    """The task's CURRENT run record, or {} when there is none. A missing or damaged file reads as empty
    (the filestore keeps a damaged one aside and says so once); the last VALID version is what a crashed
    write left behind, because a write is an atomic replace."""
    store = _fs.read_json(run_path(project, task), default={}, want=dict)
    return _known((store or {}).get("current"), project, task)


def _fresh_run(project, task, sig, base=""):
    return {"v": SCHEMA_VERSION, "task": str(task), "project": str(project), "brief_sig": sig,
            "base": base, "status": "running", "at": time.time(), "since": time.time(),
            "plan": {"lane": "", "ladder": [], "stages": []}, "rungs": [], "next": None,
            "stages": {}, "resume": None, "usage": {}}


def _prune_project(project):
    """The last N run files of one project by mtime stay; the older ones go (I6). Best effort: a prune
    that cannot happen never shadows the write that asked for it."""
    folder = os.path.join(runs_dir(), str(project))
    try:
        entries = []
        for name in os.listdir(folder):
            if name.endswith(".run.json"):
                try:
                    entries.append((os.stat(os.path.join(folder, name)).st_mtime, name))
                except OSError:
                    pass
    except OSError:
        return
    for _mtime, name in sorted(entries)[: max(0, len(entries) - _dir_keep())]:
        try:
            os.remove(os.path.join(folder, name))
        except OSError:
            pass


def _store_run(project, task, mutate):
    """The locked read-modify-write of the record (filestore.update_json: the one door for this file).
    Returns the store written."""
    def guarded(store):
        cur = store.get("current")
        if isinstance(cur, dict) and cur and not _known(cur, project, task):      # another version's record is kept in the history, never edited as if it were ours
            store.setdefault("history", []).append({k: v for k, v in cur.items() if k != "history"})
            store["history"] = store["history"][-_history_keep():]
            store["current"] = None
        return mutate(store)

    store = _fs.update_json(run_path(project, task), guarded, default={"current": None, "history": []}, want=dict)
    _prune_project(project)
    return store


def _supersede(store, cur, sig):
    """The task's brief changed: the old run goes to the record's `history` (bounded) and a fresh one
    starts. `cur` is the current run (or {}); `sig` the new brief signature."""
    if isinstance(cur, dict) and cur.get("brief_sig") and cur.get("brief_sig") != sig:
        store.setdefault("history", []).append({k: v for k, v in cur.items() if k != "history"})
        store["history"] = store["history"][-_history_keep():]


def _adopt_legacy(cur, text, sig):
    """True when `cur` is the run of this task as it was keyed before `run_sig` (its key is the task's own `brief_sig(text)`, `## Plan` and all):
    it is the SAME run - its key is rewritten to `sig` and `since` stays, so the key change resets no in-flight run's budget window."""
    if not isinstance(cur, dict) or not cur.get("brief_sig") or cur.get("brief_sig") == sig:
        return False
    if cur.get("brief_sig") != _taskfile.brief_sig(text):
        return False
    cur["brief_sig"] = sig
    return True


def note_route(project, task, text, lane="", base=""):
    """The route/plan commit just landed (before_room's one commit): the run of this task version starts,
    or the same one refreshes. A changed brief signature supersedes (the old run to history); an unchanged
    one only refreshes. Never raises: a record that cannot be written says nothing and the dispatch goes on."""
    try:
        sig = _taskfile.run_sig(text)

        def mutate(store):
            cur = store.get("current") or {}
            _adopt_legacy(cur, text, sig)
            if isinstance(cur, dict) and cur.get("brief_sig") == sig:
                cur["at"] = time.time()
                if lane:
                    cur.setdefault("plan", {})["lane"] = lane
                if base:
                    cur["base"] = base
                store["current"] = cur
                return
            _supersede(store, cur, sig)
            store["current"] = _fresh_run(project, task, sig, base)
            store["current"]["plan"]["lane"] = lane or ""

        _store_run(project, task, mutate)
    except Exception:                                               # noqa: BLE001 - the record is evidence, not the door
        pass


def ensure_run(project, task, text, lane="", base=""):
    """The run record of this task version exists (the run budget's lazy start: a task that no route/plan/split commit ever touched - a `scout: skip`
    bypass, a stage that already carries its `lane:`, a task run whole, a room the bridge opens - has no record, and an unrecorded run is never
    budgeted). An existing record of the same `run_sig` is left exactly as it is (`since` and `at` untouched); a missing one, or one of an older
    version (an owner edit), starts a run now. Returns True when this call started one. Never raises."""
    try:
        if not str(text or "").strip():
            return False
        stored = read_run(project, task).get("brief_sig")
        if stored == _taskfile.run_sig(text):
            return False
        note_route(project, task, text, lane=lane or _taskfile.field(text, "lane") or "", base=base)
        return stored != _taskfile.brief_sig(text)          # a run keyed the old way is adopted by note_route, not started
    except Exception:                                               # noqa: BLE001
        return False


def note_split(project, task, stages, text="", base="", recut=False):
    """The split commit just landed: the parent's run now names its stages - the parent waits for them
    (its own room is done), and each stage is its own task with its own record. Supersedes on a changed
    brief signature like note_route; an unchanged one keeps the record and only refreshes the stages. A
    re-cut supersedes on purpose: the retired stages go to history with the run they belonged to.
    Never raises."""
    try:
        stages = [str(s) for s in (stages or [])]
        sig = _taskfile.run_sig(text) if text else ""

        def mutate(store):
            cur = store.get("current") or {}
            if sig:
                _adopt_legacy(cur, text, sig)
            same = isinstance(cur, dict) and (not sig or cur.get("brief_sig") == sig) and not recut
            if same:
                cur.setdefault("plan", {})["stages"] = stages
                cur["at"] = time.time()
                if base:
                    cur["base"] = base
                store["current"] = cur
                return
            _supersede(store, cur, sig or (cur.get("brief_sig") or ""))
            store["current"] = _fresh_run(project, task, sig or (cur.get("brief_sig") or ""), base)
            store["current"]["plan"]["stages"] = stages
            # A re-cut is the same root run cut again: its budget window (`since`, read by `budget`'s
            # root-task ledger) carries over, so the spend before the re-cut keeps counting.
            if recut and isinstance(cur, dict) and isinstance(cur.get("since"), (int, float)) and cur["since"] > 0:
                store["current"]["since"] = cur["since"]

        _store_run(project, task, mutate)
    except Exception:                                               # noqa: BLE001
        pass


def note_park(project, task, kind, why=""):
    """A park made OUTSIDE the rooms (F4, the run's budget in `rigcore.budget`): the run record says
    `parked` with the park's kind, the way a row's `task_parked` mark says it for a room's park.
    The park itself is the park store's (`parked.park`); this is the run's copy of the fact. While
    the park stands, the dispatcher's own hold keeps the task off the room-opening path, so the
    record keeps saying `parked`; the next refresh after the owner lifted it (no mark on a row -
    a budget park has no row) puts the run back to `running`. Never raises."""
    try:
        def mutate(store):
            cur = store.get("current")
            if not isinstance(cur, dict) or not cur.get("task"):
                return
            cur["status"] = "parked"
            cur["resume"] = None
            cur["parked_why"] = str(kind or "parked")
            if why:
                cur["parked_detail"] = str(why)[:400]
            cur["parked_at"] = time.time()
            store["current"] = cur

        _store_run(project, task, mutate)
    except Exception:                                               # noqa: BLE001
        pass


def note_usage(project, task, usage, merge=None):
    """The run's usage slot, written by the run's budget reader (`rigcore.budget`) at the
    room-opening decision: what the run's rooms spent (their own gateway keys, the gateway's spend
    log since the run's start), the ceiling, the aliases, and why the read did not stand when it
    did not. Adding a field to the slot is free; the reader is the only writer of it. `merge(old, new)`,
    when given, makes the slot written from the one the record holds, read under the record's lock
    (two readers writing at once lose nothing either kept). Never raises."""
    try:
        def mutate(store):
            cur = store.get("current")
            if not isinstance(cur, dict) or not cur.get("task"):
                return
            cur["usage"] = dict(merge(cur.get("usage"), usage) if merge else (usage or {}))
            store["current"] = cur

        _store_run(project, task, mutate)
    except Exception:                                               # noqa: BLE001
        pass


def _row_key(row):
    return (float(row.get("last_try") or row.get("created") or row.get("at") or 0),
            str(row.get("cid") or ""))


def _rows_of(rows, project, task):
    """The task's own rooms (the one reader is `parked.task_rooms`; the fallback below mirrors it for a
    host where that import cannot stand): no reviewer, its project named, oldest first."""
    if _parked is not None:
        try:
            return _parked.task_rooms(rows or (), project, task)
        except Exception:                                           # noqa: BLE001
            pass
    mine = [r for r in (rows or ()) if isinstance(r, dict) and not r.get("review_of")
            and str(r.get("task") or "") == str(task or "")
            and str(project) in {str(p) for p in [r.get("project")] + list(r.get("projects") or []) if p}]
    return sorted(mine, key=lambda r: float(r.get("created") or r.get("at") or 0))


def _newest(rows):
    best = None
    for row in rows:
        if isinstance(row, dict) and (best is None or _row_key(row) > _row_key(best)):
            best = row
    return best


def _park_mark(row):
    """The row's `task_parked` mark (its kind: `ladder`, ...), or "" - a park stands until the owner lifts it."""
    return str((row or {}).get("task_parked") or "")


def _stage_files(root, stages):
    """The stages that are FINISHED in the canonical tree: the stage file sits in `docs/TASKS/done/` and not also in the open queue (`taskfile.task_in_done`,
    the one reading of "done"). A stage file in `docs/TASKS/` is an OPEN stage - the split commits every stage there - so its presence says nothing
    about the work: a resumed run re-dispatches it, and the resume point is the first stage that is not in `done/`."""
    out = set()
    tasks_dir = os.path.join(root, "docs", "TASKS")
    for sid in stages or ():
        try:
            if _taskfile.task_in_done(tasks_dir, str(sid)):
                out.add(str(sid))
        except (TypeError, ValueError, OSError):
            pass
    return out


def refresh_run(project, task, rows=(), root="", task_done=False, depth=None, now=None):
    """The resume read (the plan's F2.2): where this task's run stands NOW, derived from the same sources
    the ladder reads - the task's room rows (`ladder_state`, `model_failures`, `task_parked`), the task
    files in the tree (a done stage is a file in `done/`), the task's own done fact. The derived view is written
    into the record and returned. The record gains facts, never decisions: the next rung is the ladder's
    (`ladder.state_of`), not this module's; a park stands; a done task ends its run. Never raises, and an
    absent record reads as absent (nothing to refresh)."""
    try:
        at = float(now if now is not None else time.time())

        def mutate(store):
            cur = store.get("current")
            if not isinstance(cur, dict) or not cur.get("task"):
                return
            # 1) the task's own fact ends the run (its file is in done/ or gone: the git fact)
            if task_done:
                cur["status"], cur["resume"], cur["at"], cur["ended"] = "done", None, at, at
                return
            rooms = _rows_of(rows, project, task)
            newest = _newest(rooms)
            # 2) a park for the task stands until the owner lifts it: the run is parked, no resume point
            mark = _park_mark(newest)
            if mark:
                cur["status"], cur["resume"], cur["parked_why"], cur["at"] = "parked", None, mark, at
                return
            cur["status"] = "running"
            cur.pop("ended", None)
            # 3) the rungs spent and the next attempt: the ladder's own reading of the newest row
            if newest is not None:
                failures = {str(k): int(v) for k, v in ((newest.get("model_failures") or {})).items()}
                cur["rungs"] = [{"lane": lane, "rejections": n} for lane, n in sorted(failures.items())]
                ladder = (newest.get("model_ladder") or {})
                if isinstance(ladder, dict) and ladder.get("lanes"):
                    cur.setdefault("plan", {})["ladder"] = list(ladder.get("lanes") or [])
                state = _ladder.state_of(newest, task, depth)
                cur["next"] = state if (isinstance(state, dict) and state.get("rung")) else None
            # 4) the stages: one in `done/` is done, one still in the queue is open; a stage row says its own state
            book = cur.setdefault("stages", {})
            stages = (cur.get("plan") or {}).get("stages") or []
            present = _stage_files(root, stages) if root else None
            for sid in stages:
                sid = str(sid)
                entry = book.get(sid) or {}
                if present is not None:
                    entry["status"] = "done" if sid in present else ("open" if entry.get("status") in (None, "", "done", "committed") else entry["status"])
                srow = _newest(_rows_of(rows, project, sid))
                smark = _park_mark(srow)
                if smark:
                    entry["status"], entry["result"], entry["errors"] = "parked", smark, [smark]
                elif srow is not None:
                    sdepth = _parked.stage_depth(root, project, sid) if (root and _parked is not None) else depth
                    sstate = _ladder.state_of(srow, sid, sdepth)
                    if isinstance(sstate, dict) and sstate.get("why"):
                        entry["result"] = entry.get("result") or str(sstate.get("why"))
                    if isinstance(sstate, dict) and int(sstate.get("rejections") or 0) > 0:
                        # bounded and de-duplicated: a refresh that sees the same rejection does not grow the list
                        msg = "rejected on %s" % (sstate.get("lane") or "its lane")
                        errors = entry.setdefault("errors", [])
                        if msg not in errors:
                            errors.append(msg)
                        entry["errors"] = errors[-3:]
                if entry:
                    entry.setdefault("status", "open")
                    book[sid] = entry
            # 5) the resume point: the first stage that is not done, or the task itself, on the
            #    ladder's next rung - what a killed pass would have done next
            open_stage = next((str(s) for s in stages if (book.get(str(s)) or {}).get("status") != "done"), "")
            nxt = cur.get("next") or {}
            cur["resume"] = {"stage": open_stage,
                             "rung": str(nxt.get("rung") or ""),
                             "lane": str(nxt.get("lane") or ""),
                             "why": str(nxt.get("why") or "")}
            cur["at"] = at
            store["current"] = cur

        _store_run(project, task, mutate)
    except Exception:                                               # noqa: BLE001
        pass
    return read_run(project, task)


def report(cur):
    """One line for the dispatcher's journal: where the run stands and what a killed pass would do next.
    "" when there is nothing to say (no record, or nothing since the last line)."""
    if not isinstance(cur, dict) or not cur.get("task"):
        return ""
    status = str(cur.get("status") or "running")
    bits = ["%s/%s: run %s" % (cur.get("project") or "?", cur.get("task"), status)]
    if status == "parked":
        bits.append("parked (%s)" % (cur.get("parked_why") or "the owner's turn"))
    elif status == "done":
        bits.append("done")
    else:
        resume = cur.get("resume") or {}
        on = resume.get("stage") or cur.get("task")
        rung, lane = str(resume.get("rung") or ""), str(resume.get("lane") or "")
        where = " on %s/%s" % (rung, lane) if rung and lane else (" on the %s rung" % rung if rung else "")
        bits.append("resumes %s%s" % (on, where))
    book = cur.get("stages") or {}
    if book:
        bits.append("stages: " + ", ".join("%s=%s" % (sid, (book.get(sid) or {}).get("status") or "open")
                                           for sid in sorted(book)))
    usage = cur.get("usage") or {}
    if isinstance(usage, dict) and (usage.get("spend") is not None or usage.get("why")):
        cap = ""
        if usage.get("budget") is not None:
            try:
                cap = "$%.2f" % float(usage.get("budget") or 0)
            except (TypeError, ValueError):
                cap = ""
        if usage.get("spend") is not None:
            try:
                line = "spent $%.2f in %d call(s)" % (float(usage.get("spend") or 0), int(usage.get("calls") or 0))
                if cap:
                    line += " of the %s budget" % cap
            except (TypeError, ValueError):
                line = ""
        else:
            line = ("the %s run budget is not checked" % cap) if cap else "the run budget is not checked"
        if line:
            if usage.get("why"):
                line += " (%s)" % str(usage.get("why"))[:80]
            bits.append(line)
    return "; ".join(bits)


_LAST_SAYED = {}


def say_once(project, task, cur):
    """The report line, only when it changed since this process last said it for the task (in memory: a
    restart says its resume line again on the first pass - after a restart that is the point). A tick that
    sees the same run does not say the same thing again."""
    line = report(cur)
    if not line:
        return ""
    key = (str(project), str(task))
    if _LAST_SAYED.get(key) == line:
        return ""
    if len(_LAST_SAYED) > 5000:
        _LAST_SAYED.clear()
    _LAST_SAYED[key] = line
    return line


__all__ = ["SCHEMA_VERSION", "ensure_run", "note_park", "note_route", "note_split", "note_usage", "read_run",
           "refresh_run", "report", "run_path", "runs_dir", "say_once"]
