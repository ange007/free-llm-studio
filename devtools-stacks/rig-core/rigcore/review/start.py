"""`rigcore.review.start` - starting a reviewer over a finished branch.

The one door every review comes through (`start_reviewer`: the overseer's ending loop, the panel's `.reviewer.json`, the `review`
action, the merge button's fallback), the refusals that guard it (`review_refused`: nothing to read, too many silent reviewers, an
unchanged head, a red check, a reviewer still due), the reviewer's tree and brief, and the one retry after a round that reached no
verdict. A static review lands inside `start_reviewer` itself (`landing.land_review_round`) and a void round restarts a reviewer from
`landing`, so `start` and `landing` import each other; each reaches the other only inside functions."""
import os
import time

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.basebranch as _basebranch
import rigcore.common.basepin as _basepin
import rigcore.common.basepingate as _basepingate
import rigcore.common.cause as _cause
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.mailbox as _mailbox
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.places as _places
from rigcore import dispatch as _dispatch
import rigcore.common.checkplan as _plan
import rigcore.gate.check as _check
import rigcore.gate.tree as _gtree
import rigcore.gate.hygiene as _hygiene
import rigcore.gate.validate as _validate
from rigcore import git as _git
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.review.brief as _brief
import rigcore.review.carryblock as _carryblock
import rigcore.review.independence as _independence
import rigcore.review.lifecycle as _lifecycle
import rigcore.review.packet as _packet
import rigcore.review.recheck as _recheck
import rigcore.review.static as _static
import rigcore.review.spent as _spent
import rigcore.common.reviewstrength as _strength
import rigcore.review.tree as _revtree
import rigcore.review.landing as _revlanding
import rigcore.review.verdict as _revverdict


REVIEW_RESTART_S = 3 * 3600      # a reviewer started and not answered yet is waited for this long before another one may start


def reviewer_alive(parent):
    """The identifier of this task's live reviewer, or None.

    We search among the records rather than in the parent's `review_cid` field: that field is overwritten by
    whichever of two passes saved last, and then the second reviewer reads a diff whose verdict nobody will ask for.
    """
    for rcid, row in _records.iter_goals():
        if str(row.get("review_of") or "") != str(parent):
            continue
        try:
            info = _canvas.oh_get("/conversations/" + rcid) or {}
        except Exception:                                        # noqa: BLE001
            continue
        # Without "paused": hung reviewers are exactly what the watchdog pauses, so a pause here means "no longer
        # working", not "still working". Otherwise one such record blocks a new one forever.
        if (info.get("execution_status") or "") in ("running", "waiting_for_confirmation",
                                                    "idle", ""):
            return rcid
    return None


def reviewers_of(parent, branch=None):
    """Every reviewer ever started for this task (on this branch, when one is named), as ids.

    Counted from the goal records, not from the canvas, for two measured reasons.

    The canvas link does not exist: `parent_conversation_id` is `None` on every reviewer **by
    construction**. A conversation whose working directory differs from its parent's is refused a
    parent (`422 {"detail":"Parent conversation ... belongs to a different workspace"}`), and
    `start_reviewer` below hands the reviewer the task's own directory deliberately, after a measured
    bug where an inheriting child reviewed `master` instead of the branch. `tags.reviewof` is the only
    link the canvas carries, and `review_of` in the record is that same fact without a listing call.

    And a record outlives the conversation. `reviewer_alive()` asks which reviewer is working *now*
    and deliberately excludes `paused`, so it is blind to the dead ones - which is the entire
    population this has to count.
    """
    out = []
    want = str(branch or "")
    for rcid, row in _records.iter_goals():
        if str(row.get("review_of") or "") != str(parent):
            continue
        # A reviewer of another branch of the same task judged another diff and does not count against
        # this one. A branch missing on either side is not a mismatch we can prove, so it still counts.
        got = str(row.get("branch") or "")
        if want and got and got != want:
            continue
        out.append(rcid)
    return out


def pending_reviewer(row, started, now=None):
    """"" or why no second reviewer starts: one of `started` began after the subject's last verdict and less than
    `REVIEW_RESTART_S` ago - it is still due (paused on a lane, slow), and a new one only duplicates it (four reviewers of one
    room on 2026-10-15, each started when the one before paused)."""
    now = time.time() if now is None else now
    last = max([float(r.get("at") or 0) for r in (row.get("review_rounds_history") or []) if isinstance(r, dict)] or [0.0])
    newest = 0.0
    for rcid in started:
        at = float((_records.recall_goal(rcid) or {}).get("review_started") or 0)
        if at > last:
            newest = max(newest, at)
    if newest and now - newest < REVIEW_RESTART_S:
        return "a reviewer started %d min ago has not answered yet - no second one" % int((now - newest) / 60)
    return ""


