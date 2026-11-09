"""`rigcore.common.cause` - what happens next to a task after a room ended without its task file changing, decided by WHY it ended.

Design: docs/research/2026-10-15-retry-by-cause-not-by-timer.md. Pure rules, no I/O (HOST_SAFE): the callers gather the facts
(`rigcore.common.endfacts`) and write what these functions answer. There is no clock in this module except two grace periods that
only say how long the bridge's own look at the tree may take (`LOOK_GRACE_S`) and how long a task may stay unreadable (`UNREAD_PARK_S`).

    classify_end(room_row, goal_row, facts) -> {"kind", "why", "claim", "heads"}
    gate_of(goal_row, head="")              -> the state of the gate, from the `check_*` fields and the review verdict
    decide_end(kind, gate, ledger, now)     -> {"action", "why", "park_kind"}

A room did WORK only through commits it made itself: the bridge's `agent` commits (checkpoints and the look at a finished tree) in
`start_head..`, changing at least one path that is not junk and not a task file. Inherited commits, a best ref the room inherited, the
rig's own commits (hygiene, autofix) and heads that survive only under an `attempt/` tag are not work.
"""

import rigcore.common.refusal as _refusal
import rigcore.common.settings as _settings
import rigcore.common.budgets as _budgets
import rigcore.common.taskconflict as _taskconflict
import rigcore.common.waits as _waits

AGENT_AUTHOR = "agent"                   # the identity the bridge commits a room's tree under (`git.git_commit_task`)
TASKS_DIR = "docs/TASKS/"
WHY_SHOWN = 300                        # the longest reason a card shows (`panel.rooms`, `state.model`, `policy.automerge_hold`): cut at a word, never in one
LOOK_GRACE_S = _waits.LOOK_GRACE_S                  # how long a finished room's tree may stay unlooked-at before the answer is `unknown`
UNREAD_PARK_S = 24 * 3600                # how long a room may stay unreadable (watcher up) before the owner is asked
EMPTIES_PER_SIG = _budgets.EMPTIES_PER_SIG                      # rooms that left nothing, per version of the task file, before the owner is asked
ATTEMPTS_PER_SIG = _budgets.ATTEMPTS_PER_SIG                     # rooms opened per version of the task file
ATTEMPTS_PER_DAY = _budgets.ATTEMPTS_PER_DAY                     # rooms opened per task per day (never lifted by an edit)

COMMITTED, EMPTY, SUPERSEDED, UNKNOWN, DEFERRED = "committed", "empty", "superseded", "unknown", "deferred"
OK, RED, NAMED_TEST_MISSING, RIG_UNMEASURED = "ok", "red", "named_test_missing", "rig_unmeasured"
REVIEW_CHANGES, REVIEW_STALE, MERGE_REFUSED_OTHER, NO_GATE = "review_changes", "review_stale", "merge_refused_other", "none"
SECOND_REVIEW = "second_review"          # a weak approval whose second review is asked or about to be: the rig waits, nobody is asked (`common.refusal`)
NONE, FIX_ROUND, NEXT_RUNG, RETRY_RUNG, OWNER, WAIT_LOOK, REREAD, NOTICE, REREVIEW = (
    "none", "fix_round", "next_rung", "retry_rung", "owner", "wait_look", "reread", "notice", "rereview")
# park kinds this module names (`parked.SIG_KINDS` lifts the first three by an owner edit or a once-used `cleared_on`)
PARK_EMPTY, PARK_CHECK_UNMEASURABLE, PARK_UNREAD = "empty", "check_unmeasurable", "unread"
PARK_RED_GATE_SAME = "red_gate_same"      # the same red gate verdict answered twice and red again: the owner's turn (an owner park, not lifted by a file edit)
PARK_REVIEW_ROUNDS = "review_rounds"      # a record reviewed `REVIEW_ROUNDS_MAX` times with no approval that held: the owner decides (`review.start.rounds_capped`)
PARK_BASE_MOVES = "base_moves"              # three reconcile rounds and the base moved on again: the owner decides (`review.redgate`), one card per room
RED_GATE_BLOCKS = (PARK_RED_GATE_SAME, PARK_BASE_MOVES)    # the blocks a red-gate sweep sets on a room and lifts with its park
PARK_ATTEMPTS, PARK_ATTEMPTS_DAY = "attempts", "attempts_day"
NOFINISH = "nofinish"                      # goal record: a room whose turn ended without finishing, resumed once before it counts (`supervise.nofinish`)
PARK_BASE_RED = "base_red"                 # the task check is red on the BASE too, or dies in a file outside the task's FILES while loading: no room edit turns it green
BASE_RED = "base_red"                      # `check_cause` of such a check: measured, neither the room's fault nor the rig's
GATE_FIX = (RED, REVIEW_CHANGES)           # `review_stale` is not a fix: the rig reviews the new head (`REREVIEW`)
EXPECT_NO_MEASURE = ("runs", "measures")   # `check_expect` values whose job is a command that RUNS: never a "named test missing"
LOAD_ERROR = "load_error"                  # `check_red_cause` of a red check whose test did not even load: a real defect even at stage 0


