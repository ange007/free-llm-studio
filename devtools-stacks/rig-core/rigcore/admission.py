"""`rigcore.admission` - the bridge side of the one start/resume gate. The rule is `rigcore.common.places.admit`; this
module only reads the rooms the canvas lists and words the refusal. Every path that starts or resumes a room on the
bridge host asks `may_start` (a new room, a fix round, a heir, a reviewer) or `may_resume` (a room that already
exists): `dispatch.start_conversation`, `room.resume_or_push`, `room.inject`, the stale-`changes` sweep, a fix round,
goal-watch's redrive and queue. review-server asks the same rule for the panel's `run`/`continue`.
"""
import hashlib
import os
import re
import secrets
import shlex
import threading
import time

from rigcore import canvas as _canvas
from rigcore import gateway as _gateway
import rigcore.common.attemptrank as _attemptrank
import rigcore.common.config as _config
import rigcore.common.diskcache as _diskcache
import rigcore.common.editsig as _editsig
import rigcore.common.filestore as _fs
import rigcore.common.holds as _holds
import rigcore.common.ladder as _ladder
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.loadgov as _loadgov
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.ownerstarts as _ownerstarts
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.quiescehold as _quiesce
import rigcore.common.settings as _settings
import rigcore.common.taskfile as _taskfile
from rigcore import common as _common
from rigcore import records as _records

try:                                                         # the run budget (F4): an absent module is an absent gate (I10), as in the dispatcher
    import rigcore.budget as _budget
except Exception:                                            # noqa: BLE001
    _budget = None

PLACE_GRANT_S = 600          # a start just approved counts while the canvas still shows its room as not started
TASKLESS_GRANT_S = 60        # ...but a start with no task name cannot be matched to its room, so it counts briefly
GRANT_LOCK_WAIT_S = 30       # how long a start waits for another process's check-and-grant before it answers "busy"
_LOCK = threading.RLock()    # in one process, the check and its grant are one step...


class _GrantStore:
    """The grants not yet visible as a lane, kept in a file: goal-watch's room jobs, the bridge and the panel are
    separate processes, and a grant held in one process's memory is invisible to the others - four of them could each
    see the same free lane and together exceed `rooms.max_running`. `may_start` holds `lock()` from its check to its
    grant, so across processes too the two are one step. A grant is `{"cid", "own", "task", "projects", "until"}`;
    `clear`, iteration, `len` and `==` are kept for the callers that only look."""

    def path(self):
        return os.environ.get("RIG_ADMISSION_GRANTS") or os.path.join(_config.GATE_DIR, "admission-grants.json")

    def load(self):
        """The grants still alive (a missing or unreadable file is no grants)."""
        rows = _fs.read_json(self.path(), default=[], want=list)
        now = time.time()
        return [g for g in rows if isinstance(g, dict) and float(g.get("until") or 0) > now]

    def save(self, rows):
        _fs.write_json(self.path(), list(rows))

    def lock(self):
        return _fs.path_lock(self.path(), wait=GRANT_LOCK_WAIT_S)

    def clear(self):
        with self.lock():
            self.save([])

    def __iter__(self):
        return iter(self.load())

    def __len__(self):
        return len(self.load())

    def __eq__(self, other):
        return self.load() == other

    __hash__ = None


_GRANTS = _GrantStore()


def rooms(task=""):
    """Every listed room as a `places.room_row`, plus the grants not yet visible. Grants for `task` itself are the
    asker's own earlier approval (a fix round asks, then its heir starts) and are not counted against it."""
    return _with_grants(_canvas_rows(), task)


def _canvas_rows():
    """The canvas half of `rooms()`: one row per listed room. Slow (it calls the canvas), so `may_start` reads it before
    it takes the grants lock."""
    rows = []
    for room in _canvas.conversations(limit=None):              # every room: an old paused one past the first page holds its place too
        cid = str(room.get("id") or "")
        tags = room.get("tags") or {}
        # Only a silent room that has a project, is not abandoned or handed over and has no rig step in flight needs the canvas's
        # events (`places.stale` calls the reader only then): the start gate asks for them one room after another under its lock.
        stale = (str(room.get("execution_status") or "").lower() in _places.SILENT_STATES
                 and bool(tags.get("project") or tags.get("projects"))
                 and _places.stale(_records.recall_goal(cid), lambda: _canvas.room_step(cid, room.get("created_at"))))
        rows.append(_places.room_row(room, stale, task=str(tags.get("task") or (_records.recall_goal(room.get("id")) or {})
                                                           .get("task") or "")))
    return rows


def _with_grants(rows, task=""):
    """The grants half of `rooms()`: read afresh (under the lock, when the caller holds it), laid over the canvas rows."""
    grants = _GRANTS.load()
    by_cid = {r["cid"]: r for r in rows}
    for grant in grants:
        if grant["cid"] and grant["cid"] in by_cid:
            row = by_cid[grant["cid"]]
            row.update(lane=True, holds=row["holds"] or not row["reviewer"])   # started or resumed a moment ago, not yet shown running
        elif grant["cid"] and grant.get("own"):
            # A grant on the room's OWN id (known before it was created): counted as one lane until that room shows
            # up, whatever else its task holds. Matching by task (below) lost it the moment a sibling room of the same
            # task was listed, and double counted a reviewer's: 2026-10-10 "лейни зайняті: 4 з 3".
            rows.append({"cid": grant["cid"], "task": grant["task"], "projects": grant["projects"], "reviewer": False,
                         "status": "granted", "holds": True, "lane": True})
        elif grant["task"] and (grant["task"] == task
                                or any(r["task"] == grant["task"] and r["holds"] for r in rows)):
            continue
        else:
            rows.append({"cid": grant["cid"] or "granted:%s" % grant["task"], "task": grant["task"],
                         "projects": grant["projects"], "reviewer": False, "status": "granted", "holds": True,
                         "lane": True})
    return rows


class CodedRefusal(str):
    """A refusal sentence that also carries `places.admit`'s code (`code`), so a caller asks the code, never the words (`lanes_full`)."""
    code = ""


def _coded(text, code):
    said = CodedRefusal(text)
    said.code = code
    return said


def lanes_full(why):
    """True when a refusal of this module's gate is "every lane is taken" (`places.admit` code `full`)."""
    return getattr(why, "code", "") == _ownerstarts.FULL


OWNER_QUEUE_TTL_S = 5        # the panel's owner-start queue is read at most this often by the rig's own resumes
OWNER_FIRST_MAX_S = 1800     # an owner's start older than this no longer holds the rig's own resumes: a queue nobody serves must not starve the rig
_OWNER_QUEUE = {"at": 0.0, "rows": []}


