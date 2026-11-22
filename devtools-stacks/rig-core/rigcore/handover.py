"""`rigcore.handover` - built by `rig/rigcore-move` (design section 4.1,
docs/research/2026-09-29-rig-core-module-design.md). Extend this docstring by hand with what
the module actually is; the tool only ever appends code below it."""
import math
import os
import re
import shlex
import threading
import time
import subprocess

from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.waits as _waits
import rigcore.common.backend as _backend
import rigcore.common.backoff as _backoff
import rigcore.common.actionbudget as _actions
import rigcore.common.teststretch as _stretch
import rigcore.common.callceiling as _ceiling
import rigcore.common.config as _config
import rigcore.common.due as _due
import rigcore.common.editsig as _editsig
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.handover_hold as _hold
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.infraend as _infraend
import rigcore.common.ladder as _ladder
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.handover_note as _note
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.prompts as _prompts
import rigcore.common.roomburn as _roomburn
import rigcore.common.scrub as _scrub
import rigcore.common.state as _state
import rigcore.common.taskfile as _taskfile
import rigcore.common.text as _text
from rigcore import dispatch as _dispatch
from rigcore import findings as _findings
from rigcore import gateway as _gateway
import rigcore.gate.basered as _basered
import rigcore.gate.check as _check
import rigcore.gate.rounds as _rounds
from rigcore import git as _git
from rigcore import lanes as _lanes
from rigcore import mechtrail as _mech
from rigcore import needtools as _needtools
from rigcore import notify as _notify
from rigcore import outcome as _outcome
from rigcore import records as _records
from rigcore import room as _room
import rigcore.review.independence as _independence
from rigcore import roomtask as _roomtask


def tier_ladder(key, cid, chat_id, thread, evs):
    """Move a finished conversation to the tier its next step needs. Returns True if it acted.

    Driven here rather than asked of the agent, and expressed as messages inside the conversation, so a
    browser-started conversation gets the same behaviour as one from `/new`.
    """
    if _records.binding_tier(key):
        return False
    # rig-prompts-2026-10-04-injected-hints-contradict-the-brief: a panel task's room has no ask tool, no
    # task_tracker, and an independent reviewer after it - the ladder's "ask me and wait", "duplicate into
    # task_tracker" and "review yourself" all contradict its brief. 5 of 6 such rooms ended their turn on it.
    if _room.is_panel_room(cid):
        return False
    stage = _records._stage(key)
    model = _room.conversation_model(cid)

    if model == "plan":
        items = _records.saved_plan_items(cid, key)
        if items:
            if stage.get("to_code"):
                return False
            moved = ""
            if _lanes.paid_switch_hold(cid, "code"):
                return False                                     # a paid lane the run's budget holds: the chat ladder waits (an owner's chat is never held)
            try:
                r = _dispatch.switch_profile(cid, "code")
                moved = str((r or {}).get("model") or "code").split("/")[-1]
            except Exception as e:
                _common.log("ladder to code:", str(e)[:120])
                return False
            _records._set_stage(key, to_code=True)
            _room.inject(key, cid, _i18n.tr("ladder_to_code", items))
            _notify.say(chat_id, "🪜 План готовий (%d пунктів) — перемкнув на **%s** і попросив агента "
                         "спитати, чи починати." % (items, moved or "code"), thread=thread)
            return True

        if stage.get("detail"):
            return False
        if not _records.looks_like_plan(_room.last_agent_text(cid, evs)):
            return False
        _records._set_stage(key, detail=True)
        _room.inject(key, cid, _i18n.tr("ladder_save_plan"))
        _notify.say(chat_id, "🪜 План обговорено — попросив розписати його у файл і трекер, доки модель "
                     "розумна.", thread=thread)
        return True

    if model == "code":
        if stage.get("review") or not _room.wrote_files(evs):
            return False
        moved = ""
        if _lanes.paid_switch_hold(cid, "review"):
            return False                                         # a paid lane the run's budget holds: the chat ladder waits (an owner's chat is never held)
        try:
            r = _dispatch.switch_profile(cid, "review")
            moved = str((r or {}).get("model") or "review").split("/")[-1]
        except Exception as e:
            _common.log("ladder to review:", str(e)[:120])
            return False
        _records._set_stage(key, review=True)
        _room.inject(key, cid, _i18n.tr("ladder_to_review"))
        _notify.say(chat_id, "🪜 Код написано — перемкнув на **%s** і відправив на самоперевірку."
                     % (moved or "review"), thread=thread)
        return True

    return False


def _task_over(row):
    """True when the room's task is over for it: its file sits under `docs/TASKS/done/` (and not also open: a re-opened task is not over), or a room of
    the task that began AT or AFTER this one merged (`places.superseded_by_merge`'s rule: an older merge belongs to an earlier life of the task, which a
    re-opened task climbs again from the start)."""
    task = str(row.get("task") or "")
    began = _parked._parks_epoch(row.get("created")) or 0.0
    for project in [p for p in (row.get("projects") or [row.get("project")]) if p]:
        if _taskfile.task_in_done(os.path.join(_config.CANVAS_PROJECT_ROOT, str(project), "docs", "TASKS"), task):
            return True
        if any(_mergetruth.is_merged(r) and (_parked._parks_epoch(r.get("created")) or 0.0) >= began
               for r in _parked.task_rooms(_parked.load_rows(_config.SNAP_DIR), str(project), task)):
            return True
    return False


def room_events(cid, limit=60):
    """The room's newest `limit` events, newest first; `[]` when the canvas cannot say."""
    try:
        got = _canvas.oh_get("/conversations/%s/events/search" % _canvas.events_target(cid), limit=limit, sort_order="TIMESTAMP_DESC") or {}
    except Exception:                                             # noqa: BLE001 - unread says nothing
        return []
    return [e for e in ((got.get("items") if isinstance(got, dict) else got) or []) if isinstance(e, dict)]


def credit_out_of_steps(cid, row):
    """The goal record of room `cid`, which ended at its step limit, after its lane was credited with a failure (owner, 2026-10-21): the room
    ran out of steps with no result, so the lane it ran on failed the task like a counted rejection, and the next attempt - its heir, a fix round
    or a new room (`panel.attemptlane`) - goes up the ladder. `ladder.steps_out_credit` says which endings count - and `common.infraend` whether the
    end was the lane's or the gateway's fault (the lane dead by guard.json, the room held by the outcome audit, its recent events mostly LLM errors):
    that is no failure of the lane at the task and is stamped `steps_out_skipped`, never credited. The decision is `lanes.rotate_worker`'s (record
    only: the room is stopped, nothing is switched); where it ends the ladder the room goes through `_end_over_ceiling` (stopped, committed, claims freed)
    and is stamped only once that is done, so a pass that could not finish asks again. Idempotent: `steps_out` / `steps_out_skipped` mark a judged room."""
    if row.get(_ladder.STEPS_OUT_KEY) or row.get(_ladder.STEPS_OUT_SKIPPED):
        return row
    lane = _ladder.base_lane(_room.conversation_model(cid))               # the lane the room RAN on
    infra = _infraend.infra_reading(cid, lane, _independence.load_guard(), room_events(cid), _infraend.audit_state())
    counts, why = _ladder.steps_out_credit(row, _task_over(row), infra)
    if not counts:
        if not infra:
            return row
        fresh = _records.recall_goal(cid) or row
        fresh[_ladder.STEPS_OUT_SKIPPED] = {"at": time.time(), "why": infra, "lane": lane}
        _records.save_goal(cid, fresh)
        _common.log("steps:", "%s ran out of steps but it is not the lane's failure: %s" % (str(cid)[:8], infra[:120]))
        return fresh
    status, _lane = _lanes.rotate_worker(cid, row, _fixbudget.review_rounds(row), record_only=True)
    fresh = _records.recall_goal(cid) or row                 # `rotate_worker` saved the ladder: never save the stale copy over it
    _common.log("steps:", "%s ran out of steps - the lane it ran on (%s) is credited with a failure (%s)" % (str(cid)[:8], lane, status))
    if status in (_ladder.RUNG_SPLIT, _ladder.RUNG_PARK):
        projects = fresh.get("projects") or []
        if not _end_over_ceiling(cid, fresh, projects, task_branch_of(cid, fresh, projects), status, "the step limit"):
            return fresh                                      # not stopped yet: not stamped, the next pass finishes it
        fresh = _records.recall_goal(cid) or fresh
    fresh[_ladder.STEPS_OUT_KEY] = {"at": time.time(), "why": why, "lane": lane}
    _records.save_goal(cid, fresh)
    return fresh


_ERROR_WAIT = _backoff.Backoff()       # rooms in `error` that are not at the step limit: when to look again
_WATCH_KICK = {}                       # room -> when it last marked itself due


def kick_watchdog(why=""):
    """Ask for the room's pass now rather than on the schedule: mark the room as due, goal-watch-run serves it first.

    The end of a turn is exactly the moment a task needs moving: commit it, hand it to review, ask about the
    merge. This used to wait for the timer, so a branch ready at 18:05 got its question at 18:20, and the silence
    read as "nothing is happening". It used to start a `goal-watch.py` per call, uncounted (see `common.due`); now
    it starts no process. Only the room that ended its turn (the first word of `why`); none: nothing to mark.
    """
    who = str(why or "").split()[0] if why else ""
    if _due.wake_too_soon(_WATCH_KICK, who, WATCH_DEBOUNCE):
        return False
    _due.mark_due(who)
    _common.log("сторож:", "прохід на межі ходу%s: кімнату позначено" % ((": " + why) if why else ""))
    return True


def wall_reached(cid):
    """Whether the conversation stopped precisely at the step limit rather than at something a person should see."""
    try:
        evs = _canvas.oh_get("/conversations/%s/events/search" % _canvas.events_target(cid),
                     limit=20, sort_order="TIMESTAMP_DESC") or {}
        items = evs.get("items") if isinstance(evs, dict) else evs
    except Exception as e:                                        # noqa: BLE001
        _common.log("передача:", "причину помилки не прочитав: %s" % str(e)[:80])
        return False
    for ev in (items or []):
        if str(ev.get("kind")) != "ConversationErrorEvent":
            continue
        code = str(ev.get("code") or "")
        if _scrub.hit_step_limit(code):
            return True
        if _ERROR_WAIT.changed("code:" + str(cid), code):           # once per change of the code, not per pass
            _common.log("передача:", "%s стала не на межі кроків, а на %s" % (str(cid)[:8], code))
        return False
    return False


# The conversations whose sentence has already been pronounced. For the log only: the decision is read from canvas afresh each time.
_HOPELESS_TOLD = set()


def resume_hopeless(cid):
    """Whether canvas itself said that a retry will not help.

    An error event carries a `classification`: `kind=internal, retryable=false` means not "try again" but "there
    will be no more". That state has already happened to us: canvas was restarted in the middle of a tool call,
    the orphaned `tool_call_id` stayed in the history, and every resume failed with the same KeyError on the first
    iteration. The branch and the tree are intact meanwhile — only the history is poisoned.
    """
    try:
        got = _canvas.oh_get("/conversations/%s/events/search" % _canvas.events_target(cid),
                     limit=20, sort_order="TIMESTAMP_DESC") or {}
        items = got.get("items") if isinstance(got, dict) else got
    except Exception as e:                                        # noqa: BLE001
        _common.log("передача:", "класифікацію помилки не прочитав: %s" % str(e)[:80])
        return False
    for ev in (items or []):
        if str(ev.get("kind")) != "ConversationErrorEvent":
            continue
        mark = ev.get("classification") or {}
        if not isinstance(mark, dict):
            return False
        hopeless = str(mark.get("kind") or "") == "internal" and mark.get("retryable") is False
        if hopeless and str(cid) not in _HOPELESS_TOLD:
            # Once. `retryable is False` is a sentence that will not change because we read it a second time;
            # said every twenty seconds, it drowns the rest of the log.
            _HOPELESS_TOLD.add(str(cid))
            _common.log("передача:", "%s: %s визнана невиправною самою канвою" % (str(cid)[:8],
                                                                        ev.get("code")))
        return hopeless
    return False