def is_work_commit(commit, is_junk=None):
    """True when `commit` (`{"sha", "author", "paths"}`) is work of the room: the agent identity, at least one path that is not junk and not
    a task file under `docs/TASKS/`."""
    if str((commit or {}).get("author") or "") != AGENT_AUTHOR:
        return False
    for path in (commit or {}).get("paths") or []:
        path = str(path).replace("\\", "/")
        if path.startswith(TASKS_DIR) or (is_junk is not None and is_junk(path)):
            continue
        return True
    return False


def _works(commits, is_junk):
    return any(is_work_commit(c, is_junk) for c in commits or [])


def nofinish_waits(goal, now):
    """True while the goal record says the room ended without finishing (`NOFINISH`, written by `supervise.nofinish`) and its one resume is
    not spent - for at most `LOOK_GRACE_S` after it was seen. Such a room is not judged yet: the `empty` park and the attempts cap skip it."""
    seen = (goal or {}).get(NOFINISH) or {}
    if not isinstance(seen, dict) or not seen or seen.get("resumed"):
        return False
    return not now or float(now) - float(seen.get("at") or 0) < LOOK_GRACE_S


def classify_end(room_row, goal_row, facts):
    """`{"kind", "why", "claim", "heads"}` for a finished room whose task file did not change.

    `facts` (all gathered by the caller, none read here): `now`, `ended_at` (epoch), `pending` (the bridge's look at the tree is not
    recorded yet: `records.work_pending(row, branch, ended_at, grace=None)`), `branch_exists` (True/False/None), `start_head` (the goal
    record's), `commits` (the commits in `start_head..<tip>`, each `{"sha", "author", "paths"}`; None when unreadable), `tip_ahead` (commits of the
    branch over the base: the old evidence, for a room without a `start_head`), `heads` (`[{"sha", "commits", "attempt_only"}]`: the
    heads the look and the checkpoints recorded and the best ref, with their commits inside `start_head..` and whether they are reachable
    only from an `attempt/` tag) and `is_junk` (a callable on a path)."""
    goal = goal_row or {}
    claim = " ".join(str((goal.get("outcome_note") or (room_row or {}).get("outcome_note") or "")).split())[:300]
    heads = [str(h.get("sha") or "")[:12] for h in facts.get("heads") or [] if h.get("sha")]

    def out(kind, why):
        return {"kind": kind, "why": why, "claim": claim, "heads": heads}
    now = float(facts.get("now") or 0)
    ended = float(facts.get("ended_at") or 0)
    if nofinish_waits(goal, now):
        return out(DEFERRED, "the room ended without finishing its task: the rig resumes it once before it counts")
    if facts.get("pending"):
        if not ended or now - ended < LOOK_GRACE_S:
            return out(DEFERRED, "the bridge has not yet looked at what the room left in its tree")
        return out(UNKNOWN, "the bridge's look at the tree is still unrecorded or unreadable after %d h" % (LOOK_GRACE_S // 3600))
    is_junk = facts.get("is_junk")
    start = str(facts.get("start_head") or "")
    commits = facts.get("commits")
    if _works(commits, is_junk) or any(_works(h.get("commits"), is_junk) and not h.get("attempt_only") for h in facts.get("heads") or []):
        return out(COMMITTED, "the room made commits of its own that change non-junk files")
    listed = facts.get("heads") or []
    if listed and all(h.get("attempt_only") for h in listed):
        return out(SUPERSEDED, "its heads survive only under an attempt tag: the owner threw the work away")
    look = str(goal.get("left_work_state") or "")
    clean = look in ("clean", "committed")
    if facts.get("branch_exists") is False:
        return out(EMPTY, "the branch does not exist and the look found a clean tree") if look == "clean" else \
            out(UNKNOWN, "the branch does not exist and no clean look was recorded")
    if not start:
        if facts.get("tip_ahead") == 0 and look == "clean":
            return out(EMPTY, "no start head on record; the branch holds nothing over the base and the look found a clean tree")
        return out(UNKNOWN, "no start head on record, so inherited commits cannot be told from the room's own")
    if commits is None:
        return out(UNKNOWN, "the commits since the start head could not be read")
    if clean:
        return out(EMPTY, "no commit of the room's own since its start, and the look at the tree found it clean")
    return out(UNKNOWN, "no look at the tree is recorded")


def gate_of(goal_row, head=""):
    """The gate of a room's work as one of `ok | red | named_test_missing | rig_unmeasured | review_changes | review_stale |
    merge_refused_other | none`, from the goal record's `check_*` fields, review verdict and gate code. NEVER from the `merge_why` sentence (a human
    line that words a consumer check "unverified" too). `head`: the branch head now, when the caller knows it (a review of an older head is stale)."""
    row = goal_row or {}
    verdict = str(row.get("review_verdict") or "")
    expect = str(row.get("check_expect") or "")
    cmd = str(row.get("check_cmd") or "")
    state = str(row.get("check_state") or "")
    if cmd and row.get("check_green") is False:           # a stage 0 (`runs`) that does not run is red too: its one job is a command that runs
        return RED
    if verdict in ("changes", "diagnosis"):
        return REVIEW_CHANGES
    if head and verdict == "ok" and str(row.get("review_head") or "") and str(row.get("review_head")) != head:
        return REVIEW_STALE
    if cmd and state == "unmeasured":
        return NAMED_TEST_MISSING if (row.get("check_cause") == NAMED_TEST_MISSING and expect not in EXPECT_NO_MEASURE) else RIG_UNMEASURED
    check_ok = not cmd or row.get("check_green") is True or expect == "runs"
    if row.get("merge_ok") is False and check_ok and verdict == "ok":
        return _refusal.refusal_gate(row, head)          # by the gate's code (`merge_code`): red / review_stale / rig_unmeasured / merge_refused_other / none
    blocked = row.get("automerge_blocked")
    if (check_ok and verdict == "ok" and row.get("merge_ok") is True and isinstance(blocked, dict) and blocked.get("why")
            and (not head or str(head).startswith(str(blocked.get("key") or "?").split(":")[0]))):
        return MERGE_REFUSED_OTHER      # the gate is open, auto-merge keeps refusing for a standing reason: nobody else will act, the owner does
    if check_ok and (row.get("merge_ok") is True or verdict == "ok"):
        return OK
    return NO_GATE


def empty_reason(rooms):
    """The sentence of a park for rooms that left nothing (`rooms`: `editsig.empties_of`, oldest first): which rooms, and what the last one CLAIMED against
    what the tree held."""
    ids = ", ".join(str(r.get("cid") or "?") for r in rooms)
    claim = " ".join(str((rooms[-1] if rooms else {}).get("claim") or "").split())[:120]
    return "room%s %s left nothing in the tree (the look found it clean)%s" % ("s" if len(rooms) > 1 else "", ids or "?",
                                                                            ("; the last one claimed: %s" % claim) if claim else "")


def _step(action, why, park_kind=""):
    return {"action": action, "why": why, "park_kind": park_kind}


def decide_end(kind, gate, ledger, now=0.0):
    """What happens next - `{"action", "why", "park_kind"}` - for a room of `kind` (`classify_end`) at `gate` (`gate_of`).

    `ledger`: `empties` (rooms that left nothing for this version of the file, INCLUDING this one), `version_rooms` and `day_rooms`
    (rooms opened), `top_rung` (the room ran on the top rung), `collapsed` (`code` and `strong` resolve to the same links), `fix_spent` (the
    review fix budget is used up), `branch_ahead` (commits the room's branch holds over the base: an `empty` room on such a branch is judged as
    `committed`, by the branch's gate), `check_heads` (distinct heads that ended on `named_test_missing`), `watcher_up`, `unknown_since` and
    `paused_s` (how long it has been unreadable, and for how long the clock stood still), `caps_by_hold` (the room caps are the rig's wait, counted by
    `parked._cap_hold`: this answers none of them)."""
    led = ledger or {}
    if kind == DEFERRED:
        return _step(WAIT_LOOK, "the bridge has not looked yet")
    if kind == SUPERSEDED:
        return _step(NONE, "the owner threw this work away")
    if kind == EMPTY and int(led.get("branch_ahead") or 0) > 0:
        kind = COMMITTED                 # the room added nothing, but the branch it continued holds work over the base: that work's gate decides, never an `empty` park
    if kind == UNKNOWN:
        if not led.get("watcher_up", True):
            return _step(NOTICE, "the bridge's watcher is not running: nothing can be read, the clock stands still")
        since = led.get("unknown_since")
        waited = float(now or 0) - float(now if since is None else since) - float(led.get("paused_s") or 0)       # 0 is "before marks were dated": ancient, not now
        if waited >= UNREAD_PARK_S:
            return _step(OWNER, "what the room left could not be read for %d h" % (UNREAD_PARK_S // 3600), PARK_UNREAD)
        return _step(REREAD, "what the room left could not be read yet")
    if kind == COMMITTED:
        if gate == REVIEW_STALE:
            return _step(REREVIEW, "the review approved another head than the branch has: the rig reviews the new head")
        if gate in GATE_FIX:
            step = _step(NEXT_RUNG if led.get("fix_spent") else FIX_ROUND, "the gate is %s" % gate)
        elif gate == NAMED_TEST_MISSING:
            if int(led.get("check_heads") or 0) >= 2 or led.get("check_spent"):
                return _step(OWNER, "the named test of the check was not found on two different heads (or the notes are spent): the file is the defect",
                               PARK_CHECK_UNMEASURABLE)
            step = _step(FIX_ROUND, "the named test of the check was not found: the room is told to create it")
        elif gate == RIG_UNMEASURED:
            return _step(NOTICE, "the check could not be run (the rig's fault): measured again next tick")
        elif gate == SECOND_REVIEW:
            return _step(NONE, "a second review of the approved head is running or about to be asked: nobody is asked")
        elif gate == MERGE_REFUSED_OTHER:
            return _step(OWNER, "the merge was refused for a reason the owner decides")
        else:
            return _step(NONE, "the work waits for the owner's merge" if gate == OK else "no gate result yet")
    elif kind == EMPTY:
        if led.get("collapsed"):
            return _step(OWNER, "the code and strong lanes resolve to the same links, a retry would be the same attempt", PARK_EMPTY)
        if led.get("top_rung") or int(led.get("empties") or 0) >= EMPTIES_PER_SIG:
            return _step(OWNER, "the room left nothing again" if not led.get("top_rung") else "the room left nothing on the top rung", PARK_EMPTY)
        step = _step(RETRY_RUNG, "the room left nothing: one retry on the next rung")
    else:
        return _step(NONE, "unknown kind")
    if led.get("caps_by_hold"):
        return step                      # the caps are counted once, by `parked._cap_hold` (over the rooms that worked), as the rig's wait - never an owner park here
    if int(led.get("version_rooms") or 0) >= ATTEMPTS_PER_SIG:
        return _step(OWNER, "%d rooms were opened for this version of the file" % ATTEMPTS_PER_SIG, PARK_ATTEMPTS)
    if int(led.get("day_rooms") or 0) >= ATTEMPTS_PER_DAY:
        return _step(OWNER, "%d rooms were opened for this task today" % ATTEMPTS_PER_DAY, PARK_ATTEMPTS_DAY)
    return step


def conflict_in_hand(entry):
    """True when a merge conflict the merge recorded (`conflicts[project]`, `merge.finish`) is somebody's now: a resolver room works on it (`pending`
    WITH its `rcid`) or its proposed patch waits for the owner's apply (`proposed`). A `pending` entry with no resolver is not: the resolver never
    started (2e79ccc0, 2026-10-24: "a reviewer without a tree of its own" - the entry stayed `pending` and every merge press answered "the resolver
    is still working", for nobody); nor is `unstarted`, `blocked` (the resolver gave up) or `rejected` (the owner refused its patch)."""
    entry = entry if isinstance(entry, dict) else {}
    return entry.get("state") == "proposed" or (entry.get("state") == "pending" and bool(entry.get("rcid")))


def open_merge_conflicts(row):
    """`[(project, entry)]`: the merge conflicts on the record that belong to a branch head the gate measured last (`check_head`, `test_head`, or
    `test_unmeasured_head` - the full run is not measured on a branch that does not merge into its target, `gate.landing`) and that nobody has in
    hand (`conflict_in_hand`) - what a reconcile round answers. Keyed `<branch short head>:<base short head>`. Not a conflict of task files only, nor one
    on a task already done on the base (`taskconflict.mechanical`): the merge takes the base's copy of a task file, and a done task is closed as done."""
    heads = [str(row.get(k) or "") for k in ("check_head", "test_head", "test_unmeasured_head") if row.get(k)]
    out = []
    for project, entry in sorted((row.get("conflicts") or {}).items()) if isinstance(row.get("conflicts"), dict) else []:
        short = str((entry or {}).get("key") or "").split(":")[0]
        if (len(short) >= 7 and any(h.startswith(short) for h in heads) and (entry or {}).get("files") and not conflict_in_hand(entry)
                and not _taskconflict.mechanical(entry, str(row.get("task") or ""))):
            out.append((project, entry))
    return out


def conflict_key(files, base_head):
    """The identity of a conflict with the base (`red_gate_reason`'s `base` items, `review.redgate.red_gate_signature`): the conflicting files AND the
    base head they conflicted against - a base that moved is a new failure, never "the same" one."""
    return "%s@%s" % (",".join(sorted(str(f) for f in files or ())), str(base_head or "")[:12])


def red_gate_reason(goal_row):
    """The room's own red gate while its review is ok or absent, as `[(source, line, excerpt), ...]` - empty when there is nothing to fix; a `base` item carries a fourth part, its `conflict_key`.

    `source` is `validate` (the pre-merge validate_code FAIL on the room's files), `check` (the task's own check is red), `run` (the last
    test run is red) or `base` (the base does not merge into the branch: a refresh, or the merge itself, found the conflict - `open_merge_conflicts`). Read from the goal record's fields, as `gate_of` and `refusal_gate` read them. Never listed: a review that asks for
    changes (the review's own fix round), a check the rig could not measure (`RIG_UNMEASURED`, `NAMED_TEST_MISSING`: a notice and the task file's
    own rule), a base that does not load or is red (not the room's fault) and a stage-0 check (`EXPECT_NO_MEASURE`: red by design until the
    later stages land) - except a stage-0 check whose test does not load (`LOAD_ERROR`), which is a real defect."""
    row = goal_row or {}
    if str(row.get("review_verdict") or "") in ("changes", "diagnosis"):
        return []
    out = []
    if row.get("validate_ok") is False and not row.get("validate_overruled"):
        out.append(("validate", str(row.get("validate_line") or ""), str(row.get("validate_excerpt") or "")))
    expect = str(row.get("check_expect") or "")
    by_design = expect in EXPECT_NO_MEASURE and row.get("check_red_cause") != LOAD_ERROR
    if row.get("check_cmd") and row.get("check_green") is False and not by_design and not row.get("check_base_broken") and not row.get("base_red"):
        out.append(("check", str(row.get("check_line") or ""), str(row.get("check_excerpt") or "")))
        refresh = row.get("base_refresh") if isinstance(row.get("base_refresh"), dict) else {}
        if (refresh.get("state") in ("conflict", "marked") and refresh.get("files") and refresh.get("head") == row.get("check_head")
                and _taskconflict.kind(refresh["files"], str(row.get("task") or "")) != _taskconflict.TASK_FILES):
            # the base's repair conflicts with the stale branch (`conflict`: nothing merged; `marked`: the rig left the merge open in the room's tree): the files go into the brief
            # (only task files: the next refresh takes the base's copy of them, no room is asked)
            out.append(("base", "the base %s does not merge into your branch, it conflicts in: %s" % (str(refresh.get("base_head") or "")[:12],
                                                                                                 ", ".join(refresh["files"])[:300]),
                        "\n".join(refresh["files"]), conflict_key(refresh["files"], refresh.get("base_head"))))
    elif (row.get("test_green") is False and not row.get("test_base_broken") and expect not in EXPECT_NO_MEASURE
          and (not row.get("check_cmd") or (row.get("check_green") is True and _settings.get("review.green_suite")))):
        # a green task check over a red suite is red too (`review.green_suite`): no review starts on it (`gate.check.red_at_head`), so the run goes back
        # to the room here - else such a room had neither a review nor a fix round (31 `done` rooms over a red suite, 2026-11-03)
        out.append(("run", str(row.get("test_line") or ""), str(row.get("test_fail_excerpt") or "")))
    for project, entry in open_merge_conflicts(row):
        if any(o[0] == "base" for o in out):
            break
        # the MERGE found the conflict (an approved branch, an overruled review: no red check above): the same reconcile round as any conflicting
        # branch, bounded by the same budget - else nobody acts while the resolver is missing (2e79ccc0)
        files = [str(f) for f in entry["files"]]
        base_head = str(entry.get("key") or "").partition(":")[2]
        out.append(("base", "%s: the branch does not merge into the base %s, it conflicts in: %s" % (project, base_head[:12], ", ".join(files)[:300]),
                    "\n".join(files), conflict_key(files, base_head)))
    return out


# ------------------------------------------------------------------------------------------- who fixes a hold (task lifecycle plan D1)
#
# Every hold that stops a task - a park, a cap, a hold at the queue door or before dispatch - has ONE next actor, read from the evidence the rig stored
# (who wrote the task file, the parent it was cut from, the re-cut record, the conflict key, the base head, the runner): the owner (one card), the
# splitter (a re-cut of the stage's parent, or of the task's own split), a wait of the rig's (keyed on what would change the answer) or done (close the
# task). Owner rules: a rig or environment cause is never the owner's card; a defect in a file the owner wrote is one card.
FIX_OWNER, FIX_RECUT, FIX_WAIT, FIX_DONE = "owner", "recut", "wait", "done"
FIX_ACTORS = (FIX_OWNER, FIX_RECUT, FIX_WAIT, FIX_DONE)
# holds of a check the rig judged before any room: the task FILE's defect (its check proves nothing, or is not ready for the queue)
FILE_DEFECTS = ("check_base_unmeasured", PARK_CHECK_UNMEASURABLE, "not_ready")
# holds whose answer only the runner, the base or the rig's own tools change: a wait keyed on them
RUNNER_WAITS = ("check_no_runner", "check_verb_refused", "check_runner_absent", "rig_gap", "check_measure_failed", "check_measuring_on_base")
BASE_WAITS = ("check_base_unrunnable", "base_broken", PARK_BASE_RED)
ROOM_ENDS = (PARK_EMPTY, "rejected", "same_red", "same_blocker", "heir_cap")    # the task's rooms ended without a result


def who_fixes(kind, facts=None):
    """`{"actor", "key", "why"}`: who acts next on a hold of `kind` (a park kind, an `owner_hold_detail` kind or a dispatcher hold code). `actor` is one of
    `FIX_ACTORS`, "" for no hold or a task a person took by hand. `facts` (gathered by `parked.hold_fix`, none read here): `rig` (the rig wrote the task
    file: `taskfile.is_rig_written`), `stage` (a stage whose parent says it was split: the splitter can re-cut it), `recut` (`parked.recut_state` of a
    burned stage of a stage: `due` / `used` / ""), `unreadable` (a split that got no readable plan), `conflict` (the same red gate is a base conflict),
    and the keys' parts `sig` (the file), `base` (the base head), `version` (the rig's) and `cid`. Pure: the same evidence gives the same answer."""
    f = facts or {}
    rig = bool(f.get("rig"))

    def out(actor, key, why):
        return {"actor": actor, "key": key, "why": why}
    base, sig, version = str(f.get("base") or "")[:12], str(f.get("sig") or "")[:16], str(f.get("version") or "")[:12]
    if not kind or kind == "held":
        return out("", "", "")
    if kind == "ready_unmerged":
        return out(FIX_OWNER, "merge", "a green, approved branch waits for the owner's merge")
    if kind == "carried":
        return out(FIX_WAIT, "carry:%s" % f.get("cid", ""), "a stage-0 branch waits for the last stage that carries it")
    if kind == "check_green_on_base":
        return (out(FIX_DONE, "base:%s" % base, "the rig wrote the file and its check is green on the base: the task is done") if rig else
                out(FIX_OWNER, "file:%s" % sig, "the owner's check is green on the base before any work: done, or it proves nothing"))
    if kind in FILE_DEFECTS:
        if not rig:
            return out(FIX_OWNER, "file:%s" % sig, "the owner's file is the defect: one card")
        if f.get("stage"):
            return out(FIX_RECUT, "proof:%s@%s" % (sig, base), "a stage the rig wrote: its parent is re-cut with the finding")
        return out(FIX_WAIT, "base:%s" % base, "a file the rig wrote and the splitter cannot re-cut: measured once per base head")
    if kind in RUNNER_WAITS:
        return out(FIX_WAIT, "runner:%s" % version, "the rig cannot measure the check yet (runner, verb or measurement job)")
    if kind in BASE_WAITS:
        return out(FIX_WAIT, "base:%s" % base, "the base is red or does not load before any work: the next base head decides")
    if kind == "split_person":
        if f.get("unreadable"):
            return out(FIX_WAIT, "planner:%s" % version, "no lane gave a readable plan: the planner is the rig's")
        return out(FIX_RECUT, "split:%s@%s" % (sig, version), "the rules refused the plan's form: mended and cut again, never a person")
    if kind == "ladder":
        if f.get("recut") == "due":
            return out(FIX_RECUT, "recut:%s" % sig, "a burned stage of a stage: its parent is re-cut once")
        return out(FIX_OWNER, "brief:%s" % sig, "the stage burned again after its parent's one re-cut (or cannot be cut)")
    if kind in ROOM_ENDS:
        if rig and f.get("recut") == "due":
            return out(FIX_RECUT, "recut:%s" % sig, "the rig's stage: its parent is re-cut once")
        if kind == PARK_EMPTY:           # a room that left nothing is the lanes' (the independent review: 0 of 8 the task's), never the owner's card
            return out(FIX_WAIT, "lanes:%s" % version, "rooms left nothing: the rig's lanes, asked again when the rig changes")
        return out(FIX_OWNER, "brief:%s" % sig, "the task's rooms ended without a result")
    if kind == PARK_RED_GATE_SAME:
        if f.get("conflict"):
            return out(FIX_WAIT, "conflict:%s" % base, "the same red gate is a conflict with a moving base: the room's reconcile round")
        return out(FIX_OWNER, "gate", "the same red gate after a fix round")
    if kind == PARK_UNREAD:
        return out(FIX_WAIT, "look:%s" % f.get("cid", ""), "the bridge never recorded its look at the room's tree: the rig's")
    if kind in (PARK_ATTEMPTS, PARK_ATTEMPTS_DAY):
        return out(FIX_WAIT, "cap:%s" % kind, "a cap on rooms is a counter of the rig's")
    return out(FIX_OWNER, kind, "the owner decides")


__all__ = ["FIX_ACTORS", "FIX_DONE", "FIX_OWNER", "FIX_RECUT", "FIX_WAIT", "FILE_DEFECTS", "RUNNER_WAITS", "BASE_WAITS", "ROOM_ENDS", "who_fixes",
           "AGENT_AUTHOR","ATTEMPTS_PER_DAY", "ATTEMPTS_PER_SIG", "COMMITTED", "DEFERRED", "EMPTIES_PER_SIG", "EMPTY", "FIX_ROUND", "GATE_FIX",
           "LOAD_ERROR", "LOOK_GRACE_S", "MERGE_REFUSED_OTHER", "NAMED_TEST_MISSING", "NEXT_RUNG", "NO_GATE", "NOFINISH", "NONE", "NOTICE", "nofinish_waits", "OK", "OWNER", "REREVIEW", "SECOND_REVIEW", "PARK_ATTEMPTS",
           "PARK_ATTEMPTS_DAY", "PARK_BASE_MOVES", "PARK_REVIEW_ROUNDS", "PARK_BASE_RED", "RED_GATE_BLOCKS", "BASE_RED", "PARK_CHECK_UNMEASURABLE", "PARK_EMPTY", "PARK_RED_GATE_SAME", "PARK_UNREAD", "RED", "REREAD", "RETRY_RUNG", "REVIEW_CHANGES", "REVIEW_STALE",
           "RIG_UNMEASURED", "SUPERSEDED", "UNKNOWN", "UNREAD_PARK_S", "WAIT_LOOK", "classify_end", "conflict_in_hand", "conflict_key", "open_merge_conflicts", "decide_end", "empty_reason", "gate_of",
           "is_work_commit", "red_gate_reason"]
