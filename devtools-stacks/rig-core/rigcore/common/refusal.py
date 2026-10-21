"""`rigcore.common.refusal` - what KIND of refusal a merge refusal is, so only the one a person decides reaches the owner.

Pure rules, no I/O (HOST_SAFE). A room whose work is green and approved can still be refused a merge. Most refusals are not the owner's:

    red             the run, the validate gate or the task's own check is red: the room's to fix (a fix round, then the next rung)
    review_stale    the review approved another head than the branch has now: the rig reviews again by itself
    rig_unmeasured  the rig could not read the head or the run: a notice on the card, measured again
    merge_refused_other  everything else (junk the rig cannot clean, overlap with the owner's uncommitted work, a consumer check
                    that stays unverified, a runaway cap, an owner stop): a person decides

`refusal_gate(row, head)` answers one of those four. The goal record's own fields come first (`review_ok_head` against the branch head
the caller knows); the `merge_why` sentence is a human line written in Ukrainian by `rigcore.merge.policy`, so where only the sentence
exists it is matched against `REFUSAL_TABLE` - the ONE place those patterns live. The patterns are written as unicode escapes so this
file stays ASCII; the comment on each says what the sentence reads.
"""
import re

import rigcore.common.reviewstrength as _reviewstrength

_RED, _STALE, _UNMEASURED, _OTHER = "red", "review_stale", "rig_unmeasured", "merge_refused_other"   # the strings of `rigcore.common.cause`
_SECOND = "second_review"      # a weak approval whose second review is running or about to be asked (`common.reviewstrength.waiting_for_second`)

# (gate, pattern, what the sentence reads). First match wins: the more specific kinds come before the generic ones.
REFUSAL_TABLE = (
    # "the head of the branch could not be read - the review approval cannot be verified"
    (_UNMEASURED, re.compile(r"\u0433\u043e\u043b\u043e\u0432\u0443 \u0433\u0456\u043b\u043a\u0438 \u043d\u0435 \u043f\u0440\u043e\u0447\u0438\u0442\u0430\u0432"),
     "unread head"),
    # "the review approved head X, but the branch is now at Y - a new review is needed"
    (_STALE, re.compile(r"\u043f\u043e\u0442\u0440\u0456\u0431\u043d\u0435 \u043d\u043e\u0432\u0435 \u0440\u0435\u0432['\u2019]\u044e"),
     "approved head is not the branch head"),
    # "the room said done, but <the run is red / never reached the package>"
    (_RED, re.compile(r"done, \u0430\u043b\u0435 "), "done claimed over a bad run"),
    # "the last run is red"
    (_RED, re.compile(r"\u043e\u0441\u0442\u0430\u043d\u043d\u0456\u0439 \u043f\u0440\u043e\u0433\u0456\u043d \u0447\u0435\u0440\u0432\u043e\u043d\u0438\u0439"), "red run"),
    # "validate: N ok, M FAIL (files)" and "validate: has errors"
    (_RED, re.compile(r"validate: (\d+ ok, \d+ FAIL|\u043c\u0430\u0454 \u043f\u043e\u043c\u0438\u043b\u043a\u0438)"), "validate gate red"),
    # what a person decides: "junk in the branch", "the merge touches files you changed and did not commit", a consumer check that stays unverified
    (_OTHER, re.compile(r"\u0443 \u0433\u0456\u043b\u0446\u0456 \u0441\u043c\u0456\u0442\u0442\u044f|\u0437\u043b\u0438\u0442\u0442\u044f \u0442\u043e\u0440\u043a\u0430\u0454\u0442\u044c\u0441\u044f \u0444\u0430\u0439\u043b\u0456\u0432|unverified"), "owner's call"),
    # "did not check the overlap" (a connection error reading the owner's tree: not a verdict)
    (_UNMEASURED, re.compile(r"\u043d\u0435 \u043f\u0435\u0440\u0435\u0432\u0456\u0440\u0438\u0432 \u043f\u0435\u0440\u0435\u0442\u0438\u043d"), "overlap not measured"),
    # "no green run is recorded" / "no measured run on this head"
    (_UNMEASURED, re.compile(r"\u0437\u0435\u043b\u0435\u043d\u043e\u0433\u043e \u043f\u0440\u043e\u0433\u043e\u043d\u0443 \u043d\u0435 \u0437\u0430\u0444\u0456\u043a\u0441\u043e\u0432\u0430\u043d\u043e|"
                                r"\u043d\u0435\u043c\u0430\u0454 \u0432\u0438\u043c\u0456\u0440\u044f\u043d\u043e\u0433\u043e \u043f\u0440\u043e\u0433\u043e\u043d\u0443"), "run not measured"),
)


def refusal_text_gate(why):
    """The gate `REFUSAL_TABLE` reads in a `merge_why` sentence, or "" when no pattern matches."""
    text = str(why or "")
    for gate, pattern, _what in REFUSAL_TABLE:
        if pattern.search(text):
            return gate
    return ""


def refusal_gate(row, head=""):
    """`red | review_stale | rig_unmeasured | merge_refused_other` for a record whose merge was refused while its review is ok.

    `head`: the branch head the caller knows now ("" when it does not). Order: an approval bound to another head is stale (a field);
    the sentence, by `REFUSAL_TABLE`; then the run and validate fields when the sentence names nothing; else a person decides."""
    row = row or {}
    bound = str(row.get("review_ok_head") or "")
    if head and bound and bound != head and row.get("review_ok") and not row.get("review_overruled"):
        return _STALE
    if _reviewstrength.waiting_for_second(row):         # a weak ok whose second review is asked (or will be, the moment it can start): the rig's wait, nobody is asked
        return _SECOND
    named = refusal_text_gate(row.get("merge_why"))
    if named:
        return named
    expected_red = row.get("check_expect") == "runs" and row.get("check_green") is True
    if (row.get("validate_ok") is False and not row.get("validate_overruled")) or (row.get("test_green") is False and not expected_red):
        return _RED
    return _OTHER


__all__ = ["REFUSAL_TABLE", "refusal_gate", "refusal_text_gate"]