def waits_for_person(cid, row=None):
    """Whether no machine work is left for this task: green, the review approved, the merge was asked about.

    Such a state does not change because we re-evaluate it: it changes when a person presses something. So no
    further API calls — and no decisions there is nothing to take.
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    if _mergetruth.is_merged(row) or row.get("review_of"):
        return False
    if not (row.get("merge_asked") and _parked.waits_for_merge(row)):       # the one reading of "ready to merge" (the gate's own answer)
        return False
    return True


# The conversations already told about the second ceiling. For the log/notice only, the same shape as
# `_HOPELESS_TOLD` above - the decision itself is re-read from canvas afresh on every pass.
_SECOND_CEILING_TOLD = set()


def _goal_load(cid):
    return _records.recall_goal(cid) or {}


def calls_ceiling_reached(cid, row):
    """THE HARD BACKSTOP on calls (efficiency plan step 4, 2026-11-04): a reason string when the SUCCESSFUL calls of this room and its
    predecessors on the branch, since the last review approval, passed the configured `SECOND_CEILING_CALLS` (600); else None. The action budget
    with its no-progress cut (`end_over_action_budget`) is the one meter that ends a room; this constant only catches a room it cannot
    (a fix round, one with a green run). Rooms the review approved, that wait for a merge, merged or were handed over are never cut. A room with
    no per-key count (no key, no panel) is judged by the canvas count against the same constant."""
    if _ceiling.skip(row) or _parked.waits_for_merge(row):
        return None
    try:
        mine = _room.room_ok_calls(cid)
        calls = _room.conversation_calls(cid) if mine is None else mine
    except Exception:                                            # noqa: BLE001
        return None
    if mine is None:
        return ("%d головних викликів (>= %d, подвоєний max_iterations)" % (calls, _config.SECOND_CEILING_CALLS)
                if calls and calls >= _config.SECOND_CEILING_CALLS else None)
    total = calls + _ceiling.chain_total(row.get("inherit_of"), _goal_load, head_counts=False)
    limit = _config.SECOND_CEILING_CALLS
    if total >= limit:
        return "%d успішних викликів ланцюга кімнат (>= %d, жорсткий поріг)" % (total, limit)
    return None


def second_ceiling_reached(cid, row):
    """A `running` room already given more steps once that kept going past the second ceiling (the calls of its chain, `calls_ceiling_reached`).
    Returns `(reason, kind)`: the reason (for the log and the notice), `kind` is `calls`. `("", "")` when it did not. (A second bound, 24 h since the
    branch's last commit, was never measured and was removed 2026-10-23: the calls ceiling and the no-commit rungs cover the same case.)"""
    reason = calls_ceiling_reached(cid, row)
    return (reason, "calls") if reason else ("", "")


# rig-bridge-2026-09-27-a-ceiling-handover-cuts-a-fresh-branch
#
# Measured: c19f5a55 (pie-js-12) hit the second ceiling above and handed over. `maybe_auto_handover`
# used to create the heir FIRST (`start_conversation`'s native-tree path always mints a fresh worktree
# and a fresh branch, `openhands/<cid>`, unconditionally - there is no other way left to get a native
# tree at all since `worktree_make` was removed, rig-canvas-25), and only AFTER that tried to release
# the predecessor's worktree and switch the heir onto its branch. The release ran a shell command and
# treated "no exception" as success, without ever checking `git worktree list` for whether the branch
# actually came free - so when the predecessor was still `running` (this is exactly the second-ceiling
# path: `/goal/stop` and `/pause` are fired but are not synchronous with the agent actually letting go
# of its tree), the release silently did nothing, the switch on the heir's own tree failed for the
# same reason (`fatal: '<branch>' is already checked out at '<predecessor's path>'`), and the code
# logged a one-line warning and carried on anyway - marking the heir handed-over while it stood on the
# branch `start_conversation` gave it at birth. That branch's name comes from `branch_name()` too, but
# fed the *handover's own* title (`row.get("title")`, here blank) rather than the dispatcher's
# project-prefixed one (`rig_branch_name()` in review-server), which is why it came out with a
# different shape (`task/pie-js-12-a-template-is-not--7bdc36c3`, no project slug) as well as being new.
#
# Fixed here two ways: the release now happens BEFORE the heir is created at all (so native-tree
# creation never races the predecessor's own agent for the same branch), and it is verified against
# `git worktree list` rather than trusted by omission - a release that does not verify stops the whole
# handover with one notice and mints nothing, never falling back to a fresh branch.
def release_task_worktree(cid, row, projects):
    """Release every project's worktree the predecessor `cid` was holding, so the branch the heir
    must continue on is actually free. Returns True only once EVERY project's worktree is confirmed
    gone from git's own registry (`git worktree list`) - never merely "the remove command did not
    raise", which is what let a still-running predecessor keep its branch checked out while the code
    believed it had been released."""
    parent_root = _records.worktree_here(row.get("worktree") or ("%s/%s" % (_config.WORKTREE_ROOT, cid)))
    host_parent_root = _records.worktree_on_host(parent_root) if parent_root else ""
    if not host_parent_root:
        return True                                                # no native worktree to release
    if not _canvas.stop_before_removal(cid, who="handover-release"):    # stop-before-remove: the predecessor never runs over a released tree
        _common.log("handover:", "%s: the room is still running after the stop - its tree is not released" % str(cid)[:8])
        return False                                               # the handover stops the way it does for any release that did not verify
    ok = True
    for project in projects:
        repo = _records.project_on_host(project)
        path = _records.tree_checkout(host_parent_root, project)
        try:
            # rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees: never a
            # bare `git worktree prune` here - see rigcore.git.safe_prune_command's own docstring.
            _canvas.oh_post("/bash/execute_bash_command",
                    # Only the rig's own lock is lifted (`rig: ...`); a lock someone else took still holds the tree.
                    {"command": "%s; git -C %s worktree remove --force %s >/dev/null 2>&1; %s"
                                 % (_git.unlock_tree_script(repo, path).strip(), repo, path, _git.safe_prune_command(repo)), "timeout": 120})
        except Exception as e:                                     # noqa: BLE001
            ok = False
            _common.log("передача:", "дерево батька не відпустилось: %s" % str(e)[:80])
            continue
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": "git -C %s worktree list --porcelain" % repo,
                           "timeout": 60}) or {}
        except Exception as e:                                     # noqa: BLE001
            ok = False
            _common.log("передача:", "дерево батька не перевірилось: %s" % str(e)[:80])
            continue
        if path in str(out.get("stdout") or ""):
            ok = False
            _common.log("передача:", "дерево батька лишилось зареєстрованим: %s (%s)" % (project, path))
    return ok


# Mirrors review-server's `task_id_from_branch()` (host-scripts/review-server) - not an import: that
# process runs on the host with a direct path to the project tree, this one runs inside the
# studio-bridge container and reaches it only through the canvas's own bash tool.
BRANCH_TASK_RE = re.compile(r"^task/(.+)-[0-9a-f]{8}$")


def branch_task_id(project, branch):
    """The task id a `task/<project-slug>-<task-id>-<cid8>` branch names, checked against this
    project's own docs/TASKS (open or done) - "" for anything else, including a branch this rig did
    not name itself. Same rule as review-server's `task_id_from_branch`, read afresh here rather than
    imported, because the two run in different containers with no shared module path."""
    m = BRANCH_TASK_RE.match(str(branch or ""))
    if not m:
        return ""
    body = m.group(1)
    proj_slug = re.sub(r"[^a-z0-9]+", "-", str(project or "").lower()).strip("-")[:24]
    if proj_slug and body.startswith(proj_slug + "-"):
        body = body[len(proj_slug) + 1:]
    if not body:
        return ""
    home = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    try:
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": "ls %s/docs/TASKS %s/docs/TASKS/done 2>/dev/null" % (home, home),
                       "timeout": 30}) or {}
    except Exception:                                               # noqa: BLE001
        return ""
    ids = set()
    for line in str(out.get("stdout") or "").splitlines():
        line = line.strip()
        if line.endswith(".md"):
            ids.add(line[:-3])
    # Exact only: the branch name is cut to a length, so a prefix of it also names the parent of a stage task (`x-s2` -> `x`).
    return body if body in ids else ""


def backfill_task_from_branch(row, projects):
    """Write `row["task"]` from its own branch name when it is missing. Measured on c19f5a55: a blank
    `task` hid its branch from review-server's `existing_task_branch()`, worked around there (198357d)
    by falling back to the branch name at read time - this fixes it at the source, so the heir
    inherits a real task id instead of an empty one, and every other reader of this record sees it
    too. Returns True when it changed `row` (so the caller knows to save it)."""
    if row.get("task"):
        return False
    branch = row.get("branch")
    if not (branch and projects):
        return False
    task_id = branch_task_id(projects[0], branch)
    if not task_id:
        return False
    row["task"] = task_id
    return True


def abandon_heir(heir):
    """Undo a heir room that did not land on the branch it was meant to continue - stop, pause,
    delete. The same shape `start_conversation()` itself already uses when a claim race loses (see
    its own rollback, above): a room that cannot honestly continue the task is not left running on
    the wrong branch with a warning; it is removed, and the handover is refused."""
    for path in ("/conversations/%s/goal/stop", "/conversations/%s/pause"):
        try:
            _canvas.oh_post(path % heir, {})
        except Exception:                                           # noqa: BLE001
            pass
    try:
        _canvas.request("delete", "/conversations/" + str(heir), timeout=30)
    except Exception:                                               # noqa: BLE001
        pass


def _burn(event, heir, cid, row, projects, infra=False):
    """One line in the rooms-per-task ledger (`common.roomburn`): an heir of `cid` left `empty` (`infra`: the rig could not stand it on its branch). The
    heir's OPENING is recorded once, centrally, by `dispatch.start_conversation` (`record_new_room`: its start head and its place in the caps)."""
    _roomburn.note(_config.SNAP_DIR, event, heir, cid, projects[0] if projects else "", row.get("task") or "", infra=infra)
    if infra and projects and row.get("task"):
        _editsig.unnote_room(_config.SNAP_DIR, projects[0], row.get("task"))          # a room the rig removed before it ran is no attempt of this file version


def uncount_room(heir):
    """An heir the rig removed because it never started (`review.sweeps`): ledger line marked infra and the version count given back, so it is
    not counted against the task's caps (only rooms that worked are attempts)."""
    row = _records.recall_goal(heir) or {}
    _burn("empty", heir, row.get("inherit_of") or "", row, _records.row_projects(row), infra=True)


def _registered_heir_paths(repo, key):
    """The paths `git worktree list --porcelain` of `repo` lists for the tree with identity `key`, in the spelling git lists them; None when it cannot be read."""
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": "git -C %s worktree list --porcelain" % shlex.quote(repo), "timeout": 60}) or {}
    except Exception:                                            # noqa: BLE001
        return None
    return None if out.get("exit_code") not in (None, 0) else [line[len("worktree "):].strip() for line in str(out.get("stdout") or "").splitlines()
            if line.startswith("worktree ") and _tree_key(line[len("worktree "):]) == key]


def _repo_spellings(project, path):
    """`project`'s repository spellings to try for the registration listed at `path`; the root `path` stands under (`<root>/.worktrees/...`) goes first."""
    leaf = str(project or "").strip("/")
    roots = list(dict.fromkeys([_config.CANON_ROOT, _config.CANVAS_PROJECT_ROOT] + list(getattr(_config, "ROOT_ALIASES", ()) or ())))
    roots.sort(key=lambda root: not str(path).startswith(root.rstrip("/") + "/.worktrees/"))
    return [r.rstrip("/") + "/" + leaf for r in roots if r]


def release_heir_tree(heir_home, projects):
    """Let go of the dropped heir's own tree (`heir_home`, asked of the canvas BEFORE the room is deleted) and check against `git worktree list` that it is
    gone: its tree outlives its conversation and would refuse the predecessor put back afterwards ("held by another tree"). True when nothing of it is
    registered any more (also when it had no tree). Found by identity (`_tree_key`), removed in the spelling git LISTS it with the repository spelling that
    goes with it (`_repo_spellings`): CT 109 has both `/opt/data/projects/.worktrees/...` and `/workspace/.worktrees/...`, git 2.34 refuses any other pairing."""
    if not heir_home:
        return True
    key = _tree_key(heir_home)
    ok = True
    for project in projects:
        for path in _registered_heir_paths(_records.project_on_host(project), key) or []:
            for repo in _repo_spellings(project, path):
                try:
                    _canvas.oh_post("/bash/execute_bash_command",
                                    {"command": "%s; git -C %s worktree remove --force %s >/dev/null 2>&1; %s"
                                                % (_git.unlock_tree_script(repo, path).strip(), shlex.quote(repo), shlex.quote(path), _git.safe_prune_command(repo)), "timeout": 120})
                except Exception as e:                           # noqa: BLE001
                    _common.log("передача:", "дерево наступниці не відпустилось: %s" % str(e)[:80])
                now_listed = _registered_heir_paths(repo, key)
                if now_listed is not None and path not in now_listed:
                    break                                        # gone from git's own registry: the next spelling is not needed
        left = _registered_heir_paths(_records.project_on_host(project), key)
        if left is None or left:
            ok = False
            _common.log("передача:", "дерево наступниці лишилось зареєстрованим: %s (%s)" % (project, ", ".join(left or [heir_home])))
    return ok


def _drop_heir(heir, cid, row, projects):
    """`abandon_heir` for an heir that did nothing, counted as an empty room. Its tree is released too, verified. Returns whether it was released:
    only then may the predecessor be put back (a branch an heir's tree still holds would refuse it)."""
    try:
        heir_home = _git.task_home(heir) or ""                   # asked now: a deleted room is not asked
    except Exception:                                            # noqa: BLE001
        heir_home = ""
    abandon_heir(heir)
    released = release_heir_tree(heir_home, projects)
    _burn("empty", heir, cid, row, projects, infra=True)
    return released


# One notice per predecessor, not one per poll: a release or a switch that keeps failing would
# otherwise repeat the same sentence every 30-120s, the same one-shot shape as `_HOPELESS_TOLD` and
# `_SECOND_CEILING_TOLD` above.
_RELEASE_FAILED_TOLD = set()
# A handover that failed is not retried every pass: each attempt creates (and removes) a room. The 2026-09-29 incident
# (8d7a5ef7 -> a11062a2) was a loop of attempts over a heir the canvas never knew, and 2026-10-04 six heirs of 70993e8b
# in eight hours, each unable to stand on the task's branch: the ten-minute timer that stood here lived in the
# bridge's memory. The failure is now written into the predecessor's record and `common.handover_hold` decides.
_HANDOVER_WARNED = set()
HEIR_KEY_SAID = "heir_key_said"       # the predecessor's record field (a time): its heir's key wait was said to the owner, once, across the processes of goal-watch


def _handover_warn(cid, kind, text, detail, branch="", charge=True):
    """Remember a failed handover in the predecessor's record and say it once per predecessor and kind. The same failure
    twice in a row on one branch holds the handover until the reason changes (`handover_hold`), and says so once.
    `charge=False` only says it: the failure is already written where it belongs (the branch's wait, `_held_by_another_room`)."""
    row = _records.recall_goal(cid)
    held = False
    if row and charge:
        # the failure is the BRANCH's: the memory is kept on the branch too, so a second predecessor on it is held with the first
        # (`handover_hold`, 2026-11-21: two rooms on one branch burned four heirs for one refusal)
        at = branch or row.get("branch")
        result = []
        _hold.branch_update(_config.SNAP_DIR, at, lambda shared: result.append(_hold.failed(row, kind, at, detail, time.time(), shared=shared)))
        if not result:                                           # the branch's store was out of reach: the predecessor's own record still counts
            result.append(_hold.failed(row, kind, at, detail, time.time()))
        held = result[0]
        _records.save_goal(cid, row)
    said = [(kind, text)]
    if held:
        said.append(("handover_held", "Передачу справ призупинено: двічі поспіль те саме, нові кімнати не відкриваю, "
                                      "поки не зміниться гілка. Ця кімната працює далі."))
    for tag, words in said:
        if (str(cid), tag) not in _HANDOVER_WARNED:
            _HANDOVER_WARNED.add((str(cid), tag))
            _notify.room_notice(cid, words, tag, detail)


# The delay of a held branch, kept in this process when `handover-branches.json` cannot be written (else a retry on every pass): `{branch: (at, n)}`.
_HELD_LOCAL = {}


def hold_ready(row, now=None, cid=None):
    """`handover_hold.ready` for this predecessor, read with the memory of its branch (`handover_hold.branch_record`): a hold or a recent failure of
    another room on the same branch counts too. A LIVE hold set because another tree held the branch (`about_holder`) is lifted once the branch is free
    (one `git worktree list` per such hold; an unreadable list lifts nothing); any other hold lasts its TTL. `cid`: the predecessor (its own tree is not "another")."""
    row, now = row if row is not None else {}, time.time() if now is None else now
    branch = row.get("branch")
    shared = _hold.branch_record(_config.SNAP_DIR, branch)
    ready = _hold.ready(row, now, shared=shared)
    if ready[1] == "held":
        live = [h for h in (row.get("handover_hold"), shared.get("handover_hold")) if _hold.hold_live(h, branch, now)]
        if live and all(_hold.about_holder(h) for h in live):
            _project, path, readable = _branch_holder(cid, row, _records.row_projects(row), branch)
            if readable and not path:
                _hold.branch_update(_config.SNAP_DIR, branch, _hold.lift)
                _HELD_LOCAL.pop(branch, None)
                if row.get("handover_hold") is not None:
                    _hold.lift(row)
                    if cid:
                        _records.save_goal(cid, row)
                return _hold.ready(row, now, shared=_hold.branch_record(_config.SNAP_DIR, branch))
    if ready[0] and branch in _HELD_LOCAL and _HELD_LOCAL[branch][0] + _hold.RETRY_SECONDS > now:
        return False, "wait"                                      # the branch's delay could not be written to its store: kept here
    return ready