def owner_waiting(now=None):
    """The owner's starts waiting for a lane (`common.ownerstarts`, the panel's queue read over HTTP, cached `OWNER_QUEUE_TTL_S`); [] when it
    cannot be read. The rig's own resumes go after them (`may_start`), as the dispatcher's own picks do (`dispatcher.panelio.serve_owner_starts`).
    Only entries younger than `OWNER_FIRST_MAX_S` count: the dispatcher serves the queue every tick, so an older one means it is not being served."""
    now = time.time() if now is None else now
    if now - _OWNER_QUEUE["at"] >= OWNER_QUEUE_TTL_S or now < _OWNER_QUEUE["at"]:
        _OWNER_QUEUE.update(at=now, rows=_ownerstarts.waiting_from_panel(_config.PANEL_BASE_URL, _config.PANEL_TOKEN_FILE))
    return [e for e in _OWNER_QUEUE["rows"] if now - float(e.get("at") or now) < OWNER_FIRST_MAX_S]


CAPACITY_CODES = ("full", "limit", "unsafe")      # `places.admit` refusals that clear when a room ends: every lane taken, the project's places taken


def round_waits_for_place(cid, task, projects):
    """True when the fix round of room `cid` is refused only for lack of a place now (every lane taken, or the project's places: `places.admit` `full`,
    `limit`, `unsafe`), asked read-only; False when a place is free, the round is refused for another reason (the budget, a parked task), or the places
    cannot be read. The round is queued then, not stuck: `cooloff` keeps its hold while it waits (2026-11-21: the 3 h net opened new rooms on fresh branches)."""
    try:
        refusal = _places.admit(rooms(task), [p for p in (projects or []) if p], task, _records.project_policy_all(), _settings.get("rooms.max_running"),
                                _settings.get("rooms.count_reviewers"), replaces=str(cid or ""))
    except Exception:                                            # noqa: BLE001
        return False
    return bool(refusal) and refusal.get("code") in CAPACITY_CODES


def lane_free(cids=()):
    """True when a lane is free, or one of the rooms `cids` already holds one (its start was served): the signal a note waiting for a lane
    is asked again on (`presses.Lanes`). An unreadable canvas is False."""
    try:
        held = _places.lanes_of(rooms(), _settings.get("rooms.count_reviewers"))
        return len(held) < _settings.get("rooms.max_running") or any(r["cid"] in set(cids) for r in held)
    except Exception:                                            # noqa: BLE001
        return False


def queue_owner_resume(cid, why, fix=False):
    """A person's resume (Telegram's buttons and `/resume`, or the owner's fix note: `fix`) that the lanes refused goes to the owner-start queue
    through the panel's one door (`common.ownerstarts`): the sentence to say when it was queued, else "" (refused for another reason, or no
    panel: the caller says `why`)."""
    if not lanes_full(why):
        return ""
    got = _ownerstarts.post_room_start(_config.PANEL_BASE_URL, _config.PANEL_TOKEN_FILE, str(cid or ""), "run",
                                       reason=_ownerstarts.FIX if fix else "")
    if got.get("queued"):
        return _i18n.tr("owner_start_queued", "#%s" % (got.get("position") or 1))
    return _i18n.tr("owner_start_started") if got.get("ok") else ""          # a lane freed meanwhile: the door started it


def _sentence(refusal):
    code, limit, named = refusal["code"], refusal["limit"], _places.named(refusal)
    if code == "full":
        return _coded("лейни зайняті: %d з %d (%s)" % (len(refusal["rooms"]), limit, named), code)
    if code == "fix_first":
        return "лейн потрібен раундам правок, що чекають (%s): завершення перевіреної роботи йде перед новою задачею" % named
    if code == "on_it":
        return "%s: кімната %s вже працює над цією задачею" % (refusal["project"], named)
    return "%s: кімната(и) %s тримає місце (ліміт %d%s)" % (
        refusal["project"], named, limit,
        ", проект не позначений безпечним для паралельної роботи" if code == "unsafe" else "")


def rounds_waiting():
    """The fix rounds that have a verdict and no lane yet (`parked.waiting_rounds`); [] when the records cannot be read -
    the priority is a courtesy to reviewed work, never a reason to refuse everything. Only the rounds the fix loop would start
    (`fix_round_startable`; the panel's recommended attempt is not read here, it is an HTTP call per start) count."""
    try:
        waiting = _parked.waiting_rounds(_parked.load_rows(_config.SNAP_DIR))
        if not waiting:
            return []
        held, policy = rooms(), _records.project_policy_all()     # one read of the places for all the rounds
        startable = [w for w in waiting if fix_round_startable(w, rooms=held, policy=policy)[0]]
        return fix_rounds_that_reserve(startable, held)
    except Exception:                                          # noqa: BLE001
        return []


FIX_IDLE_SETTING = "rooms.fix_hold_idle_h"


def fix_rounds_that_reserve(waiting, held):
    """`waiting` without the rounds of a room idle for longer than `rooms.fix_hold_idle_h` (`places.reserving`): they run when a lane frees but keep none.
    `held`: the rooms as `places.room_row` shapes. The canvas is asked (`room_step`, cached a minute) only for a room that is not working."""
    try:
        limit = float(_settings.get(FIX_IDLE_SETTING) or 0)
    except Exception:                                            # noqa: BLE001
        limit = 0.0
    created = {str(r.get("cid") or ""): r.get("created") for r in held or ()}
    return _places.reserving(waiting, held, lambda cid: _canvas.room_step(cid, created.get(cid)), limit)


def task_done_refusal(projects, task, replaces="", reviewer=False, root=""):
    """"" when a room may work `task`, else why not: the task is already done on the project's base branch
    (`common.taskdone`, asked through the hook `rigcore.git` registers). A reviewer or resolver serves a merge and is
    never refused; neither is a room continuing one whose own work is merged - that room is the one that closed the
    task, and its own branch, when the base already contains it, is passed on so the probe can tell."""
    if reviewer or not task or not projects:
        return ""
    row = (_records.recall_goal(replaces) or {}) if replaces else {}
    if _mergetruth.is_merged(row):
        return ""
    return _hooks.task_done_why(projects, task, str(row.get("branch") or row.get("parked") or ""), root)


def not_current_attempt(cid, task, recommended):
    """"" when room `cid` is its task's current attempt - or nothing names one (`recommended`, `{task: cid}`, is the panel's
    `taskrows.pick_recommended_attempt` per task: the attempt the owner's card names) - else why not. The one reading the fix sweep
    (`fix_round_startable`), the owner's fix on a card (`decide.card_fix`) and the fix notes waiting in the mailbox ask, so a fix is
    never accepted for a room no round will be sent to; the cards compare the same way (`attemptrank.is_current`)."""
    rec = (recommended or {}).get(task) if task else None
    if rec and not _attemptrank.is_current(cid, rec):
        return "not the recommended attempt of task %s (the panel recommends %s)" % (task, str(rec)[:8])
    return ""