def review_refused(cid, projects=None, branch=None):
    """Why another reviewer must not be started for this task - or "" when one may be.

    Five rules, and deliberately not a sixth.

    *Nothing to read.* `branch_is_empty` is the bridge's own count of what the branch holds over the
    base (`branch_load`, `rev-list --count "$BASE"..<branch>`) - the same answer the overseer already
    prints as "the branch carries nothing yet" before it refuses to finish a task. A reader sent to an empty
    diff can only invent something. `None` there means we failed to count, which is not "empty" and
    does not refuse: unknown is never a reason to stop reviewing.

    *Too many that said nothing.* `len(reviewers_of(...)) - review_rounds`, per branch, against
    `REVIEW_MAX_VOID`.

    *Unchanged head.* The head did not move since the last verdict (`lifecycle.unchanged_head`).

    *Red check or suite.* The task's own check, or the suite (`review.green_suite`), is red at this head (`gate.check.red_at_head`): goal-watch
    hands its output to the room, and review starts once it is green. 16 of 135 rounds ran on a red check (one room had ten in six hours);
    90 of 587 on a red suite (2026-11-03).

    *An open blocker nothing proved here.* The last attempt left one concrete blocker open - the gate's own red line, or a
    blocker finding of its review - and the declared check that closes it has no green the runner attested for THIS head
    (`review.carryblock.unproven_on_head`, over `common.runverdict.acceptance_proven`). Measured by the room audit of 2026-11-29
    (studio-room-check-evidence): an overlay retry passed its broad checks and reached a full review cycle while the caller
    its review named was never changed. The retry paths say the same thing in the brief (`carryblock.acceptance_note`), and
    this door is what makes it matter: no reader until that one command is green on this head.

    And not: "the task room ended in `error`". That was the tempting fourth rule and it is wrong.
    Measured on this rig the day this was written, all five task rooms were `error` or `paused`, and
    the one room whose branch actually carries work (964ba9db, 88 commits over base) is itself
    `error`. A room's last turn failing says nothing about whether the branch it left behind is worth
    reading, so that rule would have stopped every review on this rig - the one outcome worse than
    reviewing too often.
    """
    row = _records.recall_goal(cid) or {}
    branch = branch or row.get("branch")
    apps = _records.row_projects(row) if projects is None else [str(p) for p in (projects or [])]
    if not branch:
        return _i18n.t("review.reviewer.refuse_no_branch")
    if _git.branch_is_empty(cid, apps, branch, fresh=True) is True:
        return _i18n.t("review.reviewer.refuse_empty_branch", branch=branch)
    # *Nothing new since the last verdict.* The verdict on this head stands; judging it again only repeats it.
    head = _git.branch_head(cid, apps[0] if apps else None)
    # (a second review of a weak approval reads the head the weak one judged: `second_review` asks for a rating, and that is the one door)
    same = "" if row.get("review_min_rating") is not None else _lifecycle.unchanged_head(row, head)
    if same:
        return same
    red = _check.red_at_head(row, head)
    if red:
        return red
    # *A blocker nothing proved on this head.* The last attempt left one concrete blocker open and its acceptance check
    # (`carryblock.blocker_of`: the gate's red line, or the blocker a review named) has no green the runner attested for
    # this head. The room audit of 2026-11-29 (studio-room-check-evidence) measured a retry reach a full review cycle
    # over broad green checks while the caller the finding named was never changed on the new head: a reader would have
    # approved work the finding said was wrong. The broad suite is not the proof, and neither is a room's word - only
    # `runverdict.acceptance_proven` is, and a rule that refuses nothing when the head is unknown keeps this from
    # blocking a review on a measurement the rig never made.
    if _carryblock.unproven_on_head(row, head):
        what, check = _carryblock.blocker_of(row)
        return _i18n.t("review.reviewer.refuse_open_blocker", branch=branch, what=what, check=check, head=str(head)[:8])
    started = reviewers_of(cid, branch)
    pending = pending_reviewer(row, started)
    if pending:
        return pending
    verdicts = int(row.get("review_rounds") or 0)
    void = len(started) - verdicts
    if void >= _config.REVIEW_MAX_VOID:
        return _i18n.t("review.reviewer.refuse_void", branch=branch, started=len(started), verdicts=verdicts, void=void,
                       limit=_config.REVIEW_MAX_VOID)
    return rounds_cap_why(row)


def rounds_cap_why(row):
    """"" while the record may get another review round, else why not: it has had `REVIEW_ROUNDS_MAX` rounds (`review_rounds`) without an
    approval that holds. Every other bound is per head (`review_stop`, `unchanged_head`) or per kind of round (`AUTO_FIX_ROUNDS_MAX`), so a
    branch whose head moves after every approval (8597df74: an autofix commit voided each of its 32 approvals) was reviewed without end."""
    rounds = int((row or {}).get("review_rounds") or 0)
    if (row or {}).get("review_ok") or rounds < _config.REVIEW_ROUNDS_MAX:
        return ""
    return _i18n.t("review.reviewer.refuse_rounds", rounds=rounds, limit=_config.REVIEW_ROUNDS_MAX)


def rounds_capped(cid):
    """`rounds_cap_why` of room `cid`'s record; the first time it holds the task is parked for the owner (`cause.PARK_REVIEW_ROUNDS`,
    `task_parked` on the record) with one card note. Later calls only answer."""
    row = _records.recall_goal(cid) or {}
    why = rounds_cap_why(row)
    if not why or row.get("task_parked") == _cause.PARK_REVIEW_ROUNDS:
        return why
    project, task = (_records.row_projects(row) or [""])[0], str(row.get("task") or "")
    try:
        if task:
            _parked.park(_config.SNAP_DIR, project, task, _cause.PARK_REVIEW_ROUNDS, why, str(cid), str(row.get("branch") or ""))
    except Exception as e:                                       # noqa: BLE001 - the mark below is still written
        _common.log("review:", "%s: the park was not written: %s" % (str(cid)[:8], str(e)[:100]))
    _records.update_goal(cid, lambda fresh: fresh.update(task_parked=_cause.PARK_REVIEW_ROUNDS))
    _common.log("review:", "%s: %s" % (str(cid)[:8], why))
    try:
        _notify.card_note(cid, _i18n.t("review.reviewer.rounds_capped", rounds=int(row.get("review_rounds") or 0)))
    except Exception:                                            # noqa: BLE001
        pass
    return why