def _tree_key(path):
    """A tree's identity across the spellings git may have recorded it under: the host spelling, and the part after `/.worktrees/` (`<id>/<leaf>`) when it has one
    (`git.restore_tree_script` compares the same part). The panel leaves a panel-dispatched room's registration in the canvas spelling (`/workspace/.worktrees/...`)."""
    text = _records.worktree_on_host(str(path or "").strip()).rstrip("/")
    at = text.find("/.worktrees/")
    return text[at + len("/.worktrees/"):] if at >= 0 else text


def _dir_exists(path):
    """False only when the canvas says the directory is not there; an answer that cannot be read is "there" (the holder stays a holder)."""
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": "[ -d %s ] && echo THERE || echo GONE" % shlex.quote(path), "timeout": 30}) or {}
    except Exception:                                            # noqa: BLE001
        return True
    return "GONE" not in str(out.get("stdout") or "")


def other_holder(cid, row, projects, branch):
    """`_branch_holder` without its third answer: `(project, path)`, `("", "")` when there is no holder or it cannot be told."""
    return _branch_holder(cid, row, projects, branch)[:2]


def _branch_holder(cid, row, projects, branch):
    """`(project, path, readable)`: `(project, path)` of a worktree that is NOT the predecessor's own and has `branch` checked out, read from `git worktree list --porcelain`
    (what git itself will refuse the heir's checkout for: `fatal: '<branch>' is already used by worktree at ...`), else `("", "")`.
    "Own" is by identity (`_tree_key`), not by the spelling git lists. A registration whose directory is gone (git marks it `prunable`) is not a holder.
    An answer that cannot be read is not a holder, and is not "free" either: `readable` is False (no hold is lifted on it)."""
    parent_root = _records.worktree_here(row.get("worktree") or ("%s/%s" % (_config.WORKTREE_ROOT, cid)))
    host_parent_root = _records.worktree_on_host(parent_root) if parent_root else ""
    want = "branch refs/heads/%s" % branch
    readable = True
    for project in projects:
        repo = _records.project_on_host(project)
        own = _tree_key(_records.tree_checkout(host_parent_root, project)) if host_parent_root else ""
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                                  {"command": "git -C %s worktree list --porcelain" % repo, "timeout": 60}) or {}
        except Exception:                                        # noqa: BLE001
            readable = False
            continue
        if out.get("exit_code") not in (None, 0):
            readable = False
            continue
        for block in re.split(r"\n\s*\n", str(out.get("stdout") or "")):
            lines = [line.strip() for line in block.splitlines()]
            path = next((line[len("worktree "):].strip() for line in lines if line.startswith("worktree ")), "")
            if (path and want in lines and _tree_key(path) != own and not any(line.split(" ")[0] == "prunable" for line in lines)
                    and _dir_exists(path)):
                return project, path, True
    return "", "", readable


def _room_standing_in(path):
    """The id of the room whose own tree `path` is (its goal record's `worktree`), "" when none says so."""
    try:
        for other, record in _records.iter_goals():
            tree = _records.worktree_on_host(_records.worktree_here(record.get("worktree") or "")) if record.get("worktree") else ""
            if tree and (path == tree or path.startswith(tree.rstrip("/") + "/")):
                return str(other)
    except Exception:                                            # noqa: BLE001
        pass
    return ""


def _held_by_another_room(cid, row, projects, branch):
    """True when another room's tree holds the branch the heir would continue: then NO heir is created. One journal line names the
    holder, the failure is written on the BRANCH (`handover_hold.BRANCH_HELD`, a delay of RETRY_SECONDS for every predecessor on it),
    and the holder goes on (2026-11-21: the heir was made first, git refused it the branch, and it was deleted - four times)."""
    project, path, readable = _branch_holder(cid, row, projects, branch)
    if not path:
        if readable:                                             # an unreadable list is not "free": nothing is lifted on it
            _hold.branch_update(_config.SNAP_DIR, branch, _hold.lift)   # nobody else holds it: a wait (or a lapsed hold) that was only about a holder is over
            _HELD_LOCAL.pop(branch, None)
        return False
    holder = _room_standing_in(path)
    _common.log("передача:", "%s: гілку %s тримає дерево іншої кімнати %s (%s) - наступницю не створюю, нехай тримачка працює далі"
                % (str(cid)[:8], branch, str(holder)[:8] or "?", path))
    streak = _hold.branch_update(_config.SNAP_DIR, branch, lambda shared: (_hold.failed(
        {}, _hold.BRANCH_HELD, branch, "held by %s at %s" % (str(holder)[:8] or "?", path), time.time(), shared=shared),
        _hold.held_streak(shared, branch))[1])
    if streak is None:                                           # the store cannot be written: the delay and its streak are kept here
        streak = _HELD_LOCAL.get(branch, (0.0, 0))[1] + 1
        _HELD_LOCAL[branch] = (time.time(), streak)
    else:
        _HELD_LOCAL.pop(branch, None)
    if streak == _hold.BRANCH_HELD_NOTICE_AFTER:                 # said once: the streak passes this number once, and `_handover_warn` keeps it to one per predecessor
        _handover_warn(cid, _hold.BRANCH_HELD,
                       "Передача справ не відбувається: гілку `%s` тримає дерево іншої кімнати (%s), і так вже %d перевірки поспіль. "
                       "Ця кімната працює далі; якщо тримачка мертва - звільніть її дерево." % (branch, str(holder)[:8] or path, streak),
                       "held by %s at %s" % (str(holder)[:8] or "?", path), branch, charge=False)
    return True


def _heir_key_wait(cid, why):
    """Say once per predecessor that its heir waits for a room key of its own (`dispatch.KEY_REFUSED`): the room stays as it is and the handover is retried.
    Not a failed handover - nothing is counted toward `handover_hold`."""
    tag = "handover_heir_no_key"
    if (str(cid), tag) in _HANDOVER_WARNED:
        return
    _HANDOVER_WARNED.add((str(cid), tag))
    try:                                                         # goal-watch is a new process every pass: the mark that it was said lives in the predecessor's record
        record = _records.peek_goal(cid)
        if record and record.get(HEIR_KEY_SAID):
            return
        if record:                                               # never invent a record that would hold only the mark
            _records.update_goal(cid, lambda row: row.update({HEIR_KEY_SAID: time.time()}) or row, light=True)
    except Exception as e:                                       # noqa: BLE001 - the notice is evidence, not the door
        _common.log("handover:", "the heir's key wait mark was not kept: %s" % str(e)[:100])
    try:
        _notify.room_notice(cid, _i18n.t("handover.heir_no_key", why=str(why or "")[:160]), tag, str(why or "")[:200])
    except Exception as e:                                       # noqa: BLE001
        _common.log("handover:", "the heir's key wait was not said: %s" % str(e)[:100])


def _stop_and_pause(cid, why="handover: the room is stopped while the work moves"):
    _records.pause_and_note(cid, "handover", why)


def _canvas_knows(cid):
    """Whether the canvas API itself answers for this conversation - not whether a create call said so."""
    try:
        info = _canvas.oh_get("/conversations/%s" % cid)
    except Exception:                                            # noqa: BLE001
        return False
    return bool(info)


def _resume_quietly(cid):
    """Start a room this hand-over itself held or paused. Not asked again: the heir was admitted when it was created
    (`inherit_from` makes it replace its predecessor), and a predecessor put back after a failed hand-over takes back
    the lane it held a moment ago."""
    try:
        _room.resume_or_push(cid, restore=True)
    except Exception as e:                                       # noqa: BLE001
        _common.log("передача:", "%s не відновилась: %s" % (str(cid)[:8], str(e)[:100]))


def _put_back(cid, row, projects, branch):
    """A handover that failed after the predecessor let go of its tree gives the predecessor its tree, claims and lane back, so it goes
    on as before. 2026-11-05: 674352be's heir did not stand on the branch ("not a git repository"), the predecessor stayed paused
    with no tree and held one of pie-js's two places for the whole silent window (6 h) while its task waited. Returns whether it
    was put back; a tree that cannot be re-added leaves it paused (its place then lapses as any silent room's does)."""
    ok, why = _git.ensure_task_tree(_git.task_home(cid, row), projects, branch)
    if not ok:
        _common.log("handover:", "%s: its tree did not come back - the room stays paused: %s" % (str(cid)[:8], str(why)[:120]))
        return False
    _resume_quietly(cid)
    _restore_claims(cid, projects)
    return True


def _restore_claims(cid, projects):
    try:
        _git.claim_projects(cid, projects)
    except Exception as e:                                       # noqa: BLE001
        _common.log("передача:", "claim не повернувся: %s" % str(e)[:100])


def task_branch_of(cid, row, projects):
    """The branch a handover must continue: the goal record's own, else the one the predecessor's tree
    still stands on (a record can lose its `branch`), else the nearest ancestor's (`inherit_of`)."""
    if row.get("branch"):
        return row["branch"]
    home = _git.task_home(cid, row)
    if home:
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": "git -C %s branch --show-current" % home, "timeout": 30}) or {}
            current = " ".join(str(out.get("stdout") or "").split())
        except Exception:                                        # noqa: BLE001
            current = ""
        if current.startswith("task/"):
            return current
    seen = {str(cid)}
    older = str(row.get("inherit_of") or "")
    for _hop in range(5):
        if not older or older in seen:
            break
        seen.add(older)
        parent = _records.recall_goal(older) or {}
        if parent.get("branch"):
            return parent["branch"]
        older = str(parent.get("inherit_of") or "")
    return ""


def event_total(cid):
    """The room's event count - the one measure of "the context has grown" that the ceiling handover
    (`HANDOVER_EVENTS`) and the clean round (`CLEAN_ROUND_EVENTS`) share. None when the canvas cannot say."""
    try:
        count = _canvas.oh_get("/conversations/%s/events/count" % _canvas.events_target(cid)) or {}
        return int(count.get("count") if isinstance(count, dict) else count or 0)
    except Exception:                                            # noqa: BLE001
        return None