def fix_round_startable(entry, recommended=None, root="", rooms=None, policy=None):
    """`(ok, why)`: would the fix loop start the round waiting as `entry` (`{"cid", "task", "projects"}`, the shape of
    `parked.waiting_rounds`)? THE one test the bridge's fix sweep, the dispatcher and the panel share, so a lane is held only for
    a round that will really start. It does not: when `recommended` (`{task: cid}`, the panel's recommended attempt per task)
    names another attempt of its task, when the task is already done on the base branch (`task_done_refusal`; `root`, the
    projects root, for a caller that reads the repositories itself), or - when the caller hands over the `rooms` it counts
    (`places.room_row` shapes) and the project `policy` - when the round's project has no place for it (`places.admit`, the one
    rule): a lane kept for a round that cannot take a place there is kept for nothing (2026-10-16: 139 refusals "kept for
    the fix round" against 23 skips of the same rounds, "no place - limit 3"). A lane being full is not a reason: the round waits for it."""
    cid, task = str(entry.get("cid") or ""), str(entry.get("task") or "")
    other = not_current_attempt(cid, task, recommended)
    if other:
        return False, other
    projects = [p for p in entry.get("projects") or [] if p]
    done = task_done_refusal(projects, task, replaces=cid, root=root)
    if done:
        return False, "no place - %s" % done
    if rooms is not None and projects:
        refusal = _places.admit(rooms, projects, task, policy or {}, None, replaces=cid)
        if refusal:
            return False, "no place - %s" % _sentence(refusal)
    return True, ""


HOLD_REFUSALS = "task-hold-refusals.json"      # `{"<project>/<task>": signature}`: a refusal already told, until the file or the park changes
HELD_MARK = "held"                             # `task_parked` on the room whose heir a task hold refused (`task_hold_refusal`), until `held_mark_lifted`


TASK_FILE_STATE_TTL_S = 15       # a task file is read through the canvas at most this often per task, across all processes: the hold and gate readers ask the same file in bursts


def task_file_state(project, task, fresh=False):
    """`(fields, text, in_done)` of the task file, read through the canvas shell (this host has no project tree): `in_done` when the
    file sits under docs/TASKS/done/. `fields` is None when the file cannot be read - unknown holds nothing.

    Kept `TASK_FILE_STATE_TTL_S` across processes (`common.diskcache`); a read that failed is not kept; `fresh=True` re-reads."""
    got = _diskcache.disk_cached("taskfile:%s/%s" % (project, task), TASK_FILE_STATE_TTL_S, lambda: _read_task_file(project, task), fresh=fresh)
    return (got[0], got[1], got[2]) if got else (None, "", False)


def task_text_any(project, task):
    """The task file's text wherever it sits, docs/TASKS/ or done/ (`task_file_state` gives "" for a finished one): the run budget follows a finished stage's
    `parent:` to its root, so a stage that is done still counts in its root's spend. "" when the file cannot be read."""
    _fields, text, in_done = task_file_state(project, task)
    if text or not in_done:
        return text
    got = _diskcache.disk_cached("taskfile:%s/%s" % (project, task), TASK_FILE_STATE_TTL_S, lambda: _read_task_file(project, task))
    return str(got[3] if got and len(got) > 3 else "")


def _read_task_file(project, task):
    """The canvas read behind `task_file_state`: `[fields, text, in_done]`, or None (not kept) when the shell could not be asked."""
    tasks = "%s/%s/docs/TASKS" % (_config.CANVAS_PROJECT_ROOT, project)
    one = shlex.quote(str(task) + ".md")
    script = ('cd %s 2>/dev/null || exit 0; if [ -f done/%s ]; then echo @@IN-DONE@@; head -c 200000 done/%s; elif [ -f %s ]; then cat %s; fi'
              % (shlex.quote(tasks), one, one, one, one))
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 30})
    except Exception:                                            # noqa: BLE001
        return None                                              # the shell could not be asked: not kept
    if not out:
        return None
    return _task_file_entry(str(out.get("stdout") or ""))


def _task_file_entry(said):
    """The `[fields, text, in_done(, finished text)]` entry one task file's shell output makes (`_read_task_file`, `prefetch_task_files`)."""
    if "@@IN-DONE@@" in said:
        return [{}, "", True, said.split("@@IN-DONE@@", 1)[1].lstrip("\n")]      # the finished file's own text rides along: the run budget follows its `parent:`
    meta, _body = _taskfile.parse(said) if said.strip() else (None, "")
    return [(_taskfile.flat(meta) if meta is not None else None), said, False]      # a file that is not there is an answer too (kept)


FAMILY_FILES_MAX = 41           # task files one prefetch reads: the root and `budget.FAMILY_MAX` stages
PREFETCH_TIMEOUT_S = 30         # the shell call's own bound; a caller's deadline cuts it shorter
_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]+$")


def prefetch_task_files(project, names, deadline=None):
    """Read the task files `names` of `project` in ONE canvas shell call and keep each in the cache `task_file_state` reads (`diskcache.keep`): the run budget's
    family read (the root and its stages, one file each) otherwise costs one docker exec per file, and a large family never finished within the bridge's 2.5 s read
    deadline. Names that are not plain file stems, and names the cache already holds fresh, are skipped; the call is bounded by `deadline` (an absolute time) and
    nothing is asked past it. Each file's output is framed by markers carrying a fresh random nonce (a file's text cannot forge one) and closed by an end marker
    with the read's exit code: a file whose end marker is missing (a cut answer) or whose read failed is not kept. A shell that cannot be asked keeps nothing
    (the one-by-one reads then go on as before). Never raises."""
    try:
        names = [n for n in dict.fromkeys(str(x) for x in (names or ()) if x) if _SAFE_NAME.match(n)][:FAMILY_FILES_MAX]
        names = [n for n in names if not _diskcache.held_fresh("taskfile:%s/%s" % (project, n), TASK_FILE_STATE_TTL_S)]
        if len(names) < 2:
            return
        wait = float(PREFETCH_TIMEOUT_S)
        if deadline is not None:
            wait = min(wait, deadline - time.time())             # the fraction of a second left counts too: a floor to whole seconds skipped it
            if wait <= 0:
                return
        timeout = max(1, int(wait))                              # the shell's own bound is whole seconds; the HTTP call below is cut at `wait` itself
        nonce = "@@%s@@" % secrets.token_hex(12)
        parts = ["cd %s 2>/dev/null || exit 0" % shlex.quote("%s/%s/docs/TASKS" % (_config.CANVAS_PROJECT_ROOT, project))]
        for name in names:
            one = shlex.quote(name + ".md")
            parts.append("printf '%%s BEGIN %%s\\n' '%s' '%s'; if [ -f done/%s ]; then echo @@IN-DONE@@; head -c 200000 done/%s; elif [ -f %s ]; then cat %s; fi; "
                         "printf '\\n%%s END %%s %%s\\n' '%s' '%s' \"$?\"" % (nonce, name, one, one, one, one, nonce, name))
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": "; ".join(parts), "timeout": timeout}, timeout=wait)
        if not out:
            return
        for name, body in _framed_files(str(out.get("stdout") or ""), nonce, names):
            _diskcache.keep("taskfile:%s/%s" % (project, name), _task_file_entry(body))
    except Exception:                                            # noqa: BLE001 - the one-by-one reads stand
        pass


