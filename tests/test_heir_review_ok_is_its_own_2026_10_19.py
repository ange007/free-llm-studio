"""rig-review-2026-10-19-an-heir-carries-review-ok-over-code-its-predecessor-rejected.

pie-js-40, 2026-10-18: the merge gate of the heir 6a396b94 said `review_ok: true` over a head whose predecessor's review (a4094f83, round 1)
had returned a blocker that was still in the merged code. An heir is CARRIED its predecessor's record (`handover.CARRY_KEYS`), so what its
`review_ok` says is not necessarily its own review's. `rigcore.merge.heirok` (read by `merge_gate`) decides, for an heir:

* a review of its own that approved exactly the head being merged counts, whatever the lineage said before;
* otherwise a head or a tree that a room of the lineage rejected is refused, with a reason that names the head and the room, in uk and en;
* otherwise an approval bound to exactly this head stands, and one bound to no head is refused;
* a room that is no heir, and an owner's overrule, are as they were.
"""
import calendar
import re
import time

import pytest
import rigcore.common.mergecode as mergecode

ANCESTOR = "a4094f83-ab11-402a-b2f5-b56ac2e82d82"
HEIR = "6a396b94-1902-498d-8cb5-14643001f722"
REJECTED = "f43716b0332c845f955a0f33a5df982746db06d3"        # what the predecessor's round 1 rejected
OTHER = "457af4b241dba5a0e30f48b06fa3fe8b76e0cd7f"           # a head the heir moved the branch to
MADE = "2026-10-17T23:25:17.000000Z"                          # when the heir was made
BEFORE, AFTER = calendar.timegm(time.strptime("2026-10-17T20:00:00", "%Y-%m-%dT%H:%M:%S")), \
    calendar.timegm(time.strptime("2026-10-18T01:00:00", "%Y-%m-%dT%H:%M:%S"))
FINDING = {"severity": "major", "where": "packages/x/annotate-object.ts:225", "what": "infinite-line distance"}


def _ancestor(m, **extra):
    row = {"objective": "x", "projects": ["demo-project"], "branch": "task/demo-branch", "task": "demo-a-task",
           "review_rounds": 1, "review_verdict": "changes", "review_ok": False, "review_head": REJECTED, "review_last_head": REJECTED,
           "review_findings": [FINDING],
           "review_rounds_history": [{"round": 1, "verdict": "changes", "findings": [FINDING], "at": BEFORE}]}
    row.update(extra)
    m.save_goal(ANCESTOR, row)


def _heir(m, own_review=False, **extra):
    """The heir's record: carried the predecessor's rounds and `review_head`; with `own_review` also a round of its own, after it was made."""
    history = [{"round": 1, "verdict": "changes", "findings": [FINDING], "at": BEFORE}]
    if own_review:
        history.append({"round": 2, "verdict": "ok", "findings": [], "at": AFTER})
    row = {"objective": "x", "projects": ["demo-project"], "branch": "task/demo-branch", "task": "demo-a-task", "inherit_of": ANCESTOR,
           "task_of": ANCESTOR, "created": MADE, "review_ok": True, "review_rounds": len(history), "review_head": REJECTED,
           "review_rounds_history": history}
    row.update(extra)
    m.save_goal(HEIR, row)


def _gate(m, head):
    """The gate with every other condition standing aside (a docs-only diff, no overlap): what is left is the review's word."""
    m.branch_head = lambda cid, project: head
    m.diff_is_docs_only = lambda projects, branch: True
    m.owner_merge_overlap = lambda projects, branch: (True, "no overlap")
    return m.merge_allowed(HEIR)


# ---------------------------------------------------------------------------------------------------- an heir of a rejected head is refused
def test_an_approval_carried_over_the_head_its_predecessor_rejected_is_refused(bridge):
    m = bridge.module
    _ancestor(m)
    _heir(m, review_ok_head=REJECTED)                        # carried: the heir never reviewed anything itself
    allowed, why = _gate(m, REJECTED)
    assert allowed is False
    assert REJECTED[:8] in why and ANCESTOR[:8] in why and HEIR[:8] in why, why


def test_an_approval_carried_to_another_head_is_refused_too(bridge):
    """The acceptance case: the heir's record carries `review_ok` and `review_head`, the branch is on a different head, no review of the
    heir has judged it. Bound to the predecessor's head it is stale; bound to nothing it is refused as carried."""
    m = bridge.module
    _ancestor(m)
    _heir(m, review_ok_head=REJECTED)
    allowed, why = _gate(m, OTHER)
    assert allowed is False and "нове рев'ю" in why                       # `review_approval_stale`, as before
    _heir(m)                                                              # bound to no head at all
    allowed, why = _gate(m, OTHER)
    assert allowed is False and HEIR[:8] in why and ANCESTOR[:8] in why and OTHER[:8] in why, why


def test_the_same_code_under_another_commit_is_the_same_rejection(bridge, monkeypatch):
    """A rebase or an amend moves the head and leaves the work: the tree is what the review judged."""
    m = bridge.module
    _ancestor(m)
    _heir(m, own_review=True)                                             # an own review, bound to no head (a record from before the binding)
    import rigcore.git as rigit                                            # after the bridge fixture: the test's own copy of the package
    trees = {REJECTED: "tree-one", OTHER: "tree-one"}
    monkeypatch.setattr(rigit, "commit_tree", lambda project, sha: trees.get(sha))
    allowed, why = _gate(m, OTHER)
    assert allowed is False and REJECTED[:8] in why and OTHER[:8] in why and ANCESTOR[:8] in why, why
    trees[OTHER] = "tree-two"                                             # different code: nothing was rejected about it
    assert _gate(m, OTHER)[0] is True


