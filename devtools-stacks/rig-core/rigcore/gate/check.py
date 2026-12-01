"""`rigcore.gate.check` - a task or stage file's own `check:` line, measured by the gate.

rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes. Prose acceptance is the room's claim; a `check:`
(front matter, one command, `&&` between steps) is the rig's own measurement. The gate runs it in the room's tree
on every new head (`check_gate_run`), records the answer on the goal record (`check_green`, `check_head`,
`check_line`, `check_state`), and `merge_allowed` calls `check_gate`: with a `check:` declared the merge needs a
green run of the CURRENT head. A task with no `check:` is untouched - nothing here writes to its record.

A check that cannot run (bad command, no tree, the runner refused) is `unmeasured` with the reason, never green.

`check_expect: runs` (front matter) is for ONE kind of stage, "make the check" (stage 0 of a task the scout found no
runnable check for): its test is red ON PURPOSE, so the gate asks only that the command executed and reported tests
(`rigcore.actions.result`'s `counts.reported`). A red result with a test report is acceptable there; a command that did not run, or ran nothing,
is still red. Every other stage and task keeps "green or no merge".
What each command line means is `rigcore.common.checkplan`, whether it can be measured for the project is `rigcore.common.measure`;
this module only runs the calls and keeps the record. A green check of a stage that CREATED its test is then run once on the
base code (`rigcore.gate.base.fail_to_pass`): green there turns the record red with "the test does not test the change".
"""
import calendar
import re
import threading
import time
from datetime import datetime

from rigcore import common as _common
import rigcore.actions.result as _result
import rigcore.common.waits as _waits
import rigcore.common.cause as _cause
import rigcore.common.checkplan as _plan
import rigcore.common.editsig as _editsig
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.measure as _measure
import rigcore.common.measurement as _measurement
import rigcore.gate.base as _base
import rigcore.gate.basered as _basered
import rigcore.gate.refresh as _refresh
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.prompts as _prompts
import rigcore.common.runverdict as _runverdict
import rigcore.common.settings as _settings
import rigcore.common.taskfile as _taskfile
import rigcore.common.taxonomy as _taxonomy
from rigcore import basebroken as _basebroken
from rigcore import canvas as _canvas
from rigcore import git as _git
from rigcore import notify as _notify
from rigcore import onbase as _onbase
from rigcore import records as _records
from rigcore import serverkit as _serverkit

RESTORE_RETRY_S = _waits.RESTORE_RETRY_S             # a tree that did not come back (or was released again) is re-added after this long, not never
UNMEASURED_RETRY_S = _waits.MEASURE_AGAIN_S         # a runner that could not start is not asked again on every pass for this long
STEP_TIMEOUT_S = 1500
_SLUG_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,120}$")
EXPECT_RUNS = "runs"


def _project_of(row):
    return (_records.row_projects(row) or [""])[0]


def _task_file_body(cid, project, slug):
    """The task file `docs/TASKS/<slug>.md` on the project's working branch; "" when empty, None on a failed read."""
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    script = _taskfile.show_script(_git.base_branch_cmd(root), root, slug + ".md")
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 60}) or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("перевірка:", "%s: файл задачі не прочитався: %s" % (str(cid)[:8], str(e)[:100]))
        return None
    return str(out.get("stdout") or "")


def read_task_check_expect(cid, row):
    """(command, files, expect) from the room's task file on the project's working branch, or (None, None, "") when
    the file could not be read - which is "not known", never "no check". `expect` is `check_expect:` when it is a
    word this gate knows (`runs`, or `measures`: stage 0 of a measurement task), else ""."""
    slug = str((row or {}).get("task") or "").strip()
    project = _project_of(row)
    if not slug or not project or not _SLUG_OK.match(slug):
        return "", [], ""
    body = _task_file_body(cid, project, slug)
    if not (body or "").strip():
        return None, None, ""
    expect = _plan.field(body, "check_expect").strip().lower()
    return (_plan.field(body, "check"), _plan.file_list(_plan.field(body, "files")),
            expect if expect in (EXPECT_RUNS, _measurement.EXPECT_MEASURES) else "")


def read_task_check(cid, row):
    """(command, files) from the room's task file on the project's working branch, or (None, None) when the file
    could not be read - which is "not known", never "no check"."""
    cmd, files, _expect = read_task_check_expect(cid, row)
    return cmd, files


_BRANCH_TASK = re.compile(r"^task/(.+)-[0-9a-f]{8}$")


def _slug_candidates(row, project):
    """The task id the record names, else the one its `task/<project>-<task>-<cid8>` branch names."""
    named = str((row or {}).get("task") or "").strip()
    if named:
        return [named]
    found = _BRANCH_TASK.match(str((row or {}).get("branch") or ""))
    if not found:
        return []
    body = found.group(1)
    proj = re.sub(r"[^a-z0-9]+", "-", str(project or "").lower()).strip("-")[:24]
    out = [body[len(proj) + 1:]] if proj and body.startswith(proj + "-") else []
    return [s for s in out + [body] if s]