def _framed_files(said, nonce, names):
    """`[(name, text)]` of the files `prefetch_task_files` framed in `said`: only a file whose BEGIN and END markers (with `nonce`) are both there, in order,
    and whose END carries exit code 0. The newline the frame put before END is taken off."""
    out = []
    for name in names:
        begin, end = "%s BEGIN %s\n" % (nonce, name), "\n%s END %s " % (nonce, name)
        start = said.find(begin)
        if start < 0:
            continue
        start += len(begin)
        stop = said.find(end, start)
        if stop < 0:
            continue                                             # the answer was cut before this file ended: not kept
        code = said[stop + len(end):].split("\n", 1)[0].strip()
        if code != "0":
            continue
        out.append((name, said[start:stop]))
    return out


def task_sig_remote(project, task):
    """`parked.task_sig` of the task file read through the canvas shell (`hooks.set_task_sig_reader`, registered by the bridge's own processes): this
    host has no projects tree and `/workspace` is the canvas's, so without it a park tied to the file's version never saw the file change and held
    every room opened for the edited file (pie-js-custom-field-renderer-...-s1, 2026-10-31: four rooms, each stopped "parked split_person"). "" when the file cannot be hashed."""
    path = "%s/%s/docs/TASKS/%s.md" % (_config.CANVAS_PROJECT_ROOT, project, task)
    script = "[ -f %s ] && sha1sum %s | cut -c1-16" % (shlex.quote(path), shlex.quote(path))
    said = str((_canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 30}) or {}).get("stdout") or "").strip()
    return said if len(said) == 16 and all(c in "0123456789abcdef" for c in said) else ""


TASK_VIEW_TTL_S = 60         # a task file read through the canvas shell is reused this long: the gate asks it once per start, a sweep per room


def task_file_remote(project, task):
    """`(text, has_stages)` of `<project>/docs/TASKS/<task>.md` read through the canvas shell - this host has no projects tree - for
    `parked.cut_state` (`hooks.set_task_file_reader`, registered by the bridge's own processes). `text` is None when the file is not there; the stage
    files are `<task>-s<N>...` open or under `done/` (`taskfile.has_stages`). Raises when the shell cannot be asked: unknown, never "no file"."""
    def read():
        tasks = "%s/%s/docs/TASKS" % (_config.CANVAS_PROJECT_ROOT, project)
        one = shlex.quote(str(task) + ".md")
        stages = shlex.quote("^%s-s[0-9]+(-|\\.md$)" % str(task))      # task ids are [a-z0-9-]: nothing to escape
        script = ("cd %s 2>/dev/null || { echo @@NO-TREE@@; exit 0; }; ls -1 . done 2>/dev/null | grep -Eq %s && echo @@STAGES@@; "
                  "if [ -f %s ]; then echo @@TEXT@@; cat %s; else echo @@NO-FILE@@; fi" % (shlex.quote(tasks), stages, one, one))
        said = str((_canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 30}) or {}).get("stdout") or "")
        if "@@NO-TREE@@" in said or ("@@TEXT@@" not in said and "@@NO-FILE@@" not in said):
            raise RuntimeError("the task folder of %s could not be read through the canvas" % project)
        staged = "@@STAGES@@" in said.split("@@TEXT@@", 1)[0]
        return (said.split("@@TEXT@@", 1)[1].lstrip("\n") if "@@TEXT@@" in said else None), staged
    return _common.cached("task-view:%s/%s" % (project, task), TASK_VIEW_TTL_S, read)


def task_hold_detail(project, task, fields, in_done, predecessor, parks, rows, text="", parent_done="", continuing=""):
    """`(kind, sentence)` when no further room may be made on `task` now, else `("", "")`: the file (`file`: done, blocked; `decision`: asked of a
    person - `taskfile.person_hold`, the dispatcher's own reading, when the file `text` is given), an operator stop on the predecessor
    (`operator_stop`), and the owner's hold (`parked.owner_hold_detail`: its kind - a park kind, `ladder`, `rejected`, `carried`, `ready_unmerged`,
    `held`). The dispatcher asks the same `parked` functions: one rule."""
    why = _parked.file_hold(fields, in_done, parent_done=parent_done)
    if why:
        return "file", why
    why = _taskfile.person_hold(fields, text) if text and not in_done else ""
    if why:
        return "decision", why
    if _places.operator_stopped(predecessor):
        return "operator_stop", "an operator stop is on record for the room it would continue"
    # the projects root lets a file-kind park (`parked.FILE_KINDS`) see that the task file changed: without it an edit lifted the park for the
    # dispatcher but not here, and the panel refused the dispatch (2026-10-21, pie-js-40-s1)
    return _parked.owner_hold_detail(rows, parks, project, task, _editsig.cleared_used(_config.SNAP_DIR, project, task, (fields or {}).get("cleared_on")),
                                     _config.CANVAS_PROJECT_ROOT, folder=_config.SNAP_DIR, sig=_taskfile.brief_sig(text) if text else "",
                                     continuing=continuing)


def task_hold_why(project, task, fields, in_done, predecessor, parks, rows, text="", parent_done="", continuing=""):
    """The sentence of `task_hold_detail`, "" when nothing holds the task."""
    return task_hold_detail(project, task, fields, in_done, predecessor, parks, rows, text, parent_done, continuing)[1]