def drop_review_if_subject_over(cid):
    """"" when a reviewer may be started for room `cid`, else why not - the queued review is dropped with one log line. THE check
    every way a review is queued (goal-watch's ending, the panel's `.reviewer.json`, the `review` action, a button) asks before a
    conversation is created: `places.subject_over_why` over the record (merged, closed, retired, abandoned). 2026-10-15: three
    reviewers, one after another, were started for the abandoned pie-js-39 and each was stopped only after it began. A room whose
    conversation is merely gone is not over here: goal-watch still owes its unmerged work a review. Nor is a review started for a record a
    newer one on its branch has superseded with a strong approval of its head or a later one (`gate.tree.superseded_review_why`, 2026-10-24)."""
    row = _records.recall_goal(cid) or {}
    why = _places.subject_over_why(row) or _gtree.superseded_review_why(cid, row)
    if not why:
        return ""
    dropped = _mailbox.drop_review_requests(_config.REVIEW_DIR, cid)
    _common.log("review:", "%s: no reviewer - %s; the queued review is dropped%s" % (str(cid)[:8], why, " (request removed)" if dropped else ""))
    return why


def is_main_tree(home):
    """True when a reviewer would stand outside any room's own tree: no directory, or a project's main tree."""
    return not _revtree.is_own_tree(home)


def task_scope(cid, row):
    """(files, contract): the task's `files` - the only ones its author may change - and the shared contract block
    (`brief.contract_block`); ([], "") for a task with no task file."""
    try:
        facts = _check.task_facts(cid, row) or {}
    except Exception:                                             # noqa: BLE001
        return [], ""
    files = list(facts.get("files") or [])
    return files, _brief.contract_block(facts.get("acceptance"), facts.get("check"), files, str(facts.get("check_expect") or "").strip().lower())


def second_reader_short(cid, row, pick):
    """"" when `pick` may read the head, else why not (logged): while a second review is asked (`review_min_rating` on the record) the reader a room is
    STARTED for must reach that bar (`reviewstrength.reaches_bar`; the author's own model only with `review_second_same`), whichever door asked for
    the room. `second_review` tests its own pick by the same rule, but the pick that runs is made here again - and after a static read that did not land,
    on the agent pool, where `choose_reviewer_lane` falls back to its ranking when no head reaches the bar (1e09d3a4, 5f91db9d, aa54c740: a 61.1 head
    read heads whose bar was 72 and 65.6). A first review (no `review_min_rating`) is not touched: its weak round is what asks the second review."""
    need = (row or {}).get("review_min_rating")
    if need is None or _strength.reaches_bar(pick, need, bool((row or {}).get("review_second_same"))):
        return ""
    why = "the second review's reader %s on lane %s is rated %s, under the bar %g" % (
        (pick or {}).get("model") or "-", (pick or {}).get("lane") or "-", (pick or {}).get("overall"), float(need))
    _common.log("review:", "%s: not starting a reviewer - %s" % (str(cid)[:8], why))
    return why


def _base_pin_stop(projects):
    """The base pin's question of a review's start (design 2026-11-27, project base branch and sync health): a
    review reads a branch AGAINST the project's base, so on a host that opted in (`config.base_pin_enforce`) a
    pinned project's base must be the confirmed one - the store's pin read fresh, the canonical checkout holding
    the pinned branch's ref at its exact top level, and the legacy base resolution (the branch the review would
    actually read against) naming that branch. A refusal names the project and is a gate with no override - the
    reviewer is not started, nothing else is read. Off (the default): the legacy base resolution runs exactly as
    before, the store is not read at all. Returns the refusal's words, "" when the review may start."""
    if not _config.base_pin_enforce():
        return ""
    for project in sorted(set(projects or [])):
        root = os.path.join(_config.projects_root(), project)
        run = _basepin.probe_runner(root)
        ok, why, pin = _basepingate.gate(project, root, run)
        if not ok:
            return why
        if pin:
            # the branch the review would read against (the legacy rule, asked through the same runner - one
            # execution context): a pinned project's review never runs on a base the pin does not confirm, and
            # a base the resolution could not name is a refusal, never a guessed "master"
            ok, why = _basepingate.target_check(project, _basebranch.working_base(run), pin)
            if not ok:
                return why
    return ""


