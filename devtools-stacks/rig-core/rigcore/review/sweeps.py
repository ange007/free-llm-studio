"""`rigcore.review.sweeps` - built by `rig/rigcore-move` (design section 4.1,
docs/research/2026-09-29-rig-core-module-design.md). Extend this docstring by hand with what
the module actually is; the tool only ever appends code below it."""
import time
import requests

from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.backend as _backend
import rigcore.common.cause as _cause
import rigcore.common.config as _config
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.i18n as _i18n
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.redgatedue as _redgatedue
import rigcore.common.settings as _settings
from rigcore import findings as _findings
import rigcore.gate.basered as _basered
import rigcore.gate.tests as _tests
import rigcore.gate.tree as _tree
import rigcore.gate.validate as _validate
from rigcore import git as _git
from rigcore import handover as _handover
from rigcore import lanes as _lanes
import rigcore.merge.dirt as _dirt
import rigcore.merge.policy as _policy
from rigcore import notify as _notify
from rigcore import records as _records
from rigcore import room as _room
import rigcore.review.escalate as _revescalate
import rigcore.review.fixround as _revfixround
import rigcore.review.redgate as _revredgate


_STALE_CHANGES_SWEPT_AT = [0.0]
_PANEL_BASE_URL_WARNED = [False]


def recommended_attempt_cids(fresh=False):
    """{task id: cid} for whichever attempt of that task the panel itself currently recommends -
    review-server's own `pick_recommended_attempt()`, read here rather than reimplemented, so this
    can never disagree with the card the owner sees. A task's top-level card carries its
    recommended attempt's own `cid`, whether it has one attempt or several (a lone attempt needs no
    ranking - `fold_task_attempts()` only nests more than one under `attempts`). Empty when
    `PANEL_BASE_URL` is not set - the sweep then simply never disqualifies a candidate on this
    ground alone, the same as when the request itself fails.
    """
    out = {}
    if not _config.PANEL_BASE_URL:
        if not _PANEL_BASE_URL_WARNED[0]:
            _PANEL_BASE_URL_WARNED[0] = True
            _common.log("fixes:", "PANEL_BASE_URL is not set - skipping the recommended-attempt check")
        return out
    try:
        # The panel's token: with a panel password set, this read from the bridge container is let in by it (as the writes always were).
        try:
            with open(_config.PANEL_TOKEN_FILE, encoding="utf-8") as handle:
                token = handle.read().strip()
        except OSError:
            token = ""
        cards = requests.get(_config.PANEL_BASE_URL + "/api/tasks" + ("?fresh=1" if fresh else ""), timeout=20, headers={"X-Panel-Token": token} if token else {}).json() or []
    except Exception as e:                                    # noqa: BLE001
        _common.log("fixes:", "recommended attempts could not be read: %s" % str(e)[:100])
        return out
    if not isinstance(cards, list):                           # a refusal (the panel wants its token or a sign-in) is an answer, not a list of cards
        _common.log("fixes:", "recommended attempts: the panel did not answer with cards: %s" % str(cards)[:100])
        return out
    for card in cards:
        task, cid = card.get("task"), card.get("cid")
        if task and cid:
            out[task] = cid
    return out


RECOMMENDED_TTL_S = 120     # the panel's current attempt per task, reused this long by the callers that ask per press or per waiting note


def recommended_attempt_cids_cached():
    """`recommended_attempt_cids()` read at most once in `RECOMMENDED_TTL_S`: the owner's fix on a card and every fix note waiting in the
    mailbox ask it (`admission.not_current_attempt`), and the panel builds it from every task's cards."""
    return _common.cached("recommended-attempts", RECOMMENDED_TTL_S, recommended_attempt_cids)


def recommended_attempt_cids_fresh():
    """`recommended_attempt_cids()` read now, and kept for the cached callers when the panel answered ({} when it did not: the caller keeps
    its cached reading). A door asks it before it REFUSES on the cached reading: the card the owner pressed was built on the panel's own
    reading, up to `RECOMMENDED_TTL_S` newer than the cache (2026-10-31: fixes refused on the card's room, naming an attempt the card no
    longer named)."""
    got = recommended_attempt_cids(fresh=True)
    if got:
        _common.cache_drop(_backend.cur_backend() + ":recommended-attempts")
        _common.cached("recommended-attempts", RECOMMENDED_TTL_S, lambda: got)
    return got