def task_hold_refusal(projects, task, replaces="", reviewer=False, operator=False):
    """"" when another room may be opened on `task`, else why not: the task is parked for the owner, its file says `blocked_on:`
    or sits in `done/`, or the operator stopped the room this one would continue (`task_hold_why`). THE check for every heir,
    clean round, findings room and fix round (`dispatch.start_conversation`); the dispatcher asks the same `parked` rule.
    A reviewer or resolver serves a merge and is exempt; `operator` is a person's explicit act (the owner's second room,
    a /new): they may override. A refusal is told once - one log line, the predecessor marked `task_parked: held` so no pass asks
    again - and remembered per task (`HOLD_REFUSALS`) until the task file or the park changes."""
    project = next((p for p in (projects or []) if p), "")
    if reviewer or operator or not task or not project:
        return ""
    key = "%s/%s" % (project, task)
    predecessor = (_records.recall_goal(replaces) or {}) if replaces else {}
    fields, text, in_done = task_file_state(project, task)
    parks = _parked.read_parks(_config.SNAP_DIR)
    why = task_hold_why(project, task, fields, in_done, predecessor, parks,
                        [] if in_done else _parked.load_rows(_config.SNAP_DIR), text, continuing=replaces)
    path = os.path.join(_config.GATE_DIR, HOLD_REFUSALS)
    told = _fs.read_json(path, default={}, want=dict)
    if not why:
        if key in told:
            _fs.update_json(path, lambda store: (store.pop(key, None), store)[1], default={})
        return ""
    taken = _holds.active(_config.SNAP_DIR, project, task)
    by_hand = bool(taken) and why == _holds.sentence(taken)     # a hold by a person lapses: the predecessor is NOT marked parked (that mark would outlive the hold)
    signature = hashlib.sha1(("%s|%s|%s%s" % (text, (parks.get(key) or {}).get("at"), predecessor.get(_places.OPERATOR_STOP),
                                              "|held %s" % taken.get("since") if by_hand else "")).encode("utf-8", "replace")).hexdigest()
    if told.get(key) == signature:
        return why
    _common.log("gate:", "%s: no further room - %s" % (key, why))
    if replaces and not by_hand and not why.startswith("room "):    # "room X's branch ...": that hold IS the predecessor's record, marking it would lift it
        _records.update_goal(replaces, lambda row: row.__setitem__("task_parked", row.get("task_parked") or HELD_MARK))
        try:
            _records.card_record_outcome(replaces, "held", "held", _i18n.t("admission.task_held", why=why[:300]), "bridge")
        except Exception as e:                                   # noqa: BLE001 - the refusal stands whether or not the card was told
            _common.log("gate:", "the card was not told: %s" % str(e)[:80])
    _fs.update_json(path, lambda store: (store.__setitem__(key, signature), store)[1], default={})
    return why


def held_mark_lifted(cid, row):
    """True (and the mark cleared from the record) when room `cid` carries the `task_parked: held` mark `task_hold_refusal` put on it when its heir
    was refused, and nothing holds a room continuing it any more (`task_hold_detail(..., continuing=cid)`). The mark only stops a pass from asking
    again; it must not outlive the hold. 47b80640 (2026-10-23..25): a `check_green_on_base` park refused its heir and marked it; the next install
    stopped that park from holding an approved branch, but the mark stayed, and the reconcile round its merge conflict needed never came. A task
    file that cannot be read lifts nothing."""
    project = next((p for p in list(_records.row_projects(row)) + [(row or {}).get("project")] if p), "")
    task = str((row or {}).get("task") or "")
    if (row or {}).get("task_parked") != HELD_MARK or not project or not task:
        return False
    fields, text, in_done = task_file_state(project, task)
    if fields is None and not in_done:
        return False
    _kind, why = task_hold_detail(project, task, fields, in_done, row, _parked.read_parks(_config.SNAP_DIR),
                                  [] if in_done else _parked.load_rows(_config.SNAP_DIR), text, continuing=cid)
    if why:
        return False

    def clear(fresh):
        if fresh.get("task_parked") == HELD_MARK:
            fresh.pop("task_parked", None)
        return fresh
    _records.update_goal(cid, clear)
    _common.log("gate:", "%s: %s/%s is no longer held for a room continuing it - its held mark is lifted" % (str(cid)[:8], project, task))
    return True


NOT_A_PARK = ("carried", "ready_unmerged", "rejected")    # holds on a NEW room only: a room already working there is the loop's own, not given up on


def parked_hold(projects, task, continuing=""):
    """`(kind, sentence)` when `task` is parked for the owner - a park kind, a cap or an ended ladder (`parked.owner_hold_detail`, the dispatcher's
    own rule, read-only) - or taken by hand (`common.holds`, kind `held`) - else `("", "")`. Not the holds that only refuse a NEW room (`NOT_A_PARK`): a fix round or a review loop goes on there.
    `continuing` is the room asking, so the caps do not count it against itself. The task file is read (the owner's `cleared_on`) only when a
    hold is found, so a task nothing holds costs the record folder and nothing more."""
    project = next((p for p in (projects or []) if p), "")
    if not project or not task:
        return "", ""
    taken = _holds.active(_config.SNAP_DIR, project, task)
    if taken:                         # taken by hand (`common.holds`): no task file to read, no `cleared_on` to ask. The holder's own room (`owner_started`) goes on.
        own = continuing and (_records.recall_goal(continuing) or {}).get("owner_started")
        return ("", "") if own else (_holds.HELD, _holds.sentence(taken))
    parks, rows = _parked.read_parks(_config.SNAP_DIR), _parked.load_rows(_config.SNAP_DIR)

    def held(cleared, sig=""):
        got = _parked.owner_hold_detail(rows, parks, project, task, cleared, root=_config.CANVAS_PROJECT_ROOT, folder=_config.SNAP_DIR, sig=sig, write=False, continuing=continuing, tip_check=True)
        return ("", "") if got[0] in NOT_A_PARK else got
    if not held(None)[0]:
        return "", ""
    fields, text, _in_done = task_file_state(project, task)
    cleared = _editsig.cleared_used(_config.SNAP_DIR, project, task, (fields or {}).get("cleared_on"), write=False)
    return held(cleared, _taskfile.brief_sig(text) if text else "")


def budget_configured():
    """Whether a run budget is configured, as far as this process can know (`budget.configured`: the knob where rig.conf is readable, else the panel's word, else
    the host's flag). False when the budget module is absent. Never raises."""
    try:
        return _budget is not None and bool(_budget.configured())
    except Exception:                                            # noqa: BLE001
        return False


def budget_surely_off():
    """True only when this process KNOWS no run budget is set without asking anyone NOW: the module is absent, or `budget.known_off` - the configuration is
    readable here and the knob is unset (the host), or, in the bridge, the panel's last kept word says off (or its last ask failed and the host's flag does
    not say on). A bridge that has asked nothing yet does not know. A guard that skips the budget's reads in I10 asks this FIRST: no record, tag, lane or
    panel is read when it is True."""
    try:
        return _budget is None or bool(_budget.known_off())
    except Exception:                                            # noqa: BLE001
        return False


