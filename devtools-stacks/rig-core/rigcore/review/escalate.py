"""`rigcore.review.escalate` - one last fix round on a stronger implementer lane.

Fires once, after the review fix rounds are spent and the run is still red or the preview build failed (`escalate_implementer`), on a
rung of the escalation ladder (`escalation_lane` for the one-off push of the gave-up-early sweep)."""
from rigcore import common as _common
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.ladder as _ladder
import rigcore.common.prompts as _prompts
from rigcore import findings as _findings
from rigcore import gateway as _gateway
from rigcore import lanes as _lanes
from rigcore import notify as _notify
from rigcore import records as _records
from rigcore import room as _room
import rigcore.review.fixround as _revfixround


# The lane an escalated fix round runs on: a rung of the one escalation ladder (`rigcore.common.ladder`), through `switch_and_verify`,
# which does the actual switch and confirms it took.
def escalation_lane(tiers=None):
    """The stronger implementer lane a one-off escalation runs on (the gave-up-early push): the free rung of the ladder - `strong` (else
    `reasoning` on a gateway without it). Never a pay-as-you-go lane: the ladder has none. `reasoning` is the answer when `strong` is not usable, since a lane this function
    cannot see on the gateway is not a reason to refuse escalating altogether. The fix rounds do not use this: they follow the ladder in
    `lanes.rotate_worker`."""
    rows = tiers if tiers is not None else _gateway.litellm_tiers()
    rungs = [_lanes.strong_rung(rows)]
    usable = _lanes.usable_worker_lanes(rows, rungs)
    return next((lane for lane in rungs if lane in usable), _ladder.LEGACY_STRONG)


def preview_build_failed(cid):
    """Whether this room's own preview build is currently in the `failed` state - `card_build_preview`'s
    own `preview_result()` outcome, read off the card rather than the goal row (the preview lives on
    the card store, not in `recall_goal`)."""
    try:
        pv = _records.card_load(cid).get("preview") or {}
    except Exception:                                            # noqa: BLE001
        return False
    return pv.get("state") == "failed"


def escalate_implementer(cid, prow=None):
    """One more fix round, once, on a stronger implementer lane - kontrl-tariff-34: the implementer
    could not fix its own test on its own lane, and more rounds on the *same* lane never would. Fires
    only once `auto_fix_rounds` is already spent (`AUTO_FIX_ROUNDS_MAX`) and the run is still red
    (`test_green is False`) or the preview build failed - never on a merely-unmeasured run, which is
    not the same claim as red. Returns True when the escalated round was actually sent; records
    `escalated: true` and the lane it used either way it is called again, so it never fires twice for
    the same task.
    """
    prow = prow if prow is not None else (_records.recall_goal(cid) or {})
    if prow.get("escalated") or prow.get("task_parked"):
        return False
    if not _fixbudget.spent(prow):
        return False
    red = prow.get("test_green") is False
    build_failed = preview_build_failed(cid)
    if not (red or build_failed):
        return False
    branch = prow.get("branch")
    if not branch:
        return False
    if not _revfixround.has_place(cid, prow):
        return False
    status, lane = _lanes.rotate_worker(cid, prow, _fixbudget.review_rounds(prow))
    if status in (_ladder.RUNG_SPLIT, _ladder.RUNG_PARK):
        _lanes.end_ladder(cid, prow, status)
        _common.log("escalation:", "%s: the ladder is exhausted (%s) - no round" % (str(cid)[:8], status))
        return False
    if status == "wait":
        return False
    wanted = ""
    if status == "switch_failed":     # the room cannot change model: a clean-round heir on that lane, else the room's own
        _common.log("escalation:", "%s: switching to %s failed - a clean round on it, otherwise the current tier"
                    % (str(cid)[:8], lane))
        wanted, status, lane = lane, "stay", ""
    lane = lane or str(_room.conversation_model(cid) or "")
    reasons = []
    if red:
        reasons.append("the run is red: %s" % (_findings.clean_test_line(prow.get("test_line")) or "no details"))
    if build_failed:
        reasons.append("the preview did not build")
    items = []
    if red:
        items.append("The run is red: %s. Make it green."
                     % (_findings.clean_test_line(prow.get("test_line")) or "no details"))
    if build_failed:
        items.append("The preview build failed. Make it build.")
    # The room is told only what to fix; that this is the last automatic round is the person's fact (card note).
    note = _prompts.numbered(items)
    heir = _hooks.request_clean_round(cid, note, status == "switched" or bool(wanted),
                                      wanted or (lane if status == "switched" else ""))
    if heir and wanted:
        lane = wanted
    where = heir or cid
    if not heir and ((_records.recall_goal(cid) or {}).get("task_parked") or not _room.deliver_review(cid, branch, note)):   # parked: the owner's turn, not a restart
        return False
    fresh = _records.recall_goal(where) or prow
    rounds_now = _fixbudget.bump(fresh)              # before the history entry, see `auto_fix_round`
    fresh["escalated"] = True
    fresh["escalated_lane"] = lane
    model_now = str(_room.conversation_model(where) or "") or None
    hist = list(fresh.get("fix_rounds_history") or [])
    hist.append(_revfixround.round_entry(cid, prow, rounds_now, lane, model_now, heir))
    fresh["fix_rounds_history"] = hist[-5:]
    _records.save_goal(where, fresh)
    if heir:
        _common.log("escalation:", "%s: last round in clean room %s on %s" % (str(cid)[:8], str(heir)[:8], lane))
        return True
    try:
        _notify.card_note(cid, _i18n.t("review.reviewer.escalation_note", lane=lane, model=model_now or "?"))
    except Exception:                                            # noqa: BLE001
        pass
    _common.log("escalation:", "%s: last round on %s (%s)" % (str(cid)[:8], lane, "; ".join(reasons) or "?"))
    return True


__all__ = ['escalate_implementer', 'escalation_lane', 'preview_build_failed']
