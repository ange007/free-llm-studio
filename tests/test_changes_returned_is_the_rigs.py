"""A review that returned `changes` is not an owner card while the rig will run the fix round or the next rung itself (pie-js-42, pie-js-43 on CT 109,
2026-10-15: the card showed while the bridge's stale-verdict sweep started the round). It is the owner's only when no automatic round will come."""
from rigcore.common import parked
from rigcore.panel import states as st


def row(**fields):
    return dict({"review_verdict": "changes", "review_findings": "x", "branch": "b"}, **fields)


def test_a_pending_round_while_the_budget_lasts_is_the_rigs():
    assert parked.auto_round_coming(row()) is True
    assert parked.auto_round_coming(row(auto_fix_rounds=1, rounds_split=1)) is True


def test_a_spent_budget_with_a_rung_left_is_the_rigs_and_with_none_left_the_owners():
    spent = row(auto_fix_rounds=2, rounds_split=1)
    assert parked.auto_round_coming(dict(spent, ladder_state={"rung": "strong", "lane": "strong"})) is True
    assert parked.auto_round_coming(dict(spent, ladder_state={"rung": "park", "why": "x"})) is False
    assert parked.auto_round_coming(spent) is False, "no ladder state names a rung left"


def test_a_round_that_cannot_start_or_a_parked_task_is_the_owners():
    assert parked.auto_round_coming(row(), startable=False) is False
    assert parked.auto_round_coming(row(parked=True)) is False
    assert parked.auto_round_coming(row(review_verdict="ok")) is False


def _state(pending, rounds=0):
    task = {"id": "t-1", "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None,
            "cause": {"gate": "review_changes", "fix_pending": pending}}
    return st.task_state(task, {"status": "finished", "review_verdict": "changes", "auto_fix_rounds": rounds}, (), False)


def test_the_panel_shows_a_pending_round_as_the_rigs_and_a_dead_end_as_a_card():
    for rounds in (0, 1):
        answer = _state(True, rounds)
        assert (answer["state"], answer["next_actor"], answer["reason"]["code"]) == ("queued", "rig", "fix_round_pending")
    answer = _state(False)
    assert (answer["state"], answer["next_actor"], answer["reason"]["code"]) == ("needs", "owner", "changes_returned")