def start_reviewer(cid, projects, branch, title=None):
    """Create a separate reviewer conversation over a finished branch. Returns its id or None.

    Separate, because the author of the work is its worst reviewer: they know what they meant and read the diff as
    intended rather than as written. This conversation takes no claim on the project (it only reads while the task
    stands) and does not count as a task — otherwise a review would look like work and eat the limit.

    rig-bridge-2026-09-28-review-that-converges: still the one door, but it may now resolve the round
    itself, synchronously, without spawning anything - the static reviewer (item 3), tried first when
    rotation (item 2, `next_review_lane`) picks `review-static` for this round. On a synchronous
    landing this returns None, exactly like "did not start a reviewer": the round is already recorded
    (`review_ok`/`review_verdict`/`review_models`) and the card already shown (`say_verdict`) by
    `land_review_round`, and `goal-watch.py`'s own ending loop reads that straight off the record on
    its next pass, the same way it would for any agent reviewer's landed verdict. A caller that shows
    its own "could not start a reviewer" text on a plain `None` (a Telegram button, the panel) may say
    that once, redundantly, beside the real verdict card underneath it - never a wrong recorded state.
    """
    # Before anything is created: is another reader wanted at all? This function is the one door -
    # the overseer (`goal-watch.py`), the panel's `.reviewer.json`, the `revsub:` button and the merge
    # button's review-missing fallback all arrive here - so the rule lives here instead of in four
    # copies, and a fifth path added later inherits it.
    if drop_review_if_subject_over(cid) or rounds_capped(cid):
        return None
    stop = review_refused(cid, projects, branch)
    if stop:
        _common.log("review:", "%s: not starting a new reviewer - %s" % (str(cid)[:8], stop))
        return None
    # the base pin's gate: a pinned project's review reads against its confirmed base - before any lane pick,
    # static read or room creation, so a refused start leaves the record as it was (the note below is the only
    # thing it writes)
    stop = _base_pin_stop(projects)
    if stop:
        _common.log("review:", "%s: not starting a new reviewer - base pin: %s" % (str(cid)[:8], stop))
        try:
            fresh = _records.recall_goal(cid) or {}
            if fresh.get("base_pin_refused") != stop:
                fresh["base_pin_refused"] = stop
                _records.save_goal(cid, fresh)
                text = _i18n.t("review.basepin.not_started", why=stop, branch=branch)
                if not _notify.card_note(cid, text):
                    _notify.say_conv(cid, text)
        except Exception as e:                                        # noqa: BLE001
            _common.log("review:", "could not tell about the base pin: %s" % str(e)[:80])
        return None
    row = _records.recall_goal(cid) or {}
    # The head THIS round reads. The verdict binds to it, not to whatever the branch is when the reviewer finishes
    # (a branch that moves during a review would otherwise be approved at a head nobody read), and a re-review's
    # range starts at the head the last verdict was bound to (`review.recheck`).
    try:
        started_head = str(_git.branch_head(cid, (projects or [None])[0]) or "")
    except Exception:                                             # noqa: BLE001
        started_head = ""
    if started_head:
        row["review_started_head"] = started_head
        try:
            _records.update_goal(cid, lambda fresh: dict(fresh, review_started_head=started_head))
        except Exception:                                         # noqa: BLE001
            pass
    recheck = _recheck.state(row, started_head)
    # rig-bridge-2026-10-03-the-reviewer-is-the-authors-model: the lane is chosen by the model that served the
    # author, not by a lane-name family (`review.independence`).
    pick = _independence.first_review_pick(cid, row)
    lane = pick["lane"]
    _common.log("review:", "%s: lane %s (%s; author %s per %s)" % (str(cid)[:8], lane, pick["reason"],
                                                          pick["author_model"] or "?", pick["author_source"]))
    if second_reader_short(cid, row, pick):
        return None
    if lane in (_static.STATIC_REVIEW_LANE, _independence.LEAD_LANE):
        # The presiding lane `lead` is single-shot: a review on it is the same one-completion static review,
        # sent on the bridge key (an agent room's key is refused by the lane's gate). rig-model-2026-10-04.
        landed = _static.run_static_review(cid, projects, branch, title, row=row, lane=lane)
        if landed is not None:
            verdict_model, findings, spoken, model_used = landed
            _revlanding.land_review_round(cid, model_used, verdict_model, findings, spoken, pick=pick)
            _common.log("review:", "%s: the static reviewer's verdict landed without a conversation" % str(cid)[:8])
            return None
        # The static path did not land one (lane missing, JSON never validated, bundle over the cap) -
        # fall back to an agent room, on whichever lane rotation has not already spent this task.
        row = _records.recall_goal(cid) or row
        pick = _independence.first_review_pick(cid, row, pool=_independence.agent_pool())
        lane = pick["lane"]
        if second_reader_short(cid, row, pick):
            # 1e09d3a4, 5f91db9d, aa54c740: the static read on the author's own model did not land, the agent pool held no head at the bar, its ranking
            # stood and a 61.1 head read the second review. Now nothing starts: `second_review` keeps it `pending` and asks again (`sweep_second_review`)
            return None
    # A project's memory is written by the same agents that later believe it. The only thing holding it together is
    # a reader who opens the named files: a claim without a reference is not a claim. Said only when the diff
    # touches PROJECT-BRIEF.md (rig-prompts-2026-10-04-review-prompts-disagree-on-what-a-finding-is).
    touched = []
    for project in (projects or []):
        try:
            touched += _validate.changed_file_paths(project, branch)
        except Exception:                                         # noqa: BLE001
            pass
    # a-room-ends-with-a-card-the-owner-can-open: the branch this room merges into, by the same rule as
    # the merge card (c15d74f) - pie-js has no master at all, so `git diff master..` was "unknown revision".
    bases = [(p, _git.base_branch_name(p)) for p in (projects or [])]
    base = next((n for _p, n in bases if n), "") or "master"
    try:
        task_text = _static._bundle_task_file_text(cid, projects)
    except Exception:                                             # noqa: BLE001 - the objective stands in
        task_text = ""
    check = _plan.field(task_text, "check") if task_text else ""
    expect = _plan.field(task_text, "check_expect").strip().lower() if task_text else ""
    task_files, _contract = task_scope(cid, row)
    acceptance = _brief.acceptance_of(task_text, _records.task_objective(row))

    different = ""
    if len(set(n for _p, n in bases if n)) > 1:
        different = (_common.NL + _common.NL + "The projects merge into different branches: %s - in each project's git "
                     "commands use its own." % ", ".join("%s -> %s" % (p, n or "?") for p, n in bases))

    _guard = _brief.guard_block(_records.recall_goal(cid) or row, started_head)
    _read_only = _brief.read_only_note(task_text)           # a read-only task: the reviewer reads the report, not code (`gate.readonly`)

    def compose(packet=None):
        return _brief.build(base, branch, projects, acceptance,
                            _brief.check_result(row, check, expect, head=started_head), check=check, expect=expect,
                            project_brief=any(p.rsplit("/", 1)[-1] == "PROJECT-BRIEF.md" for p in touched),
                            generated=[p for p in touched if _hygiene.path_is_generated(p)],
                            recheck=_recheck.brief_block(recheck, branch) if recheck else "",
                            files=task_files, diff_paths=touched,
                            tools=_plan.field(task_text, "tools") if task_text else "",
                            carried=_spent.carry_block(row, started_head), packet=packet,
                            note=different + (("\n" + _guard) if _guard else "") + (("\n" + _read_only) if _read_only else ""))
    brief = compose()
    # A child is obliged to take the parent's directory — the API demands it. For a task with a tree that is bad:
    # conversations created before the trees were mounted into the sandbox hold a path that does not exist there,
    # and the reviewer ended up in /workspace, i.e. reading master instead of the branch. So then — separately, with
    # the tree's own directory. The link is held by `review_of` in the record, not by parenthood.
    home = _git.task_home(cid, row)
    # The path a task's conversation recorded may be one that was released since (the branch stays, the
    # tree goes): the canvas would make the directory and `git init` it, and the reviewer would read an
    # empty master. Re-add the tree on the branch, or stop with one notice.
    if is_main_tree(home):
        # The task has no tree of its own (it worked in the main tree, or its record holds no directory): the
        # reviewer gets one checkout of the branch for itself - never the main tree, where `git checkout`
        # switches what every merge starts from.
        home, tree_why = _revtree.ensure(cid, projects, branch)
        tree_ok = bool(home)
    else:
        # Locked for the review and the preview and merge after it: it stays locked until the branch merges or is
        # abandoned (`merge.finish`, `git.drop_empty_branch`), so `rig-worktree-gc` cannot remove it from under them.
        tree_ok, tree_why = _git.ensure_task_tree(home, projects, branch, lock="review of %s, branch unmerged" % str(cid)[:8],
                                                 task=str((_records.recall_goal(cid) or {}).get("task") or ""))
    if not tree_ok:
        _common.log("review:", "%s: not starting a reviewer - %s" % (str(cid)[:8], tree_why))
        try:
            fresh = _records.recall_goal(cid) or {}
            if fresh.get("tree_refused") != tree_why:
                fresh["tree_refused"] = tree_why
                _records.save_goal(cid, fresh)
                text = _i18n.t("review.reviewer.not_started", why=tree_why, branch=branch)
                if not _notify.card_note(cid, text):
                    _notify.say_conv(cid, text)
        except Exception as e:                                    # noqa: BLE001
            _common.log("review:", "could not tell about the tree: %s" % str(e)[:80])
        return None
    # The review packet (`review.packet`): the diff, the changed files and the check's result on this head, read once here so the reviewer reads one
    # text instead of spending its steps finding them. No packet (nothing read, a failed write): the brief keeps its own reading rules.
    packet = _packet.prepare(cid, row, projects, branch, base, started_head, home, _brief.done_text(acceptance, check, expect), check=check,
                             expect=expect, files=task_files, recheck=recheck)
    if packet:
        brief = compose(packet)
        _common.log("review:", "%s: packet of %d characters (%s), check %s" % (
            str(cid)[:8], packet["chars"], "in the brief" if packet["inline"] else "a file", "to run" if packet["check_missing"] else "measured"))
    kin = {}                                      # never `parent`: it would hand over the parent's directory
    # merge-gate step 6: the reviewer room's chain holds only readers the strength rule calls strong - the author's models out, the bar in (core `reader_bar`)
    reader = _independence.reader_ask(pick, same_ok=bool(row.get("review_second_same")))
    _dispatch.NO_PLACE[0] = ""
    try:
        # rig-prompts-2026-10-04-bridge-made-rooms-skip-the-worker-and-reviewer-profiles: the `reviewer` profile -
        # terminal, three ServerKit runners, no skills, no ask tool - created idle on its lane.
        conv = _dispatch.start_conversation(brief, title=_lifecycle.room_title(cid, row, branch),
                                  projects=projects, tools_profile="review",
                                  needs_claim=False, reviewer=True,
                                  extra_tools=[_revverdict.REVIEW_TOOL_SPEC],
                                  work_dir=home, no_topic=True, role="reviewer", task=_dispatch.task_of_room(cid, row),
                                  tier=lane, of=cid, reader=reader, **kin)
    except Exception as e:                                        # noqa: BLE001
        _common.log("review:", "the reviewer was not created: %s" % str(e)[:120])
        return None
    rcid = conv.get("id") if isinstance(conv, dict) else conv
    if not rcid:
        if _dispatch.NO_PLACE[0]:
            # no lane or project place NOW is not a refusal by rule: the head stays unreviewed and the next pass asks again (pf-04, 6fa7fc88)
            try:
                _records.update_goal(cid, lambda fresh: dict(fresh, review_no_place={"at": time.time(), "why": _dispatch.NO_PLACE[0][:160]}))
            except Exception:                                     # noqa: BLE001
                pass
        return None
    on_lane = isinstance(conv, dict) and conv.get("rig_lane") == lane
    # We read back where the reviewer ended up. Three in a row finished without a verdict precisely because they
    # stood outside the repository — and that looked like a hung model, not like a wrong directory.
    try:
        got = str(((_canvas.oh_get("/conversations/" + str(rcid)) or {}).get("workspace") or {})
                  .get("working_dir") or "")
        if home and got and got.rstrip(chr(47)) != str(home).rstrip(chr(47)):
            _common.log("review:", "%s stands in the wrong place: %s instead of %s" % (str(rcid)[:8], got, home))
    except Exception as e:                                        # noqa: BLE001
        _common.log("review:", "could not re-read the reviewer's directory: %s" % str(e)[:80])
    # A review runs on its own tier, not on the one inherited from the task. Measured: a `code`-tier model
    # (ox-alpha) writes up to the budget limit and puts its conclusion at the end — at 6000 tokens it returned
    # nothing, at 16384 it thought for 235 seconds. A judge whose entire output is the verdict cannot work that way;
    # the other aliases answer the same question in 7-13 seconds.
    # rig-bridge-2026-09-28-review-that-converges: `lane` is rotation's own pick (item 2), not always
    # "review" any more - `switch_profile`/`switch_and_verify` can only ever hand a room *a lane*, so
    # that is the actual granularity a round's model rotates at.
    try:
        if not on_lane:
            _dispatch.switch_profile(rcid, lane)
        _common.log("review:", "%s switched to lane %s" % (str(rcid)[:8], lane))
    except Exception as e:                                       # noqa: BLE001
        _common.log("review:", "the tier did not switch: %s" % str(e)[:120])
    try:
        fresh = _records.recall_goal(rcid) or {}
        fresh["review_of"] = cid            # the mark by which this conversation is not a task
        fresh["branch"] = branch
        fresh["review_lane"] = lane          # `collect_reviewer_verdicts` reads this back for `review_models`
        fresh["review_pick"] = pick          # `land_reviewer_verdict` hands it to the round's record
        # rig-bridge-50: the wall clock the reviewer was actually dispatched, read back by
        # `reviewer_verdict` to tell a `finished` that arrived suspiciously fast from one that had
        # time to do real work. `execution_status` alone cannot make that distinction.
        fresh["review_started"] = time.time()
        fresh["review_read_head"] = started_head      # `lifecycle.duplicate_verdict`: one landed verdict per head
        # rig-bridge-2026-09-22-a-reviewer-is-watched-by-nothing: tagged rather than left blank, so the panel can tell "unattributed" from
        # "unread": the alias of the reviewer's own gateway key (`create_room` asked the panel for one), or why it has none.
        fresh["keyed"] = _dispatch.key_state(conv)
        if packet:      # what it held (a later measurement reads this), and the file `retire_reviewer` removes
            fresh["review_packet"] = {"path": packet["path"], "chars": packet["chars"], "inline": packet["inline"],
                                      "check_missing": packet["check_missing"], "head": packet["head"]}
        _records.save_goal(rcid, fresh)
    except Exception:                                            # noqa: BLE001
        pass
    _common.log("review:", "%s is reading branch %s" % (str(rcid)[:8], branch))
    return rcid


