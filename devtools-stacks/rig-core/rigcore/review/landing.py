"""`rigcore.review.landing` - what happens once a review round's raw verdict is known.

`land_review_round` is the single tail for every reviewer (an agent room or a static completion): the anchor and scope rules, the
arbiter, the recorded verdict and round history, the fix round or escalation, the merge gate and the card. `land_reviewer_verdict`
takes a finished reviewer's verdict under a per-task lock, `collect_reviewer_verdicts` walks the reviewers, and `drop_stale_approval`
clears an approval whose head moved. A void round restarts a reviewer (`start.retry_void_round`)."""
import time

from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.dispatchnudge as _dispatchnudge
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.i18n as _i18n
import rigcore.common.ladder as _ladder
import rigcore.gate.hygiene as _hygiene
from rigcore import findings as _findings
from rigcore import git as _git
from rigcore import notify as _notify
import rigcore.merge.policy as _policy
from rigcore import records as _records
import rigcore.review.anchors as _anchors
import rigcore.review.arbiter as _arbiter
import rigcore.review.independence as _independence
import rigcore.review.lifecycle as _lifecycle
import rigcore.review.recheck as _recheck
import rigcore.review.routerating as _routerating
import rigcore.review.static as _static
import rigcore.review.spent as _revspent
from rigcore import cards as _cards
import rigcore.review.escalate as _revescalate
import rigcore.review.fixround as _revfixround
import rigcore.review.improvements as _improve
import rigcore.review.patchapply as _patchapply
import rigcore.review.start as _revstart
import rigcore.common.reviewstrength as _strength
import rigcore.review.verdict as _revverdict
import rigcore.review.watch as _revwatch


DIFF_CAP_CHARS = 200000
ROUND_LOG_KEEP = 40


def review_diff(cid, prow, since=None):
    """The branch's diff over its base for every project of the task, as one text; None when it cannot be read
    or was cut by the read cap (a cut diff would make findings past the cut look unanchored). With `since` (a
    commit id): only what the branch changed after it - a re-review's range."""
    branch = prow.get("branch")
    parts = []
    for project in _records.row_projects(prow):
        if not branch:
            return None
        try:
            text, _files = _static._branch_diff_and_files(cid, project, branch, cap_chars=DIFF_CAP_CHARS,
                                                          **({"since": since} if since else {}))
        except Exception:                                         # noqa: BLE001
            return None
        if len(text or "") >= DIFF_CAP_CHARS - 1000:
            return None
        parts.append(text or "")
    return "\n".join(parts).strip() or None


def _drop_hygiene_owned(cid, prow, findings):
    """(kept, dropped): the review's findings without those about a junk path (`hygiene.drop_junk_findings`) - the project's own junk set
    is read as the hygiene gate reads it. Never an error: a set that cannot be read drops nothing."""
    try:
        lines = []
        for project in _records.row_projects(prow) or [None]:
            lines += _git.hygiene_junk_lines(project=project, cid=cid)
    except Exception:                                             # noqa: BLE001
        return findings, []
    return _hygiene.drop_junk_findings(findings, lines)


def _since_lines(cid, prow, since):
    """`anchors.diff_lines` of what the branch changed after `since`; None when that diff is empty or cannot be read."""
    text = review_diff(cid, prow, since=since)
    return _anchors.diff_lines(text) if text else None


class _Round:
    """What `land_review_round` hands from phase to phase (`_normalise_verdict`, `_record_round`, `_log_and_card`): the call's own arguments, then
    what each phase leaves for the next. Like `_Poll` in `rigcore.loop`: a phase reads what it needs at its top and writes back what the next one reads."""

    def __init__(self, cid, model_used, verdict_model, findings, spoken, rcid, pick, void_why):
        self.cid, self.model_used, self.verdict_model, self.findings, self.spoken = cid, model_used, verdict_model, findings, spoken
        self.rcid, self.pick, self.void_why = rcid, pick, void_why
        self.prow = self.prev_round = self.filter_counts = self.filtered_all = self.no_verdict = None
        self.task_files = self.contract = self.off_task = self.dismissed_all = self.noted = self.diff_paths = None
        self.judged_head = self.revived = self.had_findings = self.arbiter_cleared_all = self.same_head = self.flip = self.flip_held = None
        self.entry = self.same = self.second_landed = self.shown_round = self.strength = self.verdict = self.void_round = None