def test_a_rejection_further_up_the_lineage_blocks_too(bridge):
    m = bridge.module
    grandparent = "a0a0a0a0-0000-0000-0000-000000000000"
    m.save_goal(grandparent, {"projects": ["demo-project"], "review_verdict": "changes", "review_last_head": REJECTED})
    _ancestor(m, review_verdict=None, review_head=None, review_last_head=None, inherit_of=grandparent)
    _heir(m, review_head=None, review_ok_head=REJECTED)
    allowed, why = _gate(m, REJECTED)
    assert allowed is False and grandparent[:8] in why, why


def test_the_refusal_reaches_the_owner_by_name_in_both_languages(bridge):
    m = bridge.module
    _ancestor(m)
    _heir(m, review_ok_head=REJECTED)
    m.branch_head = lambda cid, project: REJECTED
    for lang, word in (("uk", "Не злито"), ("en", "Not merged")):
        m.STATE["lang"] = lang
        allowed, why = m.merge_allowed(HEIR)
        assert allowed is False and why.startswith(word) and "{" not in why, why
        done = m.git_finish_branch(HEIR, ["demo-project"], "task/demo-branch", "t")
        assert done == [("demo-project", mergecode.NO_GREEN, why)]
        card = m.merge_unblock("demo-project", done[0][1], done[0][2])
        assert why in card, card
    # not an answer the rig finds by itself: a person decides (`refusal_gate`), and the text matches no other kind
    from rigcore.common import refusal
    assert refusal.refusal_text_gate(why) == "" and refusal.refusal_gate({"review_ok": True, "merge_why": why}) == "merge_refused_other"


def test_every_refusal_text_is_in_both_catalogues_with_the_same_names():
    import rigcore.common.i18n as i18n
    for key in ("merge.heir_ok_carried", "merge.heir_rejected_head", "merge.heir_rejected_tree"):
        uk, en = i18n.catalogue("uk")[key], i18n.catalogue("en")[key]
        assert re.findall(r"{(\w+)}", uk) and sorted(re.findall(r"{(\w+)}", uk)) == sorted(re.findall(r"{(\w+)}", en)), key


# ---------------------------------------------------------------------------------------------------- an heir whose own review passed is allowed
def test_an_heirs_own_approval_of_the_head_it_merges_stands(bridge):
    m = bridge.module
    _ancestor(m)
    _heir(m, own_review=True, review_ok_head=OTHER)
    assert _gate(m, OTHER)[0] is True, "the predecessor's rejection was of an older head"


def test_an_own_approval_after_a_rejection_of_the_same_head_stands(bridge):
    """A new review that passes is the newest word, even on a head an older review rejected."""
    m = bridge.module
    _ancestor(m)
    _heir(m, own_review=True, review_ok_head=REJECTED)
    assert _gate(m, REJECTED)[0] is True


def test_an_owners_overrule_is_the_owner_speaking(bridge):
    m = bridge.module
    _ancestor(m)
    _heir(m, review_overruled=True)
    assert _gate(m, REJECTED)[0] is True


# ---------------------------------------------------------------------------------------------------- a clean lineage is unchanged
def test_an_approval_of_this_head_in_a_lineage_that_rejected_nothing_stands(bridge):
    m = bridge.module
    _ancestor(m, review_verdict="ok", review_ok=True, review_head=None, review_last_head=OTHER, review_ok_head=OTHER)
    _heir(m, review_head=None, review_ok_head=OTHER)                      # carried, but bound to exactly the head merged, and nothing rejected it
    assert _gate(m, OTHER)[0] is True


def test_a_room_that_is_no_heir_is_not_judged_here(bridge):
    m = bridge.module
    m.save_goal(HEIR, {"objective": "x", "projects": ["demo-project"], "branch": "task/demo-branch", "task": "demo-a-task",
                       "review_ok": True, "review_rounds": 1, "review_head": REJECTED, "review_ok_head": REJECTED})
    assert _gate(m, REJECTED)[0] is True


def test_a_clean_heir_does_not_read_git_or_the_lineage(bridge, monkeypatch):
    """A room with no approval, or no predecessor, costs the gate nothing more than it did."""
    import rigcore.git as rigit
    import rigcore.merge.heirok as heirok
    m = bridge.module
    monkeypatch.setattr(rigit, "branch_head", lambda cid, project: pytest.fail("the head is read only for an heir that holds an approval"))
    assert heirok.approval_refusal(HEIR, {"review_ok": False, "inherit_of": ANCESTOR}) == ""
    assert heirok.approval_refusal(HEIR, {"review_ok": True}) == ""
    assert heirok.approval_refusal(HEIR, {}) == ""
    assert m is not None


def test_a_head_a_void_round_parked_was_judged_by_nobody():
    import rigcore.merge.heirok as heirok
    rooms = [("a", {"review_head": "h1", "review_stop": "h1"}), ("b", {"review_verdict": "changes", "review_last_head": "h2", "review_head": "h3"}),
             ("c", {"review_verdict": "ok", "review_last_head": "h4", "review_head": ""})]
    assert heirok.rejected_heads(rooms) == {"h3": "b", "h2": "b"}
