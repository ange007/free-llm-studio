"""`rigcore.review.watch` - the reviewers that are alive: who they are, their card, and removing one.

A reviewer deliberately has no topic of its own, so the event loop never walks it: `follow_reviewers` shows its tool calls on a card in
the task's topic, `live_reviewer_conversations` and `reviewer_stuck` find the ones that hung, and `retire_reviewer` removes one whose
verdict is already in the task's record."""
from datetime import datetime
import requests

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.backend as _backend
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.text as _text
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.review.tree as _revtree


def is_reviewer(cid):
    """Whether this conversation is a reviewer. We ask the record, and if it is already gone — the conversation's own tags."""
    try:
        if (_records.recall_goal(str(cid)) or {}).get("review_of"):
            return True
    except Exception:                                             # noqa: BLE001
        pass
    try:
        info = _canvas.oh_get("/conversations/" + str(cid)) or {}
        return bool((info.get("tags") or {}).get("reviewof"))
    except Exception:                                             # noqa: BLE001
        return False


def live_reviewer_conversations(limit=30):
    """[(cid, parent_cid, chat_id, thread)] for every reviewer the canvas lists as `error`/`stuck` right
    now - `recover_conversation` only ever acts on those two statuses, so nothing here is spent reading
    events for a reviewer that is simply still working. `chat_id`/`thread` are the *parent's* own
    binding (a real topic, a `room:<cid>` entry, or nothing at all) - a reviewer has no topic of its
    own, but any notice this pass sends belongs where the task itself is already being watched.
    """
    out = []
    try:
        rooms = _canvas.all_conversations(limit) or []          # one page on purpose: a reviewer that just errored or stuck is among the newest, and each listed room costs a lookup
    except Exception as e:                                        # noqa: BLE001
        _common.log("review watch:", "the list could not be read: %s" % str(e)[:100])
        return out
    for room in rooms:
        cid = str(room.get("id") or "")
        if not cid:
            continue
        tags = room.get("tags") if isinstance(room.get("tags"), dict) else {}
        parent = str(tags.get("reviewof") or "")
        if not parent:
            continue
        if str(room.get("execution_status") or "") not in ("error", "stuck"):
            continue
        chat_id, thread = None, None
        try:
            pkey = _records.binding_key_for(parent)
            if pkey:
                chat_id, thread = _text.split_bkey(pkey)
        except Exception:                                        # noqa: BLE001
            pass
        out.append((cid, parent, chat_id, thread))
    return out


def reviewer_stuck(rcid):
    """Whether the reviewer is hung: no events are being added and there is no verdict.

    A hung reviewer looks exactly like a working one — the same `running`, the same data, and not one error in the
    log. So we ask not about the state but about movement: the time of the last event against the clock.
    """
    try:
        target = _canvas.events_target(rcid)
        rows = _canvas.oh_get("/conversations/%s/events/search" % target, limit=1,
                      sort_order="TIMESTAMP_DESC") or {}
        items = rows.get("items") if isinstance(rows, dict) else rows
        if not items:
            return False
        stamp = str((items[0] or {}).get("timestamp") or "")[:19]
        if not stamp:
            return False
        when = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S")
        idle = (datetime.utcnow() - when).total_seconds() / 60.0
        return idle > _config.REVIEW_STALE_MINUTES
    except Exception:                                            # noqa: BLE001
        return False                                             # unknown is not hung


# The label and the key of the reviewer's card. The key differs from the task's, because these are two different
# cards in one topic: "what the task is doing" and "what the one checking it is looking at".
REVIEW_LABEL = _i18n.t("review.reviewer.card_label")


def review_card_key(chat_id, thread, rcid=None):
    """The key of the review card. With the reviewer in the key — because a card keyed on the topic means the next

    reviewer quietly rewrites the previous one's message: nothing new appears in the chat, and the review looks
    like silence. A message of its own for each makes it visible that something new has started.
    """
    tail = (":" + str(rcid)[:8]) if rcid else ""
    return "rev:%s:%s%s" % (chat_id, thread or 0, tail)