def budget_hold(projects, task, lane_free=None, paid=False, readonly=False, next_lane="", task_known_none=False):
    """The run budget's answer, wherever this process runs: where the budget's configuration is readable (the host, a test) `budget_hold_local`; in
    the bridge container, which has no `/etc/rig.conf`, runs dir or spend token, the HOST's answer (`budget.ask_host`: the panel runs the same
    `budget.admit_run`), and a host that does not answer holds a PAID move only. `lane_free` is local-only; a caller that passes it says `paid=True`.

    With no budget configured: "" (I10) - the panel's own answer says so for a task it is asked about, `budget_configured` for the rest. With one, a PAID move is
    held when it cannot be put against a run: no task named and the room's task not KNOWN to be none (`task_known_none`, `room_task_subject`: an owner's chat is
    no run's money - an unreadable record is not known) - `NO_TASK`; a task with no project to read its run under - `NO_PROJECT`. Never raises."""
    try:
        if _budget is None:
            return ""
        project = next((p for p in (projects or []) if p), "")
        if task and project and not _budget.reads_locally():
            # the bridge: the panel is asked whatever the host's flag says, and its answer carries whether a budget is set at all (`budget_on`)
            asked, hold, why = _budget.ask_host(project, task, next_lane=next_lane, paid=paid, readonly=readonly)
            if asked:
                return why if hold else ""
            if paid and _budget.bridge_knows_budget_on():          # no panel to ask and no local read, and the host's flag says a budget is set: money that cannot be judged is not a yes
                _budget._say_budget_once("nochannel", "the run budget cannot be asked (this process has no panel and does not read the budget): a paid move is held")
                return NO_CHANNEL
            return ""
        if not budget_configured():
            return ""                                            # I10: no budget, no hold, nothing read
        if not task:
            return NO_TASK if paid and not task_known_none else ""
        if not project:
            return NO_PROJECT if paid else ""
        return budget_hold_local(projects, task, lane_free=lane_free, paid=paid, readonly=readonly, lane=next_lane)
    except Exception as error:                                   # noqa: BLE001 - the budget is evidence, not the door; but a paid move is not made blind
        return unjudged_hold(error, paid=paid or lane_free is not None)


NO_CHANNEL = "the run budget cannot be judged here (no panel to ask, no budget configuration to read); a paid move is not made blind"
NO_TASK = "the run budget is set and the task of this paid move is not known; it is not made blind"
NO_PROJECT = "the run budget is set and the project of this paid move is not known, so its run cannot be read; it is not made blind"


def _room_tags(cid):
    """Room `cid`'s canvas tags, None when the canvas could not be asked or answered no room (a `null`: unknown, never "no tags")."""
    try:
        conv = _canvas.oh_get("/conversations/" + str(cid))
    except Exception:                                            # noqa: BLE001
        return None
    return dict(conv.get("tags") or {}) if isinstance(conv, dict) else None


def room_task_subject(cid, row=None, tags=None):
    """`(task, projects)`: what the run budget puts a move of the EXISTING room `cid` against. `task` is the task the room's run pays from - its goal record's,
    else the nearest room it continues (`records.room_lineage`), else its canvas `task` tag (`tags` when the caller has them, else read: a panel-dispatched room
    has no record file by design, and `records.recall_goal` gives None inside its tag-retry window); "" when the rig KNOWS the room has none (its record and
    every record of its lineage are read, and its tags are read and name none: an owner's chat); None when it cannot tell (a record or a lineage record that
    cannot be read, tags that cannot be read). `projects` from the record, else the tags. Never raises (None, [] on a failure)."""
    try:
        cid = str(cid or "")
        if not (isinstance(row, dict) and row):
            row = _records.recall_goal(cid) if cid else None
        readable = isinstance(row, dict) and bool(row)
        task, gap, projects = "", False, []
        if readable:
            for _here, record in _records.room_lineage(cid, row):
                if not record:
                    gap = True                                   # a room it continues has no record to read: its task is not known to be none
                    continue
                task = str(record.get("task") or "").strip()
                if task:
                    break
            projects = list(_records.row_projects(row)) + [str(row.get("project") or "")]
        projects = [p for p in projects if p]
        if not task or not projects:
            if tags is None and cid:
                tags = _room_tags(cid)
            if isinstance(tags, dict):
                task = task or str(tags.get("task") or "").strip()
                projects = projects or [p.strip() for p in str(tags.get("projects") or tags.get("project") or "").split(",") if p.strip()]
        projects = list(dict.fromkeys(projects))
        if task:
            return task, projects
        return ("" if readable and not gap and isinstance(tags, dict) else None), projects
    except Exception:                                            # noqa: BLE001 - not proven none is unknown
        return None, []


def room_budget_hold(cid, lane="", row=None, tags=None):
    """The run budget's word on a PAID move of the existing room `cid` (a lane switch onto `lane`): `budget_hold` against the room's task and projects
    (`room_task_subject`). No budget configured: "" (I10). A room whose task is KNOWN to be none is not held; one whose task cannot be told is (`NO_TASK`), and so
    is one whose project cannot be told (`NO_PROJECT`). Never raises."""
    try:
        if budget_surely_off():
            return ""
        task, projects = room_task_subject(cid, row, tags)
        if task == "":
            return ""                                            # known to be none (an owner's chat): no run's money
        return budget_hold(projects, task or "", lane_free=lambda _lane: False, paid=True, next_lane=str(lane or ""))
    except Exception as error:                                   # noqa: BLE001
        return unjudged_hold(error, paid=True)


def room_task_known_none(cid, row=None, tags=None):
    """True only when the rig KNOWS room `cid` has no task (`room_task_subject` says ""). A record, a lineage record or tags that cannot be read are "not known":
    the budget holds a paid move for it. Never raises."""
    return room_task_subject(cid, row, tags)[0] == ""


def unjudged_hold(error, paid=True):
    """The sentence that holds a PAID move whose budget check raised (a free move goes on: ""). With no budget configured as far as this process can know
    (`budget_configured`), nothing is held either (I10). Said once per `budget.TOLD_EVERY_S`. Never raises."""
    try:
        if not paid:
            return ""
        if not budget_configured():
            return ""                                            # the budget is off here, or off as far as the panel or the host's flag told this process (I10)
        _budget._say_budget_once("failure", "the run budget check failed (%s): a paid move is held" % (error.__class__.__name__ if isinstance(error, BaseException) else str(error)[:80]))
        return "the run budget could not be judged (%s); a paid move is not made blind" % (error.__class__.__name__ if isinstance(error, BaseException) else str(error)[:80])
    except Exception:                                            # noqa: BLE001
        return ""


def lane_proven_free(lane):
    """True only when the gateway lists `lane` and every deployment behind it is free (`ladder.lane_is_free`); an unnamed lane or a gateway that cannot be
    read is not proven free."""
    try:
        return bool(lane) and bool(_ladder.lane_is_free(_gateway.litellm_tiers(max_age=60.0), lane))
    except Exception:                                            # noqa: BLE001
        return False


