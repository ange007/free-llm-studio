"""`rigcore.gate.tree` - the room's own worktree must be a live checkout of its branch before the rig sends it work.

Research 2026-10-04: a fix round or a goal went into a room whose tree was gone, a bare `git init` (poster-gen:
the branch head stayed 547c578 for 7 hours across four rooms, 2245 calls), a `.git` pointer the canvas could not
open, or a detached HEAD. Nothing could be committed, validate refused every file, and the audit loop redrove an
answer of `blocked` 29 times in 80 s. The rig only looked at the tree to SKIP the room.

`room_tree_ready` is the one check every hand-off asks (the review-file consumer in `bridge.take_reviews`, the
goal redrive in goal-watch, the stale-`changes` sweep). It repairs from the branch ref through
`git.ensure_task_tree` (`restore_tree_script`); only when that refuses does the room get a `tree_error` with the
reason, a note under its card and a log line, and the hand-off waits - it is not dropped and not retried every
tick (`RETRY_SECONDS`).
"""
import os
import re
import time

from rigcore import canvas as _canvas
import rigcore.admission as _admission
from rigcore import common as _common
import rigcore.common.waits as _waits
import rigcore.common.hooks as _hooks
import rigcore.common.places as _places
import rigcore.common.i18n as _i18n
import rigcore.common.reviewstrength as _strength
from rigcore import git as _git
from rigcore import notify as _notify
from rigcore import records as _records
from rigcore import room as _room

RETRY_SECONDS = _waits.MEASURE_AGAIN_S


def subject_over_why_now(subject, local_dir=None):
    """"" while the room `subject` (the one a reviewer reads) is alive, else why it is not (`places.subject_over_why`): gone from the
    canvas (abandoned, deleted), merged, closed or retired, or its tree gone - `local_dir` (the tree as the asking host spells it,
    a reviewer stands in its subject's) is read on disk, else the subject's own working directory by the canvas shell. What cannot
    be read (the canvas down) is not "over": nothing is refused on an unknown."""
    exists, held, where = True, {}, ""
    try:
        info = _canvas.oh_get("/conversations/%s" % subject) or {}
        where = str((info.get("workspace") or {}).get("working_dir") or "")
        held = dict(_records.recall_goal(subject) or {})
        for key in ("merged", "closed", "retired"):
            held.setdefault(key, (info.get("tags") or {}).get(key))
    except Exception as e:                                        # noqa: BLE001
        text = str(e).lower()
        if "404" in text or "not found" in text:
            exists = False
    gone = False
    if exists:
        if local_dir is not None:
            gone = _admission.worktree_missing_on_disk(local_dir)
        elif where:
            gone = _git.tree_missing(where)
    return _places.subject_over_why(held, exists, gone)


REVIEWED_HEAD_FIELDS = ("review_ok_head", "review_second_head", "review_head", "test_head", "check_head")     # the head a record's review is about, in order


def superseded_review_why(cid, row=None, goals=None):
    """"" unless a review of room `cid` is moot, else why: a NEWER record on the same branch (created after it, not a reviewer) holds a STRONG
    approval (`review_ok`, `reviewstrength.STRONG`) of the head this record's review is about (`REVIEWED_HEAD_FIELDS`, the first it has) or of a
    later head of the branch (`git.head_contains`). `goals` (`{cid: record}`) saves the walk over the records. What cannot be read - no head, no
    creation time, git not answering - is not moot: the review goes on.

    2026-10-24, efi-a11y-aria-on-wrapper-div-s2: three records on one branch; 549ef54e was strongly approved on f36d053 at 13:03, and at 19:28 the
    rig still started a reviewer (def453d8) for 45ef214d's weak approval of aff30e2 - whose running reviewer then refused the panel's merge of
    549ef54e as "a room is working on this task"."""
    row = row if row is not None else (_records.recall_goal(cid) or {})
    branch, born = str(row.get("branch") or ""), _places.epoch(row.get("created"))
    mine = next((str(row[k]) for k in REVIEWED_HEAD_FIELDS if row.get(k)), "")
    project = (_records.row_projects(row) or [""])[0]
    if not branch or born is None or not mine or not project or row.get("review_of"):
        return ""
    for other, held in (goals.items() if goals is not None else _records.iter_goals()):
        held = held or {}
        if str(other) == str(cid) or held.get("review_of") or str(held.get("branch") or "") != branch:
            continue
        later = _places.epoch(held.get("created"))
        approved = str(held.get("review_ok_head") or "")
        if later is None or later <= born or not held.get("review_ok") or held.get("review_strength") != _strength.STRONG or not approved:
            continue
        if _git.head_contains(project, mine, approved):
            return "superseded on its branch by %s: a strong approval of %s, which holds %s" % (str(other)[:8], approved[:12], mine[:12])
    return ""


