"""`rigcore.common.cardkey` - what a room's card looks like, as one string: the state an owner's decision was answered in.

The bridge writes it beside the decision's result (`records.decision_result`, `card_key`); the panel compares it with the record as it is now
(`panel.decisions.last_refusal`). Equal: the card has not changed since the owner's action was refused, so the refusal is still the news and
the card says it in red. Different: the card moved on (a new head, a new review, the gate opened or shut, a fix round, a merge) and the old
refusal is history. Read from the goal record's own fields; never from a sentence. Stdlib only."""

FIELDS = ("branch", "settled_head", "test_head", "review_verdict", "review_ok_head", "merge_ok", "merge_code", "auto_fix_rounds",
          "hygiene_head", "merged")


def of(goal):
    """The card's state key of the goal record `goal`."""
    goal = goal or {}
    return "|".join(str(goal.get(name) if goal.get(name) is not None else "") for name in FIELDS)


__all__ = ["FIELDS", "of"]