def stale_changes_candidates():
    """Every task room whose last verdict is `changes`, with real findings, that the fix loop never
    touched - `review fix rounds none - and that is safe to hand a fresh goal to right now:
      - the project's automation is not "off";
      - not superseded or parked (`supersede_sibling_attempts()`/`park`'s own fields) and, when the
        panel can be asked, the *recommended* attempt of its task - not a legacy duplicate
        (rig-bridge-2026-09-27-stale-sweep-defects: 0c6429f5 was pie-js-15's outdated attempt, its
        sibling 902c23b8 the one the panel actually recommends);
      - its projects have a place for it (`may_start()`, the one lane and project limit every start obeys; a
        read-only question here - `auto_fix_round` takes the place when it really runs);
      - the room itself is not mid-turn;
      - the branch's tree still merges cleanly into its base (`merge_tree_clean`, the same check
        `automerge_conditions` gates a merge on) *and* the room's own worktree is itself readable
        (`gate.tree.room_tree_ready()`: a broken tree is repaired from the branch, else the round waits).
    Returns `[(cid, row), ...]`, so a dry run and the real sweep walk the identical list - the proof
    this was asked for is this list, printed before anything runs. Every room that passes logs why,
    not only every room that is skipped.
    """
    out = []
    recommended = recommended_attempt_cids()
    for cid, row in _records.iter_goals():
        if not row or row.get("review_of"):
            continue                                        # a reviewer's own record, not a task
        verdict = row.get("review_verdict")
        if verdict == _findings.VERDICT_DIAGNOSIS:
            verdict = _findings.verdict_by_rule(verdict, row.get("review_findings") or [])
        if verdict != _findings.VERDICT_CHANGES:
            continue                              # a `diagnosis` recorded before it counted as `changes` is swept too
        if not _findings.unapplied(row.get("review_findings")):     # every finding applied by the rig (`review.patchapply`): its re-check is due, not a round
            continue
        if not _parked.has_own_review(row):
            continue                              # an heir's `changes` is its predecessor's: the findings are in its brief, the round it would start is not its rejection
        ladder_state = row.get("ladder_state") if isinstance(row.get("ladder_state"), dict) else {}
        if ladder_state.get("rung") in ("split", "park"):
            continue                              # the ladder ended: the dispatcher splits it or the owner has it - never swept again
        waiting = ladder_state.get("rung") == "strong" and not ladder_state.get("lane")      # the strong lane was down: the round waits for it
        if _fixbudget.review_rounds(row) and not waiting:
            continue                              # the loop already reached this one - not stale
        ok, conflict = _round_ready(cid, row, recommended)
        if ok:
            out.append((cid, dict(row, _conflict=conflict) if conflict else row))
    return out


def _round_ready(cid, row, recommended):
    """`(ok, conflict)`: whether a fix round may be handed to this room now - the checks every automatic round shares (the stale `changes` sweep and the
    red-gate sweep): not superseded or parked, the recommended attempt, a branch, projects with a place, a room not mid-turn, a tree that merges (a
    conflict is returned as the text to reconcile, not a skip) and a readable tree of its own. Every skip logs why."""
    if _places.superseded_why(row) or row.get("parked"):
        return False, ""                              # a replaced or parked attempt - not this room's turn
    projects = _records.row_projects(row)
    branch = row.get("branch")
    if not branch or not projects:
        return False, ""
    if _records.project_policy(projects) == "off":
        return False, ""
    task = row.get("task")
    rec_cid = recommended.get(task) if task else None
    startable, startable_why = _admission.fix_round_startable({"cid": cid, "task": task, "projects": projects}, recommended)
    if not startable:
        _common.log("fixes:", "%s: %s - skipping" % (cid[:8], startable_why))
        return False, ""
    try:
        status = (_canvas.oh_get("/conversations/" + cid) or {}).get("execution_status")
    except Exception as e:                                # noqa: BLE001
        _common.log("fixes:", "%s: the state could not be read - skipping (%s)" % (cid[:8], str(e)[:80]))
        return False, ""
    if status == "running":
        return False, ""                              # mid-turn - the next pass sees it if it stops here
    place_ok, place_why = _admission.may_start(projects, task, replaces=cid, grant=False)
    if not place_ok:
        _common.log("fixes:", "%s: no place - %s - skipping" % (cid[:8], place_why))
        return False, ""
    try:
        tree_ok, tree_why = _policy.merge_tree_clean(projects, branch)
    except Exception as e:                                # noqa: BLE001
        _common.log("fixes:", "%s: the tree could not be checked - skipping (%s)" % (cid[:8], str(e)[:80]))
        return False, ""
    if tree_ok is None:
        _common.log("fixes:", "%s: the tree could not be checked (%s) - skipping" % (cid[:8], tree_why))
        return False, ""
    conflict = "" if tree_ok else tree_why                 # a conflicting branch gets a rebase-or-resolve round, not a skip
    if conflict:
        _common.log("fixes:", "%s: the tree is not clean (%s) - the round goes with a task to reconcile with the base" % (cid[:8], conflict))
    # A broken, missing or detached tree is repaired from the branch ref, not skipped (f63860d6 was skipped
    # four times and could never be fixed); only a tree that cannot be repaired holds the round, with a reason.
    if not row.get("worktree"):
        _common.log("fixes:", "%s: the record has no tree of its own - skipping" % cid[:8])
        return False, ""
    healthy, tree_health_why = _tree.room_tree_ready(cid, row)
    if not healthy:
        _common.log("fixes:", "%s: the room's own tree - %s - the round waits" % (cid[:8], tree_health_why))
        return False, ""
    tree_health_why = "healthy"
    rank_why = ("the panel recommends exactly this one" if (task and rec_cid == cid)
               else "the only known attempt of this task")
    _common.log("fixes:", "%s: passed the checks - tree %s, project(s) %s free, %s - the round is starting"
        % (cid[:8], tree_health_why, ", ".join(projects), rank_why))
    return True, conflict