def _normalise_verdict(d):
    """The round's findings put through the rules (hygiene-owned, out of scope, anchored, the re-review's scope, the remembered dismissals) and the
    state the arbiter and the verdict read: the goal record, the previous round, the filter counts, the head judged, the weak-ok `flip`. Left on `d`."""
    cid, verdict_model, findings = d.cid, d.verdict_model, d.findings
    prow = _records.recall_goal(cid) or {}
    history = list(prow.get("review_rounds_history") or [])
    prev_round = history[-1] if history else None
    recheck = _recheck.state(prow, prow.get("review_started_head"))
    findings = list(findings or [])
    # Rules before the author sees anything: blocker/major only, each anchored to a line in the diff, no
    # style-only notes, at most five (`review.anchors`). A review whose every finding falls to the rules
    # has nothing left to reject on - it lands `ok`, like the arbiter clearing the last one.
    filter_counts, filtered_all, no_verdict = None, False, False
    task_files, contract = _revstart.task_scope(cid, prow)
    off_task, dismissed_all = [], False
    noted, diff_paths = [], None            # what the reviewer noticed that does not block (`review.improvements`), and the diff's files
    if verdict_model in (_findings.VERDICT_OK, _findings.VERDICT_CHANGES) and findings:
        # Junk and test-run artefacts are the hygiene gate's: it removes them or holds the merge (and tells the author once), so a
        # finding that names one is not a round's business - it is how one `.last-run.json` cost vicus-e2e-60 five rounds.
        findings, hygiene_owned = _drop_hygiene_owned(cid, prow, findings)
        raw = findings
        full_diff = review_diff(cid, prow)
        # A finding about a file that is neither in the diff nor among the task's `files` is not the author's to fix (he may
        # not touch it): it is recorded out of scope and never reaches him, and it can not come back through the fallback below.
        raw, off_task = _anchors.split_scope(raw, full_diff, task_files)
        findings, filter_counts = _anchors.filter_findings(raw, full_diff)
        filter_counts["dropped_out_of_scope"] = len(off_task)
        # The non-blocking rest is not thrown away: it is counted as dropped above (the measurement keeps its meaning) and kept for the task's improvement task.
        noted = _improve.improvements_of(raw)
        diff_paths = _anchors.diff_files(full_diff) if full_diff else None
        if off_task:
            _common.log("review:", "%s: %d finding(s) name files outside the diff and the task's files%s" % (
                str(cid)[:8], len(off_task), " (the base is broken)" if prow.get("test_base_broken") or prow.get("check_base_broken") else ""))
        # A re-review after a fix round answers for what changed since the head the last verdict judged, and for
        # the previous findings' files - a new finding about code already judged is dropped (`review.recheck`).
        out_of_scope = []
        if findings and recheck:
            since_text = review_diff(cid, prow, since=recheck["since"])
            before = findings
            findings, dropped = _recheck.scope(
                findings, _anchors.diff_lines(since_text) if since_text else None, recheck["prior"],
                approved=bool(recheck.get("approved")))
            out_of_scope = [f for f in before if f not in findings]
            filter_counts["dropped_out_of_scope"] += dropped
        # After an `ok`, a finding about code that did not change since it cannot withdraw the approval: it is kept
        # as a minor note that says why (4be7d8c9 pie-js-12: r4 ok, r5 changes on findings not about the change).
        approved_head = recheck["since"] if recheck and recheck.get("approved") else ""
        demoted = [dict(f, severity="minor", demoted="not about the change since the approved head %s" % approved_head[:8])
                   for f in out_of_scope] if approved_head else []
        held = out_of_scope if approved_head else []
        if approved_head:
            out_of_scope = []
        if hygiene_owned:
            filter_counts["dropped_hygiene"] = len(hygiene_owned)
        filtered_all = not findings
        # 2026-10-04 design review: a finding like "you did not update the caller" points at an UNCHANGED line,
        # so the anchor rule drops it - and a round whose every finding fell that way used to land `ok`, i.e.
        # approve broken work. Only when nothing but minor/style notes fell does an empty list mean ok. What
        # goes to the author then is a blocker/major that names a `path:line` (a caller the diff should have
        # changed, per `brief.FINDING_RULE`) or a file the diff touches - a deleted file has no line to name - and,
        # in a re-review, an out-of-scope blocker (a fix that broke code changed earlier). Capped.
        # A round whose only findings are blockers/majors naming nothing usable is not an approval either: it
        # lands without a verdict and another reader is asked.
        no_verdict = False
        lost = (filter_counts or {}).get("dropped_unanchored") \
            or any(_anchors.finding_severity(f) == "blocker" for f in out_of_scope)
        if filtered_all and lost:
            files = _anchors.diff_files(full_diff) if full_diff else None
            findings = [f for f in raw if _anchors.finding_severity(f) in _anchors.KEEP_SEVERITIES
                        and f not in held
                        and not (f in out_of_scope and _anchors.finding_severity(f) != "blocker")
                        and _anchors.in_scope(f.get("where"), files, task_files)
                        and (_anchors.names_a_line(f.get("where")) or _anchors.names_a_diff_file(f.get("where"), files or ()))
                        and not (_anchors.finding_severity(f) != "blocker" and _anchors.is_style_only(f.get("what")))
                        ][:_anchors.MAX_FINDINGS]
            filtered_all = not findings
            no_verdict = filtered_all and bool((filter_counts or {}).get("dropped_unanchored"))
        findings = findings + demoted
        if findings != raw:
            _revverdict.publish_findings(_records.row_projects(prow), findings)
            _common.log("review:", "%s: findings after the rules: %d of %d (%s)" % (
                str(cid)[:8], len(findings), len(raw),
                ", ".join("%s=%d" % kv for kv in sorted(filter_counts.items()) if kv[0] != "anchor_checked" and kv[1])))
    judged_head = str(prow.get("review_started_head") or "")
    revived = []
    if filter_counts is not None and findings:
        findings, gone = _arbiter.drop_dismissed(findings, prow.get("review_dismissed"), judged_head,
                                                 lambda since: _since_lines(cid, prow, since))
        # A remembered dismissal never ends a round on its own for a blocker: the finding goes back to the arbiter with the
        # other disputed ones (below), and stays a finding if the arbiter cannot rule.
        blockers = [f for f in gone if _anchors.finding_severity(f) == "blocker"]
        gone = [f for f in gone if f not in blockers]
        findings = findings + blockers
        # ... once per head: a blocker already put to the arbiter on this head stays a finding without another ruling
        revived, asked = _arbiter.revive_once(blockers, prow.get("review_revived"), judged_head)
        if revived:
            _records.update_goal(cid, lambda r: r.update(review_revived=asked) or r)
        if gone or blockers:
            filter_counts["dropped_dismissed"] = len(gone)
            filter_counts["dismissed_blockers_to_arbiter"] = len(revived)
            dismissed_all = bool(gone) and not findings
    had_findings = bool(findings)
    arbiter_cleared_all = False
    # One verdict per head: an `ok` on record is not withdrawn by a second reading of that head, nor (on a later head) by a
    # reviewer's change of mind, until the arbiter has looked at what withdraws it.
    same_head = bool(judged_head) and judged_head == str(prow.get("review_last_head") or "")
    # (a weak `ok` is no verdict to hold: a reader at or over the floor that asks for changes after it withdraws it at once, `common.reviewstrength`)
    flip = (verdict_model == _findings.VERDICT_CHANGES and bool(findings) and bool(prev_round) and prow.get("review_verdict") == _findings.VERDICT_OK
            and int(prow.get("review_rounds") or 0) > 0 and prow.get("review_strength") != _strength.WEAK)
    flip_held = []
    d.findings = findings
    d.prow, d.prev_round, d.filter_counts, d.filtered_all, d.no_verdict = prow, prev_round, filter_counts, filtered_all, no_verdict
    d.task_files, d.contract, d.off_task, d.dismissed_all, d.noted, d.diff_paths = task_files, contract, off_task, dismissed_all, noted, diff_paths
    d.judged_head, d.revived, d.had_findings, d.arbiter_cleared_all, d.same_head, d.flip, d.flip_held = (
        judged_head, revived, had_findings, arbiter_cleared_all, same_head, flip, flip_held)


