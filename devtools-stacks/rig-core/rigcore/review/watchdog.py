"""`rigcore.review.watchdog` - a reviewer that cannot move forward gets one retry, then is dropped.

`reviewer_watchdog` walks the `review_of` records: it answers a reviewer's own confirmation prompt, nudges a stuck one once, and
after the retry removes it and starts another on a different lane."""
import time

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.places as _places
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.review.lifecycle as _lifecycle
import rigcore.review.start as _revstart
import rigcore.review.spent as _revspent
import rigcore.review.verdict as _revverdict
import rigcore.review.watch as _revwatch


def _keep_last_test(parent, rcid, row):
    """Before a hung reviewer is removed: its last test run goes to the next one's brief (`review.spent`). Never an error."""
    try:
        _revspent.remember_last_test(parent, rcid, row.get("review_read_head"))
    except Exception as e:                                        # noqa: BLE001
        _common.log("review:", "%s: its last test run was not kept: %s" % (str(rcid)[:8], str(e)[:100]))


def reviewer_watchdog():
    """Retry once, then drop, a reviewer that cannot move forward.

    Measured live (room c102587d, review_of ea78bf37): a fresh reviewer reaches `running` and takes real
    turns, then a gateway hiccup the canvas itself marks `retryable` leaves it at `execution_status:
    error` forever - `reviewer_verdict()` only calls `finished` terminal, so nothing ever retries or
    retires it, and the parent's `review_cid` stays set, refusing every later `reviewer` press. This walks
    the same `review_of` records `collect_reviewer_verdicts` walks and gives a stuck reviewer one more
    try before giving up on it.
    """
    acted = 0
    for rcid, row in _records.iter_goals():
        parent = row.get("review_of")
        if not parent or row.get("verdict_taken"):
            continue
        try:
            status = (_canvas.oh_get("/conversations/" + rcid) or {}).get("execution_status")
        except Exception as e:                                    # noqa: BLE001
            _common.log("review:", "%s: the state cannot be read: %s" % (str(rcid)[:8], str(e)[:80]))
            continue
        if status == "waiting_for_confirmation":
            # A reviewer is not in the bridge's per-room loop, so its prompt never reached auto_confirm: d6005d4e held
            # @foundation's one place for 3 h on an unanswered `cp -r node_modules` (2026-10-17). Same rule as a room.
            try:
                note = _canvas.auto_confirm(rcid)
            except Exception as e:                                # noqa: BLE001
                _common.log("review:", "%s: auto-confirm: %s" % (str(rcid)[:8], str(e)[:100]))
                note = ""
            if note:
                _common.log("review:", "%s: %s" % (str(rcid)[:8], note[:160]))
                acted += 1
            continue
        if status not in ("error", "idle", "stuck"):
            if row.get("reviewer_stuck_since"):
                row.pop("reviewer_stuck_since", None)
                row.pop("reviewer_retried", None)
                _records.save_goal(rcid, row)
            continue
        now = time.time()
        stuck_since = row.get("reviewer_stuck_since")
        if not stuck_since:
            row["reviewer_stuck_since"] = now
            _records.save_goal(rcid, row)
            continue
        if (now - float(stuck_since)) / 60.0 < _config.REVIEWER_STUCK_GRACE_MINUTES:
            continue
        if not row.get("reviewer_retried"):
            if _places.operator_stopped(row) or not _revverdict.nudge_has_place(rcid):
                continue                                          # stopped by the operator, or no lane: not woken now
            try:
                _canvas.send_message(rcid, _i18n.tr("reviewer_retry_nudge"))
                row["reviewer_retried"] = now
                row["reviewer_stuck_since"] = now                  # a fresh window for the retry itself
                _records.save_goal(rcid, row)
                _common.log("review:", "%s: %s with no movement for %d min - one retry"
                    % (str(rcid)[:8], status, _config.REVIEWER_STUCK_GRACE_MINUTES))
                acted += 1
            except Exception as e:                                # noqa: BLE001
                _common.log("review:", "%s: the retry did not go: %s" % (str(rcid)[:8], str(e)[:100]))
            continue
        _keep_last_test(parent, rcid, row)
        gone = _revwatch.retire_reviewer(rcid)
        # Unlink it from the parent, skip its lane, and (once per review round) retry on another lane.
        retry = _lifecycle.release_stuck(parent, row)
        prow = _records.recall_goal(parent) or {}
        again = _revstart.start_reviewer(parent, _records.row_projects(prow), prow.get("branch"), prow.get("title")) \
            if retry and prow.get("branch") else None
        if again:
            _records.update_goal(parent, lambda fresh: fresh.__setitem__("review_cid", str(again)) or fresh)
        try:
            _notify.card_note(parent, _i18n.t("review.reviewer.reviewer_hung", rcid=str(rcid)[:8], status=status,
                              tail=_i18n.t("review.reviewer.reviewer_hung_new", new=str(again)[:8]) if again else
                              _i18n.t("review.reviewer.reviewer_hung_retry")))
        except Exception as e:                                    # noqa: BLE001
            _common.log("review:", "%s: could not warn the card: %s" % (str(rcid)[:8], str(e)[:100]))
        _common.log("review:", "%s: %s after the retry - removed (%s), new reviewer: %s"
                    % (str(rcid)[:8], status, gone, str(again)[:8] if again else "no"))
        acted += 1
    return acted


__all__ = ['reviewer_watchdog']