def end_superseded_reviewer(cid, why):
    """End the running reviewer `cid` of a record whose review is moot (`superseded_review_why`), quietly: the canvas's stop, read back, and an
    operator-stop mark so nothing automatic wakes it; a line in the panel's notices, nothing on Telegram (it is no failure and asks nothing of the
    owner). True when the canvas confirms the stop."""
    stopped = _canvas.stop_before_removal(cid, children=False, who="superseded review")
    try:
        _records.mark_operator_stop(cid, _places.SUPERSEDED_REVIEW_STOP + why[:120])
    except Exception:                                             # noqa: BLE001
        pass
    _common.log("review:", "%s: the reviewer is %s - %s" % (str(cid)[:8], "ended" if stopped else "NOT stopped", why[:160]))
    try:
        _notify.room_notice(cid, _i18n.t("review.reviewer.superseded_ended", room=str(cid)[:8], why=why[:300]), "panel", "a moot review - panel only")
    except Exception as e:                                        # noqa: BLE001
        _common.log("review:", "notice not recorded: %s" % str(e)[:80])
    return stopped


_NOT_RESUMED_SAID = set()      # (room, reason) already logged: a vanished room is asked about every cycle (2026-11-25: ~70 identical lines an hour for one room)


def _say_not_resumed(cid, why):
    """Log "not resumed" once per room and reason; a changed reason is said again."""
    key = (str(cid), why)
    if key in _NOT_RESUMED_SAID:
        return
    if len(_NOT_RESUMED_SAID) >= 500:
        _NOT_RESUMED_SAID.clear()
    _NOT_RESUMED_SAID.add(key)
    _common.log("tree:", "%s: not resumed - %s" % (str(cid)[:8], why))


def room_may_run(cid, row=None, tags=None, operator=False, local_dir=None):
    """(ok, why): THE one question every resume, continue and run asks - may this room work now?

    No when its card is over (`places.ended_reason`: merged, closed or retired - a person's own `operator` resume skips that
    one reading) or when its tree is gone. Without `local_dir` the tree is the bridge's `room_tree_ready` (repaired from the
    branch when it can be, never for a merged room); with `local_dir` - the room's working directory as the PANEL's host
    spells it - the tree is read from disk and not repaired. 2026-10-14: a merged room's tree was removed under a live
    conversation, three automatic resumes woke it, every hook failed to start, and it wrote the canonical tree."""
    row = row if row is not None else (_records.recall_goal(cid) or {})
    why = "" if operator else _places.ended_reason(row, tags)
    if why:
        _say_not_resumed(cid, why)
        return False, why
    subject = str(row.get("review_of") or (tags or {}).get("reviewof") or "")
    if subject:                                                                   # a reviewer reads another room's branch: no tree of its own, but its subject must be alive
        why = "" if operator else (subject_over_why_now(subject, local_dir) or superseded_review_why(subject))
        if why:
            _say_not_resumed(cid, why)
            return False, why
        return True, ""
    if local_dir is not None:
        if _admission.worktree_missing_on_disk(local_dir):
            why = "its tree %s is gone - nothing here can run" % local_dir
            _say_not_resumed(cid, why)
            return False, why
        return True, ""
    return room_tree_ready(cid, row, guard=False, operator=True)       # the card was asked above