def red_gate_candidates(only=None):
    """Every task room whose gate is red while its review is ok or absent (`cause.red_gate_reason`: a failing validate, a red task check or run),
    that no round has answered yet and that is safe to hand a round to now: the same checks as a stale `changes` verdict (`_round_ready`: the
    recommended attempt that is not done on the base, a place, not mid-turn, a readable tree), plus `room_may_run`, an unspent `check` budget and
    a measured state (`red_gate_key`) not already answered. `only`: these rooms alone (the place poll's). Returns `[(cid, row, reasons), ...]`."""
    out = []
    recommended = None
    for cid, row in _records.iter_goals():
        if only is not None and cid not in only:
            continue
        if row and row.get("task_parked") in _cause.RED_GATE_BLOCKS and _revredgate.red_gate_block_lifted(cid, row):
            row = _records.recall_goal(cid) or row               # the owner lifted the park: the block is gone from the record
        elif row and row.get("task_parked") == _cause.PARK_BASE_RED and _basered.base_red_lifted(cid, row):
            row = _records.recall_goal(cid) or row               # the base moved on (or the owner cleared it): the check is measured again
        elif (row and row.get("task_parked") == _admission.HELD_MARK and not row.get("review_of") and not _mergetruth.is_merged(row)
              and _cause.red_gate_reason(row) and _admission.held_mark_lifted(cid, row)):
            row = _records.recall_goal(cid) or row               # the hold that refused its heir is gone: the room's own rounds go on (one file read, only for a red record)
        reasons = _cause.red_gate_reason(row) if row else []
        if not _revredgate.round_due(row, reasons):
            continue                              # nothing red, parked, spent, answered, or the ladder ended (the dispatcher splits it or the owner has it)
        if recommended is None:
            recommended = recommended_attempt_cids()
        # rig-worktree-2026-10-21: `room_may_run` re-adds a released tree (`git worktree add`), so it is asked only of a room that will really get a
        # round. It used to come first: 13 rooms whose round was refused a line later (another attempt is the recommended one, the task is already done on the base,
        # the conversation gone) had their tree re-added every hour, and `rig-worktree-gc` removed it every hour - ~40 times each in two days.
        over = _places.ended_reason(row)                                   # the half of `room_may_run` that reads no tree
        if over:
            _common.log("fixes:", "%s: red gate, but the room may not run (%s) - skipping" % (cid[:8], over))
            continue
        ok, conflict = _round_ready(cid, row, recommended)
        if not ok:
            continue
        may, why = _tree.room_may_run(cid, row)                            # the tree was repaired by `_round_ready`; this reads it
        if not may:
            _common.log("fixes:", "%s: red gate, but the room may not run (%s) - skipping" % (cid[:8], why))
            continue
        out.append((cid, dict(row, _conflict=conflict) if conflict else row, reasons))
    return out


