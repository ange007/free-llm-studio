"""`rigcore.panel.attemptlane` - the lane a new room for a task starts on: the first rung by the task file's difficulty, the strong rung for
one retry after a room that left nothing, and the rung a review-rejected earlier room had reached - never below it, never a paid lane.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). The rules themselves are
`rigcore.common.ladder`; this reads the gateway's lanes and the task's earlier rooms and asks them."""

import os

import rigcore.common.attempts as _attempts
import rigcore.common.editsig as _editsig
import rigcore.common.filestore as _fs
import rigcore.common.parked as _parked
import rigcore.gateway as _gateway
import rigcore.lanes as _lanes
import rigcore.review.independence as _ind
from rigcore import _legacy_panel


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
        family = str(_ind.canonical(head, index) or head)
        scored.append((family in set(failed_families or ()), -rating, _ind.AGENT_POOL.index(lane), lane, head))   # a tie goes to the earlier pool lane (strong before plan)
    if not scored:
        return "", "no free agent lane's head clears the %s floor of the task's size (lane %s, %s)" % (
            category or "rating", size_lane, "%.1f" % floor if floor is not None else "no floor published")
    failed, rating, _order, lane, head = sorted(scored)[0]
    return lane, "%s: the strongest free lane over the %s floor %s of lane %s - %s, head %s rated %.1f%s" % (
        FINAL_WHY, category or "rating", "%.1f" % floor if floor is not None else "(none published)", size_lane, lane, head, -rating,
        " (its model failed the task before: no other lane clears the floor)" if failed else "")


def final_attempt_lane(project, task, text):
    """`(lane, why)` when the task's one final attempt is due (`parked.final_due`), else ("", ""). No lane over the floor is recorded at once
    (`parked.note_final` with no lane), so the next reading of the task is the owner's card that says so, and the room is not opened."""
    folder, root = _legacy_panel.SNAP_DIR, _legacy_panel.PROJECTS_ROOT
    rows = _parked.load_rows(folder)
    if not _parked.final_due(rows, folder, root, project, task):
        return "", ""
    tiers = _gateway.litellm_tiers(_legacy_panel.LITELLM, _legacy_panel.litellm_key())
    if not tiers:
        return "", ""                                              # the gateway cannot be read: nothing is decided now
    failed = set()
    for row in _parked.task_rooms(rows, project, task):
        failed.update(_legacy_panel._ladder.fold_history(row).get("model_failed_families") or [])
    lane, why = final_lane(text, rows, tiers, failed_families=failed)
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