def _record_round(d):
    """The round's bookkeeping: the arbiter on the repeated or disputed findings, the improvements, the verdict by rule, the round counters and
    the void round, the history entry (pick, strength, filter counts, repeats) and the saved history. The recorded `verdict`, the history `entry`,
    `shown_round`, `same`, `strength`, `second_landed`, `void_round` and the goal record `prow` are left on `d`."""
    cid, model_used, verdict_model, rcid, pick, void_why = d.cid, d.model_used, d.verdict_model, d.rcid, d.pick, d.void_why
    findings, prow, prev_round, filter_counts, filtered_all, no_verdict = d.findings, d.prow, d.prev_round, d.filter_counts, d.filtered_all, d.no_verdict
    task_files, contract, off_task, dismissed_all, noted, diff_paths = d.task_files, d.contract, d.off_task, d.dismissed_all, d.noted, d.diff_paths
    judged_head, revived, had_findings, arbiter_cleared_all, same_head, flip, flip_held = (
        d.judged_head, d.revived, d.had_findings, d.arbiter_cleared_all, d.same_head, d.flip, d.flip_held)
    if verdict_model in (_findings.VERDICT_OK, _findings.VERDICT_CHANGES) and (prev_round or flip or revived):
        disputed = list(findings) if flip else _arbiter.repeated_disputed_findings(prev_round, {"findings": findings})
        disputed += [f for f in revived if f not in disputed]
        if disputed:
            bundle_text, _over = _static.build_review_bundle(cid, prow)
            rulings = _arbiter.maybe_run_arbiter(cid, prow, disputed, bundle_text, contract)
            if rulings is None and flip and same_head:
                flip_held, findings = findings, []
                _common.log("review:", "%s: a second reading of head %s withdrew the approval and the arbiter could not rule - "
                            "the recorded verdict stands" % (str(cid)[:8], judged_head[:8]))
            if rulings is not None:
                findings = _arbiter.apply_arbiter_rulings(findings, disputed, rulings)
                arbiter_cleared_all = had_findings and not findings
                prow = _records.recall_goal(cid) or prow
                prow["review_dismissed"] = _arbiter.remember_dismissed(
                    prow.get("review_dismissed"), _arbiter.dismissed_findings(disputed, rulings), judged_head)
                rulings = _arbiter.label_rulings(rulings, disputed)
                prow["arbiter_rulings"] = rulings
                _records.save_goal(cid, prow)
                try:
                    _arbiter.arbiter_card_publish(cid, rulings)
                except Exception as e:                            # noqa: BLE001
                    _common.log("arbiter:", "%s: could not update the card: %s" % (str(cid)[:8], str(e)[:80]))
    prow = _records.recall_goal(cid) or prow
    if noted:
        # After the arbiter: what it just dismissed is in `review_dismissed`, and an improvement about that place is not one. The pending list is filed as
        # the task's improvement task once the task merges (`panel.improvefile`); a later round updates an item by its hash and never repeats it.
        kept_notes, dropped_notes = _improve.screen_improvements(noted, diff_paths, task_files, prow.get("review_dismissed"), findings)
        prow["review_improvements"] = _improve.merge_pending_improvements(prow.get("review_improvements"), kept_notes, int(prow.get("review_rounds") or 0) + 1)
        filter_counts["improvements_kept"] = len(kept_notes)
        filter_counts["improvements_dropped"] = dropped_notes
    # A round that reached no verdict is not a round: it neither counts toward the cap nor moves the round number
    # (7 of them were spent on reasoning lanes that never concluded, 2026-10-10). It is retried once on another model.
    if rcid:
        # rig-bridge-2026-09-29-auto-merge-counts-lines-instead-of-asking-whether-the-review-read-them:
        # an agent reviewer reads the real repo through its own tool calls, unbounded by the static
        # bundle's token cap - a verdict landing this way clears any `review_bundle_truncated` left
        # over from an earlier static attempt on this same task.
        prow["review_bundle_truncated"] = False
    # `verdict_by_rule` deliberately passes an empty-findings `changes` through unchanged - a reviewer
    # that gave no structured complaint at all. That guard must not also swallow the opposite case:
    # real findings that the arbiter itself just dismissed to nothing, which is exactly "no finding
    # above minor" and belongs at `ok`, not at whatever word the model used before the dispute was
    # resolved.
    # A `diagnosis` with no finding is no verdict either: it is all a reviewer that stood in the wrong tree, or read a
    # diff that was only bundles, can say (2026-10-11: five rounds, each a dead end). It is void: not counted, retried once.
    empty_diagnosis = verdict_model == _findings.VERDICT_DIAGNOSIS and not findings
    verdict = _findings.VERDICT_NONE if (no_verdict or empty_diagnosis) else \
        _findings.VERDICT_OK if (arbiter_cleared_all or filtered_all or dismissed_all or flip_held) \
        else _findings.verdict_by_rule(verdict_model, findings)
    # A round that reached no verdict is not a round: it does not count toward the cap, and is retried once on a
    # different model (`retry_void_round`). Seven were spent on reasoning lanes that never concluded (2026-10-10).
    void_round = verdict == _findings.VERDICT_NONE
    # The head this round judged, against the one the last verdict judged and the one the last fix round was sent at: a
    # round that did not move the branch is not charged and its findings are not repeats (`settle_fix_round`).
    unchanged_head = same_head and not void_round
    no_commit = False if void_round else _revfixround.settle_fix_round(prow, judged_head)
    if void_round:
        failed = str((pick or {}).get("model") or "") if isinstance(pick, dict) else ""
        prow["review_void_models"] = list(prow.get("review_void_models") or []) + [failed or str(model_used)]
    else:
        prow["review_rounds"] = int(prow.get("review_rounds") or 0) + 1
        prow.pop("review_void_models", None)
        prow.pop(_patchapply.AUTHORS_KEY, None)       # a reader other than the patch's author has judged the head it made (`review.patchapply`)
        prow.pop(_revspent.CARRIED_KEY, None)         # a real verdict ends the streak: a later round starts from its own reading
        prow["review_void"] = 0
    shown_round = int(prow.get("review_rounds") or 0) + (1 if void_round else 0)
    prow["review_verdict_model"] = verdict_model
    prow["review_ok"] = (verdict == _findings.VERDICT_OK)
    prow["review_verdict"] = verdict
    prow["review_findings"] = findings
    prow["review_models"] = (prow.get("review_models") or []) + [model_used]
    hist = list(prow.get("review_rounds_history") or [])
    entry = {"round": shown_round, "model": model_used, "verdict": verdict, "findings": findings,
             "at": time.time()}
    if void_round:
        entry["void"] = True
        if void_why:
            entry["void_why"] = void_why
    elif verdict == _findings.VERDICT_CHANGES and (prow.get("test_base_broken") or prow.get("check_base_broken")):
        entry["base_broken"] = True      # asked for changes over a run the BASE broke: not a rejection of the work (`ladder`)
    if off_task:
        entry["out_of_scope"] = [{"where": f.get("where"), "what": str(f.get("what") or "")[:200]} for f in off_task[:_anchors.MAX_FINDINGS]]
        if prow.get("test_base_broken") or prow.get("check_base_broken"):
            entry["out_of_scope_base_broken"] = True
    if flip_held:
        entry["flip_held"] = [{"where": f.get("where"), "what": str(f.get("what") or "")[:200]} for f in flip_held[:_anchors.MAX_FINDINGS]]
    if any(f.get("demoted") for f in findings):
        entry["demoted"] = [f["demoted"] for f in findings if f.get("demoted")][:1]
    same = None
    strength, second_landed = None, False
    if isinstance(pick, dict):
        same = bool(pick.get("same_model"))
        entry.update(author_model=pick.get("author_model") or "", reviewer_model=pick.get("model") or "",
                     same_model=same, independence=pick.get("reason") or "")
        shares = pick.get("author_shares") or {}
        if shares:       # who served the turns this round judged, and how much of them (rig-review-2026-10-13)
            entry.update(author_shares=dict(list(shares.items())[:4]), author_share=shares.get(pick.get("author_model")),
                         author_source=pick.get("author_source") or "")
        _routerating.note_first_round(prow, entry, pick)
        if same:
            prow["same_model_reviews"] = int(prow.get("same_model_reviews") or 0) + 1
    if not void_round:
        # whose word this is (rig-review-2026-10-20): the reviewer's model, its rating and the review lane's floor; a round with no pick is weak
        # judged by the model that answered the reviewer room (its key's spend), not by the lane head it was sent to: a lane that fell to a weak link is
        # that link's word (`independence.judged_pick`); a static review has no key of its own and keeps the head
        try:
            judged = _independence.judged_pick(rcid, pick) if rcid else pick
        except Exception as e:                                    # noqa: BLE001
            _common.log("review:", "%s: the reviewer's own spend could not be read, the lane head stands: %s" % (str(cid)[:8], str(e)[:80]))
            judged = pick
        strength = _strength.note_strength(prow, entry, judged)
        if prow.get("review_second") in ("asked", "pending"):
            second_landed = True
            prow["review_second"] = "done"                      # the second review that was asked has landed; the gate reads its strength (unless it landed short, `reask_second` below)
    if filter_counts:
        entry["filter"] = {k: v for k, v in filter_counts.items() if v and k != "anchor_checked"}
        entry["anchor_checked"] = bool(filter_counts.get("anchor_checked"))
        prow["review_dropped"] = {k: int((prow.get("review_dropped") or {}).get(k, 0)) + int(v)
                                  for k, v in filter_counts.items() if k != "anchor_checked"}
    # A finding an earlier round already raised is a repeat: the history says which round first raised it (`repeat_of`), and a round with
    # one moves the author a rung up the ladder (`lanes.rotate_worker` reads `repeat_escalations`) - the same lane is not sent the same round.
    entry["findings"], repeats, prow["review_finding_seen"] = _findings.mark_repeats(
        findings, prow.get("review_finding_seen"), int(prow.get("review_rounds") or 0))
    if unchanged_head and repeats:
        # The same findings against the same head are not a repeat: nobody had changed anything for the review to be
        # repeating (the fix round did not run - 2026-10-11, pf-03, e32cb818). `no_commit` says why on the round.
        entry["findings"] = [{k: v for k, v in f.items() if k != "repeat_of"} for f in entry["findings"]]
        repeats = 0
        entry["unchanged_head"] = True
    entry["findings"] = [_findings.without_patch(f) for f in entry["findings"]]      # a patch is kept on `review_findings` only, for the round it serves
    if no_commit:
        entry["fix_round_no_commit"] = True
    prow["review_repeats"] = repeats
    if repeats:
        entry["repeat_of"] = sorted({f["repeat_of"] for f in entry["findings"] if "repeat_of" in f})
        if verdict == _findings.VERDICT_CHANGES:
            prow["repeat_escalations"] = int(prow.get("repeat_escalations") or 0) + 1
            _common.log("review:", "%s: %d findings repeat earlier rounds (%s) - the author will go up a ladder rung"
                        % (str(cid)[:8], repeats, ",".join(str(r) for r in entry["repeat_of"])))
    hist.append(entry)
    prow["review_rounds_history"] = hist[-5:]
    d.prow, d.entry, d.same, d.second_landed, d.shown_round, d.strength, d.verdict, d.void_round = (
        prow, entry, same, second_landed, shown_round, strength, verdict, void_round)


