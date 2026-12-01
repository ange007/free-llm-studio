"""`rigcore.review.fixround` - the fix round a review asks for: its text, its record, and sending it.

`review_fix_note` composes what goes to the room (the findings, one numbered item each), `fix_round_objective` the goal a round sets,
`auto_fix_round` runs the loop once on the lane the ladder picks (`lanes.rotate_worker`) and `settle_fix_round` closes a round against
the head a review judged (a round that moved nothing is given back). `has_place` and `round_entry` are shared with the red-gate and
escalation rounds (`redgate`, `escalate`)."""
import re
import time

from rigcore import admission as _admission
from rigcore import common as _common
import rigcore.review.carryblock as _carryblock
import rigcore.common.config as _config
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.ladder as _ladder
import rigcore.common.prompts as _prompts
from rigcore import dispatch as _dispatch
import rigcore.gate.check as _check
import rigcore.gate.refresh as _refresh
from rigcore import findings as _findings
from rigcore import git as _git
from rigcore import lanes as _lanes
from rigcore import notify as _notify
from rigcore import records as _records
from rigcore import room as _room


def review_text(payload):
    """This round's fix items, numbered: a line comment is `path:line - what`, the producer's note follows as it
    was written (the rig's own notes are already numbered items, and a review's carries the reviewer's patches as diffs after them,
    `patches_block`). No header and no order line: the goal around it (`fix_round_objective`) carries the task and the one order.
    rig-prompts-2026-10-04."""
    items = []
    for note in (payload.get("comments") or []):
        where = "%s:%s" % (note.get("file"), note.get("line"))
        if note.get("side") == "old":
            where += " (deleted line)"
        items.append("%s - %s" % (where, " ".join(str(note.get("text") or "").split())))
    general = str(payload.get("note") or "").strip()
    if general and not items:
        if re.match(r"^\s*1\. ", general) or "\n" in general:
            return general
        return _prompts.numbered([general])
    body = _prompts.numbered(items)
    if general:
        body += _common.NL + _common.NL + general
    return body or _prompts.numbered(["The review asked for changes and named none. Re-read the diff against "
                                      "DONE WHEN."])


def fix_round_objective(cid, payload):
    """The goal a fix round sets: the task block, this round's items only, one order line - replacing the last
    goal, never appended to it (rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes).
    Saves `objective`, `task_block`, `fix_goals` and, once, the room's own `task_text` on the record.
    Returns the goal text."""
    row = _records.recall_goal(cid) or {}
    if not row.get("task_text") and not row.get("task_block"):
        own = _records.strip_fix_blocks(row.get("objective"))
        if own:
            row["task_text"] = own
    block = _check.task_block_for(cid, row)
    n = int(row.get("fix_goals") or 0) + 1
    # `Round N of M` is the review's own count (`auto_fix_round` has already counted the round this file carries):
    # a hygiene or regression hand-off is not one of its M rounds, so it cannot make the first review fix "Round 2".
    goal = _prompts.fix_round_goal(block, review_text(payload), max(_fixbudget.review_rounds(row), 1),
                                   _config.AUTO_FIX_ROUNDS_MAX)
    fresh = _records.recall_goal(cid) or row
    for key in ("task_text", "task_facts", "task"):
        if row.get(key) and not fresh.get(key):
            fresh[key] = row[key]
    fresh["objective"] = goal
    fresh["task_block"] = block
    fresh["fix_goals"] = n
    _records.save_goal(cid, fresh)
    return goal


def minors_fix_note(minors, smells):
    """The fix items for an approved branch's minor notes and diff smells (the `minors` card action, `/fix`)."""
    items = ["Minor review note: %s" % m for m in (minors or [])]
    items += ["Diff smell to fix or explain in the task file: %s" % s for s in (smells or [])]
    if not items:
        items = ["Check the places where a condition or an early return was removed. Write in the task file why "
                 "each one is safe, or restore it."]
    return _prompts.numbered(items)


def build_fix_note(errors_text):
    """The fix item for a preview build that failed, with the build's own errors."""
    return (_prompts.numbered(["The preview build failed. Fix these build errors:"])
            + _common.NL + "```" + _common.NL + str(errors_text or "").strip()[:4000] + _common.NL + "```")