def maybe_auto_handover(key, cid, chat_id, thread, status=None):
    """Hand over to a successor if the history has become expensive. Returns the successor's id or None.

    The topic stays the same: we rebind it to the successor, because for a person this is the same task, and
    looking for it in a new topic is needless work. The hint flags are reset: they were about the previous conversation.
    """
    row = _records.recall_goal(cid)
    if not row or not row.get("objective"):
        return None
    if row.get("handed_over"):
        return None
    if status != "running" and end_unfinished(row):
        finish_end(cid, row)                                      # the rig ended it, the stop came late: committed, claims freed, the end told now
        return None
    if not hold_ready(row, cid=cid)[0]:
        return None                                               # a failed attempt is not repeated every pass
    # Merged work needs no hand-over: the branch is in master, and the conversation over it is history. This check
    # did not exist before, and a dead conversation with a merged branch entered the hand-over machinery every
    # twenty seconds for three days in a row (7565 passes on 044bc96e), reaching a refusal each time.
    if _mergetruth.is_merged(row):
        return None
    # The work is finished and waiting for a person: there is nothing to hand over and nothing to decide.
    if waits_for_person(cid, row):
        return None
    # A room in `error` that is neither at the step limit nor hopeless is looked at again after a growing wait, not
    # on every pass (96a5463c: 1,720 identical lines and as many event reads in 48 h).
    if status == "error":
        if not _ERROR_WAIT.due(str(cid)):
            return None
    else:
        _ERROR_WAIT.clear(str(cid))
        _ERROR_WAIT.clear("code:" + str(cid))
    total = event_total(cid)
    if total is None:
        return None
    # A room that stopped at the step limit failed the lane it ran on - whether or not there is anything to hand over (owner, 2026-10-21): the
    # credit is written first, so the heir below, a fix round or a new room of the dispatcher all start from it.
    at_wall = status == "error" and wall_reached(cid)
    if at_wall:
        row = credit_out_of_steps(cid, row)
    if total < _config.HANDOVER_EVENTS:
        if status == "error":
            _ERROR_WAIT.miss(str(cid), total)                    # the same event count again: asked again after a growing wait
        return None
    # Never mid-step: the end of a turn is `finished`, and so are exhausted steps. A conversation that reached the
    # iteration limit spent its history but not its work: the branch stands, and a successor must continue it.
    # Otherwise the task freezes exactly where a person finds it hardest to notice.
    #
    # The one exception: a `running` room that has already re-crossed a second, independent ceiling
    # (see `second_ceiling_reached` above) is force-evaluated through this same machinery rather than
    # exempted forever by still reporting `running` - that was exactly the gap `af4b7d15` demonstrated.
    forced_reason, over_calls = None, None
    if status not in ("finished", "error"):
        if status != "running":
            return None
        forced_reason, kind = second_ceiling_reached(cid, row)
        over_calls = forced_reason if kind == "calls" else None
        if not forced_reason:
            return None
        _common.log("передача:", "%s: другий поріг у running - %s" % (cid[:8], forced_reason))
        # Said once, not every poll: a room stuck at "half-written, no progress" a few lines below
        # returns None every cycle without handing over, and this would otherwise repeat the same
        # sentence every 30-120s until that clears - the same one-shot shape as `_HOPELESS_TOLD`.
        if str(cid) not in _SECOND_CEILING_TOLD:
            _SECOND_CEILING_TOLD.add(str(cid))
            _notify.room_notice(cid, "Кімната й досі `running` понад другий поріг (%s) - веду через передачу "
                             "справ як фінішовану." % forced_reason, "second_ceiling", forced_reason)
    # The step limit is a spent history; an unrecoverable internal error is a poisoned history. In both cases the
    # work is intact, and only a successor can continue it.
    if status == "error":
        if not (at_wall or resume_hopeless(cid)):
            _ERROR_WAIT.miss(str(cid), total)           # the same event count again: the wait doubles
            return None
        _ERROR_WAIT.clear(str(cid))
        _ERROR_WAIT.clear("code:" + str(cid))
        if at_wall and not row.get(_ladder.STEPS_OUT_SKIPPED):          # an infra end moves no rung: the heir goes on as it always did
            over_calls = "the step limit"          # its lane failed (credited above): the heir starts on the rung the ladder says, as after the calls ceiling
    projects = row.get("projects") or []
    # The plan the skill asks for is `docs/plans/PLAN-<task>.md`; a room whose objective names no plan still has it.
    left = _records.open_plan_items(projects, _records.plan_names(row.get("objective"))
                                    or (_records.plan_names(_prompts.plan_path(row.get("task")))
                                        if row.get("task") else []))
    # A closed plan and a red suite are not "done": a plan speaks of the author's intention, a suite of whether it
    # works. Two failing tests are work, however many boxes are ticked.
    # `left is None` is "no plan file named / could not count": unknown, not finished. Only a counted zero is closed.
    # (rig-bridge-2026-10-03: a plan-less room was read as finished and never handed over at the ceiling.)
    if left is not None and not left and row.get("test_green") is not False:
        return None                                              # робота скінчилась - передавати нічого
    # And only when there is something whole to hand over: either nothing in the tree is half-written, or a plan item was just closed.
    dirty = 0
    # We look for the half-written in the task's own tree. The canonical directory stands on master and is almost
    # always clean, so a check there answered "there is nothing" about work it never saw.
    home = _git.task_home(cid, row)
    for project in projects:
        where = home or ("%s/%s" % (_config.CANVAS_PROJECT_ROOT, project))
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": "git -C %s status --porcelain | wc -l" % where,
                           "timeout": 60}) or {}
            parts = str(out.get("stdout") or "0").split()
            dirty += int(parts[0]) if parts and parts[0].isdigit() else 0
        except Exception:                                        # noqa: BLE001
            dirty += 1                                           # не знаємо - вважаємо, що недописане є
    if left is None:
        # Unknown plan: hand over only when there is work to carry - a dirty tree or commits on the branch.
        # A half-written tree is exactly the work a plan-less room has (nobody can commit before the end), so
        # there is no "wait for a boundary" here: no plan item exists whose closing would mark one.
        if not dirty:
            empty = _git.branch_is_empty(cid, projects, row.get("branch"), fresh=True)   # decides: never on a cached count
            if empty is not False:
                return None                                      # empty branch, clean tree: nothing to hand over
    seen = row.get("handover_left")
    row["handover_left"] = left
    _records.save_goal(cid, row)
    progressed = seen is not None and left is not None and left < int(seen)
    if dirty and not progressed and left is not None:
        _common.log("передача:", "%s чекає межі: %d незакомічених, пунктів %s (було %s)"
            % (cid[:8], dirty, left, seen))
        return None
    _common.log("передача:", "%s доросла до %d подій, лишилось %s пунктів" % (cid[:8], total, left))
    branch = task_branch_of(cid, row, projects)
    if branch and not row.get("branch"):
        row["branch"] = branch                                    # the record lost it; put it back
        _records.save_goal(cid, row)
    if branch and backfill_task_from_branch(row, projects):
        _records.save_goal(cid, row)
    # The order (2026-09-29, 8d7a5ef7 -> a11062a2): the predecessor is stopped only AFTER the heir exists
    # and the canvas API confirms it. The old order paused the predecessor first and trusted whatever
    # `start_conversation` returned, so a heir the canvas never knew left the task with two paused rooms.
    #   1. create the heir on its native branch only (`keep_native_branch`: no task branch of its own),
    #   2. ask the canvas for it, and hold it while the tree changes hands,
    #   3. stop the predecessor, commit its work, release its worktree (verified against git),
    #   4. put the heir on the predecessor's branch (verified), then let it start.
    # Any failure before step 3 leaves the predecessor exactly as it was, live; after step 3 the heir is
    # removed and the predecessor's (committed) branch is left free.
    # rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes: the heir starts from the task
    # block (TASK / DONE WHEN on its own tree key / FILES), never from the objective's stacked fix rounds.
    block = _check.task_block_for(cid, row, worktree=_prompts.WORKTREE_SLOT)
    text = (block + _common.NL + _common.NL
            + _i18n.tr("handover_previous_grown", total)
            + ((_common.NL + _common.NL + _i18n.tr("handover_run_red", _findings.clean_test_line(row.get("test_line")))
                + (_common.NL + _common.NL + "```" + _common.NL + str(row.get("test_fail_excerpt"))[:1200] + _common.NL + "```"
                   if row.get("test_fail_excerpt") else "")
                + _common.NL + _common.NL + _i18n.tr("handover_make_green"))
               if row.get("test_green") is False else "")
            + (_common.NL + _common.NL + _i18n.tr("handover_task_branch", branch)
               if branch else ""))
    # The brief is the first thing the heir reads (2026-10-06: df7e807b asked twice "give me the files"; the review brief came
    # 2h33m later): the open findings with file:line, and the branch state, in the same message as the task.
    ahead = None
    try:
        ahead = _git.branch_load(projects[0], branch) if projects and branch else None
    except Exception:                                            # noqa: BLE001
        pass
    extra = _note.heir_sections(open_findings(row), branch, ahead)
    if extra:
        text += _common.NL + _common.NL + extra
    # The heir continues the task, so it continues its record too - the fix-round budget, the review rounds and findings - exactly as a
    # clean-round heir does (`CARRY_KEYS`); the lane ladder is its predecessor's HISTORY (`ladder_history`), not its own count. Carried only the objective, each ceiling heir
    # began at review round 1 on its own lane: pie-js-24-s15's 96a5463c had spent 2 rounds and failed `plan` twice, its heir
    # a00c4ef0 started at 0 rounds on `code`, and four heirs in a row got the same blockers without the ladder ever moving.
    heir_lane = None
    if over_calls:
        # The calls ceiling ended an attempt that never said done: the ladder moves one rung, exactly as for a rejected one
        # (`rotate_worker` records the rung without switching this room; the heir starts on it). The attempt also counts as one more
        # failed round for the heir's own later rejections (`repeat_escalations`, carried), so a strong attempt that runs over again
        # reaches `split`.
        rung, lane = _ceiling_rung(cid, row)
        if rung == "wait":
            return None                                          # no usable next lane now: asked again next pass, nothing stopped
        row = _records.recall_goal(cid) or row                    # `rotate_worker` saved the ladder: never save the stale copy over it
        if not at_wall:                                           # a room at the step limit carries `steps_out` already (`credit_out_of_steps`)
            row["ceiling_cut"] = True                             # the cut room counts in `parked`'s chain though it was never reviewed
            _records.save_goal(cid, row)
        if rung in (_ladder.RUNG_SPLIT, _ladder.RUNG_PARK):
            _end_over_ceiling(cid, row, projects, branch, rung, over_calls)
            return None
        heir_lane = lane or None
    carry = {k: row[k] for k in CARRY_KEYS if k in row}
    carry["objective"] = carry["task_block"] = block
    if over_calls:
        carry["repeat_escalations"] = int(row.get("repeat_escalations") or 0) + 1
    return _hand_over(key, cid, chat_id, thread, row, projects, branch, text,
                      "Ця розмова доросла до %d подій - передала справи новій (%%s). Топік, гілка й ціль ті самі." % total,
                      carry=carry, heir_lane=heir_lane)


def _ceiling_rung(cid, row):
    """`(rung, lane)` the next attempt of a task whose room ran over the calls ceiling takes: `lanes.rotate_worker`'s own decision (record
    only - the room is not switched), read back from the `ladder_state` it saved. `wait` when no next lane is usable now."""
    status, _lane = _lanes.rotate_worker(cid, row, _fixbudget.review_rounds(row), record_only=True)
    if status == "wait":
        return "wait", ""
    state = (_records.recall_goal(cid) or {}).get("ladder_state") or {}
    return str(state.get("rung") or status), str(state.get("lane") or "")


def _stopped(cid, tries=3):
    """Whether the canvas now reports this room as not running - the stop is a request, not a fact (`/goal/stop` and `/pause` are not
    synchronous with the agent letting go)."""
    for i in range(tries):
        try:
            seen = str((_canvas.oh_get("/conversations/%s" % cid) or {}).get("execution_status") or "").lower()
            if seen and seen != "running":                       # an empty answer says nothing: it is not "stopped"
                return True
        except Exception:                                        # noqa: BLE001
            return False
        if i + 1 < tries:
            time.sleep(1.0)
    return False


def _end_over_ceiling(cid, row, projects, branch, rung, why, stop_why=None, stop=True):
    """The ladder ended for a room over the calls ceiling (`split`, or `park` for a stage of a stage): the room is stopped and the stop is checked
    before anything is released - a room still running keeps its claims and the next pass asks again (the ladder is already recorded and
    is told once; `finish_end` is that pass for a room that stopped late). Then its work is committed, its claims freed, and `lanes.end_ladder`
    says what happens next (the dispatcher reads the `ladder_state` and cuts or parks the task: no new room opens on it). `stop=False`: the
    caller saw the room stopped already, so it is not paused (and its pause recorded) a second time."""
    if stop:
        _stop_and_pause(cid, **({"why": stop_why} if stop_why else {}))
    if not _stopped(cid):
        _common.log("передача:", "%s: стеля викликів - кімната не зупинилась, claim не звільняю" % str(cid)[:8])
        return False
    try:
        _records.save_trajectory(cid)
    except Exception:                                            # noqa: BLE001
        pass
    _git.git_commit_task(projects, "робота перед кінцем драбини", cid=cid)
    _git.release_claims(cid)
    _lanes.end_ladder(cid, row, rung)
    _common.log("передача:", "%s: стеля викликів (%s) - драбина закінчилась: %s" % (str(cid)[:8], why, rung))
    return True


def end_unfinished(row):
    """True when the rig ended this room on purpose (`ceiling_cut`: the calls ceiling, the action budget, a repeat), its ladder's end is
    recorded (`ladder_state` rung split or park) and that ending never finished: the stop was not seen in time, so the work was not committed,
    the claims not freed and the end not told (`lanes.end_ladder` sets `told`). A handed-over room is its heir's business."""
    state = (row or {}).get("ladder_state")
    state = state if isinstance(state, dict) else {}
    return bool((row or {}).get("ceiling_cut") and state.get("rung") in _places.LADDER_ENDS and not state.get("told")
                and not (row or {}).get("handed_over"))


def finish_end(cid, row):
    """Finish the ending `end_unfinished` names, now that the room is not running (`maybe_auto_handover`, every poll of the room): its work
    committed, its claims freed, the end told. Every ending of this kind waited for "the next step" of the room to try again (`nudge_budget`
    counts actions), and a room paused by the ending takes none: 689747e6 (pie-js, 2026-10-26 20:18) was paused at 262 actions, the canvas
    showed the stop 16 minutes later, and its claims, its uncommitted work and its place stayed with it. True when the ending finished."""
    state = row.get("ladder_state") or {}
    projects = row.get("projects") or []
    done = _end_over_ceiling(cid, row, projects, task_branch_of(cid, row, projects), state.get("rung"), str(state.get("why") or ""), stop=False)
    if done:
        _common.log("handover:", "%s: the end of its ladder finished after the stop (%s)" % (str(cid)[:8], state.get("rung")))
    return done


BY_CLASS_SETTING = "lifecycle.budget_by_class"


def _by_class():
    """True while the budgets are read from the merged rooms of the room's own class (setting `lifecycle.budget_by_class`, default on); off pools them."""
    try:
        import rigcore.common.settings as _settings
        return bool(_settings.get(BY_CLASS_SETTING))
    except Exception:                                            # noqa: BLE001 - the default is per class
        return True


def room_class(cid, row):
    """The class whose merged rooms a task room's budgets are read from (`actionbudget.CLASSES`: whole, stage, deeper), or None - pooled - with the setting
    `lifecycle.budget_by_class` off. The cut depth of its task (`lanes.task_cut_depth`, read where the tree is) is stamped once on its record
    (`actionbudget.DEPTH_KEY`): the samples of later rooms read it, and this room reads no task file again."""
    if not _by_class():
        return None
    row = row or {}
    depth = row.get(_actions.DEPTH_KEY)
    if isinstance(depth, bool) or not isinstance(depth, int):
        try:
            depth = int(_lanes.task_cut_depth(row))
        except Exception:                                        # noqa: BLE001 - unread: the id's marks say it, nothing is stamped
            return _actions.goal_row_class(row)
        if cid:
            _records.update_goal(cid, lambda fresh: fresh.update({_actions.DEPTH_KEY: depth}) or fresh, light=True)
    return _actions.class_of_depth(depth)


def _class_samples(key, cls):
    """The `key` stamps of the merged, not heir-assisted rooms of the last `ACTION_BUDGET_DAYS` days, of class `cls` (None: all of them)."""
    return _actions.samples(list(_records.iter_goals()), time.time(), _config.ACTION_BUDGET_DAYS, key, cls=cls)


STALL_SWITCH_WAIT_KEY = "stall_switch_wait"     # goal record: the stall cut held because its move up the ladder did not take, `{steps, n, at}`
STALL_SWITCH_RETRY_STEPS = 5                     # actions between two tries of that move (one try per poll would call switch_llm every few seconds)
CLASS_FLOOR_SETTING = "lifecycle.budget_floor_%s"    # per class (`actionbudget.CLASSES`): the rank of the pooled merged rooms that is the class's least budget


def class_floor(cls):
    """The least action budget of a room of class `cls` (owner, 2026-11-20): `ACTION_BUDGET_FLOOR`, raised to the rank `lifecycle.budget_floor_<cls>` (+
    `ACTION_BUDGET_MARGIN`) of the merged rooms of EVERY class (`actionbudget.pooled_floor`) - the class's own reading can raise its budget, never take it
    under the pooled one. None (pooled anyway) or a setting of 0: `ACTION_BUDGET_FLOOR` alone."""
    floor = int(_config.ACTION_BUDGET_FLOOR)
    if not cls:
        return floor
    try:
        percent = _setting_int(CLASS_FLOOR_SETTING % cls)
    except Exception:                                            # noqa: BLE001 - an unknown class or an unread store: the fixed floor
        return floor
    return _actions.pooled_floor(_class_samples(_actions.KEY, None), percent, floor, _config.ACTION_BUDGET_MIN_ROOMS, _config.ACTION_BUDGET_MARGIN)


def action_budget(cls=None):
    """The actions a task room of class `cls` may take (`common.actionbudget`; `room_class`, None pools every class): the rank `ACTION_BUDGET_PERCENT` of the merged,
    not heir-assisted rooms of that class of the last `ACTION_BUDGET_DAYS` days, between `class_floor(cls)` (`ACTION_BUDGET_FLOOR`, raised to the pooled rank the
    owner set for the class) and the step limit; the step limit while fewer than `ACTION_BUDGET_MIN_ROOMS` of that class say it. Re-read at most every ten minutes."""
    def derive():
        return _actions.budget(_class_samples(_actions.KEY, cls), _config.ACTION_BUDGET_PERCENT, class_floor(cls), _config.TASK_ITERATIONS,
                               _config.ACTION_BUDGET_MIN_ROOMS, _config.ACTION_BUDGET_MARGIN)
    return _common.cached("action-budget:%s" % (cls or "all"), 600, derive)