def _log_and_card(d):
    """What follows the saved round: the compact outcome log, the head judged and the approval for it, the reviewer's own patches, the merge gate,
    the second review of a weak approval, the author's fix round or the escalation, the card, the reviewer's retirement and the void round's retry.
    The verdict actually recorded."""
    cid, rcid, spoken, void_why = d.cid, d.rcid, d.spoken, d.void_why
    prow, entry, same, second_landed, shown_round, strength, verdict, void_round = (
        d.prow, d.entry, d.same, d.second_landed, d.shown_round, d.strength, d.verdict, d.void_round)
    # `review_rounds_history` keeps five rounds; this compact log keeps the whole task for model-outcomes.
    log = list(prow.get("review_round_log") or [])
    log.append([shown_round, verdict, same])
    prow["review_round_log"] = log[-ROUND_LOG_KEEP:]
    prow.pop("review_cid", None)
    # The head the reviewer was started on, not the one the branch has now: a branch that moved while it read is
    # unreviewed at its new head, and the stale-approval check then asks for another round there.
    judged = prow.pop("review_started_head", None)
    if not judged:
        try:
            judged = _git.branch_head(cid, (_records.row_projects(prow) or [None])[0])
        except Exception:                                        # noqa: BLE001
            judged = None
    if judged and verdict != _findings.VERDICT_NONE:
        # only a head somebody judged: a no-verdict round must not move the start of the next re-review's range
        prow["review_last_head"] = judged
        prow.pop("review_rotate", None)
        prow.pop("review_min_rating", None)               # a second review's asked-for rating is for the round that read it (`start.second_review`)
        prow.pop("review_second_same", None)              # ... and so is the leave to ask the author's own model in a fresh room
    if judged and verdict in (_findings.VERDICT_CHANGES, _findings.VERDICT_DIAGNOSIS):
        prow["review_head"] = judged
    elif judged and verdict == _findings.VERDICT_NONE:
        void = int(prow.get("review_void") or 0) + 1
        prow["review_void"] = void
        if void >= 2:
            prow["review_head"] = judged
            prow["review_stop"] = judged
    # rig-bridge-2026-10-03: an approval is for one head. `merge_allowed` reads false when the branch moved.
    if prow["review_ok"] and judged:
        prow["review_ok_head"] = judged
    else:
        prow.pop("review_ok_head", None)
    patched = None
    if verdict in (_findings.VERDICT_OK, _findings.VERDICT_CHANGES):
        # the reviewer's small clean patches - of its findings and of its improvements - are applied by the rig when the project's `project.review_fixes`
        # is on (off: only recorded), BEFORE the verdict is saved and the gate published: an approval never stands alone for a head the rig is about to
        # move. Applied findings get no author round, applied improvements no improvement task; the moved head gets the gate and a re-check by another
        # reader (rig-review-2026-11-02-a-project-applies-the-reviewers-own-fixes-by-default)
        try:
            patched = _patchapply.apply_round(cid, prow, judged, [entry.get("reviewer_model"), (strength or {}).get("model")], shown_round)
        except Exception as e:                                    # noqa: BLE001 - the round goes on as before: findings to the author, improvements filed
            _common.log("review:", "%s: the reviewer's patches were not judged: %s" % (str(cid)[:8], str(e)[:100]))
    moved = bool(patched and patched.get("commit"))    # the rig committed: this verdict is about the head before it
    reasked = False
    if prow["review_ok"] and judged and not moved and _strength.lands_short(strength, second_landed):
        # rig-review-2026-10-24: the lane fell to a link under the bar while the head it was sent to would have cleared it; 2026-10-26: a second review
        # counts only when the model that ANSWERED it reaches the bar. The asked model is left out of the next ask, and a second review that landed
        # short is asked again (bounded, `reask_second`)
        reasked = _strength.reask_second(prow, judged, strength, second_landed, time.time())
        _common.log("review:", "%s: %s answered by %s (rated %s), asked of %s (rated %s), the bar %g%s" % (
            str(cid)[:8], "a second review" if second_landed else "a round", strength.get("model") or "?", strength.get("rating"),
            strength.get("picked_model") or "?", strength.get("picked_rating"), _strength.needed_rating(strength),
            " - the second review is asked again" if reasked else ""))
    _records.save_goal(cid, prow)
    try:
        _policy.publish_merge_gate(cid)
    except Exception as e:                                        # noqa: BLE001
        _common.log("gate:", "could not publish: %s" % str(e)[:100])
    if verdict == _findings.VERDICT_OK and prow.get("review_strength") == _strength.WEAK and not moved:
        # asked BEFORE the card below, so what the card and the gate say is already true (a second review running, or nobody left to ask)
        try:
            _revstart.second_review(cid, prow, retry=reasked)       # (`reasked`: `pending` again for this head, so the ask is a retry of it)
            _policy.publish_merge_gate(cid)                      # the gate's sentence now says whether a second review is running
        except Exception as e:                                    # noqa: BLE001 - the landed round stands regardless; the gate holds the merge
            _common.log("review:", "%s: the second review after a weak approval did not go: %s" % (str(cid)[:8], str(e)[:100]))
    auto_ran = False
    if verdict == _findings.VERDICT_CHANGES and prow.get("review_findings"):
        # the findings the rig did not apply (`apply_round` above) go to the author
        prow = _records.recall_goal(cid) or prow
        if _findings.unapplied(prow.get("review_findings")):
            auto_ran = _revfixround.auto_fix_round(cid, prow, spoken)
            if not auto_ran:
                auto_ran = _revescalate.escalate_implementer(cid, prow)
        else:
            auto_ran = moved                                     # every finding applied: the ending pass measures the new head and asks the re-check
    elif verdict == _findings.VERDICT_OK and moved:
        auto_ran = True             # an approval of the head before the rig's commit: no verdict card, the card note and the re-check of that commit speak
    if auto_ran:
        pass
    elif verdict == _findings.VERDICT_NONE and not prow.get("review_stop"):
        _common.log("review:", "%s: no verdict - not sending a card, waiting for another reader" % str(cid)[:8])
    elif verdict == _findings.VERDICT_OK and _strength.waiting_for_second(_records.recall_goal(cid) or {}):
        _common.log("review:", "%s: a weak approval with its second review on the way - no verdict card, that review speaks" % str(cid)[:8])
    else:
        spoken_final = spoken
        if verdict == _findings.VERDICT_CHANGES and prow.get("review_findings") \
                and _records.project_policy(_records.row_projects(prow)) != "off":
            fresh_parent = _records.recall_goal(cid) or prow
            ladder_rung = (fresh_parent.get("ladder_state") or {}).get("rung")
            if ladder_rung in (_ladder.RUNG_SPLIT, _ladder.RUNG_PARK):
                spoken_final = (str(spoken or "").rstrip() + _common.NL + _common.NL +
                                (_i18n.t("review.reviewer.ladder_split") if ladder_rung == _ladder.RUNG_SPLIT
                                 else _i18n.t("review.reviewer.ladder_park")))
            elif _fixbudget.spent(fresh_parent) \
                    and not fresh_parent.get("escalated"):
                spoken_final = (str(spoken or "").rstrip() + _common.NL + _common.NL +
                                _i18n.t("review.reviewer.fix_rounds_exhausted", rounds=_config.AUTO_FIX_ROUNDS_MAX))
        try:
            _cards.say_verdict(cid, prow.get("branch") or "", verdict, spoken_final)
        except Exception as e:                                    # noqa: BLE001
            _common.log("review:", "could not show the verdict: %s" % str(e)[:100])
    if rcid:
        rrow = _records.recall_goal(rcid) or {}
        rrow["verdict_taken"] = True
        _records.save_goal(rcid, rrow)
        _revwatch.retire_reviewer(rcid)
    again = None
    if void_round and not prow.get("review_stop"):
        try:
            again = _revstart.retry_void_round(cid, prow)
        except Exception as e:                                    # noqa: BLE001 - the landed round stands regardless
            _common.log("review:", "%s: the retry after an empty review did not go: %s" % (str(cid)[:8], str(e)[:100]))
    if void_round and (prow.get("review_stop") or not again):
        # a second review's own reader gave no verdict and no other one is coming: the record must not say one is running - the owner decides
        # (`give_up_second` touches nothing unless a second review is asked or pending for the standing approval)
        _records.update_goal(cid, _strength.give_up_second)
        try:
            _policy.publish_merge_gate(cid)
        except Exception as e:                                    # noqa: BLE001
            _common.log("gate:", "could not publish: %s" % str(e)[:100])
    if void_round and void_why == "max_steps":
        try:
            _notify.card_note(cid, _i18n.t("review.reviewer.max_steps", rcid=str(rcid or "")[:8], tail=(
                _i18n.t("review.reviewer.max_steps_new", new=str(again)[:8]) if again else _i18n.t("review.reviewer.max_steps_none"))))
        except Exception as e:                                    # noqa: BLE001
            _common.log("review:", "%s: could not tell the card the reviewer ran out of steps: %s" % (str(cid)[:8], str(e)[:100]))
    return verdict