def findings_task(cid, levels=None):
    """Create a task out of the review findings. Returns an id or None.

    The plan lives in a file, not only in the text: the watchdog counts open plan items, so from this minute
    the findings are tracked like any other work instead of living in a message that scrolls away.
    """
    row = _records.recall_goal(cid) or {}
    items = [f for f in (row.get("review_findings") or [])
             if not levels or _findings.sev_key(f) in levels]
    if not items:
        return None
    projects = row.get("projects") or []
    plan = _prompts.plan_path("review-%s" % cid[:8])      # `prompts.PLAN_DIR`: the plan path moved with the plan dir (design C1)
    lines = [
        "TASK: close the review findings of branch `%s`." % (row.get("branch") or "-"),
        "1. Put them in the plan `%s`, one line each:" % plan,
    ]
    for item in items:
        lines.append("   - [ ] %s" % _prompts.finding_item(item))
    lines += [
        "2. One at a time: fix it, run the check, write the command and its result under the item.",
        "3. Close every blocker and major. A minor may stay open with one line why.",
        "4. Call %s once, as your last action." % _prompts.OUTCOME_TOOL_NAME,
        "The rig commits your files. An independent reviewer reads the branch after you finish.",
    ]
    text = _common.NL.join(lines)
    try:
        conv = _dispatch.start_conversation(text, title=_i18n.t("review.reviewer.fix_title", title=(row.get("title") or cid[:8])[:40]),
                                  inherit_from=cid,
                                  projects=projects, role="heir", task=_dispatch.task_of_room(cid, row))
    except Exception as e:                                       # noqa: BLE001
        _common.log("findings:", "the task was not created: %s" % str(e)[:120])
        return None
    heir = conv.get("id") if isinstance(conv, dict) else conv
    if heir:
        try:
            fresh = _records.recall_goal(heir) or {}
            fresh["from_review_of"] = cid
            _records.save_goal(heir, fresh)
        except Exception:                                        # noqa: BLE001
            pass
    return heir


def review_fix_note(row, extra_text=None, conflict=""):
    """The text handed to a room for "fix": its structured findings, formatted, with the reviewer's own
    words in front of them where those say more than the list already does.

    `row.get("review_note")` (what the `fix` button used to send verbatim) is never written anywhere in
    this file - only `review_findings`, parsed from the verdict tool call, ever carries real content.
    Falling back to it silently sent an empty string; this is the one place that composes what actually
    goes to the room, for the manual button and the automatic loop alike.
    """
    # rig-prompts-2026-10-04: one numbered line per open finding, English, nothing else - the reviewer's prose is
    # for the person, and the fix-round goal around this text carries the task and the order.
    # A finding the rig already applied the reviewer's patch for is not the author's (`review.patchapply`); one that carries a patch says so, and the
    # patch follows the list as a diff to apply (rig-review-2026-10-27-a-finding-carries-its-fix).
    found = [f for f in _findings.unapplied(row.get("review_findings")) if str(f.get("what") or "").strip()]
    items = [_prompts.finding_item(f) + (" (the reviewer's patch P%d below)" % (n + 1) if f.get("patch") else "") for n, f in enumerate(found)]
    # rig-bridge-2026-09-29-changed-files-are-not-checked-before-review: a validate FAIL goes into the
    # SAME message a review's own findings do, verbatim (first ~20 lines) - a room fixing a reviewer's
    # complaint but not the compile error the gate already caught would otherwise never see it named.
    failing = row.get("validate_ok") is False and row.get("validate_excerpt")
    if failing:
        items.append("validate_code fails, and that blocks the merge: %s" % str(row.get("validate_line") or "")[:200])
    if not items:
        prose = _findings.strip_machine_blocks(str(extra_text if extra_text is not None
                                                   else row.get("review_note") or "")).strip()
        items = [prose[:1500] if prose else
                 "The review asked for changes and named no finding. Re-read the diff against DONE WHEN."]
    if conflict:                  # the branch cannot merge into its base: one more thing to fix, not a reason to skip the round
        items.append("The branch no longer merges into the base cleanly (%s). The rig has started the merge of the base into your branch in your tree: "
                     "resolve the conflict markers (`<<<<<<<`, `=======`, `>>>>>>>`) in the files named, with your file editor, keeping your work and the base's. "
                     "Run no git merge or commit: the rig commits the merge once no marker is left." % str(conflict)[:300])
    note = _prompts.numbered(items)
    if failing:
        note += (_common.NL + "```" + _common.NL
                 + _common.NL.join(str(row.get("validate_excerpt")).splitlines()[:20]) + _common.NL + "```")
    note += patches_block(found, row.get("review_last_head") or row.get("review_head"))
    # studio-room-check-evidence (2026-11-29): the last concrete unresolved blocker of this task goes with the findings, and the one
    # command that proves it on this head. Without it a round answered the reviewer's list and a retry still reached a review over
    # a blocker nobody measured (`review.carryblock`).
    carried = _carryblock.acceptance_note(row)
    if carried:
        note += _common.NL + _common.NL + carried
    return note