def retry_void_round(cid, prow):
    """Ask once more, on a different model, after a round that reached no verdict. The first void round of a streak
    only: a second one stops (`review_stop`). The model that gave nothing is excluded (`review_void_models`,
    compared by `independence.canonical`, so the same model on another lane is out too). Returns the new reviewer's
    id, or None when no retry was started (no other model, or the start was refused)."""
    if int(prow.get("review_void") or 0) != 1 or not prow.get("branch"):
        return None
    fresh = _records.recall_goal(cid) or prow
    pick = _independence.pick_for_task(cid, fresh)
    if not pick.get("model"):
        _common.log("review:", "%s: review without a verdict, no other model for a retry" % str(cid)[:8])
        return None
    _common.log("review:", "%s: review without a verdict from %s - retry on %s (%s)" % (
        str(cid)[:8], ", ".join(fresh.get("review_void_models") or []) or "?", pick["lane"], pick["model"]))
    again = start_reviewer(cid, _records.row_projects(fresh), fresh.get("branch"), fresh.get("title"))
    if again:
        _records.update_goal(cid, lambda row: row.__setitem__("review_cid", str(again)) or row)
    return again


SECOND_RETRY_S = 300                 # a second review that could not start yet is tried again this often (the sweep, `sweep_second_review`)
SECOND_PENDING_MAX_S = 6 * 3600      # ... and when it still could not start after this long, it is the owner's (`review_second: none`)