def land_review_round(cid, model_used, verdict_model, findings, spoken, rcid=None, pick=None, void_why=""):
    """Everything that happens once a review round's raw verdict is known, whichever reviewer
    produced it - an agent room (`collect_reviewer_verdicts`, `rcid` given) or a static completion
    (`start_reviewer`'s own static-first attempt, `rcid=None`): apply the arbiter to any finding
    repeated from the previous round despite the room's own claim to have fixed it, derive the
    recorded verdict by rule (`verdict_by_rule`), record the round (`review_rounds`,
    `review_models`, `review_rounds_history`), run the auto-fix loop or the implementer escalation,
    publish the merge gate, and show the card - the single tail `collect_reviewer_verdicts` used to
    run inline for the agent path only. Returns the verdict actually recorded.

    `void_why` names why a round with no verdict gave none (`max_steps`: the reviewer used its whole step limit); it is written on the
    round's history entry and said on the task's card.
    """
    d = _Round(cid, model_used, verdict_model, findings, spoken, rcid, pick, void_why)
    _normalise_verdict(d)
    _record_round(d)
    return _log_and_card(d)


def land_reviewer_verdict(rcid):
    """The one place a finished reviewer's verdict lands on its task. Returns the recorded verdict, or None.

    rig-bridge-2026-10-03: the bridge's `collect_reviewer_verdicts` and goal-watch each had their own landing,
    with different limits (goal-watch: a hard-coded two rounds, no arbiter, no review_models), so the round
    count depended on which process saw the verdict first. Both now call this. A per-task landing lock plus the
    reviewer record's `verdict_taken` flag, re-read under the lock, make a second caller a no-op - it returns
    None, exactly as "nothing to land" does.
    """
    row = _records.recall_goal(rcid) or {}
    parent = row.get("review_of")
    if not parent or row.get("verdict_taken"):
        return None
    verdict_model, spoken = _revverdict.reviewer_verdict(rcid)
    if verdict_model is None:
        return None
    void_why = ""
    if verdict_model == _findings.VERDICT_NONE and _revspent.ended_on_max_steps(rcid):
        void_why = "max_steps"           # the step limit ended it: a message would only wake it for more steps (180df90e: 39, still none)
    if verdict_model not in (_findings.VERDICT_OK, _findings.VERDICT_CHANGES, _findings.VERDICT_DIAGNOSIS) and not void_why \
            and _revverdict.verdict_nudge_once(rcid):                       # i.e. `no_verdict`
        return None                      # a conclusion written as text: asked once for the tool, round not spent
    try:
        with _records.goal_lock(str(parent) + ".landing", wait=0):
            if (_records.recall_goal(rcid) or {}).get("verdict_taken"):
                return None
            prow = _records.recall_goal(parent) or {}
            repeat = _lifecycle.duplicate_verdict(_records.recall_goal(rcid) or row, prow)
            if repeat:
                # Not a round: the verdict on this head stands, and this reviewer's lane goes back to the pool.
                _common.log("review:", "%s: verdict %s not counted - %s" % (str(parent)[:8], str(rcid)[:8], repeat))
                _records.update_goal(rcid, lambda fresh: dict(fresh, verdict_taken=True, verdict_repeat=repeat))
                _revwatch.retire_reviewer(rcid)
                return None
            findings = prow.get("review_findings") or []
            model_used = row.get("review_lane") or "review"
            if verdict_model == _findings.VERDICT_NONE:
                # the next reviewer of this head starts from this one's last test run, not from zero (`brief.build(carried=...)`)
                _revspent.remember_last_test(parent, rcid, (_records.recall_goal(rcid) or row).get("review_read_head")
                                             or prow.get("review_started_head"))
            landed = land_review_round(parent, model_used, verdict_model, findings, spoken, rcid=rcid,
                                       pick=row.get("review_pick"), void_why=void_why)
            _dispatchnudge.nudge("review landed")              # the reviewer's seat is free, and the task's next step may be a fix round or a merge
            return landed
    except TimeoutError:
        return None                                              # the other process is landing it right now