PATCHES_CHARS = 3500                # the note goes through a 6000-character mailbox (`room.deliver_review`): the patches get this much of it


def patches_block(found, head=""):
    """The reviewer's patches of the numbered findings, each as a diff the author applies with the file editor (the room's terminal refuses git apply);
    "" when none carries one. A patch that does not fit `PATCHES_CHARS` is named, not cut: half a diff is no patch."""
    parts, used = [], 0
    for n, f in enumerate(found or []):
        patch = str((f or {}).get("patch") or "")
        if not patch:
            continue
        if used + len(patch) > PATCHES_CHARS:
            parts.append("P%d: too long to carry here - make the fix the finding names." % (n + 1))
            continue
        used += len(patch)
        parts.append("P%d:%s```diff%s%s```" % (n + 1, _common.NL, _common.NL, patch if patch.endswith(_common.NL) else patch + _common.NL))
    if not parts:
        return ""
    lead = ("The reviewer's patches, against the head it read%s. Apply each with your file editor (your terminal may not run git apply); where a patch "
            "no longer fits the file, make the change it shows." % (" (%s)" % str(head)[:8] if head else ""))
    return _common.NL + _common.NL + lead + _common.NL + _common.NL.join(parts)


def has_place(cid, prow):
    """Whether a fix round (or an escalation) of this room's task may run now: the rig's lanes and the project's
    places, asked through the same `may_start` every start obeys. A round continues this room (`replaces`), so the room
    never counts twice; but a different room already on the same task refuses it, and a room whose place was given away
    waits for a free one (the card stays, the owner decides) - on 2026-10-04 a clean fix round opened a second
    @foundation room beside a running one, limit 1."""
    ok, why = _admission.may_start(_records.row_projects(prow), prow.get("task"), replaces=str(cid))
    if not ok:
        _common.log("fixes:", "%s: round not sent - %s" % (str(cid)[:8], why))
    return ok


def round_entry(cid, prow, number, lane, model, heir=None):
    """One `fix_rounds_history` entry. `head` is the branch head the round was sent at: a later review judging the same head
    knows the round moved nothing (`settle_fix_round`); `heir` is the room that was to run it."""
    try:
        head = str(_git.branch_head(cid, (_records.row_projects(prow) or [None])[0]) or "")
    except Exception:                                             # noqa: BLE001
        head = ""
    return dict({"round": number, "lane": lane, "model": model, "head": head, "at": time.time()},
                **({"heir": str(heir)} if heir else {}))


def settle_fix_round(prow, judged):
    """Close the last fix round against the head a review has just judged. True when the round moved nothing.

    A round is charged when its work is on the branch. If the head the review judged is the head the round was sent at,
    no commit came of it (an heir that never started, a room that ran and committed nothing): the round is given back
    (`fixbudget.refund`, at most twice a task) and the author moves up a rung (`repeat_escalations`), since the same lane
    gets the next round. A round whose head moved is settled as run. Entries from before this rule have no `head` and
    stay as they are."""
    hist = prow.get("fix_rounds_history") or []
    last = hist[-1] if hist and isinstance(hist[-1], dict) else None
    if not last or last.get("settled") or not last.get("head") or not judged:
        return False
    last["settled"] = True
    if str(last["head"]) != str(judged):
        return False
    last["no_commit"] = True
    if _fixbudget.refund(prow):
        last["refunded"] = True
        prow["repeat_escalations"] = int(prow.get("repeat_escalations") or 0) + 1
        _common.log("fixes:", "round %s did not move the branch (head %s) - not counting it, the author goes one rung up"
                    % (last.get("round"), str(judged)[:8]))
    return True