def sweep_red_gate_rounds(dry_run=False, only=None):
    """Send one automatic fix round, in the same room, to every room whose gate is red under an ok or absent review (`red_gate_candidates`; `only`:
    these rooms alone). Without it the dispatcher held the task as `FIX_FIRST` for hours and a fresh room continued the branch. Returns the number
    of rounds sent (or listed, `dry_run`)."""
    candidates = red_gate_candidates(only)
    if not candidates:
        return 0
    _common.log("fixes:", "red gates without a fix round: %d (%s)" % (len(candidates), ", ".join(c[0][:8] for c in candidates)))
    if dry_run:
        return len(candidates)
    ran = 0
    for cid, row, reasons in candidates:
        try:
            if _revredgate.red_gate_fix_round(cid, row, reasons):
                ran += 1
        except Exception as e:                                # noqa: BLE001
            _common.log("fixes:", "%s: the red-gate round did not start: %s" % (cid[:8], str(e)[:120]))
    return ran


RED_GATE_PLACE_POLL_S = 120     # how often the bridge asks whether a due red-gate round has a place now: one read of the places, only while a round is due
_RED_GATE_PLACES_AT = [0.0]


def sweep_red_gate_places(now=None):
    """The red-gate rounds that wait for a place get the first one (2026-11-22, the review of 072572fb). The hourly sweep alone lost that race: the
    dispatcher runs every 3 min and is nudged when a room ends, so the lane that freed went to a new room, and the round waited on.

    For every room whose round is due and whose work is not over (`redgatedue.round_waits`, the record alone - nothing else is read while none is) the places are asked once
    (`admission.rooms`, `places.admit` with the round as `replaces`, read-only), and the record is stamped (`redgatedue.stamp_wait`, `red_gate_wait`):
    seen and still waiting (it keeps a lane: `parked.waiting_rounds` -> `fix_first`), and the first poll that found it a place (the dispatcher's
    `FIX_FIRST_MAX_H` net is timed from it). A round with a place now is sent at once (`sweep_red_gate_rounds(only=...)`), again on each poll while
    its lane is kept (`RED_GATE_KEEP_S`: a start that lost its place in a race); after that the hourly sweep tries it. Returns the rounds sent."""
    now = float(now or time.time())
    due = []
    for cid, row in _records.iter_goals():
        try:
            if row and _redgatedue.round_waits(row):
                due.append((cid, row))
        except Exception as e:                                # noqa: BLE001 - one unreadable record does not stop the pass for the others
            _common.log("fixes:", "%s: red-gate place poll: the record could not be read (%s: %s) - skipped" % (str(cid)[:8], type(e).__name__, str(e)[:100]))
    if not due:
        return 0
    try:
        held, policy = _admission.rooms(), _records.project_policy_all()
        limit, reviewers = _settings.get("rooms.max_running"), _settings.get("rooms.count_reviewers")
    except Exception as e:                                    # noqa: BLE001 - unread: nothing is stamped, nothing is kept for it
        _common.log("fixes:", "red-gate rounds: the places could not be read: %s" % str(e)[:100])
        return 0
    send = []
    held = list(held)
    # the rounds that already have their place (still inside the kept window) are counted first, then the longest waiting: each round counted takes one
    # free lane/place of the pass (a stand-in row in `held`), so N due rounds and one free lane stamp ONE round with a place (the review of e50bd718:
    # all N were stamped, one started, and the others lost their reservation 15 min later with a 3 h net timed from a place they never had)
    def _order(item):
        wait = _redgatedue.wait_of(item[1]) if isinstance(item[1], dict) else {}
        place = float(wait.get("place") or 0)
        return (0 if place and now - place < _redgatedue.RED_GATE_KEEP_S else 1, float(wait.get("seen") or now), str(item[0]))
    try:
        due.sort(key=_order)
    except Exception as e:                                    # noqa: BLE001 - the order is a courtesy
        _common.log("fixes:", "red-gate place poll: the rounds could not be ordered: %s" % str(e)[:100])
    for cid, row in due:
        try:
            projects = _records.row_projects(row)
            if not projects:
                continue
            task = str(row.get("task") or "")
            placed = _places.admit(held, projects, task, policy, limit, reviewers, replaces=cid) is None
            old_place = float(_redgatedue.wait_of(row).get("place") or 0)
            counts = placed and (not old_place or now - old_place < _redgatedue.RED_GATE_KEEP_S)      # one that goes now takes the free place
            probe = dict(row)
            first = counts and not old_place
            if _redgatedue.stamp_wait(probe, counts, now):
                _records.update_goal(cid, lambda fresh, counts=counts: (_redgatedue.stamp_wait(fresh, counts, now), fresh)[1], light=True)
            if first:
                _common.log("fixes:", "%s: червоний гейт - для раунду правок звільнилось місце, раунд іде зараз" % cid[:8])
            place = float(_redgatedue.wait_of(probe).get("place") or 0)
            if counts and place and now - place < _redgatedue.RED_GATE_KEEP_S:
                send.append(cid)
                held.append({"cid": cid, "task": task, "projects": list(projects), "reviewer": False, "status": "running", "review_of": "",
                             "holds": True, "lane": True})
        except Exception as e:                                # noqa: BLE001 - one record does not stop the pass for the others
            _common.log("fixes:", "%s: red-gate place poll: the record failed (%s: %s) - skipped" % (str(cid)[:8], type(e).__name__, str(e)[:100]))
    return sweep_red_gate_rounds(only=set(send)) if send else 0


