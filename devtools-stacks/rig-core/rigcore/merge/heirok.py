"""`rigcore.merge.heirok` - whose approval an heir's `review_ok` is, and whether its lineage rejected the code it would merge. Host-safe, no model.

An approval is the review's word about ONE head (`review_ok_head`, `policy.review_approval_stale`). An heir is made from another room and is
carried that room's record (`handover.CARRY_KEYS`: its findings, rounds, `review_head`), so a `review_ok` on the heir's record is not
necessarily the heir's own: pie-js-40 (2026-10-18) merged a head whose predecessor's review had returned a blocker that was still in the code,
over a `review_ok: true` (rig-review-2026-10-19-an-heir-carries-review-ok-over-code-its-predecessor-rejected). The rule, for an heir:

* a review of its OWN (a round recorded after it was made, `parked.has_own_review`) that approved exactly the head being merged counts, whatever
  its predecessors said: it is the newest word on that head;
* otherwise a head - or a tree, for a rebase or an amend that moves the head and leaves the work as it was - that any room of the lineage
  (`roomtask.lineage`, the walk the task uses) had rejected is refused until a review of the heir passes it;
* otherwise an approval bound to exactly this head stands, and one bound to no head at all (nothing says what it judged) is refused.

A room that is not an heir, an owner's overrule, and an approval of another head (that is `review_approval_stale`'s) are not judged here.
"""
import rigcore.common.i18n as _i18n
import rigcore.common.parked as _parked
from rigcore import git as _git
from rigcore import records as _records
from rigcore import roomtask as _roomtask


def rejected_heads(rooms):
    """`{head: room id}` for the heads a review of one of `rooms` (`(id, record)` pairs, nearest first) rejected: the head of its last
    `changes`/`diagnosis` verdict and its `review_head` (the head a rejection was recorded at, kept after a later approval of another head).
    A `review_head` that a void round only parked (`review_stop`) was judged by nobody and is not a rejection."""
    out = {}
    for room, record in rooms:
        stop = str(record.get("review_stop") or "")
        heads = [record.get("review_head")]
        if str(record.get("review_verdict") or "") in _parked.REJECTED_VERDICTS:
            heads.append(record.get("review_last_head"))
        for head in heads:
            head = str(head or "")
            if head and head != "-" and head != stop:
                out.setdefault(head, room)
    return out


def _rejection(cid, row, head, rejected):
    """The refusal text when `head` or its tree is one of `rejected` (`rejected_heads`), else ""."""
    named = {"room": str(cid)[:8], "head": head[:8]}
    if head in rejected:
        return _i18n.t("merge.heir_rejected_head", parent=str(rejected[head])[:8], **named)
    project = (_records.row_projects(row) or [None])[0]
    tree = _git.commit_tree(project, head) if rejected else None
    for sha, room in rejected.items():
        if tree and _git.commit_tree(project, sha) == tree:
            return _i18n.t("merge.heir_rejected_tree", parent=str(room)[:8], rejected=sha[:8], **named)
    return ""


def approval_refusal(cid, row):
    """Why an heir's `review_ok` does not count for the head of its branch (the one being merged), or "". See the module text. `row` is the
    room's record; the reason names the room, the room that rejected and the head, in the language in effect. The branch head is read here,
    and only for an heir that holds an approval: any other room costs nothing. A head that cannot be read is judged by
    `policy.review_approval_stale`, not here."""
    row = row or {}
    if not row.get("review_ok") or row.get("review_overruled") or not row.get("inherit_of"):
        return ""
    try:
        head = str(_git.branch_head(cid, (_records.row_projects(row) or [None])[0]) or "")
    except Exception:                                            # noqa: BLE001
        head = ""
    bound = str(row.get("review_ok_head") or "")
    own = _parked.has_own_review(row)
    if not head or (own and bound == head):
        return ""
    parent = str(row["inherit_of"])
    why = _rejection(cid, row, head, rejected_heads([(parent, row)] + list(_roomtask.lineage(cid, row))[1:]))
    if not why and not bound and not own:
        why = _i18n.t("merge.heir_ok_carried", room=str(cid)[:8], parent=parent[:8], head=head[:8])
    return why


__all__ = ["approval_refusal", "rejected_heads"]