def room_tree_ready(cid, row=None, guard=True, operator=False):
    """(ok, why): True when the room's tree is a live checkout of its branch (after a repair if it needed one).

    A room without a recorded own tree is ok - there is nothing to check. A room that carries no pre_tool_use guard
    is not ready either (`room.guard_missing`, skipped with `guard=False`); a room whose card is over is not (`operator=True` skips that).
    On a refusal returns the reason, recorded as `tree_error` on the goal
    record; a refusal younger than `RETRY_SECONDS` is answered from the record."""
    row = row if row is not None else (_records.recall_goal(cid) or {})
    over = "" if operator else _places.ended_reason(row)
    if over:                                    # a merged or closed room's tree is never repaired: it would be a room with nothing to do
        return False, over
    if not row.get("worktree") or not row.get("branch"):
        return True, ""
    prior = row.get("tree_error") if isinstance(row.get("tree_error"), dict) else {}
    if prior.get("why") and time.time() - float(prior.get("at") or 0) < RETRY_SECONDS:
        return False, str(prior["why"])
    ok, why = _git.ensure_task_tree(_git.task_home(cid, row), _records.row_projects(row), row.get("branch"), task=str(row.get("task") or ""))
    # The tree is only half of "ready": a room with no pre_tool_use guard can write past its tree into the project's
    # main tree (vicus, 2026-09-29), so it is not sent work either. The canvas takes a guard only at creation - the
    # task goes on in a new room (a clean round, a re-dispatch), which `start_conversation` always gives one.
    unguarded = "" if (not ok or not guard) else _room.guard_missing(cid)
    if ok and not unguarded:
        if prior:
            _records.update_goal(cid, lambda fresh: (fresh.pop("tree_error", None), fresh)[1])
        return True, ""
    why = unguarded or why
    _records.update_goal(cid, lambda fresh: (fresh.__setitem__("tree_error", {"why": why, "at": time.time()}),
                                             fresh)[1])
    _common.log("tree:", "%s: not sending work to the room - %s" % (str(cid)[:8], str(why)[:160]))
    if prior.get("why") != why:
        try:
            _notify.card_note(cid, _i18n.t("gate.tree.no_work_sent", why=why[:300])
                              if unguarded else
                              _i18n.t("gate.tree.broken", why=str(why)[:300]))
        except Exception as e:                                    # noqa: BLE001
            _common.log("tree:", "could not notify the card: %s" % str(e)[:80])
    return False, why




# Fail closed (2026-10-14, 2026-10-12): a room whose working directory was removed under it lost EVERY hook ("Hook command not
# found ... No such file or directory", `blocked: false`), so the guards that keep it out of the project's main tree never ran and
# it went on in the canonical checkout. Only a hook that failed on a path under `/.worktrees/` is a gone tree: the same words for
# any other path are a missing hook binary, a rig fault that stops nobody.
HOOK_NOT_STARTED = re.compile(r"hook command not found.*no such file or directory.*/\.worktrees/", re.I | re.S)
_FAILED_CLOSED = {}                  # cid -> when this process stopped it (a stopped room's old events are read again every cycle)
FAILED_CLOSED_AGAIN_S = 3600
WORKING_DIR_EVERY_S = 120            # one working_dir probe per room per this long: also the length of one "pass" over the rooms
WORKING_DIR_CONFIRM_MAX_S = 5 * WORKING_DIR_EVERY_S      # a GONE answer older than this is not confirmed by the next one
WORKING_DIR_BACKOFF_S = 900          # no probe at all this long after a mass GONE answer
_WD_CHECKED = {}
_WD_GONE = {}                        # cid -> (first, latest) time its working_dir read GONE; a second answer a pass later stops it
_WD_MASS = {"until": 0.0, "told": False}
_HOOK_FAULT_TOLD = set()


