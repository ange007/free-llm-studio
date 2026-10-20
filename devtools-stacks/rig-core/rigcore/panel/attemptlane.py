"""`rigcore.panel.attemptlane` - the lane a new room for a task starts on: the first rung by the task file's difficulty, the strong rung for
one retry after a room that left nothing, and the rung a review-rejected earlier room had reached - never below it, never a paid lane.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). The rules themselves are
`rigcore.common.ladder`; this reads the gateway's lanes and the task's earlier rooms and asks them."""

import os

import rigcore.common.editsig as _editsig
import rigcore.common.filestore as _fs
import rigcore.common.parked as _parked
import rigcore.gateway as _gateway
import rigcore.lanes as _lanes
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
    usable = {str(r.get("alias") or "") for r in rows if not r.get("paid") and str(r.get("state") or "ok").lower() in ("ok", "slow", "")}
    if not lane or lane not in usable:
        return "", ""
    return lane, "room %s of this task left nothing: one retry on the next rung (%s), never the paid one" % (empties[-1]["cid"], lane)


def attempt_lane(project, task, task_path):
    """(lane, why) a new room for `task` starts on: `first_rung_lane` (the task file alone), raised to the rung the task's newest
    review-rejected room had reached on its ladder (`ladder.reached_lane`: `model_ladder`/`model_failures` through `pick_lane`) -
    never below it. Only among lanes the gateway serves now and that are not paid (money is never spent by the automatic ladder - only by an explicit switch - and never
    at dispatch); an unreadable record or gateway leaves the task file's answer. 2026-10-10: pie-js-24-s15 and s18 opened every
    attempt on the task file's rung, so a task rejected twice on `code` got a third room on `code`."""
    lane, why = first_rung_lane(task_path)
    if _legacy_panel._ladder is None or os.environ.get("FIRST_RUNG_OFF"):
        return lane, why
    try:
        retry, retry_why = empty_retry_lane(project, task)
        if retry:
            return retry, retry_why
        records = _parked.load_rows(_legacy_panel.SNAP_DIR)
        prior = _parked.newest_rejected(records, project, task)
        # what the rejected rooms have in common (`rigcore.common.attempts`), over the rooms made since the owner's `cleared_on`
        found = _parked.attempt_decision(records, project, task, since=_parked.cleared_since(_legacy_panel.SNAP_DIR, _legacy_panel.PROJECTS_ROOT, project, task), root=_legacy_panel.PROJECTS_ROOT)
        rows = _gateway.litellm_tiers(_legacy_panel.LITELLM, _legacy_panel.litellm_key()) if prior else []
        usable = {str(r.get("alias") or "") for r in rows if not r.get("paid") and str(r.get("alias") or "") != _legacy_panel._ladder.LAST_CHANCE_LANE
                  and str(r.get("state") or "ok").lower() in ("ok", "slow", "")}
        raised, raised_why = _legacy_panel._ladder.start_lane(lane, _legacy_panel._ladder.reached_lane(prior, usable), prior) if usable else ("", "")
        if found.get("lane") and found["lane"] in usable and not raised:
            # never the same lane as the room that failed: the evidence names the stronger one, and the brief carries the findings (`carried_findings`)
            raised, raised_why = found["lane"], found["why"]
    except Exception as error:                                     # noqa: BLE001 - the task file's rung stands
        return lane, "%s (earlier rooms' rung not read: %s)" % (why, str(error)[:80])
    return (raised, raised_why) if raised else (lane, why)


__all__ = ['attempt_lane', 'empty_retry_lane', 'first_rung_lane']