def maybe_sweep_red_gate_places():
    """Gate `sweep_red_gate_places()` to once in `RED_GATE_PLACE_POLL_S` (the bridge's fast loop calls it)."""
    now = time.time()
    if now - _RED_GATE_PLACES_AT[0] < RED_GATE_PLACE_POLL_S:
        return 0
    _RED_GATE_PLACES_AT[0] = now
    return sweep_red_gate_places(now)


def sweep_stale_changes_verdicts(dry_run=False):
    """Run the fix loop once for every stale `changes` verdict, counting it as round 1 exactly the
    way a fresh verdict would (`auto_fix_round` itself decides that, unchanged), then send the red-gate
    rounds (`sweep_red_gate_rounds`: a red validate or check under an ok or absent review). Called at start and
    hourly from `events_loop`. `dry_run=True` only lists and logs the candidates, running nothing -
    the proof that this sweep, on a rig already fixed by hand, finds none or few.
    """
    candidates = stale_changes_candidates()
    ran = 0
    if not candidates:
        _common.log("fixes:", "no stale 'changes' verdicts without an auto round")
    else:
        _common.log("fixes:", "stale 'changes' verdicts without an auto round: %d (%s)"
            % (len(candidates), ", ".join(c[:8] for c, _r in candidates)))
    if dry_run:
        return len(candidates) + sweep_red_gate_rounds(dry_run=True)
    for cid, row in candidates:
        try:
            if _revfixround.auto_fix_round(cid, row, conflict=row.pop("_conflict", "")):
                ran += 1
                _common.log("fixes:", "%s: stale verdict - round 1 started by the watcher" % cid[:8])
        except Exception as e:                                # noqa: BLE001
            _common.log("fixes:", "%s: the round did not start: %s" % (cid[:8], str(e)[:120]))
    try:
        ran += sweep_red_gate_rounds()
    except Exception as e:                                    # noqa: BLE001 - the verdict sweep above does not depend on it
        _common.log("fixes:", "the red-gate sweep failed: %s" % str(e)[:120])
    return ran


UNSTARTED_ROUND_GRACE_S = 15 * 60       # an heir sent a fix round and still not working after this is resumed, then released
UNSTARTED_ROUND_MAX_CALLS = 4            # an heir that made more calls than this has worked; the next review settles its round
FIX_ROUNDS_CHECK_SECONDS = 300
_FIX_ROUNDS_CHECKED_AT = [0.0]


def _mark_round(cid, **fields):
    def apply(row):
        hist = row.get("fix_rounds_history") or []
        if hist and isinstance(hist[-1], dict):
            hist[-1].update(fields)
        return row
    _records.update_goal(cid, apply)


