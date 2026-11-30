"""The registry of "when" clocks: no cause of "what next" may leave a clock behind, and no clock may appear unlisted (docs/research/2026-10-22-every-rule-that-decides-when-work-happens.md, section 9.4 step 1).

The owner, 2026-10-22, on finding that the dispatcher's 24 h same-task cool-off outlived the ladder: «знов різні місця імплементації правил». The structural reason (section 1 of the
inventory): a "when" rule is a constant plus a branch in the module that happens to use it, so every new owner of "what next" adds its own and the old ones stay. This file is the
test the inventory asked for. It holds two things.

  (a) For every way a finished room can end - out of steps, cut by the calls ceiling, empty, rejected, a red gate, unknown, merged, parked, an infra end - what the dispatcher's hold
      logic (`dispatcher.eligibility.same_task_cooloff` over `common.cooloff.cooloff_hold`, fed by `common.cause.decide_end`) answers: "" or ONE NAMED state (a hold code). A clock
      is only one of three named ones (`cooloff`: the short guard, `on_review`, `merge_pending`: somebody else acts, both bounded), and seven days later each of them is "". Every action
      `decide_end` can produce has a row in `ACTION_ANSWER`: a new cause of "what next" fails here until it says what the dispatcher answers for it.
  (b) A table of every time constant (`*_H`, `*_S`, `*_MIN`, `*_SECONDS`, `*_HOURS`, `*_MINUTES`) in `rigcore/` and `host-scripts/`: name, file, the inventory's row id, and a verdict
      (keep / fold / delete). A new one that is not on the list fails; so does an entry whose constant is gone (the list shrinks with the code). The clocks that stay live in
      `rigcore/common/waits.py` and the counts in `rigcore/common/budgets.py`, which list their own entries (`TABLE`) and are checked below.

A change that adds a cause of "what next" names, in its task file, the clocks it retires or says "none"; this test is what checks it.
Tier 1, no network.
"""
# slot-test: reads every source file
import os
import re
import time

import pytest

import conftest
from conftest import REPO_ROOT

PROJECT, TASK = "demo-proj", "t"
CREATED = "2026-10-22T10:00:00Z"
TEXT = "---\nid: %s\nproject: demo-proj\nsource: owner\nseverity: minor\nfiles: a.py\nacceptance: \"it works\"\n---\n# T\n\nDo it.\n"
WEEK_H = 7 * 24.0
NOW_H = 0.1

# Named states that no clock ends: a fact does (the fix round starts or is spent, the owner decides, the gate is measured again).
NO_CLOCK = ("fix_round_pending", "task_parked", "ready_unmerged", "check_rig_unmeasured", "base_red_cooloff")
# The three holds that are a clock: the short guard of a repeat of the same attempt, and somebody else's step (bounded: a review that never comes back must not hold a task).
CLOCKED = ("cooloff", "on_review", "merge_pending")


def room(cid="aaaaaaaa-1", task=TASK, **fields):
    return dict({"_cid": cid, "task": task, "project": PROJECT, "created": CREATED}, **fields)


# ------------------------------------------------------------------------------------------------ (a) what the dispatcher answers for each end

# name -> (the task's rooms, the audit's kind for the newest, the ledger `decide_end` gets, will a fix round start, did the room end badly (the breaker's reading), code now, code a week later)
ENDS = (
    ("steps_out: cut at the step limit, nothing committed",
     [dict(steps_out={"lane": "code", "at": 1.0})], "empty", {"empties": 1, "version_rooms": 1}, True, True, "", ""),
    ("ceiling_cut: cut by the calls ceiling",
     [dict(ceiling_cut=True)], "committed", {}, True, True, "", ""),
    ("empty: the room left nothing, one retry on the next rung",
     [dict()], "empty", {"empties": 1, "version_rooms": 1}, True, True, "", ""),
    ("empty twice: the owner (a park)",
     [dict()], "empty", {"empties": 2, "version_rooms": 2}, True, True, "task_parked", "task_parked"),
    ("rejected, its fix budget spent: the next rung",
     [dict(review_verdict="changes", review_rounds_history=[{"at": "2026-10-22T10:30:00Z", "verdict": "changes"}])], "committed", {"fix_spent": True}, True, True, "", ""),
    ("rejected, its fix round will start: the round comes first",
     [dict(review_verdict="changes", review_rounds_history=[{"at": "2026-10-22T10:30:00Z", "verdict": "changes"}])], "committed", {}, True, True, "fix_round_pending", "fix_round_pending"),
    ("rejected, its fix round will never start: the cause rules go on",
     [dict(review_verdict="changes", review_rounds_history=[{"at": "2026-10-22T10:30:00Z", "verdict": "changes"}])], "committed", {}, False, True, "", ""),
    ("red gate: the room's own fix round comes first",
     [dict(outcome="done", check_cmd="pytest t.py", check_state="red", check_green=False)], "committed", {}, True, False, "fix_round_pending", "fix_round_pending"),
    ("red gate, its fix budget spent: the next rung",
     [dict(outcome="done", check_cmd="pytest t.py", check_state="red", check_green=False)], "committed", {"fix_spent": True}, True, False, "", ""),
    ("red gate whose round will never start",
     [dict(outcome="done", check_cmd="pytest t.py", check_state="red", check_green=False)], "committed", {}, False, False, "", ""),
    ("rig_unmeasured: the check could not be run (the rig's fault), measured again",
     [dict(outcome="done", check_cmd="pytest t.py", check_state="unmeasured")], "committed", {}, True, False, "check_rig_unmeasured", "check_rig_unmeasured"),
    ("unknown: what the room left cannot be read yet - the short guard only",
     [dict()], "unknown", {"watcher_up": True}, True, True, "cooloff", ""),
    ("unknown for a day: the owner is asked (a park)",
     [dict()], "unknown", {"watcher_up": True, "unknown_since": 1.0}, True, True, "task_parked", "task_parked"),
    ("deferred: the bridge's look is pending - the short guard only",
     [dict()], "deferred", {}, True, True, "cooloff", ""),
    ("superseded: the owner threw the work away",
     [dict()], "superseded", {}, True, True, "", ""),
    ("merged / approved: the branch waits for its merge, bounded",
     [dict(outcome="done", merged="yes", review_verdict="ok", review_rounds_history=[{"at": "2026-10-22T11:30:00Z", "verdict": "ok"}])], "committed", {}, True, False, "merge_pending", ""),
    ("merge refused for a reason that is the owner's",
     [dict(outcome="done", review_verdict="ok", merge_ok=True, automerge_blocked={"why": "a standing condition", "key": "h1"})], "committed", {}, True, False, "ready_unmerged", "ready_unmerged"),
    ("parked: the per-day cap of rooms",
     [dict()], "empty", {"empties": 1, "version_rooms": 1, "day_rooms": 4}, True, True, "task_parked", "task_parked"),
    ("parked: the per-version cap of rooms",
     [dict()], "empty", {"empties": 1, "version_rooms": 6}, True, True, "task_parked", "task_parked"),
    ("infra end the audit read as empty: one retry on the next rung",
     [dict(outcome="partial", steps_out_skipped=True)], "empty", {"empties": 1, "version_rooms": 1}, True, True, "", ""),
    ("infra end nobody has read yet: the short guard only",
     [dict(outcome="partial", steps_out_skipped=True)], None, {}, True, True, "cooloff", ""),
    ("partial work nobody reviewed: the short guard only",
     [dict(outcome="partial")], None, {}, True, False, "cooloff", ""),
)


