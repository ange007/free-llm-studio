"""`rigcore.common.refusal` - what KIND of refusal a merge refusal is, so only the one a person decides reaches the owner.

Pure rules, no I/O (HOST_SAFE). A room whose work is green and approved can still be refused a merge. Most refusals are not the owner's:

    red             the run, the validate gate or the task's own check is red: the room's to fix (a fix round, then the next rung)
    review_stale    the review approved another head than the branch has now: the rig reviews again by itself
    rig_unmeasured  the rig could not read the head, the owner's tree or the run: a notice on the card, measured again
    merge_refused_other  everything else (junk the rig cannot clean, overlap with the owner's uncommitted work, a consumer check
                    that stays unverified, a runaway cap, an owner stop): a person decides
    none            the published refusal was answered on other inputs than the record holds now (`mergecode.published_stale`, setting
                    `gate.on_read`): it is history, the bridge asks the gate again - nobody is shown the old answer

`refusal_gate(row, head)` answers one of those from the goal record's own fields and the gate's CODE (`merge_code`, `common.mergecode`), never
from the `merge_why` sentence: that is a human line in the language in effect (2026-11-03: the sentence table it used to match called a green,
strongly approved room "red" for a quote refusal whose problem was gone). A code that does not name the kind (`blocked`, `other`, a record
published before codes) is read through the run and validate fields.
"""
import rigcore.common.mergecode as _code
import rigcore.common.reviewstrength as _reviewstrength

_RED, _STALE, _UNMEASURED, _OTHER, _NONE = "red", "review_stale", "rig_unmeasured", "merge_refused_other", "none"   # the strings of `rigcore.common.cause`
_SECOND = "second_review"      # a weak approval whose second review is running or about to be asked (`common.reviewstrength.waiting_for_second`)

# The kind a gate code names. `BY_FIELDS` do not name one: they are read through the record's run and validate fields (a red run is the room's,
# whatever else refused). Every other code (`outside`, `owner_tree`) is the owner's.
KIND_OF_CODE = {_code.RED: _RED, _code.NO_RUN: _UNMEASURED, _code.UNMEASURED: _UNMEASURED, _code.REVIEW_STALE: _STALE}
BY_FIELDS = (_code.BLOCKED, _code.OTHER, _code.NEEDS_REVIEW, _code.WEAK_APPROVAL, _code.CONSUMER, "")


def dropped_approval(row):
    """The head of an approval the rig dropped because the branch moved (`review_ok_dropped`), or "" when the record is not that shape.

    owner 2026-11-20: review_ok False + `review_ok_dropped` + a verdict that is not a request for changes (not changes / diagnosis / none) +
    no overrule. Such an approval is the rig's to ask again (`review_stale`), never an owner card. Pure."""
    row = row or {}
    if row.get("review_ok") or row.get("review_overruled"):
        return ""
    if str(row.get("review_verdict") or "") in ("changes", "diagnosis", "none"):
        return ""
    return str(row.get("review_ok_dropped") or "")


def refusal_gate(row, head=""):
    """`red | review_stale | rig_unmeasured | merge_refused_other | second_review | none` for a record whose merge was refused while its review is ok.

    `head`: the branch head the caller knows now ("" when it does not). Order: an approval bound to another head is stale (a field); a weak
    approval whose second review is due is the rig's wait; a refusal whose inputs moved is `none` (`mergecode.published_stale`); then the code."""
    row = row or {}
    bound = str(row.get("review_ok_head") or "")
    if head and bound and bound != head and row.get("review_ok") and not row.get("review_overruled"):
        return _STALE
    dropped = dropped_approval(row)
    if head and dropped and dropped != head:        # owner 2026-11-20: a dropped approval on a moved head is the same stale approval (records published before the fix say needs_review)
        return _STALE
    if _reviewstrength.waiting_for_second(row):         # a weak ok whose second review is asked (or will be, the moment it can start): the rig's wait, nobody is asked
        return _SECOND
    if _code.published_stale(row):
        return _NONE
    code = str(row.get("merge_code") or "")
    if code in KIND_OF_CODE:
        return KIND_OF_CODE[code]
    if code not in BY_FIELDS:
        return _OTHER
    expected_red = row.get("check_expect") == "runs" and row.get("check_green") is True
    if (row.get("validate_ok") is False and not row.get("validate_overruled")) or (row.get("test_green") is False and not expected_red):
        return _RED
    return _OTHER


__all__ = ["BY_FIELDS", "KIND_OF_CODE", "dropped_approval", "refusal_gate"]
