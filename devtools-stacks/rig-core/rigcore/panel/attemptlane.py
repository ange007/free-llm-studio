"""`rigcore.panel.attemptlane` - the lane a new room for a task starts on: the first rung by the task file's difficulty, the strong rung for
one retry after a room that left nothing, and the rung a review-rejected earlier room had reached - never below it, never a paid lane.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). The rules themselves are
`rigcore.common.ladder`; this reads the gateway's lanes and the task's earlier rooms and asks them."""

import os

import rigcore.common.attempts as _attempts
import rigcore.common.editsig as _editsig
import rigcore.common.filestore as _fs
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.gateway as _gateway
import rigcore.lanes as _lanes
import rigcore.review.independence as _ind
from rigcore import _legacy_panel
from rigcore import outcome as _outcome


def first_rung_lane(task_path):
    """(lane, why) the room for this task file should start on: the lane the task file routes it to, else the code lane
    (`rigcore.common.ladder.first_rung` - the first rung of the ladder), "" for the profile's own lane. Never a lane the
    gateway does not serve right now, and never an error - a read that fails is the default rung."""
    if _legacy_panel._ladder is None or os.environ.get("FIRST_RUNG_OFF"):
        return "", "first rung by difficulty is off"
    text = _fs.read_text(task_path, None, None)
    if text is None:
        return "", "task file unreadable - default rung"
    if not _legacy_panel._ladder.first_rung(text)[0]:
        return _legacy_panel._ladder.first_lane(text, ())                      # nothing to check on the gateway: the default rung, and why
    rows = _gateway.litellm_tiers(_legacy_panel.LITELLM, _legacy_panel.litellm_key())
    return _legacy_panel._ladder.first_lane(text, {str(row.get("alias") or "") for row in rows} if rows else None)


def empty_retry_lane(project, task):
    """`(lane, why)` when the task's newest room left NOTHING (`rigcore.common.cause`, counted by `editsig.note_empty` for this version of the file): the
    retry starts on the strong rung (`ladder.retry_lane`) - never the paid one - whatever the ladder's own state says: an empty is not a rejected round and
    moves no rung. ("", "") when it is not that case or the strong lane is not usable; the ladder then answers."""
    entry = _editsig.read_sig_store(_legacy_panel.SNAP_DIR, _editsig.SIGS_FILE).get(_editsig.sig_key(project, task))
    empties = _editsig.empties_of(entry)
    rooms = _parked.task_rooms(_parked.load_rows(_legacy_panel.SNAP_DIR), project, task) if empties else []
    if not empties or not rooms or str(rooms[-1].get("_cid") or "")[:8] != empties[-1]["cid"]:
        return "", ""
    rows = _gateway.litellm_tiers(_legacy_panel.LITELLM, _legacy_panel.litellm_key())
    lane = _legacy_panel._ladder.retry_lane(empties[-1].get("lane"), _lanes.strong_rung(rows), len(empties))
    usable = {str(r.get("alias") or "") for r in rows if not r.get("costs") and str(r.get("state") or "ok").lower() in ("ok", "slow", "")}
    if not lane or lane not in usable:
        return "", ""
    return lane, "room %s of this task left nothing: one retry on the next rung (%s), never the paid one" % (empties[-1]["cid"], lane)


FINAL_WHY = "final attempt"            # how `attempt_lane`'s answer starts for the one final room (`dispatching.dispatch_task` records it)


def _floor_of(lane, guard):
    """`(floor, category)` the planner published for `lane` (guard.json `lane_floors`), `(None, "")` when none."""
    entry = (((guard or {}).get(_ind.LANE_FLOORS_KEY) or {}).get("lanes") or {}).get(lane) or {}
    try:
        return (float(entry["floor"]), str(entry.get("category") or "overall")) if entry.get("floor") is not None else (None, "")
    except (TypeError, ValueError):
        return None, ""