def check_unstarted_fix_rounds(now=None):
    """A fix round sent to an heir that never started is resumed once, then released and given back.

    rig-review-2026-10-11-a-fix-round-counts-only-when-it-ran: two clean-round heirs were created paused, their one command
    was refused, and they sat paused for 10-13 h holding the project place while the round stayed charged. An heir whose
    last round entry (`auto_fix_round`) is unsettled, that is paused or idle with no more than `UNSTARTED_ROUND_MAX_CALLS`
    calls and has not moved the branch head, gets one resume after `UNSTARTED_ROUND_GRACE_S`; still not working one grace
    later, it is deleted, its predecessor (which kept the round uncharged: only the heir's record counted it) is taken
    back, and the stale-verdict sweep sends the round again. Returns how many heirs were acted on."""
    now = float(now or time.time())
    acted = 0
    for cid, row in _records.iter_goals():
        hist = row.get("fix_rounds_history") or []
        last = hist[-1] if hist and isinstance(hist[-1], dict) else None
        if not last or last.get("settled") or str(last.get("heir") or "") != str(cid) \
                or now - float(last.get("at") or now) < UNSTARTED_ROUND_GRACE_S:
            continue
        try:
            status = str((_canvas.oh_get("/conversations/" + str(cid)) or {}).get("execution_status") or "").lower()
            projects = _records.row_projects(row)
            head = str(_git.branch_head(cid, projects[0] if projects else None) or "")
            calls = _room.conversation_calls(cid)
        except Exception:                                         # noqa: BLE001 - unreadable: not judged
            continue
        if status not in ("paused", "idle") or calls > UNSTARTED_ROUND_MAX_CALLS:
            continue
        if head and head != str(last.get("head") or ""):
            _mark_round(cid, settled=True)                        # the branch moved: it ran
            continue
        resumed = float(last.get("resumed") or 0)
        if not resumed:
            try:
                _room.resume_or_push(cid, restore=True)
            except Exception as e:                                # noqa: BLE001
                _common.log("fixes:", "%s: the successor was not restored: %s" % (str(cid)[:8], str(e)[:100]))
            _mark_round(cid, resumed=now)
            _common.log("fixes:", "%s: the successor of round %s did not start - restored once" % (str(cid)[:8], last.get("round")))
            acted += 1
            continue
        if now - resumed < UNSTARTED_ROUND_GRACE_S:
            continue
        _mark_round(cid, settled=True, released=True, refunded=True)
        _handover.uncount_room(cid)                               # before the record goes: it names the task
        _handover.abandon_heir(cid)
        parent = str(row.get("inherit_of") or "")
        if parent:
            _records.update_goal(parent, lambda r: (r.pop("handed_over", None), r)[1])
            try:
                _notify.card_note(parent, _i18n.t("review.sweeps.heir_unstarted", heir=str(cid)[:8]))
            except Exception:                                     # noqa: BLE001
                pass
        _common.log("fixes:", "%s: the successor did not start even after restoring - removed, the round is not counted" % str(cid)[:8])
        acted += 1
    return acted


def maybe_check_unstarted_fix_rounds():
    """Gate `check_unstarted_fix_rounds()` to once in `FIX_ROUNDS_CHECK_SECONDS` (the bridge's fast loop calls it)."""
    now = time.time()
    if now - _FIX_ROUNDS_CHECKED_AT[0] < FIX_ROUNDS_CHECK_SECONDS:
        return 0
    _FIX_ROUNDS_CHECKED_AT[0] = now
    return check_unstarted_fix_rounds(now)


def maybe_sweep_stale_changes_verdicts():
    """Gate `sweep_stale_changes_verdicts()` to once at start and then once an hour - called from the
    fast `events_loop` poll, which otherwise runs every few seconds and would repeat it that often."""
    try:
        maybe_check_unstarted_fix_rounds()
    except Exception as e:                                        # noqa: BLE001 - the verdict sweep below does not depend on it
        _common.log("fixes:", "the successor check failed: %s" % str(e)[:100])
    now = time.time()
    if now - _STALE_CHANGES_SWEPT_AT[0] < _config.STALE_CHANGES_SWEEP_SECONDS:
        return 0
    _STALE_CHANGES_SWEPT_AT[0] = now
    return sweep_stale_changes_verdicts()


_UNKNOWN_DIRT_SWEPT_AT = [0.0]
UNKNOWN_DIRT_SWEEP_SECONDS = 6 * 3600


def sweep_unknown_dirt():
    """Tell the owner, once per change, about uncommitted files in a main tree that nobody can be named for and that
    have sat for days (`dirt.report_old_unknown`). Nothing is deleted or moved; a tracked change's patch is saved first."""
    lines = []
    for project in _git.known_projects():
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        try:
            found = _dirt.report_old_unknown(project, root)
        except Exception as e:                                # noqa: BLE001 - an unreadable tree is skipped, not guessed at
            _common.log("dirt:", "%s: the inspection failed: %s" % (project, str(e)[:100]))
            continue
        for path, saved in found:
            lines.append("%s: %s%s" % (project, path, _i18n.t("review.sweeps.dirt_patch", saved=saved) if saved else ""))
    if lines:
        _notify.say_all(_i18n.t("review.sweeps.dirt_notice", days=_dirt.UNKNOWN_DAYS, lines="\n".join(lines[:20])))
    return len(lines)


def maybe_sweep_unknown_dirt():
    """Gate `sweep_unknown_dirt()` to once at start and then every few hours (the bridge's fast loop calls it)."""
    now = time.time()
    if now - _UNKNOWN_DIRT_SWEPT_AT[0] < UNKNOWN_DIRT_SWEEP_SECONDS:
        return 0
    _UNKNOWN_DIRT_SWEPT_AT[0] = now
    return sweep_unknown_dirt()