def _task_title(body, slug):
    found = re.search(r"^#\s+(.+)$", _taskfile.split(body)[1], re.M)
    return found.group(1).strip() if found else slug


def task_facts(cid, row=None):
    """{task, title, check, acceptance, files} from the room's task file, read once and kept on the record
    (`task_facts`). {} when the room has no task file (a chat task) or it cannot be read now (not kept, so the
    next caller tries again). A record with no `task` (an old fix-round record) is found through its branch.
    rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes."""
    row = row if row is not None else (_records.recall_goal(cid) or {})
    have = row.get("task_facts")
    if isinstance(have, dict) and have.get("task") and have.get("task") == str(row.get("task") or have["task"]):
        return dict(have)                  # kept facts; the read-only gate re-reads `writes` itself (`task_taxonomy`)
    project = _project_of(row)
    if not project:
        return {}
    for slug in _slug_candidates(row, project):
        if not _SLUG_OK.match(slug):
            continue
        body = _task_file_body(cid, project, slug)
        if not (body or "").strip():
            continue
        facts = {"task": slug, "title": _task_title(body, slug), "check": _plan.field(body, "check"),
                 "acceptance": _plan.field(body, "acceptance"), "check_expect": _plan.field(body, "check_expect"),
                 "carried_from": _plan.field(body, "carried_from"), "tools": _plan.field(body, "tools"),
                 "files": _plan.file_list(_plan.field(body, "files")), "new_files": _plan.file_list(_plan.field(body, "new_files"))}
        meta = _taskfile.parse(body)[0] if body.lstrip().startswith("---") else {}
        facts["steps"] = _prompts.text_list((meta or {}).get("steps"))
        facts["assumptions"] = _prompts.text_list((meta or {}).get("assumptions"))
        facts["kind"], facts["writes"], _difficulty = _taxonomy.task_values(meta)      # the shared taxonomy: a task that does not write is a read-only room (`gate.readonly`)

        def keep(fresh):
            fresh["task_facts"] = facts
            if not fresh.get("task"):
                fresh["task"] = slug
            return fresh
        _records.update_goal(cid, keep)
        return dict(facts)
    return {}


def task_taxonomy(cid, row=None):
    """`(kind, writes)` read FRESH from the room's task file on the project's working branch (never the `task_facts` kept on the record, which is read once and
    goes stale when the author changes `writes:` after the room began); None when the file cannot be read now. The read-only gate asks this first and falls back to
    the kept facts only on None."""
    row = row if row is not None else (_records.recall_goal(cid) or {})
    project = _project_of(row)
    if not project:
        return None
    for slug in _slug_candidates(row, project):
        if not _SLUG_OK.match(slug):
            continue
        body = _task_file_body(cid, project, slug)
        if not (body or "").strip():
            continue
        meta = _taskfile.parse(body)[0] if body.lstrip().startswith("---") else {}
        kind, writes, _difficulty = _taxonomy.task_values(meta)
        return kind, writes
    return None