def stretch_limit(cls=None):
    """The actions a task room of class `cls` may take after an edit before it is asked to run its check (`common.teststretch`): the same reading as
    `action_budget` - the `ACTION_BUDGET_PERCENT`-th rank over the merged, not heir-assisted rooms of that class of the last `ACTION_BUDGET_DAYS` days, of their
    longest such stretch (the goal record's `test_stretch`) - with no floor and no margin; the step limit while fewer than `ACTION_BUDGET_MIN_ROOMS` rooms say
    it, so a rig with no data nudges no one."""
    def derive():
        return _actions.budget(_class_samples(_stretch.KEY, cls), _config.ACTION_BUDGET_PERCENT, 0, _config.TASK_ITERATIONS, _config.ACTION_BUDGET_MIN_ROOMS)
    return _common.cached("test-stretch-limit:%s" % (cls or "all"), 600, derive)


EDGE_SETTING = "lifecycle.measure_at_budget_edge"
EDGE_MARK = "budget_edge_check"          # goal record: the one measurement the action-budget edge started, `{head, at, done, green, why}`
EDGE_DEADLINE_S = _waits.EDGE_MEASURE_DEADLINE_S      # (30 min) a measurement still pending this long after it started is given up on: the room is cut as before
EDGE_WAIT_STEP_S = _waits.EDGE_MEASURE_POLL_S        # how often the measuring thread looks whether another rig step on the room has ended
EDGE_GREEN, EDGE_PENDING = "green", "pending"
_EDGE_RUNS = {}                          # {cid: the thread measuring it}: one run per room in this process
_EDGE_LOCK = threading.Lock()


def _edge_on():
    try:
        import rigcore.common.settings as _settings
        return bool(_settings.get(EDGE_SETTING))
    except Exception:                                            # noqa: BLE001 - the default is on
        return True


def _edge_measure(cid, head):
    """The measuring thread of `green_at_the_edge`: wait (up to `EDGE_DEADLINE_S`) while another rig step works on this room (`places.step_in_flight`:
    the merge loop's own `check_gate_run` stamps `measurement`), so two runs of one room's check never overlap - this one then reads the other's answer
    cached for the head -, run the task check once, and write the verdict on `EDGE_MARK`."""
    started, green, line, why = time.time(), None, "", ""
    try:
        while _places.step_in_flight(_records.recall_goal(cid) or {}) and time.time() - started < EDGE_DEADLINE_S:
            time.sleep(EDGE_WAIT_STEP_S)
        green, line = _check.check_gate_run(cid)
    except Exception as e:                                       # noqa: BLE001 - not measured: the next poll cuts as before
        why = "the check did not run: %s" % str(e)[:120]
    try:
        fresh = _records.recall_goal(cid) or {}
        ok = green is True and _outcome.gate_green(fresh, _git.row_head(cid, fresh))
        _records.update_goal(cid, lambda rec: rec.update({EDGE_MARK: dict(rec.get(EDGE_MARK) or {}, done=True, green=ok, why=why)}) or rec)
        said = why or str(line or "")
        _common.log("budget:", "%s: at the action-budget edge the check on %s is %s%s" % (
            str(cid)[:8], str(head)[:12], "green - no cut, the room reports" if ok else "not green", (" (%s)" % said[:120]) if said else ""))
    finally:
        with _EDGE_LOCK:
            _EDGE_RUNS.pop(str(cid), None)


def _edge_start(cid, head):
    """Start the one measuring thread of room `cid` (a daemon: it never holds the bridge up). False when one already runs in this process."""
    with _EDGE_LOCK:
        if str(cid) in _EDGE_RUNS:
            return False
        thread = threading.Thread(target=_edge_measure, args=(cid, head), name="budget-edge-%s" % str(cid)[:8], daemon=True)
        _EDGE_RUNS[str(cid)] = thread
    thread.start()
    return True