def follow_reviewers():
    """Show the reviewers' work in the topics of their tasks.

    A reviewer deliberately has no topic of its own, and the event loop walks only bound conversations — so several
    minutes of a review looked like silence, i.e. like something hung. A card labelled "review" goes into the
    task's topic beside the task's own card.
    """
    shown = 0
    for rcid, row in _records.iter_goals():
        parent = row.get("review_of")
        if not parent:
            continue
        chat_id, thread = _notify.conv_target(parent)
        if chat_id is None:
            continue
        since = row.get("follow_ts")
        try:
            evs = _canvas.fetch_events(rcid, since=since, kinds=["ActionEvent"], limit=40)
        except Exception as e:                                    # noqa: BLE001
            _common.log("review:", "events of %s cannot be read: %s" % (str(rcid)[:8], str(e)[:80]))
            continue
        fresh = _canvas._newer_than(evs, since)
        if not fresh:
            continue
        newest = since
        for ev in fresh:
            stamp = ev.get("timestamp")
            if stamp and (not newest or stamp > newest):
                newest = stamp
        try:
            shown += _notify.transport().tools_apply(review_card_key(chat_id, thread, rcid), chat_id, thread, fresh,
                                 label=REVIEW_LABEL)
        except Exception as e:                                    # noqa: BLE001
            _common.log("review:", "the card was not updated: %s" % str(e)[:80])
        row["follow_ts"] = newest
        _records.save_goal(rcid, row)
    return shown


def retire_reviewer(rcid):
    """Remove a reviewer conversation whose verdict has already been taken.

    The verdict and the findings are in the task's record, the reviewer will say nothing more — what remains is a
    record that is walked over on every pass and a name that looks like unfinished work. We call this only after
    the verdict is saved: deleting earlier would take its text away together with the conversation.
    """
    if not rcid:
        return False
    # We close the card in the task's topic: the next review must start its own trail rather than append to
    # somebody else's.
    try:
        mine = _records.recall_goal(rcid) or {}
        parent = mine.get("review_of")
        packet_path = (mine.get("review_packet") or {}).get("path")
        if packet_path:                  # the review packet written for this reviewer (`review.packet`), read by nobody after it
            import rigcore.review.packet as _packet               # noqa: PLC0415 - `packet` imports `static`, which reaches back here
            _packet.discard_file(packet_path)
        if parent:
            # the reviewer's own tree (`review.tree.ensure` locked it) goes back to the sweep; the task's own tree
            # stays locked for the preview and the merge
            _revtree.release(parent, _records.row_projects(_records.recall_goal(parent) or {}))
            chat_id, thread = _notify.conv_target(parent)
            if chat_id is not None:
                _notify.transport().tools_forget(review_card_key(chat_id, thread))
    except Exception:                                            # noqa: BLE001
        pass
    for path in ("/conversations/%s/goal/stop", "/conversations/%s/pause"):
        try:
            _canvas.oh_post(path % rcid, {})
        except Exception:                                        # noqa: BLE001
            pass
    gone = False
    try:
        resp = requests.delete(_backend.api_base() + "/conversations/" + str(rcid), timeout=60,
                               headers=_canvas.oh_headers())
        gone = resp.status_code < 300
    except Exception as e:                                       # noqa: BLE001
        _common.log("review:", "conversation %s was not deleted: %s" % (str(rcid)[:8], str(e)[:80]))
    if gone:
        try:
            _fs.discard(_records.goal_path(rcid))
        except OSError:
            pass
        _common.log("review:", "conversation %s removed - the verdict is already in the task record" % str(rcid)[:8])
    return gone


__all__ = ['REVIEW_LABEL', 'follow_reviewers', 'is_reviewer', 'live_reviewer_conversations', 'retire_reviewer', 'review_card_key', 'reviewer_stuck']