def auto_fix_round(parent, prow=None, spoken=None, conflict=""):
    """Run the fix loop once, exactly as the verdict card's own "fix" button would (`card_act`'s `fix`).

    Returns True when it ran. False for any reason the room still gets the normal card instead: the
    project's level is "off", the round budget (`AUTO_FIX_ROUNDS_MAX`) is already spent, there is no
    branch to hand anything to, or the hand-off itself failed.

    rig-bridge-2026-09-29-a-fix-that-failed-once-goes-to-a-smarter-model: this is only ever called
    (from `land_review_round`, or the stale-`changes` sweep) when a review already asked for changes
    again on a branch that has been through this loop before. Which lane the round runs on is
    `lanes.rotate_worker`'s call (the ladder in `rigcore.common.ladder`: the first rejection moves the round from the code lane to
    `strong`, a lane that failed the task once is never used again), switched with `switch_and_verify` and confirmed before the
    round is delivered. A ladder with no lane left sends no round - the task is split into stages, or parked when it is a stage; a switch that does not take sends it on the current lane and records the failure
    (2026-10-04: a cancelled round is worse than a round on the old lane). Every round's
    lane and resulting model are appended to `fix_rounds_history`, so the card can say which model fixed
    what.
    """
    prow = prow if prow is not None else (_records.recall_goal(parent) or {})
    if prow.get("task_parked") or _records.project_policy(_records.row_projects(prow)) == "off":   # parked: the owner's turn
        return False
    rounds = _fixbudget.review_rounds(prow)
    if _fixbudget.spent(prow):
        # the budget is spent, the ladder is not necessarily: a strong attempt that was the last budgeted round must still reach `split`
        # (decided and recorded, nothing switched or sent) - else the owner's card stands and a new room restarts on the first rung
        spent_status, _lane = _lanes.rotate_worker(parent, prow, rounds, record_only=True)
        if spent_status in (_ladder.RUNG_SPLIT, _ladder.RUNG_PARK):
            _lanes.end_ladder(parent, prow, spent_status)
        return False
    branch = prow.get("branch")
    if not branch:
        return False
    if not has_place(parent, prow):
        return False
    marked = False
    if conflict:
        # the room may not run `git merge` (`deny-git-writes`): the rig starts the merge of the base in its tree, and the round names the files with markers
        mark = _refresh.reconcile_branch(parent, prow)
        if mark.get("state") == "marked":
            marked, conflict = True, "conflicts in: %s" % ", ".join(mark.get("files") or [])
        elif mark.get("state") == "merged":
            conflict = ""                                         # the base came in clean and the rig committed it: the findings are the whole round
        else:
            return False                                          # not now (the room is working, git failed): the sweep asks again
    status, target = _lanes.rotate_worker(parent, prow, rounds)
    if status in (_ladder.RUNG_SPLIT, _ladder.RUNG_PARK):
        # every rung of the ladder rejected the task: no round goes out, the task is split into stages (a stage once more; a stage of a stage is parked)
        _lanes.end_ladder(parent, prow, status)
        _common.log("fixes:", "%s: round not sent - the ladder is exhausted (%s)" % (str(parent)[:8], status))
        return False
    if status == "wait":
        # the strong lane is not usable now and the room's own lane already failed this task: nothing is sent, no round is spent;
        # `sweeps.stale_changes_candidates` asks again hourly
        if target:                                                # the run budget holds the paid rung (`lanes.paid_switch_hold`): not an outage of the tier
            _common.log("fixes:", "%s: the run budget holds the next rung - the round waits (%s)" % (str(parent)[:8], str(target)[:160]))
            return False
        _common.log("fixes:", "%s: the strong tier is unavailable now - the round waits, not sending to the failed tier" % str(parent)[:8])
        return False
    # A switch that did not take must not cancel the round (0877cd56, a8d917b9: no fix was ever sent): the
    # round goes on the lane the room is on, and `rotate_worker` has already put the failure in `model_switches`.
    switch_failed = target if status == "switch_failed" else ""
    if switch_failed:
        _common.log("fixes:", "%s: switching to %s failed - the round goes to a clean room on %s, and if that fails, to the current tier"
                    % (str(parent)[:8], switch_failed, switch_failed))
        status, target = "stay", ""
    if status == "stay" and int(prow.get("review_repeats") or 0):
        # the review repeats a finding this lane already failed to fix and the ladder has no higher usable rung: the same author is not
        # sent the same round again - the owner's card stands
        _common.log("fixes:", "%s: the findings repeat and there is no higher rung - not sending the round to the same author" % str(parent)[:8])
        return False
    lane = target if status == "switched" else None
    note = review_fix_note(prow, spoken, conflict)
    # s4: a round is clean (fresh room, handover note) when the context is past the threshold or the lane
    # just switched; the hook returns None for "stay here", and then nothing changes from before.
    # A switch that did not take is the same case seen from the other side: this room cannot change model, so
    # the heir is created on the target lane instead (the heir cap, parking and hold rules apply as for any heir).
    # an open merge lives in this room's tree: a clean-round heir stands in a tree of its own, so the round stays in the room
    heir = None if marked else _hooks.request_clean_round(parent, note, status == "switched" or bool(switch_failed),
                                                          switch_failed or target)
    if heir and switch_failed:
        lane = switch_failed
    where = heir or parent
    if not heir and ((_records.recall_goal(parent) or {}).get("task_parked") or not _room.deliver_review(parent, branch, note)):   # parked: the owner's turn, not a restart
        return False
    fresh = _records.recall_goal(where) or prow
    _fixbudget.bump(fresh)          # before the history entry: a pre-split record's review count reads from it
    model_now = str(_room.conversation_model(where) or "") or None
    hist = list(fresh.get("fix_rounds_history") or [])
    hist.append(round_entry(parent, prow, rounds + 1, lane, model_now, heir))
    if prow.get("test_base_broken") or prow.get("check_base_broken"):
        # the room's run or check died of the BASE's own load failure: this round is not charged, and is no rejection of the work
        hist[-1]["base_broken"] = True
        _fixbudget.refund(fresh, counted=False)
    if switch_failed and str(model_now or "").split("/")[-1] != switch_failed:
        hist[-1]["switch_failed"] = switch_failed            # neither the switch nor the heir reached the lane
    fresh["fix_rounds_history"] = hist[-5:]
    _records.save_goal(where, fresh)
    if heir:
        _common.log("fixes:", "%s: fix round %d/%d in clean room %s (%s)"
            % (str(parent)[:8], rounds + 1, _config.AUTO_FIX_ROUNDS_MAX, str(heir)[:8], model_now or "?"))
        return True
    if lane:
        _notify.card_note(parent, _i18n.t("review.reviewer.fix_round_stronger", round=rounds + 1,
                                          max=_config.AUTO_FIX_ROUNDS_MAX, lane=lane, model=model_now or "?"))
        _common.log("fixes:", "%s: automatic fix round %d/%d on the stronger tier %s (%s)"
            % (str(parent)[:8], rounds + 1, _config.AUTO_FIX_ROUNDS_MAX, lane, model_now or "?"))
    else:
        _notify.card_note(parent, _i18n.t("review.reviewer.fix_round_handed", round=rounds + 1,
                                          max=_config.AUTO_FIX_ROUNDS_MAX,
                                          switch_note=_i18n.t("review.reviewer.fix_round_switch_failed", lane=switch_failed)
                                          if switch_failed else ""))
        _common.log("review:", "%s: automatic fix round %d/%d" % (str(parent)[:8], rounds + 1, _config.AUTO_FIX_ROUNDS_MAX))
    return True


def review_minors(cid):
    """The minor remarks from an approving review — only those the reviewer actually submitted.

    An approval with three minor items looked exactly like an approval with none, so they travel into the question
    itself. But they are taken only from structural findings: searching for words in a note once already turned the
    verdict line ("it can go to the person for merging") into a remark, i.e. made a complaint out of an approval.
    """
    row = _records.recall_goal(cid) or {}
    saved = row.get("review_findings") or []
    if not saved:
        if str(row.get("review_note") or "").strip():
            _common.log("review:", "%s: there is a note but no structured findings - not inventing minor remarks"
                % str(cid)[:8])
        return []
    out = []
    for f in _findings.unapplied(saved):             # a note the rig already applied the reviewer's patch for (`review.patchapply`) is done
        if _findings.sev_key(f) != "minor":
            continue
        where = (f.get("where") or "").strip()
        out.append(("%s — %s" % (where, f.get("what"))) if where else str(f.get("what")))
    return out[:5]


__all__ = ['PATCHES_CHARS', 'auto_fix_round', 'build_fix_note', 'findings_task', 'fix_round_objective', 'has_place', 'minors_fix_note', 'patches_block', 'review_fix_note', 'review_minors', 'review_text', 'round_entry', 'settle_fix_round']