def hook_start_failure(evs):
    """The text of the newest `HookExecutionEvent` whose own `error` says a hook command was not found because a path under
    `/.worktrees/` is gone, else "". Only an event that neither refused (`blocked`) nor succeeded (`success`) counts, and only
    its `error` field is read: a room that merely printed the phrase in a tool command or output is not touched. The same words
    for a path outside `.worktrees` are a missing hook binary: told once as a rig fault, no room stopped."""
    for ev in reversed(evs or []):
        if str(ev.get("kind")) != "HookExecutionEvent" or ev.get("blocked") or ev.get("success") is not False:
            continue
        error = str(ev.get("error") or "").strip()
        if HOOK_NOT_STARTED.search(error):
            return error[:200]
        if "hook command not found" in error.lower() and error[:200] not in _HOOK_FAULT_TOLD:
            _HOOK_FAULT_TOLD.add(error[:200])
            _common.log("fail-closed:", "rig fault: a hook command is missing, no tree is gone - %s" % error[:160])
            try:
                _notify.say_all(_i18n.t("room.hook_missing", error=error[:200]))
            except Exception as e:                                # noqa: BLE001
                _common.log("fail-closed:", "notice not sent: %s" % str(e)[:80])
    return ""


def _mass_gone(now):
    """Back off after more than one room read GONE within one pass: that is the host or the mount, not the rooms. Nobody is
    stopped, one urgent notice, and no probe for `WORKING_DIR_BACKOFF_S`."""
    _WD_MASS["until"] = now + WORKING_DIR_BACKOFF_S
    count = len(_WD_GONE)
    _WD_GONE.clear()
    _common.log("fail-closed:", "%d rooms read their working_dir as gone at once - tree root unreadable, no room stopped" % count)
    if not _WD_MASS["told"]:
        _WD_MASS["told"] = True
        try:
            _notify.say_all(_i18n.t("room.tree_root_unreadable", count=count))
        except Exception as e:                                    # noqa: BLE001
            _common.log("fail-closed:", "notice not sent: %s" % str(e)[:80])


def working_dir_gone(cid):
    """"" unless the conversation's working directory is CONFIRMED gone: `git.tree_missing` answers GONE only when the `.worktrees`
    root is readable and the tree has no `.git` file; the same answer a pass later (`WORKING_DIR_EVERY_S`) confirms it; and when
    more than one room reads GONE within one pass the cause is the host, so nobody is stopped (`_mass_gone`). Only a room's own
    tree (`<root>/.worktrees/<id>/<leaf>`) is judged."""
    now = time.time()
    if now < _WD_MASS["until"]:
        return ""
    try:
        info = _canvas.oh_get("/conversations/%s" % cid) or {}
    except Exception:                                             # noqa: BLE001
        return ""
    where = str((info.get("workspace") or {}).get("working_dir") or "").strip()
    if not where or not _git.tree_missing(where):
        _WD_GONE.pop(cid, None)
        if not _WD_GONE:
            _WD_MASS["told"] = False                              # the episode is over: the next one is told again
        return ""
    for other, (_first, latest) in list(_WD_GONE.items()):
        if now - latest > WORKING_DIR_CONFIRM_MAX_S:
            del _WD_GONE[other]
    first = (_WD_GONE.get(cid) or (now, now))[0]
    _WD_GONE[cid] = (first, now)
    if sum(1 for _f, latest in _WD_GONE.values() if now - latest < WORKING_DIR_EVERY_S) > 1:
        _mass_gone(now)
        return ""
    if now - first < WORKING_DIR_EVERY_S:                         # the first answer: wait for the next pass to say it again
        return ""
    del _WD_GONE[cid]
    return "Its working directory %s no longer exists." % where


