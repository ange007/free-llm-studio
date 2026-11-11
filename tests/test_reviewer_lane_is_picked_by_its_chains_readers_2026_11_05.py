"""free-llm-2026-11-04-a-reviewer-lane-is-picked-by-its-chains-readers.

Merge-gate step 6 lets the gateway walk only the readers of a reviewer room's lane chain (`reader_ask`), but the rig still picked the lane by its HEAD: 8 of the 18
rounds that stayed weak were sent to a lane whose chain held no reader at the bar while another reviewer lane's chain held one. With no head at the bar,
`choose_reviewer_lane` now picks from the lanes whose chain (the lane's rows and its `-fbN` links) holds a reader at the bar that is not the author.
"""
import pytest

AUTHOR = "p/author"
INDEX = {"author": {"agentic": 70.0, "overall": 77.0}, "heads": {"agentic": 85.0, "overall": 65.0}, "heads2": {"agentic": 80.0, "overall": 60.0},
         "reader": {"agentic": 40.0, "overall": 75.0}, "strongheadmodel": {"agentic": 60.0, "overall": 74.0}}


def row(alias, model, weight=20, paid=False):
    return {"alias": alias, "model": model, "costs": paid, "weight": weight}


@pytest.fixture
def ind(bridge):
    import rigcore.review.independence as module
    return module


def test_a_lane_whose_chain_reads_is_picked_when_no_head_reaches_the_bar(ind):
    tiers = [row("review", "p/heads"), row("strong", "p/heads2"), row("strong-fb1", "p/reader", 0)]
    pick = ind.choose_reviewer_lane(AUTHOR, tiers, INDEX)
    assert pick["bar"] == 72.0
    assert pick["lane"] == "strong" and pick["chain_reader"] == "reader" and pick["reader_overall"] == 75.0, pick
    assert ind.choose_reviewer_lane(AUTHOR, tiers[:2], INDEX)["lane"] == "review", "no chain reads: the head ranking stands as before"
    assert "chain_reader" not in ind.choose_reviewer_lane(AUTHOR, tiers[:2], INDEX)


def test_the_authors_own_model_on_a_chain_is_no_reader(ind):
    tiers = [row("review", "p/heads"), row("strong", "p/heads2"), row("strong-fb1", AUTHOR, 0)]
    assert ind.choose_reviewer_lane(AUTHOR, tiers, INDEX)["lane"] == "review"
    assert ind.readers_at_bar(tiers, INDEX, 72.0, [AUTHOR], only="strong") == []
    assert ind.readers_at_bar([row("strong-fb1", "p/reader", 0), row("review", "p/reader")], INDEX, 72.0, only="strong") == ["reader"], "only that lane's chain"


def test_a_head_at_the_bar_still_decides_and_a_strong_round_does_not_move(ind):
    tiers = [row("review", "p/heads"), row("strong", "p/heads2"), row("strong-fb1", "p/reader", 0), row("code", "p/strongheadmodel")]
    pick = ind.choose_reviewer_lane(AUTHOR, tiers, INDEX)
    assert pick["lane"] == "code" and "chain_reader" not in pick, pick


def test_the_round_is_rated_by_the_reader_that_answers(ind, bridge):
    import rigcore.common.reviewstrength as strength
    tiers = [row("review", "p/heads"), row("strong", "p/heads2"), row("strong-fb1", "p/reader", 0)]
    pick = dict(ind.choose_reviewer_lane(AUTHOR, tiers, INDEX), overall=60.0, floor=None, author_overall=77.0)
    assert strength.assess(pick)["strength"] == strength.STRONG
    assert strength.assess(dict(pick, reader_overall=None))["strength"] == strength.WEAK, "the head alone is under the bar"