def drop_stale_approval(cid):
    """Keep an approval bound to its head, both ways. Returns True when it changed the record.

    Clear a `review_ok` whose bound head is no longer the branch's, so the next pass reviews the new head. And (owner 2026-11-20) restore one
    the rig dropped (`review_ok_dropped`) when the branch is back on exactly that head (a round-regression reset): the same head was approved,
    so nothing is reviewed again. A restore needs verdict `ok`, no overrule, and a readable head.

    An overrule and a record with no `review_ok_head` are left alone (see `review_approval_stale`). Each write is a
    read-modify-write under the record lock, the fields checked again inside it.
    """
    row = _records.recall_goal(cid) or {}
    dropped = str(row.get("review_ok_dropped") or "")
    if dropped and not row.get("review_ok") and not row.get("review_overruled") and row.get("review_verdict") == _findings.VERDICT_OK:
        try:
            back = str(_git.branch_head(cid, (_records.row_projects(row) or [None])[0]) or "")
        except Exception:                                        # noqa: BLE001
            back = ""
        if not back or back != dropped:
            return False
        done = []

        def restore(fresh):
            if not fresh.get("review_ok") and not fresh.get("review_overruled") and fresh.get("review_verdict") == _findings.VERDICT_OK \
                    and str(fresh.get("review_ok_dropped") or "") == dropped:
                fresh["review_ok"] = True
                fresh["review_ok_head"] = dropped
                fresh.pop("review_ok_dropped", None)
                done.append(1)
            return fresh
        _records.update_goal(cid, restore)
        if done:
            _common.log("review:", "%s: the approval of head %s holds again - the branch is back on it" % (str(cid)[:8], dropped[:8]))
        return bool(done)
    if not row.get("review_ok") or not _policy.review_approval_stale(cid, row):
        return False               # nothing bound to drop (a dropped approval on a moved head is `review_stale` already, and the rig reviews it again)
    bound = str(row.get("review_ok_head") or "")
    try:
        now = str(_git.branch_head(cid, (_records.row_projects(row) or [None])[0]) or "")
    except Exception:                                            # noqa: BLE001
        now = ""
    if not now or now == bound:
        return False               # an unreadable head is "unknown", never a reason to throw an approval away

    def clear(fresh):
        if fresh.get("review_ok") and not fresh.get("review_overruled") \
                and str(fresh.get("review_ok_head") or "") == bound:
            fresh["review_ok"] = False
            fresh.pop("review_ok_head", None)
            fresh["review_ok_dropped"] = bound
        return fresh
    _records.update_goal(cid, clear)
    _common.log("review:", "%s: the approval of head %s no longer holds - the branch moved" % (str(cid)[:8], bound[:8]))
    return True