def fail_closed(cid, evs=None, running=True, why=""):
    """Stop a running room whose hooks could not start (`hook_start_failure` in `evs`) or whose working directory is confirmed gone,
    and say so ONCE, urgently, naming the room - in its topic and in the rig's. The stop is the canvas's fast `interrupt`
    (`canvas.stop_before_removal`), read back: "was stopped" is said only when the canvas confirms it, else "could not be stopped".
    Marked like an operator stop so nothing automatic wakes it. True when it acted. The bridge calls it for every supervised
    room each cycle, with the events it already read."""
    cid = str(cid or "")
    if not cid or not running:
        return False
    if time.time() - _FAILED_CLOSED.get(cid, 0.0) < FAILED_CLOSED_AGAIN_S:
        return False
    given, why = str(why or ""), hook_start_failure(evs) if not why else ""
    if given:
        why = given                                               # the caller already knows why (a reviewer whose subject is over)
    elif why:
        why = "Its hooks could not start (%s)." % why
    elif time.time() - _WD_CHECKED.get(cid, 0.0) >= WORKING_DIR_EVERY_S:       # a shell probe: not every cycle
        _WD_CHECKED[cid] = time.time()
        why = working_dir_gone(cid)
    if not why:
        return False
    _FAILED_CLOSED[cid] = time.time()
    stopped = _canvas.stop_before_removal(cid)
    try:
        _records.mark_operator_stop(cid, "failed closed: %s" % why[:120])
    except Exception:                                             # noqa: BLE001
        pass
    text = _i18n.t("room.failed_closed" if stopped else "room.failed_closed_unstopped", room=cid[:8], why=why)
    _common.log("fail-closed:", "%s: %s - %s" % (cid[:8], "stopped" if stopped else "COULD NOT BE STOPPED", why[:160]))
    for tell in (lambda: _notify.say_conv(cid, text), lambda: _notify.say_all("[%s] %s" % (cid[:8], text))):
        try:
            tell()
        except Exception as e:                                    # noqa: BLE001
            _common.log("fail-closed:", "notice not sent: %s" % str(e)[:80])
    return True


_CHILD_CHECKED = {}                  # cid -> when this process last asked whether a running child room's subject is still alive


def fail_closed_child(cid, subject, running=True):
    """`fail_closed` for a CHILD room the bridge does not supervise (a reviewer: `reviewof` names `subject`). It is stopped when its
    subject is over (`subject_over_why_now`: abandoned, merged, closed, retired, tree gone) or when its own working directory is
    confirmed gone, one probe per `WORKING_DIR_EVERY_S`. 2026-10-14: an abandoned room's reviewer ran 40 minutes on, its tree gone,
    in the canonical checkout. A reviewer whose review is moot (`superseded_review_why`: a newer record on the branch holds a strong approval of
    its head or a later one) is ended quietly instead (`end_superseded_reviewer`). True when it acted."""
    cid = str(cid or "")
    if not cid or not running or not subject:
        return False
    if time.time() - _CHILD_CHECKED.get(cid, 0.0) < WORKING_DIR_EVERY_S:
        return False
    _CHILD_CHECKED[cid] = time.time()
    why = subject_over_why_now(str(subject))
    if not why:
        moot = superseded_review_why(str(subject))      # a newer record on the branch already holds a strong approval: ended quietly, not failed closed
        if moot:
            return end_superseded_reviewer(cid, moot)
    return fail_closed(cid, None, True, why=("It may not run: %s." % why) if why else "")


_hooks.set_room_gate(room_may_run)                # `admission.may_resume` (a lower layer) asks this one predicate through the hook


__all__ = ["FAILED_CLOSED_AGAIN_S", "HOOK_NOT_STARTED", "RETRY_SECONDS", "REVIEWED_HEAD_FIELDS", "WORKING_DIR_EVERY_S", "end_superseded_reviewer", "fail_closed",
           "fail_closed_child", "hook_start_failure", "room_may_run", "subject_over_why_now", "room_tree_ready", "superseded_review_why", "working_dir_gone"]