def green_at_the_edge(cid, row, head):
    """`EDGE_GREEN`, `EDGE_PENDING` or "" (cut) for a room at its action-budget edge whose head the record has not measured green (2026-11-03: 3 of 9 live
    ladder parks had a check measured green on the room's head after the cut - `outcome.gate_green` reads the record and measures nothing).

    The task check (`gate.check.check_gate_run`) runs ONCE per room, in a daemon thread - never in the events loop, which supervises every room, while a
    check may take many minutes (an e2e run, a full suite). `EDGE_MARK` is stamped when it starts. While it is pending the room is not cut (`EDGE_PENDING`);
    measured green on the room's head: no cut (`EDGE_GREEN`); measured not green, or the run failed: cut as before; still pending after `EDGE_DEADLINE_S`
    (a run that hangs, a bridge restarted under it): cut as before, and said. A record that names no check (`check_cmd`), a head it already measured,
    or the setting off (`lifecycle.measure_at_budget_edge`) starts nothing: the record decides, as before."""
    row = row or {}
    if not _edge_on():
        return ""
    mark = row.get(EDGE_MARK) if isinstance(row.get(EDGE_MARK), dict) else None
    if mark:
        if mark.get("done"):
            return EDGE_GREEN if mark.get("green") and _outcome.gate_green(row, head) else ""
        if time.time() - float(mark.get("at") or 0) < EDGE_DEADLINE_S:
            return EDGE_PENDING
        _common.log("budget:", "%s: the check started at the action-budget edge is still not measured after %d min - the room is cut as before"
                    % (str(cid)[:8], EDGE_DEADLINE_S // 60))
        return ""
    if not head or not row.get("check_cmd") or (row.get("check_head") == head and row.get("check_green") in (True, False)):
        return ""
    _records.update_goal(cid, lambda fresh: fresh.update({EDGE_MARK: {"head": head, "at": time.time()}}) or fresh)
    _edge_start(cid, head)
    _common.log("budget:", "%s: at the action-budget edge the check of %s runs once off the events loop; no cut while it runs" % (str(cid)[:8], str(head)[:12]))
    return EDGE_PENDING


def end_over_action_budget(cid, row, steps):
    """A task room that has taken `steps` actions, past `action_budget()` with no green run of its own head, is ended and its task or stage handed back to the
    re-split (`_end_burned`: the same ending as a ladder that ran out) - at `ACTION_BUDGET_NO_PROGRESS_PERCENT` of the budget already when it made no progress
    in its last `ACTION_BUDGET_PROGRESS_WINDOW_PERCENT` of its actions (`actionbudget.stalled`; the stamp `progress_at` is kept by `nudges.nudge_budget`).
    A room with a green run is reporting and is left to finish. True when it ended the room
    now, False when it did nothing or the room did not stop yet (asked again on its next step). Not for a room the review approved, one waiting for a merge or
    merged, one in a fix round (its own budget), or one already ended this way."""
    state = (row or {}).get("ladder_state") or {}
    if _ceiling.skip(row) or _parked.waits_for_merge(row) or row.get("fix_rounds_history") or (state.get("by") == _actions.KEY and state.get("told")):
        return False
    cls = room_class(cid, row)
    limit = action_budget(cls)
    whole = _actions.over(steps, limit, _config.TASK_ITERATIONS)
    if not whole and not _actions.stalled(steps, limit, _config.TASK_ITERATIONS, row.get(_actions.PROGRESS_KEY), _config.ACTION_BUDGET_NO_PROGRESS_PERCENT,
                                          _config.ACTION_BUDGET_PROGRESS_WINDOW_PERCENT):
        return False
    head = _git.row_head(cid, row)
    if _outcome.gate_green(row, head):
        return False                                             # a green run on its head: it is reporting, not exploring
    if green_at_the_edge(cid, row, head):
        return False                                             # measured green (no cut: it reports), or being measured off the events loop (asked again next step)
    why = _i18n.t("lanes.action_budget_why" if whole else "lanes.action_budget_stalled_why", steps=steps, budget=limit, window=_config.ACTION_BUDGET_PROGRESS_WINDOW_PERCENT)
    if not whole:
        moved = row.get(SWITCH_KEY) if isinstance(row.get(SWITCH_KEY), dict) else None
        if moved:
            mark = moved.get("steps")
            if mark is None:                                     # moved by the commit guard: its fresh budget is counted in actions from here
                _records.update_goal(cid, lambda fresh: fresh.update({SWITCH_KEY: dict(fresh.get(SWITCH_KEY) or {}, steps=int(steps))}) or fresh)
                return False
            if int(steps) < int(mark) + int(moved.get("fresh") or switch_fresh_calls(cls)):
                return False                                     # still inside its fresh budget on the rung it was moved to
        else:
            # owner, 2026-11-20: the stall cut falls on the NEXT lane, never before the switch was made - a switch that did not take holds the cut and is
            # tried again every STALL_SWITCH_RETRY_STEPS actions; the whole budget (`over`) still ends the room.
            wait = row.get(STALL_SWITCH_WAIT_KEY) if isinstance(row.get(STALL_SWITCH_WAIT_KEY), dict) else {}
            if wait and int(steps) < int(wait.get("steps") or 0) + STALL_SWITCH_RETRY_STEPS:
                return False
            tried = switch_attempt(cid, row, "stalled", steps, why)
            if tried == SWITCH_TOOK:
                return SWITCHED
            if tried == SWITCH_FAILED:
                tries = int(wait.get("n") or 0) + 1
                _records.update_goal(cid, lambda fresh: fresh.update({STALL_SWITCH_WAIT_KEY: {"steps": int(steps), "n": tries, "at": time.time()}}) or fresh)
                _common.log("budget:", "%s: no progress at %d actions, but the move up the ladder did not take (try %d): no stall cut before it - asked again in %d "
                            "actions, the whole budget (%d) still ends it" % (str(cid)[:8], steps, tries, STALL_SWITCH_RETRY_STEPS, limit))
                return False
        _common.log("budget:", "%s: loop guard - no tree change and no green run in the last %d%% of %d actions: stopped at %d%% of the budget (%d), not run to the ceiling"
                    % (str(cid)[:8], _config.ACTION_BUDGET_PROGRESS_WINDOW_PERCENT, steps, _config.ACTION_BUDGET_NO_PROGRESS_PERCENT, limit))
    return _end_burned(cid, row, why, _actions.KEY, action_budget_cut={"steps": int(steps), "budget": int(limit), "at": time.time(), "stalled": not whole})


NO_CHANGE_FLOOR_SETTING = "lifecycle.no_change_floor_calls"
NO_CHANGE_CEILING_SETTING = "lifecycle.no_change_ceiling_calls"
FRESH_PERCENT_SETTING = "lifecycle.switch_fresh_percent"
FRESH_FLOOR_SETTING = "lifecycle.switch_fresh_floor_calls"
FRESH_CEILING_SETTING = "lifecycle.switch_fresh_ceiling_calls"
SWITCH_KEY = "stuck_switch"      # goal record: the one move up its ladder a room that changed no file got instead of its end, `{at, kind, from, to, pick, fresh, calls, steps}`
SWITCHED = "switched"            # what `end_over_no_change` / `end_over_action_budget` answer when the room was moved (or its fresh budget began), not ended: truthy


def _setting_int(key):
    """An owner setting as an int; its registry default when the store cannot be read (`common.settings.get` gives the default for a missing store)."""
    import rigcore.common.settings as _settings
    try:
        return int(_settings.get(key))
    except Exception:                                            # noqa: BLE001 - the registry's own default
        return int(_settings.BY_KEY[key].default)


def _clamp(value, floor, ceiling):
    """`value` within [`floor`, `ceiling`]; a floor above the ceiling loses to it (as `actionbudget.budget`)."""
    return int(min(int(ceiling), max(int(floor), int(value))))


def no_change_limit(cls=None):
    """The calls a task room of class `cls` (`room_class`; None pools every class) may take with no changed file of its tree before the commit guard's second rung
    moves it up its ladder (`switch_before_end`), and the second time ends it (owner, 2026-11-20: from data, like `action_budget`): the `ACTION_BUDGET_PERCENT`-th
    rank, plus `ACTION_BUDGET_MARGIN`, of the calls the merged, not heir-assisted rooms of that class of the last `ACTION_BUDGET_DAYS` days took before their FIRST
    changed file (`actionbudget.FIRST_CHANGE_KEY`), held between the settings `lifecycle.no_change_floor_calls` and `lifecycle.no_change_ceiling_calls`; the ceiling
    while fewer than `ACTION_BUDGET_MIN_ROOMS` rooms of the class carry the stamp (a record from before it says nothing). Re-read at most every ten minutes."""
    def derive():
        floor, ceiling = _setting_int(NO_CHANGE_FLOOR_SETTING), _setting_int(NO_CHANGE_CEILING_SETTING)
        return _actions.budget(_class_samples(_actions.FIRST_CHANGE_KEY, cls), _config.ACTION_BUDGET_PERCENT, min(floor, ceiling), ceiling,
                               _config.ACTION_BUDGET_MIN_ROOMS, _config.ACTION_BUDGET_MARGIN)
    return _common.cached("no-change-limit:%s" % (cls or "all"), 600, derive)


def no_change_rungs(cls=None):
    """`(rung1, rung2)` of the commit guard for a task room of class `cls` (`supervise.stall.commit_progress_recover`): the nudge at half of `no_change_limit(cls)`,
    the move up the ladder (then the end) at the limit itself. With the default settings 20-50 and 40-100 calls."""
    limit = no_change_limit(cls)
    return max(1, limit // 2), limit


def no_change_first_rung_min():
    """The smallest first rung of the commit guard over every class and the pooled reading: under it no task room is asked anything, whatever its class."""
    return min(no_change_rungs(cls)[0] for cls in (None,) + _actions.CLASSES)


def switch_fresh_calls(cls=None):
    """The calls a room of class `cls` moved up its ladder for making no change has on the new rung to change a file (`switch_before_end`):
    `lifecycle.switch_fresh_percent` of `no_change_limit(cls)`, held between `lifecycle.switch_fresh_floor_calls` and `lifecycle.switch_fresh_ceiling_calls` (40 with
    the defaults and no data); 0 when the share is 0 - the owner's off: nothing is switched, the room is ended as before."""
    percent = _setting_int(FRESH_PERCENT_SETTING)
    if percent <= 0:
        return 0
    return _clamp(math.ceil(no_change_limit(cls) * percent / 100.0), _setting_int(FRESH_FLOOR_SETTING), _setting_int(FRESH_CEILING_SETTING))


CONTEXT_EVENT_KINDS = ("Error", "Condens")     # the event kinds (by part of the name) whose text may say the context ran out


def context_trouble(events):
    """True when a room's recent `events` say its context ran out: an error or condensation event whose text names the window (`scrub.CONTEXT_MARKS`), or a
    condensation that failed or timed out."""
    for event in events or []:
        if not isinstance(event, dict) or not any(part in str(event.get("kind") or "") for part in CONTEXT_EVENT_KINDS):
            continue
        text = " ".join(str(event.get(field) or "") for field in ("detail", "error", "message", "content", "summary")).lower()
        if any(mark in text for mark in _scrub.CONTEXT_MARKS):
            return True
        if "condens" in text and any(word in text for word in ("fail", "timed out", "timeout", "error")):
            return True
    return False


def switch_before_end(cid, row, kind, count, why):
    """Move a task room that is about to be ended for changing no file (`kind`: `no_change`, the commit guard's second rung at `count` calls; `stalled`, the
    action budget's no-progress cut at `count` actions; `why` the sentence of that end) ONE rung up its ladder instead (owner, 2026-11-20: switch the model
    first, end only after). The rung is `lanes.stuck_rung` (the next lane of its ladder that has not failed the task and is usable now, a free one first, a
    larger context after context trouble - `context_trouble` of its last events -, another model family); the switch is `lanes.switch_and_verify` (switch_llm,
    read back). Then the old lane is a failed attempt of the task (`lanes.note_stuck_switch`), the move is stamped `SWITCH_KEY` with its fresh budget
    (`switch_fresh_calls`), the room's new model is told what happened and to start with one edit, and the card and the notices say it in one line.

    True when the room now runs on the new lane. False - and the caller ends the room as before - when the setting is off, the room was moved once already,
    no rung is left (or only a paid one the money rules refuse), or the switch did not take (`switch_attempt` tells the last apart)."""
    return switch_attempt(cid, row, kind, count, why) == SWITCH_TOOK


SWITCH_TOOK, SWITCH_NONE, SWITCH_FAILED = "took", "none", "failed"     # `switch_attempt`: moved / nothing to try (off, moved once, no rung) / tried and it did not take


def switch_attempt(cid, row, kind, count, why):
    """`switch_before_end`, answering what happened: `SWITCH_TOOK` (the room runs on the next lane), `SWITCH_NONE` (nothing to try: the setting off, the room
    moved once already, no rung left) or `SWITCH_FAILED` (a rung was there but the move did not happen: the gateway's lanes or the rung could not be read, or
    `switch_and_verify` did not see the new model - 2026-11-20: all three first-level stages cut for no progress were cut in the SAME second their switch
    'did not stick'; 5d73fba7's switch took two minutes later). The action budget's stall cut waits on `SWITCH_FAILED` (`end_over_action_budget`)."""
    fresh = switch_fresh_calls(room_class(cid, row))
    if fresh <= 0 or (row or {}).get(SWITCH_KEY):
        return SWITCH_NONE
    rows = _gateway.litellm_tiers(max_age=60.0)
    if not rows:
        _common.log("budget:", "%s: no file changed - the gateway's lanes cannot be read, no rung is chosen blind" % str(cid)[:8])
        return SWITCH_FAILED
    want_context = context_trouble(room_events(cid))
    try:
        lane, pick, ladder, was = _lanes.stuck_rung(cid, row, want_context, rows=rows)
    except Exception as e:                                       # noqa: BLE001 - no rung read: not tried
        _common.log("budget:", "%s: no file changed - the rung could not be read: %s" % (str(cid)[:8], str(e)[:100]))
        return SWITCH_FAILED
    if not lane:
        _common.log("budget:", "%s: no file changed - no rung to move to (%s): ended as before" % (str(cid)[:8], pick))
        return SWITCH_NONE
    money = lane == _ladder.LAST_CHANCE_LANE
    if money:
        _lanes.note_last_chance_attempt(cid, was, why)           # the ledger's entry is written BEFORE the switch, as `rotate_worker` does
    took = _lanes.switch_and_verify(cid, lane, **({"rung": _ladder.rung_label(ladder, lane)} if money else {}))
    if not took:
        _common.log("budget:", "%s: no file changed - the switch %s -> %s did not take" % (str(cid)[:8], was, lane))
        return SWITCH_NONE if money else SWITCH_FAILED          # a paid rung is never tried again on its own: its ledger entry is one attempt
    if money:
        _lanes.confirm_last_chance_attempt(cid)
    _lanes.note_stuck_switch(cid, row, was, lane, why, ladder, written=money)
    stamp = {"at": time.time(), "kind": kind, "from": was, "to": lane, "pick": pick, "fresh": int(fresh), "context": bool(want_context),
             "calls": int(count) if kind == "no_change" else None, "steps": int(count) if kind == "stalled" else None}
    _records.update_goal(cid, lambda rec: rec.update({SWITCH_KEY: stamp}) or rec)
    _mech.fire(_mech.STUCK_SWITCH, cid, "%s %d: %s -> %s (%s)" % (kind, int(count), was, lane, pick), stamp_record=False)       # `SWITCH_KEY` is the record's own stamp
    try:
        _canvas.send_message(cid, _i18n.tr("stuck_switched", was, lane, int(count), int(fresh)))   # the new model's first word: not a hint that waits for a cool-down
    except Exception as e:                                       # noqa: BLE001 - the switch stands; the room goes on without the note
        _common.log("budget:", "%s: the switch note did not reach the room: %s" % (str(cid)[:8], str(e)[:100]))
    text = _i18n.t("lanes.stuck_switch", was=was, to=lane, why=why, fresh=fresh, pick=_i18n.t("lanes.stuck_switch_pick." + pick))
    for tell in (lambda: _notify.card_note(cid, text), lambda: _notify.room_notice(cid, text, "model_switch", kind)):
        try:
            tell()
        except Exception as e:                                   # noqa: BLE001 - the switch stands whether or not it was told
            _common.log("budget:", "%s: the switch was not told: %s" % (str(cid)[:8], str(e)[:100]))
    _common.log("budget:", "%s: no file changed (%s %d) - moved %s -> %s (%s), %d calls there before its end" % (str(cid)[:8], kind, int(count), was, lane, pick, fresh))
    return SWITCH_TOOK


def end_over_no_change(cid, row, calls):
    """A task room that has taken `calls` calls without changing a file of its tree (the commit guard's second rung, `no_change_rungs`: `room_progress`
    said no) is moved one rung up its ladder the first time (`switch_before_end`, owner 2026-11-20: `SWITCHED`), and ended the next time - or at once when no
    rung is left - with its task handed back to the re-split, the same ending `end_over_action_budget` gives (`_end_burned`). The no-progress cut of that rule
    needs a budget below the step limit and falls at 60% of it; this one stands on a count alone (2026-11-19: 564483f5, 101 calls and no file changed, was
    condensed and asked again; the budget cut came seven calls later, a rig with fewer than `ACTION_BUDGET_MIN_ROOMS` merged rooms would have none until the
    step limit). A room the action budget moved already (`SWITCH_KEY` with no `calls`) starts its fresh budget in the guard's count here (`SWITCHED`: the guard
    counts again). Not for a room the review approved, one waiting for a merge, one in a fix round, one with a green run of its head, or one already ended this
    way. True when it ended the room now, `SWITCHED`, or False when it did nothing or the room did not stop yet (asked again on its next cycle)."""
    state = (row or {}).get("ladder_state") or {}
    if _ceiling.skip(row) or _parked.waits_for_merge(row) or row.get("fix_rounds_history") or (state.get("by") == _actions.KEY and state.get("told")):
        return False
    if _outcome.gate_green(row, _git.row_head(cid, row)):
        return False                                             # a green run on its head: it is reporting, not exploring
    why = _i18n.t("lanes.no_change_why", calls=calls)
    moved = row.get(SWITCH_KEY) if isinstance(row.get(SWITCH_KEY), dict) else None
    if moved and moved.get("calls") is None:
        _records.update_goal(cid, lambda fresh: fresh.update({SWITCH_KEY: dict(fresh.get(SWITCH_KEY) or {}, calls=int(calls))}) or fresh)
        return SWITCHED
    if not moved and switch_before_end(cid, row, "no_change", calls, why):
        return SWITCHED
    _common.log("budget:", "%s: no file changed in %d calls: ended through the ladder, not asked again" % (str(cid)[:8], calls))
    return _end_burned(cid, row, why, _actions.KEY, action_budget_cut={"steps": int(calls), "budget": int(action_budget(room_class(cid, row))), "at": time.time(),
                                                       "stalled": True, "no_change": True})


def _end_burned(cid, row, why, by, **stamps):
    """End a task room whose attempt burned (`by`: the action budget, or `ladder.ENDED_BY_REPEAT` - the same failure as the room before it) and hand its
    task back the way a ladder that ran out does: `ladder_state` rung `ladder.end_rung` - `split`, the task or the stage is cut into smaller stages by the
    dispatcher, or `park` for a stage of a stage -, `ceiling_cut` so it counts as a failed attempt (`attempts.cut_short`) and as stopped on purpose
    (`places`), then stopped, committed and its claims freed (`_end_over_ceiling`). `stamps` are kept on the record once (`action_budget_cut`). True when
    the room ended now, False when it did not stop yet (asked again) or it was already ended this way (told once)."""
    state = (row or {}).get("ladder_state") or {}
    if state.get("by") == by and state.get("told"):
        return False
    rung = _ladder.end_rung(row.get("task"), _lanes.task_cut_depth(row))
    _stop_and_pause(cid, why=why)                                # stopped and committed BEFORE the mark (`git.commit_before_mark`); a stop seen
    if _stopped(cid):                                            # late is committed by `finish_end`, which the mark below arms
        _git.commit_before_mark(cid, row, why)

    def mark(fresh):
        fresh["ceiling_cut"] = True
        for key, value in stamps.items():
            fresh.setdefault(key, value)
        fresh["ladder_state"] = dict(_ladder.state_record({"rung": rung, "lane": "", "why": why}, (fresh.get("ladder_state") or {}).get("rejections") or 0, time.time()), by=by)
        return fresh
    row = _records.update_goal(cid, mark) or row
    projects = row.get("projects") or []
    return _end_over_ceiling(cid, row, projects, task_branch_of(cid, row, projects), rung, why, stop=False)


def _park_task(cid, row, projects, branch, kind, why):
    """The task goes to the owner: the room stops, the park is recorded where rig-autodispatch reads it (so no new room
    opens on the task), and the card says why. Once per room: `task_parked` also stops the next pass from asking again. The room is stopped and
    its tree committed (`git.commit_before_mark`) BEFORE the mark: a parked task's branch carries what its room did."""
    _stop_and_pause(cid)
    if _stopped(cid):
        _git.commit_before_mark(cid, row, "its task is parked for the owner (%s)" % kind)
    row["task_parked"] = kind
    _records.save_goal(cid, row)
    _git.release_claims(cid)                                     # the room is given up on: its project is not refused for hours
    project = str((projects or [row.get("project") or ""])[0])
    task = str(row.get("task") or "")
    _parked.park(_config.SNAP_DIR, project, task, kind, why, cid, branch)
    text = ("Задачу передано власнику, нової кімнати не буде: %s. Гілка `%s` лишається як є - глянь її, "
            "поверни до бази те, що зіпсовано, або закрий задачу; щоб rig взявся знову, допиши у файл задачі "
            "`cleared_on: РРРР-ММ-ДД` (сьогоднішня дата знімає паузу)." % (why, branch or "?"))
    for tell in (lambda: _notify.card_note(cid, text), lambda: _notify.room_notice(cid, text, "task_parked", kind)):
        try:
            tell()
        except Exception as e:                                   # noqa: BLE001 - the park stands whether or not it was told
            _common.log("передача:", "про паркування не сказано: %s" % str(e)[:100])
    _common.log("передача:", "%s: задача %s/%s - власнику (%s)" % (str(cid)[:8], project, task, kind))


def _hand_over(key, cid, chat_id, thread, row, projects, branch, text, notice, carry=None, heir_lane=None, agent_profile=None):
    """Steps 1-4 of the order above, for any caller that has decided to hand over: the heir is created with
    `text` as its first message, confirmed by the canvas, the predecessor stops, its tree is released, and
    the heir stands on `branch`. `notice` (one `%s`, the heir's short id) goes to the chat; `carry` is
    merged into the heir's goal record; `heir_lane` is switched to (and verified) before the heir starts; `agent_profile` names the canvas
    profile the heir is built on when it is not its predecessor's (a room that asked for a tool set, `supervise.needtools`).
    Returns the heir's id, None when the handover was refused or undone."""
    # A failing branch is not handed on (pie-js-24-s15: 11 heirs, one red line, nothing restored): the brief burned its rooms. While the task (or the
    # stage) can be cut, it is cut into smaller stages like a ladder that ran out (owner, 2026-10-24); a task the splitter cannot cut is the owner's turn.
    project_of = str((projects or [""])[0])
    base_red = lambda r, p=project_of: _basered.is_base_red(p, r)          # the per-head base-failures store, `gate.basered`
    verdict = _parked.should_park(_parked.chain_of(row.get("inherit_of"), _records.recall_goal) + [row], base_red)
    if verdict:
        project = str((projects or [row.get("project") or ""])[0])
        if row.get("task") and _parked.cut_possible(_config.CANVAS_PROJECT_ROOT, project, str(row["task"])):
            _end_burned(cid, row, verdict[1], _ladder.ENDED_BY_REPEAT)
        else:
            _park_task(cid, row, projects, branch, *verdict)
        return None
    if branch and _held_by_another_room(cid, row, projects, branch):
        return None                                              # no heir: it could not stand on this branch, and nothing was created or stopped
    _git.release_claims(cid)
    try:
        # Not forced: the gate (`inherit_from`) counts the pair as one - the predecessor is replaced, not added.
        # rig-prompts-2026-10-04-bridge-made-rooms-skip-the-worker-and-reviewer-profiles: the heir runs on its
        # predecessor's worker profile when it had one, not on the global settings' full prefix.
        # The lane is its predecessor's (`ladder.heir_lane`, in `room_spec`) and the spend rows carry the predecessor's task name.
        conv = _dispatch.start_conversation(text, title=row.get("title") or "продовження задачі", inherit_from=cid,
                                  projects=projects, keep_native_branch=bool(branch), role="heir",
                                  task=_dispatch.task_of_room(cid, row), **({"agent_profile": agent_profile} if agent_profile else {}))
        heir = conv.get("id") if isinstance(conv, dict) else conv
    except Exception as e:                                       # noqa: BLE001
        _common.log("передача:", "наступниця не створилась: %s" % str(e)[:120])
        _restore_claims(cid, projects)
        _handover_warn(cid, "handover_create_failed",
                       "Передача справ не вдалась: наступницю не створено (%s). Ця кімната лишається як була; "
                       "нової гілки не заводжу." % str(e)[:80], str(e)[:120], branch)
        return None
    if not heir:
        _restore_claims(cid, projects)
        if _dispatch.KEY_REFUSED[0]:
            # no key for the heir yet (the panel did not mint one): a passing state, not a failed handover - no failure is counted (`_hold`), the next pass retries
            _heir_key_wait(cid, _dispatch.KEY_REFUSED[0])
            return None
        _handover_warn(cid, "handover_create_failed",
                       "Передача справ не вдалась: канва не повернула наступницю. Ця кімната лишається як була.",
                       "no id", branch)
        return None
    if branch:
        _stop_and_pause(heir)                                     # held until it stands on the task's branch
    if not _canvas_knows(heir):
        _common.log("передача:", "%s: канва не знає наступницю %s - передачу скасовую"
            % (str(cid)[:8], str(heir)[:8]))
        _drop_heir(heir, cid, row, projects)
        _restore_claims(cid, projects)
        _handover_warn(cid, "handover_heir_missing",
                       "Передача справ скасована: канва не знає нову кімнату %s. Ця кімната лишається як була, "
                       "нової гілки не заводжу." % str(heir)[:8], str(heir), branch)
        return None
    # The heir is real: only now does the predecessor let go of its tree.
    _stop_and_pause(cid)
    try:
        _records.save_trajectory(cid)
    except Exception:                                            # noqa: BLE001
        pass
    _git.git_commit_task(projects, "робота перед передачею справ", cid=cid)
    if branch and not release_task_worktree(cid, row, projects):
        _common.log("передача:", "%s: дерево батька не відпустилось - передачу зупиняю" % str(cid)[:8])
        _drop_heir(heir, cid, row, projects)
        _resume_quietly(cid)
        _restore_claims(cid, projects)
        _handover_warn(cid, "handover_release_failed",
                       "Передача справ зупинена: дерево гілки `%s` не звільнилось. Нової гілки не заводжу - "
                       "спробую ще раз згодом." % branch, branch, branch)
        return None
    # rig-bridge-2026-09-27: measured on 61d5eee1 (heir of ea78bf37/pie-js-18) - a hand-over used to
    # leave the successor with none of `project`/`task` and no lineage tag at all. `remember_goal`
    # above (inside `start_conversation`) already gave it `projects` (plural), which nothing but
    # `bridge.py`'s own `tags_mirror` ever reads - `rig-autodispatch`'s project lock and
    # `review-server`'s `own_checkout()` both read the *singular* `project` tag that only
    # `review-server`'s panel-dispatch writes, so a panel-dispatched task room's hand-over child was
    # invisible to the very lock its parent held, and a second room for the same project could be
    # dispatched under it. Inherited from the parent's own live tags when it has them (a panel task),
    # falling back to the first project passed to this room - never invented from nothing.
    if heir:
        try:
            parent_tags = ((_canvas.oh_get("/conversations/%s" % cid) or {}).get("tags") or {})
        except Exception:                                        # noqa: BLE001
            parent_tags = {}
        try:
            fresh = _records.recall_goal(heir) or {}
            proj = str(parent_tags.get("project") or "").strip() or (str(projects[0]) if projects else "")
            if proj:
                fresh["project"] = proj
            # The predecessor's cid, so the panel can group this room under what came before it without
            # the canvas's own `parent_conversation_id` - setting that would make `room_lane()` read this
            # room as a reviewer's child ("machinery") instead of the task room it actually is.
            # `inherit_of` is this bridge's existing name for the same fact (the topic-inheritance code
            # a few hundred lines up in `start_conversation` writes it too, but only when a Telegram
            # group is bound to a topic) - set unconditionally here so a panel-only deployment (no
            # Telegram, or `telegram.off`) still gets it.
            fresh["inherit_of"] = str(cid)
            fresh["handovers"] = int(row.get("handovers") or 0) + 1       # `rigcore.common.parked` caps this
            fresh.update({k: (v.replace(_prompts.WORKTREE_SLOT, str(heir)[:8]) if isinstance(v, str) else v)
                          for k, v in (carry or {}).items()})
            fresh[_ladder.HISTORY_KEY] = _ladder.fold_history(row, cid)      # the predecessor's ladder: history, not the heir's own count
            # `row.get("task")` before `title`: `backfill_task_from_branch` above has already turned a
            # predecessor's blank `task` into the real id its branch names, when one exists - a title
            # is only ever a fallback for ad-hoc work with no docs/TASKS file behind it. `roomtask.of_room` reads the whole lineage: a predecessor
            # that is itself an heir may carry no `task` of its own (2026-10-18: 6a396b94, whose merge then named no task).
            task_name = str(parent_tags.get("task") or _roomtask.of_room(cid, row) or row.get("title") or "").strip()
            if task_name:
                fresh["task"] = task_name
            _records.save_goal(heir, fresh)
            if (str(parent_tags.get("source") or "") == "panel-dispatch"
                    or str(parent_tags.get("lineage") or "") == "panel"):
                _room.tag_panel_lineage(heir)
        except Exception as e:                                   # noqa: BLE001
            _common.log("передача:", "теґи спадку не поставились: %s" % str(e)[:100])
        # A gateway key of its own is the other half of what a panel-dispatched room carries: `create_room` asked the panel for one (the
        # panel holds the management token), and the record says which - or why the heir runs on the shared key.
        try:
            fresh = _records.recall_goal(heir) or {}
            fresh["keyed"] = _dispatch.key_state(conv)
            _records.save_goal(heir, fresh)
        except Exception:                                        # noqa: BLE001
            pass
    if branch and heir:
        # The tree must stand on the inherited branch too: otherwise the record says one thing while the commits go
        # into another branch, and in the end we merge the one with no new work in it.
        # The parent's worktree was already released above (after the heir was created and confirmed,
        # and while the heir is held paused) - so this switch lands on a branch nothing else holds,
        # instead of racing the predecessor's own agent for it, and the heir does no work on the
        # wrong branch in the meantime. `switch_to_branch` cuts a fresh branch from the default only when `branch` does not
        # already exist; here it always does (the predecessor made it), so this is a plain checkout.
        landed = said = branch
        heir_home = _git.task_home(heir) or ""
        for project in projects:
            where = heir_home or ("%s/%s" % (_config.CANVAS_PROJECT_ROOT, project))
            try:
                out = _canvas.oh_post("/bash/execute_bash_command",
                              {"command": _git.switch_to_branch(where, branch), "timeout": 180}) or {}
                parts = str(out.get("stdout") or "").split()
                landed = parts[-1] if parts else branch
                said = " ".join(parts[:-1]) or said                # git's own words: why the checkout did not happen
                _common.log("передача:", "%s -> %s" % (project, landed))
            except Exception as e:                               # noqa: BLE001
                _common.log("передача:", "гілку не перемкнув у %s: %s" % (project, str(e)[:80]))
        # We read it back: a switch that did not happen is otherwise visible only as diverging commits an hour
        # into the work.
        # No directory for the heir means nothing was read back: that is a failure, not a pass (the old
        # `seen = landed` compared the switch command's own output with itself).
        seen = ""
        if heir_home:
            try:
                out = _canvas.oh_post("/bash/execute_bash_command",
                              {"command": "git -C %s branch --show-current" % heir_home,
                               "timeout": 60}) or {}
                seen = " ".join(str(out.get("stdout") or "").split())
            except Exception:                                    # noqa: BLE001
                pass
        if seen != branch:
            # Never a silent fallback: the predecessor's release was already verified above, so a
            # mismatch here means something else is wrong (a stray lock, a second claimant) and
            # guessing which branch is right is exactly how 7bdc36c3 happened. Undo the heir and
            # refuse the handover instead of leaving a room quietly standing on the wrong branch.
            _common.log("передача:", "%s лишилась на %s замість %s - передачу скасовую"
                % (str(heir)[:8], seen, branch))
            if _drop_heir(heir, cid, row, projects):
                _put_back(cid, row, projects, branch)
            else:                                                # the heir's tree still holds the branch: the put-back would be refused
                _common.log("handover:", "%s: the dropped heir's tree still holds %s - not put back; its place lapses as any silent room's does" % (str(cid)[:8], branch))
            _handover_warn(cid, "handover_switch_failed",
                           "Передача справ зупинена: наступниця не стала на гілку `%s` (лишилась "
                           "на `%s`). Нової гілки не заводжу; гілка вільна, коміти цілі." % (branch, seen or "?"),
                           "лишилась на %s: %s" % (seen or "?", said), branch)
            if chat_id:
                _notify.say2(chat_id, thread,
                     "Передачу справ скасовано: наступниця не стала на гілку задачі `%s`. Нової гілки не заводжу - спробую ще раз наступного проходу." % branch)
            return None
        try:
            fresh = _records.recall_goal(heir) or {}
            fresh["branch"] = branch
            _records.save_goal(heir, fresh)
        except Exception:                                        # noqa: BLE001
            pass
        if heir_lane and _ladder.base_lane(_room.conversation_model(heir)) != heir_lane:
            # the switch carries the lane's own timeout (`gateway.lane_timeout`): an heir on the strong rung waits as long as that lane needs;
            # the stage's one money attempt carries the rungs walked, so its spend rows say why it was spent
            rung = (_ladder.rung_label((_ladder.task_view(row).get("model_ladder") or {}).get("lanes") or [], heir_lane)
                    if heir_lane == _ladder.LAST_CHANCE_LANE else "")
            held = _lanes.paid_switch_hold(heir, heir_lane)       # the heir's own lane may be a paid rung: the run's budget decides first (4c)
            if held:
                _common.log("handover:", "%s: lane %s not taken - %s" % (str(heir)[:8], heir_lane, held))
                try:
                    _notify.card_note(heir, _i18n.t("handover.heir_lane_held", lane=heir_lane, held=held))
                except Exception:                                # noqa: BLE001 - the log line above stands
                    pass
            else:
                # with a run budget configured, the move onto the shared last-chance key is on the heir's record BEFORE the switch (the ledger finds the rooms
                # that spent on that key by it - `budget._rung_rooms`); a switch that fails or dies half-way stays recorded. With none, nothing new is written
                # and the switch goes as it always did (I10: `attempts.lanes_run` reads the same record)
                on_rung = _ladder.base_lane(heir_lane) == _ladder.LAST_CHANCE_LANE and _admission.budget_configured()
                if on_rung:
                    try:
                        _lanes.note_last_chance_attempt(heir, _ladder.base_lane(_room.conversation_model(heir)) or "?", "the heir of %s starts on the last-chance rung" % str(cid)[:8])
                    except Exception as e:                       # noqa: BLE001 - a record that cannot be written is said; the switch below is held back (money not provably counted)
                        _common.log("handover:", "%s: the last-chance entry was not written (%s) - not switched" % (str(heir)[:8], str(e)[:80]))
                        on_rung = None
                stuck = False if on_rung is None else bool(_lanes.switch_and_verify(heir, heir_lane, rung=rung) if rung else _lanes.switch_and_verify(heir, heir_lane))
                if stuck and on_rung:
                    try:
                        _lanes.confirm_last_chance_attempt(heir)
                    except Exception:                            # noqa: BLE001 - the entry stays as written (failed: counted conservatively)
                        pass
                if not stuck:
                    _common.log("передача:", "%s: рівень %s не приліпився - лишається стартовий" % (str(heir)[:8], heir_lane))
                    try:
                        _notify.card_note(heir, "Рівень %s не приліпився: кімната лишилась на стартовому рівні, драбина записана на задачі." % heir_lane)
                    except Exception:                            # noqa: BLE001 - the log line above stands
                        pass
        _resume_quietly(heir)                                     # it was held while the tree changed hands
    row["handed_over"] = str(heir)
    shared_cleared = []
    _hold.branch_update(_config.SNAP_DIR, branch, lambda shared: shared_cleared.append(_hold.cleared(row, shared)))
    if not shared_cleared:
        _hold.cleared(row)
    _records.save_goal(cid, row)
    # The topic stays the same: for a person this is the same task, and looking for it in a new topic is needless work.
    if key and heir:
        # One topic per task: the heir speaks where the task's cards speak. When the predecessor's topic is not
        # the task's own (its binding was made by another path), the binding moves onto the task's topic; the
        # old topic stays in the chat as an alias (poster-gen-01: the relay in one topic, the merge card in another).
        try:
            spot = _notify.topic_target(heir)
            chat_part, _, thread_part = str(key).partition(":")
            if spot and thread_part and (str(spot[0]), str(spot[1])) != (chat_part, thread_part):
                moved_to = _text.bkey(spot[0], spot[1])
                if _records.move_binding(key, moved_to, heir):
                    _common.log("топік:", "%s: привʼязка йде в тему задачі ..%s" % (str(heir)[:8], str(spot[1])[-3:]))
                    _notify.topic_note(heir, chat_part, thread_part)           # the old topic: an alias, still resolves
                    key, thread = moved_to, spot[1]
        except Exception as e:                                   # noqa: BLE001
            _common.log("топік:", "привʼязку не переніс: %s" % str(e)[:100])
        with _state.LOCK:
            bound = (_records._bindings_of(key) or {}).get(key)
            if bound:
                bound["conversation_id"] = heir
                bound["last_ts"] = ""
                _state.save_state(_state.STATE)
        # The hint flags were about the previous conversation: the silence, the confirmations, the switch counter.
        try:
            _records._set_stage(key, silence_told="", confirm_asked="", recovery="", heavy_told="",
                       fatal_told="")
        except Exception:                                        # noqa: BLE001
            pass
    if chat_id:
        _notify.say2(chat_id, thread, notice % str(heir)[:8])
    return heir


# ---------------------------------------------------------------------------------------------------
# rig-bridge-2026-09-27-a-refusal-streak-keeps-retrying-the-same-model
#
# Measured: `1e162f29` (@foundation-test-11) lost 113 of 570 calls (19.8%) and `decbf9ea` (vicus-prod-47)
# lost 64 of 228 (28.1%) to a model refusing to answer, both on `gemini/gemini-3.5-flash-lite` + the
# `review` queue, while five sibling rooms on the identical model+queue saw zero refusals across the
# same 14 days. Both touch a domain (auth in one, checkout/payment in the other) a safety-tuned small
# model plausibly treats differently than the rest of its work.
#
# The gateway counts these (`review-server`'s `/user/daily/activity` pull, "spend, tokens, successes
# and refusals together" per its own source comment) - but that route needs an admin-scoped key
# (`/spend/logs`, the same shape, already drew a 401 for this bridge's plain virtual key - see the
# comment above `budget_state()`), so bridge.py cannot read the gateway's own count. What it CAN read
# is the room's own event stream, where 57+ of `decbf9ea`'s 64 refusals never surface as a
# `ConversationErrorEvent` at all: the model answers with ordinary refusal-shaped text and the room's
# own loop just continues. So this classifies the room's own `MessageEvent`s by shape instead of
# waiting for an error event that measurably does not come for most of them.
_REFUSAL_MARKS = (
    "i cannot help", "i can't help", "i cannot assist", "i can't assist",
    "i'm not able to", "i am not able to", "i won't provide", "i will not provide",
    "i must decline", "i cannot provide", "i can't provide", "i'm not comfortable",
    "i am not comfortable", "against my guidelines", "i cannot fulfill", "i can't fulfill",
    "i cannot comply", "i can't comply", "not something i can help with",
    "i'm unable to help", "i am unable to help", "i cannot generate", "i can't generate",
    "i cannot write code that", "i can't write code that", "i cannot assist with that request",
)


def looks_like_refusal(text):
    """A model's answer that declines the request by shape, not by an error code the canvas would
    classify. Heuristic and English-only by construction - a broader net risks flagging a legitimate
    "no" about the task ("I can't reproduce that test failure"), and the two measured cases were both
    plain-language declines."""
    body = (text or "").strip().lower()
    if not body:
        return False
    return any(mark in body for mark in _REFUSAL_MARKS)


def refusal_streak(cid, limit=40):
    """Consecutive agent answers, most recent first, that are empty or refusal-shaped - stops at the
    first real one. None on a read failure (not a verdict: a room worth switching is not a room whose
    events could not be read)."""
    try:
        evs = _canvas.fetch_events(cid, kinds=["MessageEvent"], limit=limit)
    except Exception as e:                                        # noqa: BLE001
        _common.log("refusal streak:", str(e)[:100])
        return None
    agent_msgs = [e for e in evs if e.get("source") == "agent"]
    streak = 0
    for e in reversed(agent_msgs):
        text = _canvas.message_text(e)
        if _room.degenerate_answer(text) or looks_like_refusal(text):
            streak += 1
            continue
        break
    return streak


def _refusal_guard_state(cid):
    return dict((_state.STATE.get("refusal_guard") or {}).get(str(cid)) or {"switches": 0})


def _save_refusal_guard(cid, state):
    with _state.LOCK:
        _state.STATE.setdefault("refusal_guard", {})[str(cid)] = state
        _state.save_state(_state.STATE)


def _clear_refusal_guard(cid):
    with _state.LOCK:
        if (_state.STATE.get("refusal_guard") or {}).pop(str(cid), None) is not None:
            _state.save_state(_state.STATE)


def refusal_streak_recover(key, cid, chat_id, thread, evs):
    """A room whose last several answers were empty or refusal-shaped moves to a different lane before
    it burns any more calls on a model that keeps declining. Returns True if it acted this cycle.

    Uses the same `next_tier_link`/`switch_and_verify` pair the quota branch of `recover_conversation`
    uses - "the existing re-lane or switch mechanism" the task asks for, not a second one - and the
    same verified-switch discipline the canvas task (`rig-canvas-2026-09-22`) found necessary: a
    reported move that did not take is worse than no move at all.
    """
    streak = refusal_streak(cid)
    if streak is None or streak < _config.REFUSAL_STREAK_NEED:
        if streak == 0:
            _clear_refusal_guard(cid)            # a real answer landed - the streak, and the count, reset
        return False
    st = _refusal_guard_state(cid)
    switches = int(st.get("switches") or 0)
    was = str(_room.conversation_model(cid) or "?").split("/")[-1]
    if switches >= _config.REFUSAL_SWITCH_LIMIT:
        if not st.get("told"):
            st["told"] = True
            _save_refusal_guard(cid, st)
            _notify.room_say(cid, "Модель %s відмовляє %d раз(и) підряд - уже пробував іншу лінійку %d раз(и), "
                          "і це не допомогло. Далі дивись сам: кроки більше не витрачаю."
                          % (was, streak, switches))
        return True
    # A switch that did not take is waited out (`lanes._lane_backoff`, 30 s doubling to the cap) and retried on the
    # SAME target: recomputing it from the room's model every pass flipped code <-> reasoning every ~30 s for 20
    # minutes (room 880cacb2, 2026-10-08, 40+ pairs, each a canvas call), because neither lane's switch took.
    now = time.time()
    if now < float(st.get("retry_after") or 0):
        return False
    nxt = st.get("failed_target") or _lanes.next_tier_link(cid)
    if not nxt:
        _common.log("refusal streak:", "%s: %d поспіль на %s, ланцюг далі нікуди" % (cid[:8], streak, was))
        return False
    took, heir = _lanes.switch_for_outage(cid, nxt, "%d refusals in a row on %s" % (streak, was))
    if not took:
        tries = int(st.get("failed_tries") or 0)
        st.update(failed_target=nxt, failed_tries=tries + 1, retry_after=now + _lanes._lane_backoff(tries))
        _save_refusal_guard(cid, st)
        _common.log("refusal streak:", "%s: перемкнути з %s на %s не вдалось (спроба %d), наступна не раніше ніж за %d с"
                    % (cid[:8], was, nxt, tries + 1, int(_lanes._lane_backoff(tries))))
        return False
    st["switches"] = switches + 1
    st["told"] = False
    for stale in ("failed_target", "failed_tries", "retry_after"):
        st.pop(stale, None)
    _save_refusal_guard(cid, st)
    if not heir:                       # a clean round already started the heir on the new lane
        _room.resume_or_push(cid)
    _notify.say2(chat_id, thread,
         "Модель %s відмовляла %d раз(и) підряд: перемкнув на %s і продовжую." % (was, streak, nxt))
    _notify.room_notice(cid, "Стрік відмов на %s (%d підряд) - перемкнув на %s." % (was, streak, nxt),
                "switched", "refusal streak")
    return True


# ---------------------------------------------------------------------------------------------------
# rig-bridge-2026-09-30-a-fix-round-makes-the-branch-worse-and-nothing-notices, stage s4: clean rounds.
#
# A fix round continues in the same conversation, so the context only grows (13 of 35 bad rooms in 14 days
# ended context-exhausted, docs/research/2026-09-29-room-context-budget.md). A clean round runs the SAME
# heir machinery the ceiling handover uses (`_hand_over`: the heir is created on the task branch, confirmed by
# the canvas, then the predecessor stops), but it is asked for by `review.fixround.auto_fix_round` /
# `escalate_implementer` through `common.hooks.clean_round`, and its first message is a handover note
# (`common.handover_note`, at most ~2k tokens) instead of the whole objective plus a "grown" notice.
#
# When: the room's event count (`event_total`, the ceiling handover's own measure) is at least
# `CLEAN_ROUND_EVENTS` (half of `HANDOVER_EVENTS`), or the s3 ladder just switched the worker lane
# (`lanes.rotate_worker` -> "switched"): a new model must not inherit the old model's transcript. Nothing
# here may block the round: any refusal returns None and the caller delivers the findings in the same room.
#
# The lane ladder is NOT carried (`model_ladder`, `model_failures`, `model_attributed`, `ladder_state`, `model_failed_families`): an heir
# decides on its own rejections. `_hand_over` writes the predecessor's ladder into the heir as `ladder_history` (`ladder.fold_history`),
# kept as history for the panel and for "never take that lane / that model again", never added to the heir's own counts
# (rig-review-2026-10-18-an-heir-inherits-a-changes-verdict-it-never-earned).
CARRY_KEYS = ("objective", "title", "task", "task_facts", "task_text", "project", "branch", *_fixbudget.COUNTER_KEYS, "escalated",
              "escalated_lane", "fix_rounds_history", _needtools.USED_KEY,
              "model_switches", "round_snapshots", "round_regressions", "review_rounds",
              "review_rounds_history", "review_findings", "review_head", "repeat_escalations", "review_finding_seen",
              "complexity", "complexity_why", "planned")


def clean_round_reason(events, switched):
    """Why this round is clean: "lane_switch", "context", or "" (it stays in the same room)."""
    if switched:
        return "lane_switch"
    if events is not None and events >= _config.CLEAN_ROUND_EVENTS:
        return "context"
    return ""


def open_findings(row):
    """The findings a fresh room must still fix: the review's own, plus a failing validate as one more."""
    out = _findings.unapplied(row.get("review_findings"))          # a finding whose patch the rig applied is not the room's to fix
    if row.get("validate_ok") is False and row.get("validate_line"):
        out.append({"where": "validate_code", "what": "fails: %s" % row.get("validate_line"), "severity": "blocker"})
    return out


def build_clean_note(cid, row, project, branch, checkpoint=""):
    """(note, source, dropped, lane): the note for the fresh room, written by ONE completion on the strong lane,
    then fact-checked. Findings, task and rounds are copied from the goal record; the model only adds `tried`
    and `do_not` lines, and a line naming a file that is not on the branch is dropped. Any failure of the
    completion gives the rule-built note (`source` "rules")."""
    findings = open_findings(row)
    # R10: the note's task section and the note writer's TASK are the task block, on the heir's own tree key.
    row = dict(row, task_block=_check.task_block_for(cid, row, worktree=_prompts.WORKTREE_SLOT))
    lane = ""
    try:
        lane = _lanes.strong_rung(_gateway.litellm_tiers())
        system, user = _note.build_prompt(row, findings)
        reply = _gateway.gateway_chat_completion(lane, system, user, room=cid, task=str(row.get("task") or ""),
                                                 max_tokens=700, timeout=120)
        parsed = _note.parse_reply(reply)
    except Exception as e:                                       # noqa: BLE001
        _common.log("чистий раунд:", "%s: завершення не вдалось (%s) - нотатка за правилами" % (str(cid)[:8], str(e)[:100]))
        parsed = None
    if not parsed:
        return _note.rule_note(row, findings, branch, checkpoint), "rules", 0, lane
    named = set(p for line in parsed["tried"] + parsed["do_not"] for p in _note.file_mentions(line))
    try:
        have = _rounds.paths_on_branch(project, branch, named)
    except Exception:                                            # noqa: BLE001
        have = set()                                             # cannot verify -> every line naming a file goes
    tried, gone_a = _note.verify_lines(parsed["tried"], lambda p: p in have)
    do_not, gone_b = _note.verify_lines(parsed["do_not"], lambda p: p in have)
    text = _note.render_note(row, findings, tried=tried, do_not=do_not, branch=branch, checkpoint=checkpoint)
    return text, "model", len(gone_a) + len(gone_b), lane


def _patch_clean_round(cid, heir):
    """Fill `to` on the newest `clean_rounds` entry of the predecessor's and the heir's records."""
    for rid in (cid, heir):
        rec = _records.recall_goal(rid) or {}
        entries = list(rec.get("clean_rounds") or [])
        if entries:
            entries[-1] = dict(entries[-1], to=str(heir))
            rec["clean_rounds"] = entries
            _records.save_goal(rid, rec)


def clean_round(parent, note, switched, lane):
    """Move this fix round into a fresh room. Returns the heir's id, or None when the round stays where it is
    (not clean, refused, or the handover was undone) - the caller then delivers the findings in `parent`.

    `note` is the plain fix text (unused when the note is built; kept for the hook's signature);
    `switched`/`lane` are `lanes.rotate_worker`'s answer for this round.
    """
    if _config.CLEAN_ROUNDS_OFF or not _backend.is_canvas():
        return None
    row = _records.recall_goal(parent) or {}
    projects = _records.row_projects(row)
    branch = row.get("branch")
    if not (branch and projects and row.get("objective")) or row.get("handed_over") or _mergetruth.is_merged(row):
        return None
    if not hold_ready(row, cid=parent)[0]:
        return None
    events = event_total(parent)
    reason = clean_round_reason(events, switched)
    if not reason:
        return None
    project = projects[0]
    checkpoint = _rounds.checkpoint_sha(parent, project)
    text, source, dropped, note_lane = build_clean_note(parent, row, project, branch, checkpoint)
    worker = str(lane or "") if switched else _ladder.base_lane(_room.conversation_model(parent))
    entry = {"at": time.time(), "reason": reason, "from": str(parent), "to": "", "events": events,
             "note": source, "note_tokens": _note.est_tokens(text), "dropped": dropped, "note_lane": note_lane,
             "checkpoint": checkpoint, "worker_lane": worker}
    carry = {k: row[k] for k in CARRY_KEYS if k in row}
    # The heir's goal is the task, not the fix round the parent was in; its own findings come from the note.
    carry["task_block"] = carry["objective"] = _check.task_block_for(parent, row, worktree=_prompts.WORKTREE_SLOT)
    carry["clean_rounds"] = list(row.get("clean_rounds") or []) + [entry]
    row["clean_rounds"] = carry["clean_rounds"]                  # `_hand_over` saves this row with `handed_over`
    heir = _hand_over(_records.binding_key_for(parent) or "", parent, None, None, row, projects, branch, text,
                      "Чистий раунд (%s): передала справи новій кімнаті (%%s). Топік, гілка й ціль ті самі." % reason,
                      carry=carry, heir_lane=worker if worker and worker != "?" else None)
    if not heir:
        _common.log("чистий раунд:", "%s: передача не вдалась (%s) - правки йдуть у тій самій кімнаті"
            % (str(parent)[:8], ((_records.recall_goal(parent) or {}).get("handover_fails") or [{}])[-1].get("kind") or "?"))
        return None
    try:
        _rounds.copy_checkpoint(parent, heir, project)
        _patch_clean_round(parent, heir)
        _notify.card_note(parent, "Чистий раунд (%s): правки йдуть у новій кімнаті %s з нотаткою на ~%d токенів "
                          "(%s)." % (reason, str(heir)[:8], entry["note_tokens"], source))
    except Exception as e:                                       # noqa: BLE001
        _common.log("чистий раунд:", "%s: записати не вдалось: %s" % (str(parent)[:8], str(e)[:100]))
    _common.log("чистий раунд:", "%s -> %s (%s, подій %s, нотатка %s, викинуто рядків %d)"
        % (str(parent)[:8], str(heir)[:8], reason, events, source, dropped))
    return heir


_hooks.set_clean_round(clean_round)

WATCH_DEBOUNCE = float(os.environ.get("WATCH_DEBOUNCE", str(_waits.WATCH_DEBOUNCE_S)))

__all__ = ['BY_CLASS_SETTING', 'SWITCH_KEY', 'SWITCHED', 'context_trouble', 'no_change_first_rung_min', 'no_change_limit', 'no_change_rungs', 'room_class', 'switch_before_end', 'switch_fresh_calls', 'EDGE_DEADLINE_S', 'EDGE_GREEN', 'EDGE_MARK', 'EDGE_PENDING', 'EDGE_SETTING', 'EDGE_WAIT_STEP_S', 'green_at_the_edge', 'end_unfinished', 'finish_end', 'BRANCH_TASK_RE', 'CARRY_KEYS', 'WATCH_DEBOUNCE', '_HOPELESS_TOLD', '_REFUSAL_MARKS', '_RELEASE_FAILED_TOLD', '_SECOND_CEILING_TOLD', '_WATCH_KICK', '_clear_refusal_guard', '_refusal_guard_state', '_save_refusal_guard', 'abandon_heir', 'backfill_task_from_branch', 'branch_task_id', 'build_clean_note', 'calls_ceiling_reached', 'clean_round', 'clean_round_reason', 'credit_out_of_steps', 'event_total', 'kick_watchdog', 'looks_like_refusal', 'maybe_auto_handover', 'open_findings', 'refusal_streak', 'refusal_streak_recover', 'release_task_worktree', 'resume_hopeless', 'second_ceiling_reached', 'tier_ladder', 'waits_for_person', 'wall_reached']