GAVE_UP_EARLY_OUTCOMES = ("blocked", "partial")
GAVE_UP_EARLY_RULE = ("Take a different route past the first obstacle. PHP tests run through "
                      "run_tests(app, filter, worktree).")


def gave_up_early(cid, row=None):
    """Whether this room quit within its first `GAVE_UP_EARLY_CALLS_MAX` calls, with zero commits on
    its own branch, and an `outcome` claim (`capture_outcome`'s own `blocked`/`partial` - the states a
    room reaches without ever finishing; `done`/`wrong-task` are not this) - never continued this way
    before. `branch_load()` (not the outcome text) decides "zero commits": None (unread) and -1 (no
    branch at all) both refuse, the same "report, don't guess" rule `room-outcome-audit.py`'s own
    `task_branch_empty()` already follows - only a *confirmed* zero counts.
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    if row.get("gave_up_early_continued"):
        return False
    if row.get("outcome") not in GAVE_UP_EARLY_OUTCOMES:
        return False
    calls = _room.conversation_calls(cid)
    if not calls or calls > _config.GAVE_UP_EARLY_CALLS_MAX:
        return False
    projects = _records.row_projects(row)
    branch = row.get("branch")
    if not branch or not projects:
        return False
    if _git.branch_load(projects[0], branch, fresh=True) != 0:                 # decides a relaunch: never on a cached count
        return False
    return True


def continue_gave_up_early(cid, row=None):
    """Hand a room that gave up early (`gave_up_early()`) one more push, on the stronger lane
    (`escalation_lane()`, switched with `switch_and_verify` and confirmed before anything is sent),
    quoting its own excuse (`outcome_quote`/`outcome_note`) and the rule back at it, the same delivery
    path a fix round already uses (`deliver_review`). Returns True once actually sent; records
    `gave_up_early_continued` either way it is asked again, so it never fires twice for the same room.
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    if not gave_up_early(cid, row):
        return False
    branch = row.get("branch")
    lane = _revescalate.escalation_lane()
    held = _lanes.paid_switch_hold(cid, lane)
    if held:                                                     # the stronger lane may be a paid rung: the run's budget decides first (4c); asked again on the next sweep
        _common.log("gave up early:", "%s: not moved to %s - %s" % (str(cid)[:8], lane, held))
        return False
    if not _lanes.switch_and_verify(cid, lane):
        _common.log("gave up early:", "%s: did not switch to %s - not continuing" % (str(cid)[:8], lane))
        return False
    quote = str(row.get("outcome_quote") or row.get("outcome_note") or "").strip()
    note = "1. You reported `%s` after %d calls with no change in the tree. That is too early. %s" % (
        row.get("outcome"), int(_room.conversation_calls(cid) or 0), GAVE_UP_EARLY_RULE)
    if quote:
        note += _common.NL + "   Your own words: " + " ".join(quote.split())[:500]
    if not _room.deliver_review(cid, branch, note):
        return False
    fresh = _records.recall_goal(cid) or row
    fresh["gave_up_early_continued"] = True
    fresh["gave_up_early_lane"] = lane
    _records.save_goal(cid, fresh)
    try:
        _notify.card_note(cid, _i18n.t("review.sweeps.gave_up_early", outcome=row.get("outcome"),
                                       calls=_room.conversation_calls(cid), lane=lane))
    except Exception:                                            # noqa: BLE001
        pass
    _common.log("gave up early:", "%s: continued on %s (outcome %s)" % (str(cid)[:8], lane, row.get("outcome")))
    return True


_GAVE_UP_EARLY_SWEPT_AT = [0.0]


def sweep_gave_up_early(dry_run=False):
    """Walk every live room once and continue any that gave up early - `dry_run=True` only counts
    candidates, the proof that this sweep, on a rig with nothing stuck this way, finds none."""
    out = 0
    try:
        items = _canvas.conversations(limit=None)                 # every room (the canvas refuses a page over 100)
    except Exception:                                            # noqa: BLE001
        return 0
    for room in items or []:
        cid = str(room.get("id") or "")
        if not cid:
            continue
        row = _records.recall_goal(cid) or {}
        if not gave_up_early(cid, row):
            continue
        if dry_run:
            out += 1
            continue
        try:
            if continue_gave_up_early(cid, row):
                out += 1
        except Exception as e:                                    # noqa: BLE001
            _common.log("gave up early:", "%s: the continuation failed: %s" % (cid[:8], str(e)[:120]))
    return out