def second_review(cid, prow, now=None, retry=False, rejudge=False):
    """Ask once for a second review of a head a WEAK reader approved (`common.reviewstrength`), on a model rated at or over the review lane's floor AND the
    author's rating less the author tolerance (`reviewstrength.needed_rating`: the best available non-author model at or over it), through the same door as any review (so its own refusals stand: a red check, a reviewer still
    due, silent reviewers over `REVIEW_MAX_VOID`, no free place). `review_min_rating` on the record makes the pick ask for that rating and lets this head
    be read again (`review_refused`); the landed round clears it.

    The order of readers: (1) the best available non-author model at or over the bar; (2) when none reaches it, the AUTHOR'S OWN model as the reader of a fresh
    reviewer room (`review_second_same` + `review_min_rating` on the record let `pick_for_task` allow it, `choose_reviewer_lane(allow_same=)`): `start_reviewer`
    makes a new conversation with the reviewer's brief only - no `parent`, no `inherit_from`, none of the author's context - and that approval is strong
    (`reviewstrength.SAME_FRESH`); (3) only when neither can run, the owner's card. A FIRST review prefers a different model and, with none at the bar, starts on the author's own in a fresh room (`independence.first_review_pick`).

    The record says only what is true. `pending`: the ask is made and no reviewer runs yet (a refusal that passes - no place, a reviewer still due, a
    tree not ready - or an error): nothing is decided, `sweep_second_review` asks again, and the gate says it is the rig's wait. `asked`: a reviewer
    STARTED (`review_cid`; `review_second_same` says it is the author's own model). `none`: no lane's head reaches the bar, the author's own model heads no lane
    either AND no route of a review lane carries a reader at the bar (`independence.bar_reachable`; when one does, only away - 429, a spent allowance, a head
    replanned - it stays `pending`, the author's own model is asked first again at each retry), or `SECOND_PENDING_MAX_S` passed without one starting: the merge gate's refusal is the owner's card and names the clause. `done`: a round landed (a
    static review lands inside `start_reviewer`). Returns the new reviewer's id, or None."""
    head = str(prow.get("review_ok_head") or "")
    if not head or not prow.get("branch"):
        return None
    state = _strength.second_state(prow)
    if not rejudge and (state in ("none", "done") or (state and not retry)):
        return None                                               # decided for this head: one ask per approved head (`rejudge`: the one pass that asks again, `rejudge_refusal`)
    moot = _gtree.superseded_review_why(cid, prow)
    if moot:                                                      # a newer record on the branch holds a strong approval of this head or a later one
        _common.log("review:", "%s: no second review - %s" % (str(cid)[:8], moot))
        _records.update_goal(cid, lambda r: r.__setitem__("review_second_tried_at", time.time() if now is None else now) or r)    # the sweep's retry clock
        return None
    now = time.time() if now is None else now
    info = prow.get("review_strength_info") or {}
    rounds = int(prow.get("review_rounds") or 0)
    since = float(prow.get("review_second_since") or now) if state and not rejudge else now
    need = _strength.needed_rating(info)                          # at or over the floor AND the author's rating less the tolerance

    def mark(state, rating=None, same=False):
        def apply(row):
            row["review_second_head"], row["review_second"] = head, state
            row["review_second_since"], row["review_second_tried_at"] = since, now
            if rating is None:
                row.pop("review_min_rating", None)
            else:
                row["review_min_rating"] = rating
            if same and rating is not None:
                row["review_second_same"] = True                  # the author's own model may read this head, in a fresh room (`pick_for_task`)
            else:
                row.pop("review_second_same", None)
            return row
        _records.update_goal(cid, apply)

    def tell(key):
        _notify.card_note(cid, _i18n.t(key, model=info.get("model") or "?", bar=_strength.bar_text(info)))

    def pick_now(same):
        """`pick_for_task` for the record as it stands, None when the gateway or the spend log did not answer (not a verdict about the lanes)."""
        try:
            return _independence.pick_for_task(cid, _records.recall_goal(cid) or prow)
        except Exception as e:                                    # noqa: BLE001
            _common.log("review:", "%s: the second review could not pick a reader yet%s: %s" % (str(cid)[:8], " (the author's own model)" if same else "", str(e)[:100]))
            return None

    def reaches(pick, same_ok):
        return _strength.reaches_bar(pick, need, same_ok)      # the one test of a second review's reader; `start_reviewer` asks it of the pick it starts

    mark("pending", need)                                         # before anything starts: a static review lands inside `start_reviewer` and reads this
    pick, same = pick_now(False), False
    if pick is not None and pick.get("model") and not reaches(pick, False):
        # (1) nobody else reaches the bar. (2) The author's own model, as a reader that has none of the author's context: a fresh reviewer room.
        mark("pending", need, same=True)
        pick, same = pick_now(True), True
        if pick is not None and pick.get("model") and not reaches(pick, True):
            fresh = _records.recall_goal(cid) or prow
            # (a model that gave no verdict, or that a reviewer room of this head was sent to and did not answer it, is no reader to wait for)
            if _independence.bar_reachable(need, list(fresh.get("review_void_models") or ()) + _strength.unanswered_models(fresh)):
                # a reader at the bar is a route of a review lane that heads none just now (its provider answered 429, a spent allowance, a lane that was
                # replanned): a wait, not a decision. Pending, asked again every `SECOND_RETRY_S` (the gateway's own lane wait and replan bring the head back);
                # the one place that gives up is the `SECOND_PENDING_MAX_S` check below. The author's own model, fresh, is asked first by the next ask.
                mark("pending", need)
                pick = None
            else:
                mark("none")                                      # (3) neither, and no route of the gateway carries one: the owner decides, the card names the clause
                if not rejudge:
                    tell("review.reviewer.weak_none")             # (a re-judge of a refusal the owner already holds says nothing new)
                return None
        elif pick is not None and pick.get("model") and not pick.get("same_model"):
            same = False                                          # the gateway moved between the two reads and another model now reaches the bar: say so
            mark("pending", need)
    if pick is not None and pick.get("model"):
        fresh = _records.recall_goal(cid) or prow
        try:
            again = start_reviewer(cid, _records.row_projects(fresh), fresh.get("branch"), fresh.get("title"))
        except Exception as e:                                    # noqa: BLE001
            _common.log("review:", "%s: the second review did not start: %s" % (str(cid)[:8], str(e)[:100]))
            again = None
        if again:
            _records.update_goal(cid, lambda row: row.__setitem__("review_cid", str(again)) or row)
            mark("asked", need, same=same)                        # only now: a reviewer exists
            tell("review.reviewer.weak_asked_same" if same else "review.reviewer.weak_asked")
            return again
        if int((_records.recall_goal(cid) or {}).get("review_rounds") or 0) > rounds:
            return None                                           # a static round landed on the spot and said its own verdict (`done`)
    # nothing started: a refusal that passes (no place, a reviewer still due, a tree not ready), or no lane answered at all. Not a decision: asked again
    if now - since >= SECOND_PENDING_MAX_S:
        mark("none")
        tell("review.reviewer.weak_none")
    return None


