"""ca63944d (pie-js-delete-duplicate-preview-modules-s2-draw), 2026-11-05: the gate said "рев'ю просило правки (кіл: 4)" over a record whose every round
answered `ok` (two of them void, one weak) and whose last reviewer, strong, had no finding: the approval had been dropped (the branch moved), and
`merge_gate` read `review_ok` false + `review_rounds` > 0 as "asked for changes". Only a round that answered `changes` is a request for changes."""
import conftest  # noqa: F401

from test_weak_reviewer_approves_alone_2026_10_21 import CID, FINDING, _gate, _record


def test_a_dropped_approval_is_not_a_request_for_changes(bridge):
    m = bridge.module
    log = [[1, "ok", False], [2, "no_verdict", False], [2, "ok", False], [3, "no_verdict", False], [3, "ok", False], [4, "no_verdict", False], [4, "ok", False]]
    _record(m, review_ok=False, review_ok_dropped="abc", review_rounds=4, review_verdict="ok", review_round_log=log, review_rounds_history=[])
    allowed, why = _gate(m)
    assert allowed is False and "просило правки" not in why and "правок ніхто не просив" in why, why


def test_the_rounds_named_are_those_that_asked_for_changes(bridge):
    m = bridge.module
    log = [[1, "changes", False], [2, "no_verdict", False], [2, "ok", False], [3, "changes", False], [4, "no_verdict", False]]
    _record(m, review_ok=False, review_rounds=3, review_verdict="changes", review_findings=[FINDING], review_round_log=log)
    allowed, why = _gate(m)
    assert allowed is False and "просило правки (кіл: 2)" in why, why


def test_the_count_reads_the_history_when_no_log_was_kept(bridge):
    from rigcore.merge import policy
    row = {"review_rounds_history": [{"round": 1, "verdict": "changes"}, {"round": 2, "verdict": "no_verdict", "void": True}, {"round": 2, "verdict": "ok"}]}
    assert policy.review_changes_rounds(row) == 1 and policy.review_changes_rounds({}) == 0