def room_facts(cid, row=None, worktree=None):
    """`task_facts` plus where this room runs them: `app`, `worktree` (its tree key) and the task file's path in
    its tree. `worktree` overrides the key (a heir's is `prompts.WORKTREE_SLOT` until it exists)."""
    row = row if row is not None else (_records.recall_goal(cid) or {})
    facts = task_facts(cid, row)
    if not facts:
        return {}
    project = _project_of(row)
    facts["app"] = _records.project_leaf(project)
    # `dispatch.profile_for` gives a library tree the `lib` profile unless the task file asks for another worker profile.
    facts["library"] = _plan.is_library_room(project, facts.get("tools"))
    facts["worktree"] = worktree if worktree is not None else (str(cid)[:8] if row.get("worktree") else "")
    if worktree is not None:
        facts["taskfile"] = "docs/TASKS/%s.md" % facts["task"]
    else:
        home = ""
        try:
            home = _git.task_home(cid, row)
        except Exception:                                         # noqa: BLE001
            home = ""
        facts["taskfile"] = "%s/docs/TASKS/%s.md" % ((home or "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project))
                                                     .rstrip("/"), facts["task"])
    return facts


def task_block_for(cid, row=None, worktree=None):
    """The task block (TASK / DONE WHEN / FILES / plan file) every successor text starts with. A room with no
    task file gets its own task text, never the stacked fix rounds the objective used to collect."""
    row = row if row is not None else (_records.recall_goal(cid) or {})
    facts = room_facts(cid, row, worktree)
    if facts:
        return _prompts.task_block(facts)
    text = (str(row.get("task_text") or "").strip() or _records.strip_fix_blocks(row.get("objective"))
            or row.get("title") or row.get("task"))
    return _prompts.task_block({"text": text})


def declared_check(cid, row=None):
    """The `check:` command this room's task declares, "" when it declares none. Read once per room and kept on
    the record (`check_cmd`, `check_read`); a failed read is not remembered, so the next pass tries again."""
    row = row if row is not None else (_records.recall_goal(cid) or {})
    if row.get("check_read"):
        return str(row.get("check_cmd") or "")
    cmd, files, expect = read_task_check_expect(cid, row)
    if cmd is None:
        return ""

    def keep(fresh):
        fresh["check_read"] = True
        if cmd:
            fresh["check_cmd"] = cmd
            fresh["check_files"] = files
            if expect:
                fresh["check_expect"] = expect
        return fresh
    _records.update_goal(cid, keep)
    return cmd


def restore_retired_tree(cid, row, head):
    """`room_tree_retired`, after ONE attempt per branch head to bring the tree back with `ensure_task_tree`.

    The design review of 2026-10-04 measured the largest stall after approval: 15 of ~28 approved, unmerged rooms
    had "no green run recorded", and 13 of those 15 were "room retired" - their tree was released before anything
    measured it, and a retired room is never measured. Waiting for the room (or a reviewer start) to re-add the tree
    left them stuck for good; the gate now re-adds it itself, once per head, and measures. "" means measurable.
    """
    retired = _git.room_tree_retired(cid, row)
    if not retired or not row.get("branch"):
        return retired
    # One attempt per head AND per RESTORE_RETRY_S: a single attempt per head left four approved rooms retired for good
    # (measured 2026-10-10: the path held a git-init skeleton again after the one attempt, or the attempt refused and
    # said nothing a card could show). The last refusal is kept as `tree_restore_why`.
    if (row.get("tree_restore_head") == (head or "")
            and time.time() - float(row.get("tree_restore_ts") or 0) < RESTORE_RETRY_S):
        return retired

    def mark(fresh):
        fresh["tree_restore_head"] = head or ""
        fresh["tree_restore_ts"] = time.time()
        return fresh
    _records.update_goal(cid, mark)
    ok, why = _git.ensure_task_tree(_git.task_home(cid, row), _records.row_projects(row), row.get("branch"), task=str(row.get("task") or ""))
    if not ok:
        _common.log("дерево:", "%s: не повернулось для виміру - %s" % (str(cid)[:8], str(why)[:140]))
        _records.update_goal(cid, lambda fresh: dict(fresh, tree_restore_why=str(why)[:200]))
        return "%s (last restore attempt refused: %s)" % (retired, str(why)[:160])
    again = _git.room_tree_retired(cid, row)
    if not again:
        _common.log("дерево:", "%s: дерево повернуте для виміру (гілка %s)" % (str(cid)[:8], row.get("branch")))
    return again


def _note_check_heads(cid, state, cause, head):
    """The heads on which the check named a test that was not found are kept PER TASK (`editsig`, for this version of the file), not per room: "the same
    line on a second distinct head" is then seen across rooms. A measured run (green or red) clears them."""
    row = _records.recall_goal(cid) or {}
    project, task = _project_of(row), str(row.get("task") or "")
    if not project or not task:
        return
    try:
        if state != "unmeasured":
            _editsig.clear_missing_heads(_config.SNAP_DIR, project, task)
        elif cause == _cause.NAMED_TEST_MISSING and head:
            _editsig.note_missing_head(_config.SNAP_DIR, project, task, head)
    except (OSError, ValueError, TimeoutError):
        pass


def _record(cid, cmd, head, state, line, excerpt="", cause="", evidence=None):
    def mark(row):
        now = datetime.utcnow().isoformat()
        row["check_ran"] = cmd
        row["check_state"] = state
        row["check_line"] = line[:300]
        row["check_at"] = now
        if evidence is not None:
            row["check_evidence"] = evidence
        if state == "unmeasured":
            row["check_cause"] = cause or _cause.RIG_UNMEASURED     # a CODE the gate sets where it knows why, never read back from the line
            row.pop("check_green", None)
            row["check_unmeasured_head"] = head or ""
            row["check_unmeasured_ts"] = time.time()
            row["check_head"] = ""
        else:
            row["check_green"] = (state == "green")
            row["check_head"] = head or ""
            row.pop("check_red_cause", None)
            if state == "red" and cause:
                row["check_red_cause"] = cause          # why a red check is red where the gate knows (`cause.LOAD_ERROR`)
            for stale in ("check_unmeasured_head","check_unmeasured_ts", "check_cause"):
                row.pop(stale, None)
        for stale in ("check_f2p", "check_f2p_line", "check_f2p_ts"):          # of an older run: `prove_new_test` re-adds
            row.pop(stale, None)
        if state == "red" and excerpt:
            row["check_excerpt"] = excerpt[:1500]
        else:
            row.pop("check_excerpt", None)
        hist = row.get("check_history") or []
        if isinstance(hist, list) and state != "unmeasured":
            hist.append({"at": now, "head": (head or "")[:12], "green": state == "green", "line": line[:120]})
            row["check_history"] = hist[-12:]
        return row
    _records.update_goal(cid, mark)
    _note_check_heads(cid, state, cause, head)


def _narrowed(step):
    """Whether a plan step names one test (a file, a spec or a filter) rather than a whole suite or a build."""
    return step["tool"] == "run_unit_spec" or _plan.is_e2e_step(step) or bool(step["args"].get("filter") or step["args"].get("spec")
                                                                              or step["args"].get("arg"))


def _crash_unclassified(row, head):
    """A red check recorded before `basered` existed whose output says it died before any test: measured once more on this head, so a failure that is
    the base's is told as that (`check_crash_head` marks the head it was looked at again; a head that moved is looked at again)."""
    return (row.get("check_green") is False and not row.get("base_red") and not row.get("check_red_cause")
            and row.get("check_crash_head") != head and bool(row.get("check_excerpt")) and _result.crashed(row.get("check_excerpt"), 1))


def check_gate_run(cid):
    """Run the room's `check:` against its current head. Returns (green|None, line); (None, "") when the task
    declares no check - and then nothing is written. Cached per head, so a pass over a branch that has not moved
    costs no run."""
    row = _records.recall_goal(cid) or {}
    cmd = declared_check(cid, row)
    if not cmd:
        return None, ""
    row = _records.recall_goal(cid) or row
    project = _project_of(row)
    head = _git.branch_head(cid, project) if project else ""
    if row.get("task_parked") == _cause.PARK_BASE_RED and row.get("base_red"):
        return None, str(row.get("check_line") or "")            # red on the base: not measured again until the park is lifted (`basered`)
    if head and _refresh.refresh_due(row) and _refresh.refresh_branch(cid, row).get("state") == "merged":
        row = _records.recall_goal(cid) or row                   # a refresh that had to wait (the room was working) is due: a new head, measured below
        head = _git.branch_head(cid, project) or head
    if head and row.get("check_head") == head and row.get("check_ran") == cmd and "check_evidence" in row \
            and row.get("check_green") in (True, False) and not _crash_unclassified(row, head):
        if (row["check_green"] and row.get("check_f2p") == _base.UNMEASURED
                and time.time() - float(row.get("check_f2p_ts") or 0) >= UNMEASURED_RETRY_S):
            proved = prove_new_test(cid, cmd, head)              # the base run could not be made last time: ask again
            if proved:
                return False, proved
        return bool(row["check_green"]), str(row.get("check_line") or "")
    if (head and row.get("check_unmeasured_head") == head and row.get("check_ran") == cmd
            and time.time() - float(row.get("check_unmeasured_ts") or 0) < UNMEASURED_RETRY_S):
        return None, str(row.get("check_line") or "")
    return _run_check(cid, row, cmd, project, head)


_BACKGROUND = {}                         # {cid: the thread measuring it}: one background run per room in this process
_BACKGROUND_LOCK = threading.Lock()
BG_KEY = "check_bg"                      # goal record: the background measurement of a head, `{head, at, tries, state}`; state `running`, `done` or `failed`
BG_TRIES = 2                             # starts of a background measurement for one head: after that the head stays unmeasured, nothing waits for it


def background_state(row, head, now=None):
    """`running` (a measurement of `head` was started and is inside its deadline), `done`, `failed` (it raised, or ran past the deadline), or ""
    (none was started for this head). Read from the record, so every process sees it."""
    bg = (row or {}).get(BG_KEY)
    if not isinstance(bg, dict) or not _runverdict.same_head(bg.get("head"), head):
        return ""
    now = time.time() if now is None else now
    if bg.get("state") == "running" and now - float(bg.get("at") or 0) > _waits.EDGE_MEASURE_DEADLINE_S:
        return "failed"
    return str(bg.get("state") or "")


def _stamp_background(cid, head, state, tries=None):
    def put(rec):
        prior = rec.get(BG_KEY) if isinstance(rec.get(BG_KEY), dict) and _runverdict.same_head(rec[BG_KEY].get("head"), head) else {}
        rec[BG_KEY] = {"head": head, "at": time.time(), "tries": int(prior.get("tries") or 0) if tries is None else tries, "state": state}
        return rec
    _records.update_goal(cid, put)


def _measure_thread(cid, head):
    """The measuring thread: wait (up to the edge deadline) while another rig step works on the room - two runs of one room's check never overlap
    (`places.step_in_flight`, as `handover._edge_measure` does) -, run the check once, stamp how it ended. A raise is `failed`, never left `running`."""
    state, started = "done", time.time()
    try:
        while _places.step_in_flight(_records.recall_goal(cid) or {}) and time.time() - started < _waits.EDGE_MEASURE_DEADLINE_S:
            time.sleep(_waits.EDGE_MEASURE_POLL_S)
        check_gate_run(cid)
    except Exception as e:                                       # noqa: BLE001 - not measured: the gate's own pass measures it
        state = "failed"
        _common.log("check:", "%s: the background measurement failed: %s" % (str(cid)[:8], str(e)[:120]))
    finally:
        try:
            _stamp_background(cid, head, state)
        except Exception:                                        # noqa: BLE001
            pass
        with _BACKGROUND_LOCK:
            _BACKGROUND.pop(str(cid), None)


def measure_in_background(cid, head):
    """Start the room's task check on `head` once, off the caller's loop (a daemon thread; `check_gate_run` caches per head). Returns `pending` while one
    runs (started now or earlier) and `unmeasured` when none will: it already ended on this head, or `BG_TRIES` of them failed or ran past the deadline -
    the caller does not wait for a measurement that is not coming."""
    row = _records.recall_goal(cid) or {}
    state = background_state(row, head)
    tries = int((row.get(BG_KEY) or {}).get("tries") or 0) if state else 0
    if state == "running":
        return "pending"
    if state == "done" or (state == "failed" and tries >= BG_TRIES):
        return "unmeasured"
    with _BACKGROUND_LOCK:
        if str(cid) in _BACKGROUND:
            return "pending"
        thread = threading.Thread(target=_measure_thread, args=(cid, head), name="check-%s" % str(cid)[:8], daemon=True)
        _BACKGROUND[str(cid)] = thread
    _stamp_background(cid, head, "running", tries + 1)
    thread.start()
    return "pending"


@_records.rig_step("measurement", ttl_s=4 * (STEP_TIMEOUT_S + 100))   # a check plans a few steps, each bounded by STEP_TIMEOUT_S
def _run_check(cid, row, cmd, project, head, refreshed=False):
    """The measurement itself, stamped on the room's goal record while it runs (`places.step_in_flight`): a pass over a head
    already measured returns before this and writes nothing. `refreshed`: the base was merged into the branch for this very run - once."""
    observations = []

    def record(state, line, excerpt="", cause=""):
        exact = observations and all(step["tested_head"] == head for step in observations) and bool(head)
        verdict = state if exact else _result.UNMEASURED
        if observations and state == _result.UNMEASURED:
            observations[-1]["verdict"] = state
        evidence = {"command": cmd, "requested_head": head or "", "verdict": verdict, "steps": observations}
        _record(cid, cmd, head, state, line, excerpt, cause, evidence=evidence)

    def unmeasured(why, cause=_cause.RIG_UNMEASURED):
        record(_result.UNMEASURED, why, cause=cause)
        _common.log("перевірка:", "%s: не виміряна - %s" % (str(cid)[:8], why[:140]))
        return None, why

    retired = restore_retired_tree(cid, row, head)
    if retired:
        return unmeasured(retired)
    expect = str(row.get("check_expect") or "")
    bad = _measure.unmeasurable(cmd, project, None, expect)      # the one rule the dispatch guard and the scout use
    if bad:
        return unmeasured("команда перевірки не запускається: %s" % bad[1])
    steps, _why = _plan.plan_check(cmd)
    if not row.get("worktree"):
        return unmeasured("у кімнати немає власного дерева - канонічна тека міряла б не її гілку")
    key = str(cid)[:8]
    app = _records.project_leaf(project) if _records.is_library_project(project) else project
    ran_red = False
    reports = expect in (EXPECT_RUNS, _measurement.EXPECT_MEASURES)   # stage 0 of either kind: its job is a command that runs and reports
    for step in steps:
        args = dict(step["args"], app=app, worktree=key, timeout=STEP_TIMEOUT_S)
        reply = _serverkit.sk_call(step["tool"], args, timeout=STEP_TIMEOUT_S + 100)
        res = _result.interpret(reply, step["text"], step["tool"],
                                "serverkit не відповів на %s (інструмента може не бути)" % step["tool"])
        reported_head = (reply or {}).get("tested_head") if isinstance(reply, dict) else None
        tested_head = reported_head if re.fullmatch(r"[0-9a-f]{40}", str(reported_head or "")) else ""
        exact = bool(tested_head) and tested_head == head
        observations.append({"command": step["text"], "tested_head": tested_head, "exit": res["exit"],
                             "verdict": res["state"] if exact else _result.UNMEASURED})
        said = res["said"]
        if res["state"] in (_result.UNREACHABLE, _result.UNMEASURED):
            return unmeasured(res["line"])
        if reported_head is not None and not exact:
            return unmeasured("ServerKit did not verify the requested Git head")
        gone = _result.not_collected(said) if res["state"] in (_result.RED, _result.GREEN) else ""
        if gone:
            # the runner selected no test: the file the check names is not one it collects (its include rule, a mis-named path) - the
            # task's fault, told as that. A stage 0 (the room writes the test) is red with the line, so the room renames it; otherwise unmeasured.
            line = _i18n.t("gate.check.test_not_collected", path=str(step["args"].get("spec") or step["args"].get("filter") or step["text"])[:160])
            if reports:
                record("red", line, res["excerpt"])
                _common.log("check:", "%s: red - %s (%s)" % (str(cid)[:8], line, gone[:60]))
                return False, line
            return unmeasured(line, cause=_cause.NAMED_TEST_MISSING)      # the named test is not one the runner collects: the file is the defect
        if res["state"] == _result.RED and not res["counts"]["reported"]:
            # A check that died before its first test, with the very failure the BASE dies of, is the base's: not a red check of the
            # room (no rejection, no failed round) - not measured, with the base named. kontrl's master held a parse error for 13 days
            # and four rooms looped on edits they were forbidden to make (2026-10-12).
            broken = _basebroken.for_crashed_run(project, said, runner=_onbase.PHP if step["tool"] == "run_phpunit" else "")
            if broken:
                _basered.settle_base_red(cid, row, {"why": "same_on_base", "file": "", "line_no": 0, "line": broken, "failure": broken,
                                          "base_head": _git.branch_head(None, project) or "", "cmd": cmd}, head)
                return unmeasured("база проєкту зламана, не гілка кімнати: %s" % broken[:200], cause=_cause.BASE_RED)
        if res["state"] == _result.RED:
            # red because of the BASE, though the suite-wide base measure did not say so (a file outside the task's FILES that does not
            # parse; the same crash on the base when the check itself is run there): the owner's turn, never a fix round (`basered`)
            found = _basered.classify_base_red(project, said, cmd, _basered.task_files_of(row), branch=str(row.get("branch") or ""))
            if found:
                _basered.settle_base_red(cid, row, found, head)
                return unmeasured(_i18n.t("gate.basered.unmeasured", why=found["line"][:200]), cause=_cause.BASE_RED)
            # a file outside the task's FILES that the base has since repaired: the branch is STALE, so the base is merged into it and the check
            # runs once more on the new head (`refresh`) - a conflict is told and goes to the next fix round's brief, the red stays the room's
            site = None if refreshed else _refresh.stale_site(project, said, _basered.task_files_of(row), str(row.get("branch") or ""))
            if site and _refresh.refresh_branch(cid, row, site, own=("measurement",)).get("state") == "merged":
                fresh = _records.recall_goal(cid) or row
                return _run_check(cid, fresh, cmd, project, _git.branch_head(cid, project) if project else head, refreshed=True)
            if not res["counts"]["reported"]:
                _records.update_goal(cid, lambda r: r.update({"check_crash_head": head or ""}) or r)
        if res["state"] == _result.RED:
            dead = _result.load_error(said) if reports else ""
            if dead:                      # a test that does not load is not a red test: the room is told why
                line = _i18n.t("gate.check.test_not_loaded", why=dead)
                record("red", line, res["excerpt"], cause=_cause.LOAD_ERROR)
                _common.log("check:", "%s: red - %s" % (str(cid)[:8], line))
                return False, line
            if reports and res["counts"]["reported"]:
                ran_red = True            # stage 0: it ran and said so (a test red on purpose, or the numbers the base measures now)
                continue
            line = res["line"]
            if reports:
                line += " - не запустився або не показав жодного тесту (етапу 0 досить, щоб запускався)"
            record("red", line, res["excerpt"])
            _common.log("перевірка:", "%s: червона - %s" % (str(cid)[:8], line))
            return False, line
        if expect == EXPECT_RUNS and not res["counts"]["reported"]:     # a measurement may print a timing, not counts
            line = "`%s`: код 0, але жодного тесту не показано (етапу 0 треба, щоб тест запускався)" % step["text"][:100]
            record("red", line, res["excerpt"])
            return False, line
        # a step that names a test file or a filter and ran NO test (exit 0, "No tests executed", a file that is not there) proved
        # nothing: not measured, never green (daa18ab8: `php artisan test tests/Feature/GlobalSettingsUsageTest.php` on a missing file)
        if _narrowed(step) and not res["counts"]["reported"]:
            # the ONE place the cause is `named_test_missing`: the file is the defect (a test nobody wrote), not the rig. A stage 0 (`runs`,
            # `measures`) names no test to find: its command only has to run.
            return unmeasured("`%s`: код 0, але названий тест не знайдено - жодного тесту не запущено (файл відсутній або фільтр "
                              "нічого не вибирає)" % step["text"][:100],
                              cause=_cause.RIG_UNMEASURED if reports else _cause.NAMED_TEST_MISSING)
    if reports:
        line = "`%s`: запускається і звітує про тести%s (етап 0: червоний очікується)" % (
            cmd[:120], ", тест червоний" if ran_red else "")
        record("green", line)
        _common.log("перевірка:", "%s: запускається (етап 0)" % str(cid)[:8])
        return True, line
    line = "`%s`: зелена (%d виклик%s)" % (cmd[:120], len(steps), "" if len(steps) == 1 else "ів")
    record("green", line)
    _common.log("перевірка:", "%s: зелена" % str(cid)[:8])
    proved = prove_new_test(cid, cmd, head)
    return (False, proved) if proved else (True, line)


def prove_new_test(cid, cmd, head):
    """Fail-to-pass for a green check (`gate.base.fail_to_pass`): "" when nothing is wrong, else the line of a check
    that proves nothing - then the head's record turns red with it, so `check_gate` refuses the merge with that
    sentence and the room is handed it as its fix note. Only a test that PASSES on the base code is a verdict; one
    that could not be run on it is recorded (`check_f2p: unmeasured`) and asked again after `UNMEASURED_RETRY_S`."""
    row = _records.recall_goal(cid) or {}
    state, line = _base.fail_to_pass(cid, row, cmd, row.get("check_files") or [], head)

    if state == _base.PASSES:
        _record(cid, cmd, head, "red", line)                  # before the keep below: a record write clears old f2p fields
        _common.log("перевірка:", "%s: зелена, але %s" % (str(cid)[:8], line))

    def keep(fresh):
        for key in ("check_f2p", "check_f2p_line", "check_f2p_ts"):
            fresh.pop(key, None)
        if state:
            fresh.update(check_f2p=state, check_f2p_line=line[:300], check_f2p_ts=time.time())
        return fresh
    _records.update_goal(cid, keep)
    return line if state == _base.PASSES else ""


def check_gate(cid, row=None):
    """(ok, why) for `merge_allowed`. No declared check: (True, ""). A declared one needs `check_green` True,
    measured on the branch's current head."""
    row = row if row is not None else (_records.recall_goal(cid) or {})
    cmd = str(row.get("check_cmd") or "")
    if not cmd:
        return True, ""
    state = row.get("check_state")
    if state == "unmeasured":
        return False, "перевірка задачі не виміряна: %s" % (str(row.get("check_line") or "")[:160] or "без подробиць")
    if row.get("check_green") is False:
        return False, "перевірка задачі червона: %s" % (str(row.get("check_line") or "")[:160] or cmd[:120])
    if row.get("check_green") is not True:
        return False, "перевірка задачі ще не запускалась: %s" % cmd[:120]
    # The one rule (`common.runverdict`): a green check counts for the head it measured and no other - a record with no head, or a
    # branch whose head cannot be read, is stale too (it used to read as valid).
    state, why, _files = _runverdict.task_check_verdict(row, _git.branch_head(cid, _project_of(row)))
    if state == _runverdict.STALE:
        if why != _runverdict.MOVED:
            return False, _i18n.t("gate.check.head_unknown")
        return False, "перевірка задачі виміряна на іншій голові - потрібен новий прогін"
    return True, ""


RED_HEADS_BEFORE_REVIEW = 3       # distinct red heads since the last review round after which a reviewer looks anyway


def red_heads_need_review(row):
    """True once the room has pushed RED_HEADS_BEFORE_REVIEW different heads, all red on its check or its suite (`test_history` entries that name
    their head, `review.green_suite`), since the last review round:
    the room is stuck, or the check itself is wrong, and only a reader can tell which - without this, a room whose check can
    never pass would get no review, no rejection and so no rung of the ladder (rigcore.common.ladder)."""
    rounds = (row or {}).get("review_rounds_history") or []
    since = float((rounds[-1] or {}).get("at") or 0) if rounds else 0.0
    heads = set()
    entries = list((row or {}).get("check_history") or [])
    if _settings.get("review.green_suite"):
        entries += [e for e in (row or {}).get("test_history") or [] if isinstance(e, dict)]
    for entry in entries:
        try:                                       # `at` is datetime.utcnow().isoformat(), see check_gate_run
            at = calendar.timegm(time.strptime(str(entry.get("at") or "")[:19], "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            continue
        if at > since and entry.get("green") is False and entry.get("head"):
            heads.add(entry["head"])
    return len(heads) >= RED_HEADS_BEFORE_REVIEW


def red_at_head(row, head):
    """The sentence when the task's own check, or the suite (`review.green_suite`), is red AT `head`, else "". A task with no check, a run
    not measured on this head and a stage 0 (`EXPECT_RUNS`: its check and the suite are red on purpose until the later stages land) are not red
    here; nor is a suite red only where the base is red (the gate records that green, `gate.tests.base_red_line`). Review reads code that
    already passes its own check and suite; a red one goes back to the room (`check_fix_note`, the red-gate round), with no review round spent on
    it - 2026-11-03: 90 of 587 rounds read a red suite and 56 of their approvals could never merge. A room stuck on RED_HEADS_BEFORE_REVIEW red
    heads is read anyway (`red_heads_need_review`)."""
    row = row or {}
    if not head or row.get("check_expect") == EXPECT_RUNS or red_heads_need_review(row):
        return ""
    if row.get("check_cmd") and row.get("check_green") is False and row.get("check_head") == head:
        return "перевірка задачі червона на цій голові (%s) - рев'ю після зеленої" % (
            str(row.get("check_line") or row.get("check_cmd"))[:120])
    if (_settings.get("review.green_suite") and row.get("test_green") is False
            and _runverdict.same_head(row.get("test_head"), head)):
        return _i18n.t("gate.check.suite_red_at_head", line=str(row.get("test_line") or "")[:120])
    return ""


def missing_test_note(row):
    """What a room is told when the test its check names was not found: create it (English: it is read by a model)."""
    return ("The task check names a test that was not found, so nothing was measured: `%s`. %s\nCreate that test in this branch (the file or the name the "
            "check points at) so the check can run; it is measured again on the next head. Do not change the check." % (
                str((row or {}).get("check_cmd") or "")[:200], str((row or {}).get("check_line") or "")[:200]))


def rig_file_unmeasured(project, task, row):
    """(`lifecycle.who_fixes`) a `check_unmeasurable` of a file the rig wrote is no owner card: the finding goes to the dispatcher (`parked.gate_proof_kept`),
    which re-cuts the parent once per (parent brief, base head) like a check that proved nothing on the base. True when the rig took it."""
    import rigcore.onbase as _onbase
    root = _config.projects_root()
    return _parked.gate_proof_kept(_config.SNAP_DIR, root, project, task, row.get("check_line"), _onbase.checkout_head("%s/%s" % (root, project)))


def unmeasured_round(cid, row, head, say, now=None):
    """What follows a check that could not be measured on `head`, by the CAUSE the gate recorded (`check_cause`, `cause.decide_end`): `""` when nothing is
    due. `named_test_missing`: ONE note per head telling the room to create the test (side kind `check`, capped like the others); the same on a SECOND
    head is an owner park (`check_unmeasurable`, tied to the file's version): the task file is the defect. `rig_unmeasured` (a retired tree, a command
    that does not run, no worktree, serverkit unreachable, a broken base): the rig's fault, ONE notice on the card per head, never a fix round, a
    park or a rung. A second head on a file the rig wrote is no card: `"recut"` (`rig_file_unmeasured`). Returns `"note"`, `"park"`, `"recut"`, `"notice"` or `""`. `say(text)` sends to the room."""
    row = row or {}
    if not head or row.get("check_cmd") is None or row.get("check_state") != "unmeasured" or row.get("check_told") == head:
        return ""
    cause = _cause.gate_of(row)
    if cause not in (_cause.NAMED_TEST_MISSING, _cause.RIG_UNMEASURED):
        return ""
    _records.update_goal(cid, lambda fresh: fresh.update({"check_told": head}) or fresh)
    project, task = _project_of(row), str(row.get("task") or "")
    step = _cause.decide_end(_cause.COMMITTED, cause, {"check_heads": len(_editsig.missing_heads_of(_config.SNAP_DIR, project, task)),
                                                          "check_spent": _fixbudget.spent(row, "check")},
                             time.time() if now is None else now)
    if step["action"] == _cause.NOTICE:
        _notify.card_note(cid, _i18n.t("gate.check.rig_unmeasured", why=str(row.get("check_line") or "")[:200]))
        return "notice"
    if step["action"] == _cause.OWNER and rig_file_unmeasured(project, task, row):
        return "recut"
    if step["action"] == _cause.OWNER:
        entry = _editsig.read_sig_store(_config.SNAP_DIR).get(_editsig.sig_key(project, task)) or {}
        _parked.park(_config.SNAP_DIR, project, task, step["park_kind"], "%s: %s" % (step["why"], str(row.get("check_line") or "")[:160]),
                     cid, str(row.get("branch") or ""), sig=_editsig.version_tag(entry))
        return "park"
    if step["action"] == _cause.FIX_ROUND and not _fixbudget.spent(row, "check"):
        def count(fresh):
            _fixbudget.bump(fresh, "check")
            return fresh
        _records.update_goal(cid, count)
        say(missing_test_note(row))
        return "note"
    return ""


def check_fix_note(row):
    """The sentence handed back to a room whose check is red - the check's own output, not a reviewer's opinion."""
    out = str((row or {}).get("check_excerpt") or "").strip()
    return ("Перевірка задачі червона: `%s`. %s%s" % (str((row or {}).get("check_cmd") or "")[:200],
                                                    str((row or {}).get("check_line") or "")[:200],
                                                    ("\n" + out[:900]) if out else ""))


__all__ = ['EXPECT_RUNS', 'BG_KEY', 'BG_TRIES', 'background_state', 'measure_in_background', 'check_fix_note', 'missing_test_note', 'unmeasured_round', 'check_gate', 'check_gate_run', 'declared_check', 'red_at_head', 'red_heads_need_review', 'RED_HEADS_BEFORE_REVIEW', 'read_task_check',
           'prove_new_test', 'read_task_check_expect', 'restore_retired_tree', 'room_facts', 'task_block_for', 'task_facts', 'task_taxonomy']