def rejudge_refusal(cid, row, now=None):
    """Judge once more, by the rule in force now, a weak approval that was carded as `none` (no model at the bar) under an earlier rule (rig-review-2026-10-22:
    the author clause got a tolerance, and the author's own model became a last resort). Bounded: each approved head once (`review_rejudged_head`, written before
    anything else). Two ways out. The recorded reviewer passes now (`reviewstrength.assess` over its recorded rating, floor and author rating with the tolerance
    in force): the refusal is lifted (`reviewstrength.lift_refusal`), the gate is published again and the merge goes through the normal gate - nothing is merged here.
    Else the second review is asked as `second_review` asks it (a non-author model at the new bar, else the author's own in a fresh room; with neither the record
    stays `none` and says nothing: the owner already holds that card). Returns 1 when it judged."""
    now = time.time() if now is None else now
    head = str(row.get("review_ok_head") or "")
    _records.update_goal(cid, lambda r: r.__setitem__("review_rejudged_head", head) or r)
    info = row.get("review_strength_info") or {}
    got = _strength.assess({"model": info.get("model"), "overall": info.get("rating"), "floor": info.get("floor"), "floor_source": info.get("floor_source"),
                            "author_overall": info.get("author_rating"), "author_tolerance": _independence.author_tolerance("review")})
    if got["strength"] == _strength.STRONG:
        _records.update_goal(cid, lambda r: _strength.lift_refusal(r, head, got, now))
        _common.log("review:", "%s: the weak approval of %s is strong by the rule now (%s) - the refusal is lifted" % (str(cid)[:8], info.get("model") or "?", got["why"]))
        try:
            import rigcore.merge.policy as _policy                  # noqa: PLC0415 - policy reads the review modules; here only, and only to publish the gate again
            _policy.publish_merge_gate(cid)
        except Exception as e:                                    # noqa: BLE001
            _common.log("gate:", "could not publish: %s" % str(e)[:100])
        _notify.card_note(cid, _i18n.t("review.reviewer.weak_lifted", model=info.get("model") or "?", rating="%g" % got["rating"],
                                       author="%g" % got["author_rating"] if got["author_rating"] is not None else "?", tolerance="%g" % got["author_tolerance"]))
        return 1
    second_review(cid, _records.recall_goal(cid) or row, now, retry=True, rejudge=True)
    return 1