def _world(autodispatch, tmp_path, monkeypatch, rooms, bad, will_start, kind, ledger):
    """The dispatcher over goal records `rooms`, a task file, and the cause rules as the audit would have answered (`decide_end` itself, not a stub)."""
    ad = autodispatch
    glob = ad.same_task_cooloff.__globals__
    cause, taskstate, drooms = glob["_cause"], glob["_taskstate"], glob["_rooms"]
    monkeypatch.setattr(ad, "PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr(ad, "GOAL_DIR", str(tmp_path / "goals"))
    (tmp_path / "goals").mkdir(exist_ok=True)
    monkeypatch.setattr(ad, "run_read", lambda what: rooms if what == "rows" else {})
    monkeypatch.setattr(ad, "room_ended_badly", lambda project, row: (bad, "finished with 0 commits on its branch" if bad else ""))
    monkeypatch.setattr(ad, "cleared_on_of", lambda project, name, row: "")
    monkeypatch.setattr(drooms, "fix_round_will_start", lambda project, task, row: will_start)
    monkeypatch.setattr(taskstate, "cause_step", lambda project, task, row, verdict, now=None:
                        cause.decide_end(str(verdict.get("kind") or ""), cause.gate_of(row or {}), ledger, now or time.time()))
    path = tmp_path / "projects" / PROJECT / "docs" / "TASKS" / (TASK + ".md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(TEXT % TASK, encoding="utf-8")
    judged = {TASK: {"cid": str(rooms[-1]["_cid"])[:8], "kind": kind}} if kind else {}
    return ad, judged


def _answer(ad, judged, ago_h):
    why = ad.same_task_cooloff(PROJECT, TASK, ago_h, {}, judged)
    return (ad.hold_code(why) if why else ""), why


@pytest.mark.parametrize("name, fields, kind, ledger, will_start, bad, now_code, week_code", ENDS, ids=[row[0].split(":")[0] + "-" + str(index) for index, row in enumerate(ENDS)])
def test_a_finished_room_holds_the_dispatcher_by_a_named_state_never_by_a_clock(autodispatch, tmp_path, monkeypatch, name, fields, kind, ledger, will_start, bad, now_code, week_code):
    rooms = [room(**fields[0])]
    ad, judged = _world(autodispatch, tmp_path, monkeypatch, rooms, bad, will_start, kind, ledger)
    code, why = _answer(ad, judged, NOW_H)
    assert code == now_code, "%s: the dispatcher answered %r (%r), the table says %r" % (name, code, why, now_code)
    assert code == "" or code in CLOCKED + NO_CLOCK, "%s: %r is not a named state of the registry; name it, or retire the clock" % (name, code)
    late_code, late_why = _answer(ad, judged, WEEK_H)
    assert late_code == week_code, "%s: a week later the dispatcher answered %r (%r), the table says %r" % (name, late_code, late_why, week_code)
    assert late_code not in CLOCKED, "%s: a clock outlived its bound: %r" % (name, late_why)


def test_every_hold_that_is_a_clock_ends_inside_its_own_bound(autodispatch, tmp_path, monkeypatch):
    """The three clocked holds and their bounds, from the knobs (`TASK_COOLOFF_SAME_RUNG_MIN`, `TASK_REVIEW_WAIT_H`): just under the bound they hold, just over they do not."""
    ad = autodispatch
    guard_h = ad.TASK_COOLOFF_SAME_RUNG_MIN / 60.0
    review_h = ad.TASK_REVIEW_WAIT_H
    bare = ("unknown", {"watcher_up": True}, True, True)
    done = dict(outcome="done", merged="yes", review_verdict="ok", review_rounds_history=[{"at": "2026-10-22T11:30:00Z", "verdict": "ok"}])
    reviewing = dict(outcome="done", review_cid="a4a17dd0-a3f0-46ca-88c4-7ef72dcb390f")
    for fields, (kind, ledger, will_start, bad), code, bound in (({}, bare, "cooloff", guard_h), (done, ("committed", {}, True, False), "merge_pending", review_h),
                                                                 (reviewing, (None, {}, True, False), "on_review", review_h)):
        rooms = [room(**fields)]
        ad, judged = _world(autodispatch, tmp_path, monkeypatch, rooms, bad, will_start, kind, ledger)
        assert _answer(ad, judged, bound * 0.9)[0] == code, (code, "holds inside its bound")
        assert _answer(ad, judged, bound * 1.1)[0] == "", (code, "lets go past its bound")


def _grid(cause):
    """Every (kind, gate, ledger) a finished room can bring to `decide_end`."""
    kinds = (cause.COMMITTED, cause.EMPTY, cause.SUPERSEDED, cause.UNKNOWN, cause.DEFERRED, "a kind nobody named")
    gates = (cause.OK, cause.RED, cause.NAMED_TEST_MISSING, cause.RIG_UNMEASURED, cause.REVIEW_CHANGES, cause.REVIEW_STALE, cause.MERGE_REFUSED_OTHER, cause.NO_GATE, cause.SECOND_REVIEW,
             cause.BASE_RED)
    ledgers = ({}, {"fix_spent": True}, {"collapsed": True}, {"top_rung": True}, {"empties": 1}, {"empties": 2}, {"version_rooms": 6}, {"day_rooms": 4}, {"check_heads": 2}, {"check_spent": True},
               {"watcher_up": False}, {"unknown_since": 1.0}, {"unknown_since": 1.0, "paused_s": 10 ** 9})
    return [(kind, gate, ledger) for kind in kinds for gate in gates for ledger in ledgers]


def test_every_action_the_cause_rules_can_produce_has_a_dispatcher_answer_in_this_table(autodispatch):
    cause = autodispatch.same_task_cooloff.__globals__["_cause"]
    made = set()
    for kind, gate, ledger in _grid(cause):
        step = cause.decide_end(kind, gate, ledger, time.time())
        made.add(step["action"])
        assert step["action"] in ACTION_ANSWER, "decide_end(%r, %r, %r) says %r and this registry has no row for it" % (kind, gate, ledger, step["action"])
        assert step["park_kind"] == "" or step["action"] == cause.OWNER, "a park kind comes with the owner's turn only: %r" % step
    assert made == set(ACTION_ANSWER), "an action in the table that no end produces any more: %s" % sorted(set(ACTION_ANSWER) - made)


# the action -> (a step with a park kind, a will-start flag, code now, code a week later) for a room that ended without an outcome
ACTION_ANSWER = {
    "none": ("", True, "cooloff", ""),
    "wait_look": ("", True, "cooloff", ""),
    "reread": ("", True, "cooloff", ""),
    "notice": ("", True, "cooloff", ""),
    "rereview": ("", True, "cooloff", ""),
    "next_rung": ("", True, "", ""),
    "retry_rung": ("", True, "", ""),
    "fix_round": ("", True, "fix_round_pending", "fix_round_pending"),
    "owner": ("empty", True, "task_parked", "task_parked"),
}


@pytest.mark.parametrize("action", sorted(ACTION_ANSWER))
def test_the_dispatcher_answers_each_action_as_the_table_says(autodispatch, tmp_path, monkeypatch, action):
    park, will_start, now_code, week_code = ACTION_ANSWER[action]
    rooms = [room()]
    ad, judged = _world(autodispatch, tmp_path, monkeypatch, rooms, True, will_start, "empty", {})
    taskstate = ad.same_task_cooloff.__globals__["_taskstate"]
    monkeypatch.setattr(taskstate, "cause_step", lambda project, task, row, verdict, now=None: {"action": action, "why": "a test says so", "park_kind": park})
    assert _answer(ad, judged, NOW_H)[0] == now_code
    assert _answer(ad, judged, WEEK_H)[0] == week_code


def test_an_owner_step_without_a_park_is_the_owners_merge_decision(autodispatch, tmp_path, monkeypatch):
    rooms = [room()]
    ad, judged = _world(autodispatch, tmp_path, monkeypatch, rooms, True, True, "empty", {})
    taskstate = ad.same_task_cooloff.__globals__["_taskstate"]
    monkeypatch.setattr(taskstate, "cause_step", lambda project, task, row, verdict, now=None: {"action": "owner", "why": "a test says so", "park_kind": ""})
    assert _answer(ad, judged, NOW_H)[0] == "ready_unmerged" and _answer(ad, judged, WEEK_H)[0] == "ready_unmerged"


# ------------------------------------------------------------------------------------------------ (b) the table of time constants

# every unit a clock is written in: hours, seconds, minutes, days, milliseconds, and the names that are a duration by what they hold (`_TTL`, `_AGE`)
SUFFIX = r"(?:H|S|MIN|SECONDS|HOURS|MINUTES|D|DAYS|MS|TTL|AGE)"
DEFINITION = re.compile(r"^[ \t]{0,4}([A-Z][A-Z0-9_]*_%s)[ \t]*(?::[^=\n]+)?=(?!=)([^\n]*)" % SUFFIX, re.M)
# a name whose value (or whose default, under an environment override) is read from waits.py or budgets.py is a reader, not a new clock
FROM_THE_TABLE = re.compile(r"\b_(?:waits|budgets)\.")
SCANNED = (("devtools-stacks/rig-core/rigcore", "rigcore"), ("devtools-stacks/host-scripts", "host-scripts"), ("devtools-stacks/app-host-scripts", "app-host-scripts"))
SKIPPED_SUFFIXES = (".md", ".json", ".pyc", ".example", ".png", ".jpg", ".gz", ".timer", ".service")
TABLES = ("rigcore/common/waits.py", "rigcore/common/budgets.py")      # the one home of the clocks and the counts that stay: each entry is named in the file's own TABLE
INVENTORY = os.path.join(REPO_ROOT, "docs", "research", "2026-10-22-every-rule-that-decides-when-work-happens.md")
VERDICTS = ("keep", "fold", "delete")

# (file, inventory row, verdict, "NAME NAME ..."). `plumbing`: a cache, a timeout, a poll period or a cadence of a host job that decides no work (the inventory's section 7 "plumbing, not rules" and
# the infra timers). keep: needed (the row says N, or the clock stays in waits.py); fold: its logic becomes a branch of the one "what next" owner (section 9.3), the constant goes with it;
# delete: section 9.3's delete list, and the change that deletes one removes its line here.
ALLOWED = (
    ("host-scripts/canvas-lane-follow", "D23", "keep", "STALE_MINUTES"),
    ("host-scripts/canvas-lane-follow", "plumbing", "keep", "LIST_RETRY_S"),   # a room list a resume needs is asked again this long later in the same pass (2026-11-03); decides no work
    ("host-scripts/canvas-watch", "P10", "keep", "API_DOWN_MINUTES HANG_MINUTES IDLE_MINUTES MAX_UPTIME_HOURS MIN_RESTART_GAP_HOURS"),
    ("host-scripts/canvas-bash-events-prune", "plumbing", "keep", "KEEP_MIN"),   # how young a bash event file must be to stay; decides no work (was missing from the operator's prune commit)
    ("host-scripts/canvas-workspace-guard", "plumbing", "keep", "COOLDOWN_S"),
    ("host-scripts/goal-watch-run", "P11", "keep", "QUIESCE_STALE_S"),
    ("host-scripts/litellm-usage-push", "plumbing", "keep", "STALE_MIN"),
    ("host-scripts/merge-crosscheck", "plumbing", "keep", "BUDGET_S KNOWN_NO_S MEMO_TTL_S"),   # how long the nightly probe may run, and how long a no is trusted (2026-11-10); decide no work
    ("host-scripts/model-outcomes", "P15", "keep", "SETTLE_HOURS"),
    ("host-scripts/model-watch-notify", "U03", "keep", "STALE_MINUTES"),
    ("host-scripts/rig-backup", "plumbing", "keep", "OFFSITE_SKIP_DAYS OFFSITE_STATUS_HOURS UPLOAD_GRACE_HOURS"),
    ("host-scripts/rig-idle-alarm", "U16", "keep", "QUIET_HOURS REMIND_HOURS"),
    ("host-scripts/rig-mega-mount-guard", "plumbing", "keep", "RENOTIFY_SECONDS"),     # serv1's mount guard, captured into the repo as it ran (design 2026-10-25 s2)
    ("host-scripts/rig-mirror-drift", "plumbing", "keep", "STALE_HOURS"),
    ("host-scripts/rig-nightly-tests", "plumbing", "keep", "LOAD_RETRY_S RETRY_AFTER_S"),   # the nightly full run asks a busy host again after this long; a project not measurable on one commit is not retried for 3 days (2026-11-20); decide no work
    ("host-scripts/rig-opencode", "plumbing", "keep", "CONTEXT_MIN OUTPUT_MIN PROBE_SECONDS"),   # CONTEXT_MIN and OUTPUT_MIN are token sizes (a model's window and output floors), not clocks; PROBE_SECONDS is how long a free model gets to answer one tiny request before it is not routed to (3e0e2da4, 2026-11-21); decide no work
    ("host-scripts/rig-overseer", "U17", "keep", "WINDOW_HOURS"),
    ("host-scripts/rig-stale-holds", "H17", "keep", "DEFAULT_GRACE_H DENY_RECHECK_GRACE_H"),
    ("host-scripts/rig-stale-holds", "U03", "keep", "NOTIFY_REPEAT_S"),
    ("host-scripts/rig-vhost-nfs-guard", "plumbing", "keep", "RENOTIFY_SECONDS"),
    ("host-scripts/rig-worktree-gc", "plumbing", "keep", "BASH_EVENTS_EVERY_S RESTORED_GRACE_S"),
    ("host-scripts/shared-checkout-write-watch", "plumbing", "keep", "LOOKBACK_H SLACK_S"),
    ("rigcore/admission.py", "H08", "keep", "GRANT_LOCK_WAIT_S PLACE_GRANT_S TASKLESS_GRANT_S"),
    ("rigcore/admission.py", "plumbing", "keep", "OWNER_QUEUE_TTL_S OWNER_FIRST_MAX_S"),     # a cache of the panel's owner-start queue, and the age after which a queued owner start stops holding the rig's own resumes
    ("rigcore/admission.py", "plumbing", "keep", "TASK_FILE_STATE_TTL_S"),    # polling budget: how old a task file read (hold and gate readers) may be
    ("rigcore/admission.py", "plumbing", "keep", "PREFETCH_TIMEOUT_S"),    # the bound of the one shell call that reads a task family's files (a caller's deadline cuts it shorter); decides no work
    ("rigcore/admission.py", "plumbing", "keep", "TASK_VIEW_TTL_S"),    # a cache of a task file read through the canvas shell (the bridge has no tree)
    ("rigcore/audit/config.py", "F23", "keep", "WATCHER_STALE_S"),
    ("rigcore/audit/migrate.py", "plumbing", "keep", "EDIT_GRACE_S"),
    ("rigcore/canvas.py", "F31", "keep", "CONFIRM_WAIT_S"),
    ("rigcore/budget.py", "plumbing", "keep", "HOST_ASK_CACHE_S HOST_ASK_FAIL_CACHE_S HOST_ASK_TIMEOUT_S HOST_LAST_ON_KEEP_S HOST_PROBE_FAIL_KEEP_S HOST_READ_DEADLINE_S READ_TIMEOUT_S ROUTE_MAX_DAYS SETTLE_GRACE_S SETTLE_REREAD_S SINCE_SKEW_S TOLD_EVERY_S"),   # the whole bounded spend read of a bridge-side question, the fail-closed log rate, the bridge's question to the panel (timeout, answer and failure cache, a failed ask kept across the host's processes, the panel's last definite "on" that a failed ask then means) and the spend-route read (timeout, clock skew, the log's retention); decide no work
    ("rigcore/canvas.py", "plumbing", "keep", "PAGE_TOLD_TTL_S ROOM_STEP_DOWN_S ROOM_STEP_TIMEOUT_S ROOM_STEP_TTL_S"),
    ("rigcore/panel/dash_rooms.py", "plumbing", "keep", "CANVAS_WAIT_S LIVE_TTL_S"),      # CANVAS_WAIT_S: the bound of the rooms table's canvas read before it serves the last good rows stale; LIVE_TTL_S, polling budget: how old a live room's steps and activity may be before they are asked again
    ("rigcore/panel/taskrows.py", "plumbing", "keep", "TASKS_TTL_S"),       # polling budget: the age `/api/tasks` may serve
    ("rigcore/records.py", "plumbing", "keep", "PLAN_COUNT_TTL_S PLAN_PATH_TTL_S"),   # polling budget: how often a plan's open items are counted, how long its path is kept (both shared by every process)
    ("rigcore/git.py", "plumbing", "keep", "BRANCH_HEAD_TTL_S BRANCH_LOAD_TTL_S HYGIENE_FILE_TTL_S"),    # polling budget: how old a branch head / a branch's commit count / a project's hygiene file read may be
    ("rigcore/common/projectfacts.py", "plumbing", "keep", "FACTS_DEADLINE_S"),     # the time cap of one project-facts reading (a few git calls); a fact it cuts off is omitted, decides no work
    ("rigcore/common/diskcache.py", "plumbing", "keep", "PRUNE_AFTER_S"),             # polling budget: an entry of the shared cache folder nobody wrote in this long is deleted
    ("rigcore/review/independence.py", "plumbing", "keep", "SPEND_ROWS_TTL_S"),   # polling budget: a key alias's spend rows are read once per this
    ("rigcore/decide.py", "plumbing", "keep", "NOTE_GIVE_UP_S"),
    ("rigcore/mechtrail.py", "plumbing", "keep", "DOOR_TIMEOUT_S"),   # the bound of the one call that hands a mechanism's actions-log line to the panel (2026-11-20); decides no work
    ("rigcore/panel/taskfix.py", "plumbing", "keep", "DEADLINE_S ROUND_MIN_S"),     # how long the suggest-a-fix call to the lead lane may take in all, and the least one round gets; decides no work    # a fix note whose room cannot be read this long is set aside: the room is gone
    ("rigcore/cards.py", "plumbing", "keep", "CARD_TICK_SECONDS"),
    ("rigcore/common/backoff.py", "F14", "fold", "BASE_SECONDS CAP_SECONDS"),
    ("rigcore/common/cause.py", "D07", "keep", "UNREAD_PARK_S"),
    ("rigcore/common/taskstore.py", "plumbing", "keep", "LOCK_STALE_S LOCK_WAIT_S"),   # the task store's ref lock: a stale lock is taken over, a writer waits this long; decides no work
    ("rigcore/gate/e2e.py", "plumbing", "keep", "STEP_TIMEOUT_S"),   # a timeout of one e2e gate call under serverkit's 1800 s cap; decides no work
    ("rigcore/gate/landing.py", "plumbing", "keep", "BUSY_MIN INSTALL_TIMEOUT_S"),   # the merged scratch tree: younger than this it is another gate pass's (the room's tree is measured instead), the install's timeout; decide no work
    ("rigcore/common/config.py", "P19", "keep", "BUDGET_CHECK_SECONDS"),
    ("rigcore/common/config.py", "M13", "keep", "CARD_PREVIEW_MINUTES"),
    ("rigcore/common/config.py", "P12", "keep", "CHECKPOINT_SECONDS"),
    ("rigcore/common/config.py", "H04", "fold", "CLAIM_STALE_HOURS"),
    ("rigcore/common/config.py", "F04", "fold", "GAVE_UP_EARLY_SWEEP_SECONDS"),
    ("rigcore/common/config.py", "H19", "keep", "ORPHAN_FRESH_HOURS"),
    ("rigcore/common/config.py", "H20", "keep", "PREVIEW_FINISHED_HOURS"),
    ("rigcore/common/config.py", "plumbing", "keep", "POLL_SECONDS QUIET_SECONDS RECORD_SWEEP_SECONDS STALE_RUN_SWEEP_SECONDS"),
    ("rigcore/common/config.py", "V04", "fold", "REVIEWER_STUCK_GRACE_MINUTES"),
    ("rigcore/common/config.py", "V05", "keep", "REVIEW_MIN_SECONDS"),
    ("rigcore/common/config.py", "V03", "fold", "REVIEW_STALE_MINUTES"),
    ("rigcore/common/config.py", "F03", "fold", "STALE_CHANGES_SWEEP_SECONDS"),
    ("rigcore/common/config.py", "F27", "keep", "STALL_ERROR_SECONDS STALL_PROOF_SECONDS STALL_SETTLE_SECONDS STALL_SILENT_SECONDS STALL_TOOL_SECONDS"),
    ("rigcore/common/config.py", "U06", "keep", "STREAM_EDIT_SECONDS STREAM_STALE_SECONDS TG_PER_MIN THINK_EDIT_SECONDS TOOL_EDIT_SECONDS"),
    ("rigcore/common/cooloff.py", "D05", "fold", "FIX_FIRST_MAX_H"),
    ("rigcore/common/dispatchnudge.py", "plumbing", "keep", "POST_TIMEOUT_S"),
    ("rigcore/common/handover_hold.py", "F13", "keep", "BRANCH_HOLD_SECONDS RETRY_SECONDS"),
    ("rigcore/common/holds.py", "D12", "keep", "DEFAULT_HOURS MAX_HOURS OPEN_S"),
    ("rigcore/common/measurejob.py", "G10", "keep", "JOB_KEEP_S JOB_MAX_AGE_S"),
    ("rigcore/common/mergetruth.py", "M08", "fold", "NO_TTL_S"),
    ("rigcore/common/mergetruth.py", "M11", "keep", "SLACK_S"),
    ("rigcore/common/parkclose.py", "M14", "keep", "GONE_CONFIRM_S KEEP_CLOSED_S"),
    ("rigcore/common/parked.py", "F01", "fold", "FIX_HOLD_S"),
    ("rigcore/common/redgatedue.py", "F01", "keep", "POLL_STALE_S"),   # 2 x RED_GATE_KEEP_S: the bridge's place poll counts as stopped after it; the no-clock red-gate hold then falls back to the 3 h net (2026-11-22); retires none
    ("rigcore/common/redgatedue.py", "F01", "keep", "RED_GATE_KEEP_S"),   # how long a red-gate round keeps a freed lane after the bridge last saw it waiting or first found it a place (2026-11-22); retires none
    ("rigcore/common/places.py", "H02", "fold", "HEIR_HOLD_H"),
    ("rigcore/common/places.py", "H01", "fold", "HOLD_SILENT_MIN"),
    ("rigcore/common/places.py", "H07", "keep", "PAUSE_SLACK_S"),
    ("rigcore/common/places.py", "G11", "fold", "STEP_FLIGHT_S"),
    ("rigcore/common/secretmask.py", "plumbing", "keep", "KNOWN_MIN"),
    ("rigcore/common/stale.py", "H03", "fold", "ERROR_HOLD_H TRANSIENT_HOLD_MIN"),
    ("rigcore/common/stale.py", "F19", "fold", "TRANSIENT_FIRST_MIN"),
    ("rigcore/dispatcher/explain.py", "U07", "keep", "SKIP_TABLE_EVERY_S"),
    ("rigcore/dispatcher/knobs.py", "D18", "keep", "BREAKER_PROBE_H"),
    ("rigcore/dispatcher/knobs.py", "D13", "keep", "FAILURE_RETRY_COOLOFF_MIN"),
    ("rigcore/dispatcher/knobs.py", "D14", "keep", "PROJECT_BACKOFF_CAP_H PROJECT_BACKOFF_STEPS_MIN"),
    ("rigcore/dispatcher/knobs.py", "D23", "keep", "SNAPSHOT_MAX_MIN"),
    ("rigcore/dispatcher/knobs.py", "D19", "fold", "SPLIT_RETRY_H ASSESS_RETRY_H"),   # ASSESS_RETRY_H: the same pattern, a door that did not answer is not asked again for this long
    ("rigcore/dispatcher/knobs.py", "plumbing", "keep", "ASSESS_TIMEOUT_S LANE_REACT_REASK_H"),   # the client bound on the assessment forward (cut to the tick budget); how long a lane-react answer is kept before asking again; decide no work
    ("rigcore/dispatcher/knobs.py", "P13", "keep", "PLAN_START_S SCOUT_DEADLINE_S SPLIT_ALT_RESERVE_S SPLIT_DEADLINE_S TICK_BUDGET_S TICK_MARGIN_S UNIT_TIMEOUT_FALLBACK_S UNIT_TIMEOUT_S"),
    ("rigcore/dispatcher/knobs.py", "D01", "fold", "TASK_COOLOFF_SAME_RUNG_MIN TASK_REVIEW_WAIT_H"),
    ("rigcore/dispatcher/rooms.py", "H10", "fold", "RUNAWAY_HOURS STALE_IDLE_MIN"),
    ("rigcore/gate/check.py", "plumbing", "keep", "STEP_TIMEOUT_S"),
    ("rigcore/gate/tree.py", "G02", "keep", "FAILED_CLOSED_AGAIN_S WORKING_DIR_BACKOFF_S WORKING_DIR_CONFIRM_MAX_S WORKING_DIR_EVERY_S"),
    ("rigcore/gateway.py", "plumbing", "keep", "TIMEOUT_CACHE_S MODEL_INFO_TTL_S"),     # how young a /model/info answer a lane-membership reader may reuse; decides no work
    ("rigcore/git.py", "P21", "keep", "HOME_GONE_TTL_S"),
    ("rigcore/merge/breaker.py", "G07", "keep", "BREAKER_SETTLE_MAX_S"),
    ("rigcore/merge/dirt.py", "M11", "keep", "SLACK_S"),
    ("rigcore/merge/finish.py", "M09", "keep", "REFRESH_DELAY_S"),
    ("rigcore/merge/policy.py", "M03", "fold", "AUTOMERGE_BLOCK_AFTER_S"),
    ("rigcore/merge/policy.py", "plumbing", "keep", "CARRY_NAMES_TTL_S"),
    ("rigcore/merge/seen.py", "M08", "fold", "CHECK_EVERY_S"),
    ("rigcore/onbase.py", "plumbing", "keep", "STEP_TIMEOUT_S SUITE_TIMEOUT_S TREE_GIT_S WHOLE_E2E_TIMEOUT_S"),   # TREE_GIT_S: the scratch tree checkout over NFS; decides no work
    ("rigcore/panel/decisions.py", "plumbing", "keep", "FRESH_S SLOW_S"),
    ("rigcore/panel/dispatching.py", "plumbing", "keep", "ROOM_KEY_MINT_SECONDS"),
    ("rigcore/panel/improvefile.py", "plumbing", "keep", "RETRY_S"),
    ("rigcore/panel/now.py", "plumbing", "keep", "LAST_STALE_MIN RECENT_H"),
    ("rigcore/panel/pageactions.py", "plumbing", "keep", "NOW_MAX_AGE_S"),     # the last good /api/now answer kept over a restart is not served older than this; decides no work
    ("rigcore/panel/provider_state.py", "plumbing", "keep", "PLAN_STALE_H"),
    ("rigcore/panel/roomadmission.py", "H08", "keep", "ADMIT_GRANT_S"),
    ("rigcore/panel/states.py", "H03", "fold", "ERROR_WINDOW_H"),
    ("rigcore/panel/states.py", "H09", "keep", "QUIET_MIN STUCK_MIN"),
    ("rigcore/panel/throughput.py", "plumbing", "keep", "THROUGHPUT_CYCLE_SECONDS"),
    ("rigcore/presses.py", "plumbing", "keep", "RETRY_S SCAN_S NOTE_RETRY_S FREE_PROBE_S"),     # the mailbox worker's scan, a put-back press's retry, a put-back note's recheck and how often the lane-free signal is read; decide no work
    ("rigcore/preview.py", "M13", "keep", "PREVIEW_RETRY_BACKOFF_S"),
    ("rigcore/previewgc.py", "H20", "keep", "DEFAULT_HOURS"),
    ("rigcore/review/independence.py", "P14", "keep", "AUTHOR_SHARE_MIN FLOOR_POOL_MIN LANE_FLOORS_FRESH_S"),
    ("rigcore/review/parkhold.py", "F33", "keep", "PARKED_SWEEP_SECONDS RESUME_SWEEP_SECONDS"),   # RESUME_SWEEP_SECONDS: how often the sweep that resumes rooms paused for an expired hold runs
    ("rigcore/review/routerating.py", "P14", "keep", "FRESH_HOURS"),
    ("rigcore/review/start.py", "V01", "fold", "REVIEW_RESTART_S"),
    ("rigcore/review/start.py", "V06", "keep", "SECOND_PENDING_MAX_S SECOND_RETRY_S"),
    ("rigcore/review/sweeps.py", "F02", "fold", "FIX_ROUNDS_CHECK_SECONDS UNSTARTED_ROUND_GRACE_S"),
    ("rigcore/review/sweeps.py", "M11", "keep", "UNKNOWN_DIRT_SWEEP_SECONDS"),
    ("rigcore/review/sweeps.py", "plumbing", "keep", "RECOMMENDED_TTL_S"),     # a cache of the panel's current attempt per task
    ("rigcore/review/sweeps.py", "F03", "keep", "RED_GATE_PLACE_POLL_S"),     # how often the bridge asks for a place for a due red-gate round: only a trigger, like the hourly sweep (2026-11-22)
    ("rigcore/split.py", "P13", "keep", "MIN_ATTEMPT_S MIN_LINK_S"),
    ("rigcore/split.py", "plumbing", "keep", "STALE_INDEX_LOCK_S"),
    ("rigcore/split.py", "plumbing", "keep", "ADVANCE_WAIT_S"),
    ("rigcore/state/compare.py", "plumbing", "keep", "CLOSE_ROOM_WINDOW_S KEEP_DAYS WINDOW_S"),   # the close_room disagreement threshold: 75 min = 62 min the sweep can be late (room-superseded-close.timer, OnUnitActiveSec=1h + AccuracySec=2min) + 10 min the closer's own hard cap (TimeoutStartSec=600) + 3 min margin; an agree is recorded as soon as the live path does the act, so it may come far earlier; every other act kind keeps WINDOW_S (30 min, the pages run on a cache); measured 2026-11-28 on the live host: 120 sweeps in 7 days, median 26 s, max 414 s; a comparison window decides no work
    ("rigcore/state/closeplan.py", "H18", "keep", "GRACE_H TASK_DONE_CLOSE_H"),
    ("rigcore/state/invariants.py", "H18", "keep", "INPUT_STALE_S LEFTOVER_S MERGED_OPEN_S"),
    ("rigcore/state/producer.py", "plumbing", "keep", "FAILURE_TOLD_S HEARTBEAT_S INTERVAL_S MIN_GAP_S"),
    ("rigcore/state/publish.py", "plumbing", "keep", "PUBLISH_WAIT_S WAIT_STEP_S"),
    ("rigcore/state/roles.py", "H18", "keep", "CANVAS_FRESH_S"),
    ("rigcore/state/shadow.py", "plumbing", "keep", "SHADOW_EVERY_S WINDOW_S"),
    ("rigcore/common/stateholders.py", "plumbing", "keep", "FRESH_S"),
    ("rigcore/superseded.py", "H12", "fold", "DEFAULT_HOURS"),
    ("rigcore/superseded.py", "H14", "fold", "DONE_HOURS"),
    ("rigcore/superseded.py", "H13", "fold", "STALE_HOURS"),
    ("rigcore/unexplained.py", "F26", "fold", "CLOSE_H"),
    ("rigcore/unexplained.py", "F26", "keep", "REPEAT_H UNEXPLAINED_MIN"),
    # caught when the suffixes widened to _D/_DAYS/_MS/_TTL/_AGE and the app host's scripts were scanned too (2026-11-11): caches, timeouts,
    # retention and host-job cadences unless a row says otherwise
    ("app-host-scripts/app-vendor-guard", "plumbing", "keep", "RETRY_MINUTES TOLERANCE_S"),
    ("app-host-scripts/nodedeps.py", "plumbing", "keep", "COPY_TIMEOUT_S INSTALL_TIMEOUT_S RETRY_S"),
    ("app-host-scripts/packnode.py", "plumbing", "keep", "TIMEOUT_S"),
    ("app-host-scripts/packsandbox.py", "plumbing", "keep", "RUN_LIMIT_S"),
    # packs on demand (2026-11-25): the warm job's bound and its retry spacing after a failure, what "typical" says before a measurement, how fresh the
    # rig's published .needed must be for the GC to evict anything; the app host has no rigcore to read waits.py from
    ("app-host-scripts/packdemand.py", "plumbing", "keep", "DEFAULT_TYPICAL_S JOB_START_GRACE_S NEEDED_FRESH_S ROSTER_MAX_AGE_S WARM_LIMIT_S WARM_RETRY_MAX_S WARM_RETRY_S"),
    ("rigcore/dispatcher/warmup.py", "plumbing", "keep", "NEED_TIMEOUT_S"),     # the bound of the one ssh call of a pass's report; decides no work
    ("app-host-scripts/projbackup.py", "plumbing", "keep", "KEEP_DAYS"),
    ("app-host-scripts/projbranch.py", "plumbing", "keep", "GIT_TIMEOUT_S PASS_BUDGET_S"),   # the observer's one-call and whole-pass bounds (design 2026-11-27)
    ("app-host-scripts/projjobs.py", "plumbing", "keep", "BACKUP_DAYS DEFAULT_TIMEOUT_MIN"),
    ("app-host-scripts/rig-apphost-gc", "plumbing", "keep", "DEFAULT_DEBRIS_DAYS DEFAULT_DEEP_DAYS DEFAULT_IMAGE_AGE_DAYS DISK_GC_DEEP_DAYS DISK_GC_IMAGE_MIN_AGE_DAYS"),
    ("app-host-scripts/rig-projects", "plumbing", "keep", "ROLLOUT_WAIT_S"),
    ("app-host-scripts/sk-run", "plumbing", "keep", "MAX_SECONDS SERVE_MAX_MINUTES SERVE_MINUTES"),
    ("app-host-scripts/sk-run-stacks.sh", "plumbing", "keep", "DEMO_FOLLOW_MIN"),
    ("app-host-scripts/sk-run-verbs.sh", "plumbing", "keep", "MAX_SECONDS"),
    ("app-host-scripts/sk-worktree", "plumbing", "keep", "GATE_SCRATCH_STALE_MIN ROSTER_MAX_AGE SK_NM_IDLE_DAYS"),
    ("app-host-scripts/slotenv.py", "plumbing", "keep", "DEP_BUSY_S SLOT_TTL_HOURS"),
    ("host-scripts/overseer_drafts.py", "plumbing", "keep", "AGED_DAYS CLOSED_DAYS"),
    ("host-scripts/review-server", "plumbing", "keep", "CACHE_TTL DASH_TTL"),
    ("host-scripts/rig-baseline-follow", "plumbing", "keep", "MAX_AGE"),
    ("host-scripts/rig-health-daily", "plumbing", "keep", "KEEP_DAYS"),
    ("host-scripts/rig-stale-holds", "H17", "keep", "PIN_DAYS"),
    ("host-scripts/rig-update", "plumbing", "keep", "RENOTIFY_DAYS SECURITY_RENOTIFY_DAYS SETTLE_DAYS STALE_DAYS"),
    ("host-scripts/rig-worktree-gc", "plumbing", "keep", "BASH_EVENTS_KEEP_DAYS"),
    ("host-scripts/room-failures", "plumbing", "keep", "SPEND_MAX_DAYS"),
    ("host-scripts/room_keys.py", "plumbing", "keep", "REAP_MIN_AGE"),
    ("rigcore/audit/hold.py", "F20", "keep", "HOLD_MAX_AGE"),
    ("rigcore/common/branchfacts.py", "plumbing", "keep", "TIPS_TTL"),
    ("rigcore/common/config.py", "plumbing", "keep", "TOMBSTONE_TTL"),
    ("rigcore/common/dirtledger.py", "plumbing", "keep", "LEDGER_DAYS"),
    ("rigcore/common/endfacts.py", "plumbing", "keep", "UNDER_TAG_TTL"),
    ("rigcore/common/hoststop.py", "plumbing", "keep", "KEEP_DAYS"),
    ("rigcore/common/parked.py", "plumbing", "keep", "WAIT_DIGEST_DAYS"),
    ("rigcore/dispatch.py", "plumbing", "keep", "AGENT_PROFILES_TTL PROXY_PROBE_TTL"),
    ("rigcore/merge/dirt.py", "M11", "keep", "UNKNOWN_DAYS"),
    ("rigcore/panel/allmodels.py", "plumbing", "keep", "REFUSAL_DAYS"),
    ("rigcore/panel/auth.py", "plumbing", "keep", "DEVICE_DAYS"),
    ("rigcore/panel/changelog.py", "plumbing", "keep", "CACHE_TTL"),
    ("rigcore/panel/projsync.py", "plumbing", "keep", "STATUS_TTL"),
    ("rigcore/panel/proposed.py", "plumbing", "keep", "CACHE_TTL"),
    ("rigcore/panel/provider_state.py", "plumbing", "keep", "LIMIT_AGE_D"),    # a learned row unconfirmed this long is not believed: core lane_policy.LEARNED_DAYS, held equal by tests/test_one_place_rules_2026_11_11.py
    ("rigcore/panel/roomadmission.py", "plumbing", "keep", "ROOM_STEP_TTL"),
    ("rigcore/panel/rooms.py", "plumbing", "keep", "FIX_INPUTS_TTL ROOM_FAIL_TTL ROOM_PENDING_TTL"),
    ("rigcore/panel/roomsweeps.py", "plumbing", "keep", "WORKTREE_LEAK_AGE"),
    ("rigcore/panel/storages.py", "plumbing", "keep", "STORE_TTL"),
    ("rigcore/panel/throughput.py", "plumbing", "keep", "THROUGHPUT_WINDOWS_DAYS"),
    ("rigcore/review/routerating.py", "plumbing", "keep", "KEEP_DAYS WINDOW_DAYS"),
    ("rigcore/state/capture.py", "plumbing", "keep", "KEEP_DAYS"),
    ("rigcore/state/inputs.py", "plumbing", "keep", "BASE_NAME_TTL"),
    ("rigcore/telegram/topics.py", "plumbing", "keep", "TOPIC_ALIVE_TTL"),
)


def _allowed():
    entries = {}
    for path, row, verdict, names in ALLOWED:
        for name in names.split():
            assert (path, name) not in entries, "%s %s is listed twice" % (path, name)
            entries[(path, name)] = (row, verdict)
    return entries


def _defined():
    """Every `(file, NAME)` of a time constant defined in `rigcore/`, the host scripts and the app host's scripts (from the source text: this test imports none of them)."""
    found = {}
    for base, label in SCANNED:
        top = os.path.join(REPO_ROOT, *base.split("/"))
        for here, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs if d != "__pycache__" and not d.startswith(".")]
            for file_name in files:
                if file_name.startswith(".") or file_name.endswith(SKIPPED_SUFFIXES):
                    continue
                path = os.path.join(here, file_name)
                relative = label + "/" + os.path.relpath(path, top).replace(os.sep, "/")
                try:
                    with open(path, "rb") as handle:
                        raw = handle.read()
                except OSError:
                    continue
                if b"\0" in raw[:2048]:
                    continue
                for name, value in DEFINITION.findall(raw.decode("utf-8", "replace")):
                    if not FROM_THE_TABLE.search(value):
                        found.setdefault((relative, name), True)
    return found


def test_a_new_time_constant_is_not_added_without_a_row_in_the_registry():
    allowed = _allowed()
    found = _defined()
    new = sorted(key for key in found if key not in allowed and key[0] not in TABLES)
    assert not new, (
        "a new time constant is not on the allow-list of tests/test_waits_registry_2026_10_23.py: %s. A \"when\" clock lives in rigcore/common/waits.py (one of lane_back, measurement, look, owner_veto, spacing) "
        "and a count in rigcore/common/budgets.py; add it there with its reason, or list it here with the inventory row it belongs to and say which clock it retires "
        "(docs/OPERATOR.md, \"One table for when\")." % ", ".join("%s:%s" % key for key in new))


def test_an_allow_list_entry_goes_when_its_constant_goes():
    allowed = _allowed()
    found = _defined()
    gone = sorted(key for key in allowed if key not in found)
    assert not gone, "listed here but not defined any more (delete the line with the change that deleted the constant): %s" % ", ".join("%s:%s" % key for key in gone)


def test_every_allow_list_entry_names_a_row_of_the_inventory_and_a_verdict():
    with open(INVENTORY, encoding="utf-8") as handle:
        rows = set(re.findall(r"^\| ([A-Z]\d\d) \|", handle.read(), re.M))
    assert len(rows) >= 160, "the inventory's rows were not read (%d)" % len(rows)
    for (path, name), (row, verdict) in sorted(_allowed().items()):
        assert verdict in VERDICTS, "%s:%s has the verdict %r" % (path, name, verdict)
        assert row == "plumbing" or row in rows, "%s:%s names the row %r, which the inventory does not have" % (path, name, row)


def test_the_tables_name_every_entry_with_its_kind_and_reason():
    """`waits.py` and `budgets.py` are exempt from the allow-list because each lists its own entries: name -> (kind, value, reason). A constant defined there and not in its TABLE fails."""
    found = _defined()
    for relative, kinds in (("rigcore/common/waits.py", ("lane_back", "measurement", "look", "owner_veto", "spacing")), ("rigcore/common/budgets.py", ("count",))):
        path = os.path.join(REPO_ROOT, "devtools-stacks", "rig-core", *relative.split("/"))
        if not os.path.exists(path):
            continue
        module = __import__("rigcore.common." + os.path.basename(relative)[:-3], fromlist=["TABLE"])
        table = module.TABLE
        defined = sorted(name for (file, name) in found if file == relative)
        assert sorted(n for n in table if re.search(r"_%s$" % SUFFIX, n)) == defined, "%s: its time constants and its TABLE differ" % relative
        for name, (kind, value, reason) in table.items():
            assert kind in kinds, "%s: %s has the kind %r, not one of %s" % (relative, name, kind, kinds)
            assert getattr(module, name) == value and len(reason) >= 20, "%s: %s: its value, or its reason, is not stated" % (relative, name)


# ------------------------------------------------------------------------------------------------ (c) the readers read the tables, and no number moved with them

# (module, name) -> the value it had before it was read from waits.py / budgets.py (2026-10-23, waits inventory step 5: move values, change none)
READ_FROM_THE_TABLE = (
    ("rigcore.common.cause", "LOOK_GRACE_S", 7200), ("rigcore.records", "LEFT_WORK_GRACE", 7200),
    ("rigcore.gate.tree", "RETRY_SECONDS", 600), ("rigcore.gate.check", "UNMEASURED_RETRY_S", 600), ("rigcore.onbase", "RETRY_S", 600),
    ("rigcore.dispatcher.eligibility", "BASE_BROKEN_RECHECK_S", 600), ("rigcore.merge.breaker", "BREAKER_SETTLE_RETRY_S", 600),
    ("rigcore.gate.check", "RESTORE_RETRY_S", 900), ("rigcore.gate.refresh", "RETRY_S", 300), ("rigcore.merge.policy", "MEASURE_RETRY_S", 1800),
    ("rigcore.common.lanepause", "UNKNOWN_PAUSE_S", 60), ("rigcore.dispatcher.knobs", "SHORT_HOLD_S", 180.0),
    ("rigcore.common.config", "AUTOMERGE_DELAY_MINUTES", 30), ("rigcore.decide", "RERAISE_MERGE_AFTER_S", 21600.0),
    ("rigcore.common.dispatchnudge", "DEBOUNCE_S", 10.0), ("rigcore.common.dispatchnudge", "SPACING_S", 30.0), ("rigcore.common.dispatchnudge", "BUSY_RECHECK_S", 5.0),
    ("rigcore.common.dispatchnudge", "MAX_WAIT_S", 300.0), ("rigcore.common.dispatchnudge", "STALE_S", 900), ("rigcore.handover", "WATCH_DEBOUNCE", 45.0),
    ("rigcore.common.cause", "EMPTIES_PER_SIG", 2), ("rigcore.common.cause", "ATTEMPTS_PER_SIG", 6), ("rigcore.common.cause", "ATTEMPTS_PER_DAY", 4),
    ("rigcore.common.parked", "MAX_REJECTED", 3), ("rigcore.common.parked", "MAX_HEIRS", 3), ("rigcore.common.attempts", "MAX_FAILED", 3),
    ("rigcore.common.config", "AUTO_FIX_ROUNDS_MAX", 2), ("rigcore.common.fixbudget", "SIDE_CAP", 2),
)


def test_every_reader_of_a_moved_value_reads_the_table_and_the_number_is_the_old_one():
    import importlib
    waits, budgets = importlib.import_module("rigcore.common.waits"), importlib.import_module("rigcore.common.budgets")
    for module_name, name, old in READ_FROM_THE_TABLE:
        value = getattr(importlib.import_module(module_name), name)
        assert value == old, "%s.%s is %r, it was %r before the move" % (module_name, name, value, old)
    for module_name, name, old in (("rigcore.supervise.stall", "RECOVERY_LIMIT", 4), ("rigcore.common.config", "STALL_REVIVE_TRIES", 2), ("rigcore.common.config", "NUDGE_LIMIT", 3),
                                   ("rigcore.common.config", "GOAL_REDRIVES", 6), ("rigcore.common.config", "REFUSAL_SWITCH_LIMIT", 2),
                                   ("rigcore.audit.hold", "RESUME_ITERATION_LIMIT", 3), ("rigcore.audit.resume", "RESUME_LIMIT", 3), ("rigcore.common.stale", "TRANSIENT_RESUMES", 3)):
        assert getattr(importlib.import_module(module_name), name) == old, (module_name, name)
    # the five clocks that said "a measurement could not be made, ask again" with the same 600 read ONE entry; the others keep their own number
    assert {waits.MEASURE_AGAIN_S, waits.RESTORE_RETRY_S, waits.REFRESH_RETRY_S, waits.MEASURE_UNKNOWN_AGAIN_S, waits.NOT_MEASURED_KEEP_S} == {600, 900, 300, 1800, 3600}
    assert waits.LOOK_GRACE_S == 7200 and budgets.RESUME_LIMIT == 3