def maybe_sweep_gave_up_early():
    """Gate `sweep_gave_up_early()` to once at start and then once an hour - same shape as
    `maybe_sweep_stale_changes_verdicts()`, called from the same fast `events_loop` poll."""
    now = time.time()
    if now - _GAVE_UP_EARLY_SWEPT_AT[0] < _config.GAVE_UP_EARLY_SWEEP_SECONDS:
        return 0
    _GAVE_UP_EARLY_SWEPT_AT[0] = now
    return sweep_gave_up_early()


def sweep_stale_runs(dry_run=False):
    """Walk every goal record with a branch and re-gate any whose measured run has gone stale -
    `dry_run=True` only counts candidates, the proof that this sweep, on a rig with nothing stuck this
    way, finds none.

    rig-panel-2026-09-29-the-tasks-page-names-an-older-attempt-as-the-latest: measured live,
    kontrl-tariff-34 re-gated on `16e641ba`, whose worktree had already lost the branch to the
    escalation room `aa43442d` - every `.goal.json` was walked and regated on its own, with nothing
    to say an older attempt of the same task had already been superseded by a newer one. A record
    naming a `task` is now skipped here unless it *is* that task's `latest_attempt()` - the shared
    rule `rigcore.records` gives the panel too, so the two never drift again. `16e641ba`'s own record
    turned out to have no `task` field at all (a-tasks-branch-carries-its-work's own known gap) - only
    its `branch`, so `task` falls back to `branch_task_id()` off that branch, the same fallback
    review-server's own `existing_task_branch()` already uses."""
    out = 0
    for cid, row in _records.iter_goals():
        if not row.get("branch") or _mergetruth.is_merged(row) or row.get("parked") or row.get("review_of"):
            continue
        task = row.get("task") or _handover.branch_task_id((_records.row_projects(row) or [""])[0], row.get("branch"))
        if task:
            latest = _records.latest_attempt(task)
            if latest and latest != cid:
                continue                                          # an older attempt of this task
        if not dry_run and _validate.fail_under_old_rules(row):
            # a FAIL measured before the validator changed is read again under today's rules, once per head
            try:
                _validate.validate_gate_run(cid)
            except Exception as e:                                    # noqa: BLE001
                _common.log("run:", "%s: validate under new rules failed: %s" % (cid[:8], str(e)[:120]))
        fresh_ok, _why = _tests.run_still_valid(cid, row)
        if fresh_ok:
            continue
        if dry_run:
            out += 1
            continue
        try:
            if _tests.maybe_regate_stale_run(cid, row):
                out += 1
        except Exception as e:                                        # noqa: BLE001
            _common.log("run:", "%s: the re-gate failed: %s" % (cid[:8], str(e)[:120]))
    return out


_STALE_RUN_SWEPT_AT = [0.0]


def maybe_sweep_stale_runs():
    """Gate `sweep_stale_runs()` to once at start and then once an hour - same shape as
    `maybe_sweep_gave_up_early()`, called from the same fast `events_loop` poll."""
    now = time.time()
    if now - _STALE_RUN_SWEPT_AT[0] < _config.STALE_RUN_SWEEP_SECONDS:
        return 0
    _STALE_RUN_SWEPT_AT[0] = now
    return sweep_stale_runs()


__all__ = ['RECOMMENDED_TTL_S', 'recommended_attempt_cids_cached', 'recommended_attempt_cids_fresh', 'check_unstarted_fix_rounds', 'red_gate_candidates', 'sweep_red_gate_rounds', 'RED_GATE_PLACE_POLL_S', 'sweep_red_gate_places', 'maybe_sweep_red_gate_places', 'maybe_check_unstarted_fix_rounds', 'maybe_sweep_unknown_dirt', 'sweep_unknown_dirt', 'GAVE_UP_EARLY_OUTCOMES', 'GAVE_UP_EARLY_RULE', '_GAVE_UP_EARLY_SWEPT_AT', '_PANEL_BASE_URL_WARNED', '_STALE_CHANGES_SWEPT_AT', '_STALE_RUN_SWEPT_AT', 'continue_gave_up_early', 'gave_up_early', 'maybe_sweep_gave_up_early', 'maybe_sweep_stale_changes_verdicts', 'maybe_sweep_stale_runs', 'recommended_attempt_cids', 'stale_changes_candidates', 'sweep_gave_up_early', 'sweep_stale_changes_verdicts', 'sweep_stale_runs']