def sweep_second_review(cid, row, now=None):
    """The retry of `second_review`, for the one pass that walks the goal records (`landing.collect_reviewer_verdicts`): a weak approval whose second
    review is `pending` (could not start) is asked again every `SECOND_RETRY_S`; one `asked` whose reader is gone (no reviewer alive or due, `REVIEW_RESTART_S`
    since it started) is asked again too; one with no state at all (the ask was never made - the landing died first) is asked now; one that was carded as `none`
    is judged once more by the rule in force (`rejudge_refusal`, each head once). A record a newer one on its branch superseded with a strong
    approval is asked nothing (`second_review` reads `gate.tree.superseded_review_why` before it marks anything): its state stays as it is and the
    owner is not carded. Returns 1 when it asked or judged."""
    if row.get("review_of") or _mergetruth.is_merged(row) or not row.get("review_ok") or row.get("review_overruled") or row.get("review_strength") != _strength.WEAK:
        return 0
    now = time.time() if now is None else now
    state = _strength.second_state(row)
    if state == "none" and str(row.get("review_rejudged_head") or "") != str(row.get("review_ok_head") or ""):
        return rejudge_refusal(cid, row, now)
    if state in ("none", "done") or now - float(row.get("review_second_tried_at") or 0) < SECOND_RETRY_S:
        return 0
    if state == "asked" and (now - float(row.get("review_second_tried_at") or 0) < REVIEW_RESTART_S or reviewer_alive(cid)
                             or pending_reviewer(row, reviewers_of(cid, row.get("branch")), now)):
        return 0
    second_review(cid, row, now, retry=True)
    return 1


__all__ = ['REVIEW_RESTART_S', 'drop_review_if_subject_over', 'rounds_cap_why', 'rounds_capped', 'is_main_tree', 'pending_reviewer', 'rejudge_refusal', 'retry_void_round', 'review_refused', 'reviewer_alive', 'reviewers_of', 'second_reader_short', 'second_review', 'sweep_second_review', 'SECOND_RETRY_S', 'SECOND_PENDING_MAX_S', 'start_reviewer', 'task_scope']