def final_lane(text, rows, tiers, index=None, guard=None, failed_families=()):
    """`(lane, why)`: the lane of a burned task's ONE final room (`parked.final_state`) - the free agent lane (`independence.AGENT_POOL`, never money or
    the presiding lane: `ladder.routable`, `ladder.lane_is_free`) whose head model is rated highest in the category of the floor of the task's size (the
    lane its file routes it to, else the code lane), and at least that floor. A lane whose head served a model that already failed the task
    (`failed_families`) is taken only when no other clears the floor. ("", why) when none does: the owner's card says so."""
    size_lane = _legacy_panel._ladder.routed_lane(text or "") or _legacy_panel._ladder.DEFAULT_WORK_LANE
    floor, category = _floor_of(size_lane, guard if guard is not None else _ind.load_guard())
    index = index if index is not None else _ind.load_ratings()
    scored = []
    for lane in _ind.AGENT_POOL:
        head = _ind.lane_head(tiers, lane)
        if not head or not _legacy_panel._ladder.routable(lane) or not _legacy_panel._ladder.lane_is_free(tiers, lane):
            continue
        rating = _ind.rating_of(head, index, fields=tuple(dict.fromkeys((category or "overall", "agentic", "overall"))))
        if rating is None or (floor is not None and rating < floor):
            continue
        failed = sorted(_head_ids(head, index) & {str(f) for f in failed_families or () if f})
        scored.append((bool(failed), -rating, _ind.AGENT_POOL.index(lane), lane, head, failed))   # a tie goes to the earlier pool lane (strong before plan)
    if not scored:
        return "", "no free agent lane's head clears the %s floor of the task's size (lane %s, %s)" % (
            category or "rating", size_lane, "%.1f" % floor if floor is not None else "no floor published")
    _failed, rating, _order, lane, head, failed = sorted(scored, key=lambda s: s[:5])[0]
    return lane, "%s: the strongest free lane over the %s floor %s of lane %s - %s, head %s rated %.1f%s" % (
        FINAL_WHY, category or "rating", "%.1f" % floor if floor is not None else "(none published)", size_lane, lane, head, -rating,
        " (its model %s failed the task before: no other lane clears the floor)" % failed[0] if failed else "")


def _head_ids(head, index):
    """The names a lane head is compared with a failed model family by: the family the gateway's own `served` table names it (`gateway.room_served_family`
    asked of the head alone - the very table and rule a failed room's calls were named by, so both sides are one namespace), its rating-index identity
    (`independence.canonical`) and that identity without the index (for a family written when no fresh table was there)."""
    try:
        served = _gateway.room_served_family({head: 1}) if head else ""
    except Exception:                                              # noqa: BLE001 - no table: the spellings below still compare
        served = ""
    return {str(name) for name in (served, _ind.canonical(head, index), _ind.canonical(head, None), head) if name}


def room_failed_task(row, empty=False):
    """True when an ended room of the task FAILED it, so the model that served its calls is no candidate for the task's final room: it left nothing
    (`empty`: `editsig`'s count of this version, or `attempts.dead_end`), the rig cut it short (`attempts.cut_short`: the step limit or the calls
    ceiling), or its outcome is a bad attempt (`outcome.attempt_ended_badly`: partial / blocked / wrong-task, or a done over a red or unmeasured run),
    judged on the head its own runs measured. Not a failure of the model: a merged room, one the operator stopped, an end judged infrastructure's
    (`ladder.STEPS_OUT_SKIPPED`), and a room its own review approved (it has a result, as `ladder.steps_out_credit` reads it)."""
    row = row or {}
    if _mergetruth.is_merged(row) or row.get("operator_stopped") or row.get(_legacy_panel._ladder.STEPS_OUT_SKIPPED) or row.get("review_ok"):
        return False
    if empty or _attempts.dead_end(row) or _attempts.cut_short(row):
        return True
    head = str(row.get("check_head") or row.get("test_head") or "") or None
    return bool(row.get("outcome") and _outcome.attempt_ended_badly(row, head=head))


def task_failed_families(rooms, empties=(), family_of=None):
    """`(families, unnamed)` of a task's rooms: every model family the rooms recorded as failed by the review-fix rotation or a stuck switch
    (`model_failed_families`, own and history: `ladder.fold_history`), and the family that served most of the calls (`served_models`, named by
    `gateway.room_served_family` or `family_of`) of every room that failed the task some other way (`room_failed_task`; `empties`: the cid8s
    `editsig` counted as empty). `unnamed` counts the failed rooms whose record names no served model: they add nothing."""
    family_of = family_of or _gateway.room_served_family
    empty = {str(cid)[:8] for cid in empties or ()}
    families, unnamed = set(), 0
    for row in rooms or []:
        families.update(f for f in _legacy_panel._ladder.fold_history(row).get("model_failed_families") or [] if f)
        if not room_failed_task(row, empty=str(row.get("_cid") or "")[:8] in empty):
            continue
        served = row.get("served_models") if isinstance(row.get("served_models"), dict) else {}
        try:
            family = str(family_of(served) or "") if served else ""
        except Exception:                                          # noqa: BLE001 - an unreadable snapshot names no model: the room adds nothing
            family = ""
        if family:
            families.add(family)
        else:
            unnamed += 1
    return families, unnamed