def collect_reviewer_verdicts():
    """Turn a finished reviewer's verdict into the task's own card, and retire the reviewer.

    rig-canvas-25: `reviewer_verdict`, `say_verdict` and `retire_reviewer` were all real,
    already-working code with zero callers beyond their own definitions (confirmed by grep
    across the file, the same way `ask_merge` was before rig-canvas-23) - a reviewer is created
    with `no_topic=True`, so it is invisible to the per-binding poll loop that would otherwise
    have picked up its finish and called them. This is the missing caller: it walks the same
    `review_of` records `follow_reviewers` already walks, and on a terminal verdict (`ok`,
    `changes`, `diagnosis` or `no_verdict`) sets the task's `review_ok`/`review_rounds`, shows
    the existing `say_verdict` card in the task's own topic, and retires the reviewer.

    rig-bridge-2026-09-28-review-that-converges: the actual landing (verdict-by-rule, the arbiter,
    the round bookkeeping, the auto-fix/escalation loop, the card) is now `land_review_round()` -
    shared with `start_reviewer()`'s own static-first path, which lands a verdict the same way
    without ever spawning a conversation to poll here.
    """
    acted = 0
    for rcid, row in _records.iter_goals():
        parent = row.get("review_of")
        if not parent:
            if row.get("review_strength") == _strength.WEAK:       # a weak approval whose second review could not start (or was lost) is asked again
                try:
                    acted += _revstart.sweep_second_review(rcid, row)
                except Exception as e:                            # noqa: BLE001
                    _common.log("review:", "%s: the second-review retry failed: %s" % (str(rcid)[:8], str(e)[:100]))
            continue
        if row.get("verdict_taken"):
            continue
        landed = land_reviewer_verdict(rcid)
        if landed is None:
            # Still working (or another process is landing it) - a nudge if it looks hung, nothing else,
            # same as everywhere else a verdict is awaited: silence is not a reason to guess one.
            if not (_records.recall_goal(rcid) or {}).get("verdict_taken") \
                    and _revverdict.reviewer_verdict(rcid)[0] is None and _revwatch.reviewer_stuck(rcid):
                _revverdict.verdict_nudge_once(rcid)
            continue
        acted += 1
    return acted


__all__ = ['DIFF_CAP_CHARS', 'ROUND_LOG_KEEP', 'collect_reviewer_verdicts', 'drop_stale_approval', 'land_review_round', 'land_reviewer_verdict', 'review_diff']