def lane_of_room(cid="", conv=None):
    """The lane room `cid` is on now (the canvas's `agent.llm.model`, base name), "" when it cannot be read. `conv` is the conversation when the caller has it."""
    try:
        if conv is None:
            conv = _canvas.oh_get("/conversations/" + str(cid)) or {}
        return str((((conv.get("agent") or {}).get("llm") or {}).get("model")) or "").split("/")[-1]
    except Exception:                                            # noqa: BLE001
        return ""


def budget_hold_local(projects, task, lane_free=None, paid=False, readonly=False, lane=""):
    """The run budget's answer for a start on `task` (B2): a sentence when no room may open on it now, else "". The same `budget.admit_run` the dispatcher asks
    before its own rooms, so a heir, a fix round, a resume or a queued start never opens a room the budget would have held: the run record is started
    here when none exists, the ledger is read, a run at the ceiling is parked, and a read that did not stand holds a PAID next rung (`ladder.lane_is_free`
    over the gateway's own rows; a lane it cannot tell is paid; `lane_free` overrides the question, e.g. `lambda lane: False` for a rung already known to be
    paid - `lanes.paid_switch_hold`). Unset budget: "" and nothing read (I10). Never raises."""
    try:
        deadline = time.time() + _budget.HOST_READ_DEADLINE_S if _budget is not None else None     # the bridge gives up on the panel after 3 s: it starts BEFORE the task file, the rows and the scope are read
        project = next((p for p in (projects or []) if p), "")
        if _budget is None or not project or not _budget.is_on():
            return ""
        if not task:
            return NO_TASK if paid else ""
        _fields, text, in_done = task_file_state(project, task)
        if in_done:
            return ""
        if not text:
            # a task file that cannot be read says nothing about its run: a move onto a rung known to be PAID is held (money that cannot be
            # read is not a yes, B3); any other start keeps today's behaviour
            return "the run budget is set and the task file could not be read; a paid rung is not taken blind" if paid else ""
        def read_task(proj, name):                                # the budget is per ROOT task: the parent chain's files, read through the canvas shell
            return task_text_any(proj, name)                      # a finished stage's own file too: its `parent:` leads to the root
        run_rows = _parked.load_rows(_config.SNAP_DIR)
        stem = re.split(r"-s\d+(?=-|$)", str(task))[0]               # the family's root, as the splitter names its stages
        prefetch_task_files(project, [task, stem] + sorted({str(r.get("task") or "") for r in run_rows
                                                            if str(project) in _budget._ledger_projects_of(r) and _budget._stage_of(stem, str(r.get("task") or ""))}),
                            deadline=deadline)
        hold, why = _budget.admit_run(project, task, run_rows, text=text, readonly=readonly,
                                      lane_free=lane_free or lane_proven_free, read_task=read_task, lane=str(lane or ""),
                                      deadline=deadline, margin_s=0, records_dir=_config.SNAP_DIR)
        return str(why or "the run budget holds this task") if hold else ""
    except Exception as error:                                   # noqa: BLE001 - the budget is evidence, not the door; but a paid move is not made blind
        return unjudged_hold(error, paid=paid or not lane_proven_free(lane))


def may_start(projects, task, replaces="", reviewer=False, owner=False, grant=True, cid="", operator=False, lane="", budget_task="", serves="", task_known_none=False):
    """(ok, why): may a room on `task` start or resume in `projects` now? THE bridge-side gate: it asks
    `places.admit` against `rooms.max_running`, `rooms.count_reviewers` and the project's own limit.

    `budget_task` is the task whose run pays for the room, when it is not `task` (a reviewer or resolver is no task of its own for the places, but its calls
    are the reviewed room's task's money: `dispatch` passes it).

    `serves` is the room a reviewer or resolver serves, `task_known_none` says the caller already KNOWS the room has no task (`room_task_known_none`): with no task
    named, a paid move is held only when the task is merely not known (an unreadable record), never for a room whose task is known to be none (owner rule).

    `replaces` is the room this one continues (see `places`), `reviewer` marks a reviewer/helper room, `owner` the
    owner's explicit second room on a held task. `grant` keeps the approval for PLACE_GRANT_S, because the canvas shows
    a room running only some time after it was sent its work - a sweep approving four rooms in a row would otherwise
    see empty lanes four times. `grant=False` is a read-only question. A list that cannot be read answers "no": busy
    is the safe side.
    """
    held_why = _quiesce.quiesce_hold_refusal()                   # the window's rig-wide hold: no room of any kind, whoever asks (`common.quiescehold`)
    if held_why:
        return False, held_why
    wanted = [p for p in (projects or []) if p]
    done_why = task_done_refusal(wanted, task, replaces, reviewer)
    if done_why:
        return False, done_why
    if not (reviewer or owner or operator):                      # the owner's starts waiting for a lane go before every resume of the rig's own
        queued_ahead = owner_waiting()
        if queued_ahead:
            return False, _coded(_i18n.t("admission.owner_first", ahead=len(queued_ahead)), "owner_first")
    if not (reviewer or owner or operator):                      # a parked task gets no start or resume, whoever asks (a person's own act may override)
        held_kind, held_why = parked_hold(wanted, task, replaces)
        if held_kind:
            return False, held_why
    if not (owner or operator):                                  # the run's budget, for every room of the rig's own; a read-only question asks it too, but writes nothing
        # the lane the room starts or resumes on decides whether this is a PAID move: the one it is asked to start on, else the room it continues
        # (a resume stays where it is). A reviewer is gated only on a paid lane (its calls are the run's money too); an unreadable lane of a
        # continuation is not proven free.
        lane = str(lane or "") or (lane_of_room(replaces) if replaces else "")
        paid = (not lane_proven_free(lane)) if lane else bool(replaces)
        if paid or not reviewer:
            budget_for, budget_projects, none_known = str(budget_task or task or ""), wanted, bool(task_known_none)
            if not budget_for and not none_known and paid and not budget_surely_off():     # known off (I10): no record, tag or panel is read for it
                # no task named: the room it continues or serves says whose run pays (a fix round of an heir whose own record lacks `task`), or that it is none's
                room = str(replaces or serves or "")
                if room:
                    found, room_projects = room_task_subject(room)
                    budget_for, none_known = str(found or ""), found == ""
                    budget_projects = wanted or room_projects
                else:
                    none_known = True                            # a new room with no task named anywhere (an owner's chat): no run's money
            over_why = budget_hold(budget_projects, budget_for, readonly=not grant, paid=paid, next_lane=lane, task_known_none=none_known)
            if over_why:
                return False, over_why
    try:
        # the canvas and the waiting rounds (a probe each) are read before any lock is taken
        snapshot = (_canvas_rows(), _records.project_policy_all(), [] if (replaces or reviewer or owner) else rounds_waiting())
    except Exception:                                            # noqa: BLE001
        return False, "кімнати не прочитались - місця не відомі"
    if not grant:                                                # a read-only question changes nothing: no lock to hold
        return _decide(wanted, task, replaces, reviewer, owner, grant, cid, snapshot)
    try:
        guard = _GRANTS.lock()
        guard.__enter__()
    except (TimeoutError, OSError):                              # another process holds the gate too long: busy is the safe side
        return False, "ворота зайняті"
    try:
        with _LOCK:
            return _decide(wanted, task, replaces, reviewer, owner, grant, cid, snapshot)
    finally:
        guard.__exit__(None, None, None)