def final_attempt_lane(project, task, text):
    """`(lane, why)` when the task's one final attempt is due (`parked.final_due`), else ("", ""). No lane over the floor is recorded at once
    (`parked.note_final` with no lane), so the next reading of the task is the owner's card that says so, and the room is not opened.
    The models the task's rooms failed on (`task_failed_families`) are taken last."""
    folder, root = _legacy_panel.SNAP_DIR, _legacy_panel.PROJECTS_ROOT
    rows = _parked.load_rows(folder)
    if not _parked.final_due(rows, folder, root, project, task):
        return "", ""
    tiers = _gateway.litellm_tiers(_legacy_panel.LITELLM, _legacy_panel.litellm_key())
    if not tiers:
        return "", ""                                              # the gateway cannot be read: nothing is decided now
    entry = _editsig.read_sig_store(folder, _editsig.SIGS_FILE).get(_editsig.sig_key(project, task))
    failed, unnamed = task_failed_families(_parked.task_rooms(rows, project, task), [e.get("cid") for e in _editsig.empties_of(entry)])
    lane, why = final_lane(text, rows, tiers, failed_families=failed)
    if unnamed:
        why += "; %d failed room(s) name no served model" % unnamed
    if not lane:
        _parked.note_final(folder, project, task, _parked.task_version(folder, project, task), "", why)
    return lane, why


def attempt_lane_rule(project, task, task_path):
    """(lane, why, rule): what `attempt_lane` answers, and the rule of `rigcore.common.attempts` that raised the lane ("" for none; `attempts.SAME_END` is the
    loop guard - two failed rooms ended on one head with one red run), which the dispatch records on the room it opens (`rigcore.mechtrail`).

    (lane, why) a new room for `task` starts on: `first_rung_lane` (the task file alone), raised to the rung the task's newest
    review-rejected room had reached on its ladder (`ladder.reached_lane`: `model_ladder`/`model_failures` through `pick_lane`) -
    never below it. Only among lanes the gateway serves now and that are not paid (money is never spent by the automatic ladder - only by an explicit switch - and never
    at dispatch); an unreadable record or gateway leaves the task file's answer. 2026-10-10: pie-js-24-s15 and s18 opened every
    attempt on the task file's rung, so a task rejected twice on `code` got a third room on `code`."""
    lane, why = first_rung_lane(task_path)
    rule = ""
    if _legacy_panel._ladder is None or os.environ.get("FIRST_RUNG_OFF"):
        return lane, why, rule
    try:
        try:
            final, final_why = final_attempt_lane(project, task, _fs.read_text(task_path, None, None) or "")
        except Exception as error:                                 # noqa: BLE001 - the final attempt unread: the ladder's own answer below stands
            _legacy_panel.note_action("final attempt not read", "%s/%s" % (project, task), str(error)[:120])
            final, final_why = "", ""
        if final or final_why:
            return final, final_why, rule
        retry, retry_why = empty_retry_lane(project, task)
        if retry:
            return retry, retry_why, rule
        records = _parked.load_rows(_legacy_panel.SNAP_DIR)
        prior = _parked.newest_rejected(records, project, task)
        # what the rejected rooms have in common (`rigcore.common.attempts`), over the rooms made since the brief last changed (`parked.brief_since`)
        found = _parked.attempt_decision(records, project, task, since=_parked.brief_since(_legacy_panel.SNAP_DIR, project, task), root=_legacy_panel.PROJECTS_ROOT)
        rows = _gateway.litellm_tiers(_legacy_panel.LITELLM, _legacy_panel.litellm_key()) if prior else []
        usable = {str(r.get("alias") or "") for r in rows if not r.get("costs") and str(r.get("alias") or "") != _legacy_panel._ladder.LAST_CHANCE_LANE
                  and str(r.get("state") or "ok").lower() in ("ok", "slow", "")}
        raised, raised_why = _legacy_panel._ladder.start_lane(lane, _legacy_panel._ladder.reached_lane(prior, usable), prior) if usable else ("", "")
        if found.get("lane") and found["lane"] in usable and not raised:
            # never the same lane as the room that failed: the evidence names the stronger one, and the brief carries the findings (`carried_findings`)
            raised, raised_why = found["lane"], found["why"]
            rule = str(found.get("rule") or "")
            if found.get("rule") == _attempts.SAME_END:
                _legacy_panel.note_action("loop guard: identical red twice - one rung up", "%s/%s" % (project, task), "%s -> %s" % (found["why"][:160], raised))
    except Exception as error:                                     # noqa: BLE001 - the task file's rung stands
        return lane, "%s (earlier rooms' rung not read: %s)" % (why, str(error)[:80]), ""
    return (raised, raised_why, rule) if raised else (lane, why, "")


def attempt_lane(project, task, task_path):
    """(lane, why): `attempt_lane_rule` without the rule - what a reading of the lane (the dispatch's preview, the budget's question) asks."""
    return attempt_lane_rule(project, task, task_path)[:2]


__all__ = ['FINAL_WHY', 'final_attempt_lane', 'final_lane', 'attempt_lane', 'attempt_lane_rule', 'empty_retry_lane', 'first_rung_lane']