def _decide(wanted, task, replaces, reviewer, owner, grant, cid, snapshot):
    """The check and its grant. With `grant` the caller holds `_GRANTS.lock()` and `_LOCK`; the grants are read here,
    under them, and laid over the canvas rows read before."""
    everyone = _with_grants(snapshot[0], task)
    policy = snapshot[1]
    # A new room waits behind the fix rounds already holding a verdict (`places.admit`, `fix_first`); a continuation,
    # a reviewer and the owner's own start never do, so the records are read only for the rest.
    waiting = snapshot[2]
    refusal = _places.admit(everyone, wanted, task, policy, _settings.get("rooms.max_running"),
                            _settings.get("rooms.count_reviewers"), replaces=replaces, reviewer=reviewer, owner=owner,
                            waiting=waiting)
    if refusal:
        return False, _sentence(refusal)
    if grant and not (reviewer and not _settings.get("rooms.count_reviewers")):
        kept = [g for g in _GRANTS.load() if not (task and g["task"] == task)]
        # `cid` is the room being created, known before the canvas lists it: the grant is that room's own lane, so
        # the canvas row and the grant can never both count (the replaced room is not the lane's holder).
        kept.append({"cid": str(cid or replaces or ""), "own": bool(cid), "task": task or "", "projects": wanted,
                        "until": time.time() + (PLACE_GRANT_S if (task or cid) else TASKLESS_GRANT_S)})
        _GRANTS.save(kept)
    return True, ""


UNREADABLE = "кімната не читається"          # the one refusal that is about the room, not about free places
OPERATOR_STOPPED = "кімнату зупинив оператор - автоматично її не будять"   # ...and the one that is about the operator, not the lanes


def stopped_by_operator(cid):
    """True when the goal record says the operator stopped this room or abandoned its task's other attempt
    (`places.operator_stopped`): no automatic path wakes it. A record that cannot be read is not a stop."""
    try:
        return _places.operator_stopped(_records.recall_goal(str(cid or "")) or {})
    except Exception:                                            # noqa: BLE001
        return False


def may_resume(cid, owner=False, grant=True, operator=False):
    """(ok, why): may the existing room `cid` start working again? A room already running needs nothing.

    `operator=True` is a person's own resume (Telegram's resume and retry buttons): it is not refused for a stop the operator
    made, and, once admitted, it clears that stop. Every other caller is automatic and is refused a stopped room."""
    cid = str(cid or "")
    try:
        conv = _canvas.oh_get("/conversations/" + cid) or {}
    except Exception:                                            # noqa: BLE001
        return False, UNREADABLE
    if str(conv.get("execution_status") or "").lower() in _places.LANE_STATES:
        return True, ""
    if not operator and stopped_by_operator(cid):
        return False, OPERATOR_STOPPED
    if not operator and _loadgov.governor_holds_room(cid):
        return False, _i18n.t("admission.load_held")
    tags = conv.get("tags") or {}
    read = _records.recall_goal(cid)
    row = read or {}
    may, why = _hooks.room_gate(cid, row, tags, operator=operator)    # the card is open, the tree is there (rigcore.gate.tree)
    if not may:
        return False, why
    projects = _records.row_projects(row) or [p for p in str(tags.get("projects") or tags.get("project") or "").split(",") if p]
    # the task of an heir, a fix round or a reviewer is read along the rooms it continues too (`room_task_subject`); a room whose record is read and names none
    # anywhere, and whose tags name none, is a room of no run - one whose record cannot be read is not known to be one
    task = str(row.get("task") or tags.get("task") or "")
    budget_task, none_known = "", False
    if not task and not budget_surely_off():
        found, _projects = room_task_subject(cid, read, tags)
        budget_task, none_known = str(found or ""), found == ""
    ok, why = may_start(projects, task, replaces=cid, budget_task=budget_task,
                        reviewer=bool(tags.get("reviewof")), owner=owner, grant=grant, operator=operator, lane=lane_of_room(conv=conv),
                        task_known_none=none_known)
    if ok and operator and grant:
        _records.clear_operator_stop(cid)
    return ok, why


def worktree_missing_on_disk(path):
    """True only when `path` is a room's checkout `<root>/.worktrees/<id>/<leaf>` as THIS host spells it, the host can see the
    `.worktrees` root, and the checkout has no `.git` link FILE (a `git init` skeleton is a directory). A path outside `.worktrees`, or a host that cannot see the trees at
    all, answers False: unknown is not gone. The panel's read of the same question the bridge asks the canvas shell
    (`git.tree_missing`); `rigcore.gate.tree` and the dispatcher both read it here."""
    text = str(path or "").rstrip("/")
    marker = "/.worktrees/"
    if marker not in text:
        return False
    if not os.path.isdir(text.split(marker, 1)[0] + marker[:-1]):
        return False
    return not os.path.isfile(os.path.join(text, ".git"))


def room_holds_nothing_why(held, tags, project, task, workdir, projects_root):
    """"" while a room may still do something for its task and so holds its project, else why it holds nothing: the one reading
    (`places.holds_nothing_why`) with its three facts read from this host - the room's card (`held` the goal record, `tags` the
    canvas tags), the task file under `<projects_root>/<project>/docs/TASKS/done/`, the room's tree (`workdir`) on disk. The
    dispatcher's project lock and the panel's one-room-per-project admission both ask it, so they agree. A fact this host cannot
    read is not "nothing to do": the room keeps holding."""
    done = bool(project and task) and _taskfile.task_in_done(os.path.join(str(projects_root), project, "docs", "TASKS"), task)
    return _places.holds_nothing_why(held, tags, task_done=done, tree_gone=worktree_missing_on_disk(workdir))


__all__ = ['not_current_attempt', 'owner_waiting', 'lane_free', 'queue_owner_resume', 'lanes_full', 'task_file_remote', 'task_sig_remote', 'TASK_VIEW_TTL_S', 'HELD_MARK', 'held_mark_lifted', 'fix_round_startable', 'worktree_missing_on_disk', 'room_holds_nothing_why', 'PLACE_GRANT_S', 'UNREADABLE', 'OPERATOR_STOPPED', 'stopped_by_operator', 'may_resume', 'may_start', 'rooms', 'task_done_refusal', 'task_file_state', 'task_hold_detail', 'task_hold_why', 'task_hold_refusal', 'HOLD_REFUSALS']
