"""A reviewer room runs on a lane, never on a public `<account>:<model>` name (room 955edbbf ran on `google:gemini-3.7-flash`, a day-paced
deployment with no chain behind it, and sent 42 of 49 lane failures in one hour)."""
import pytest

INDEX = {"qwen3.827b": {"agentic": 78.0, "overall": 76.0}, "gemini3.7flash": {"agentic": 66.7, "overall": 66.7}}


def row(alias, model):
    return {"alias": alias, "model": model, "paid": False, "weight": 1}


@pytest.fixture
def ind(bridge):
    import rigcore.review.independence as module
    return module


def test_other_lanes_never_include_a_public_name(ind):
    tiers = [row("code", "openai/Qwen3.8-27B"), row("fast", "gemini/gemini-3.7-flash"), row("google:gemini-3.7-flash", "gemini/gemini-3.7-flash")]
    assert ind._other_lanes(tiers, ind.REVIEW_POOL) == ["code", "fast"]


def test_a_pool_headed_by_the_author_falls_to_another_lane_not_a_public_name(ind):
    tiers = [row("review", "openai/Qwen3.8-27B"), row("google:gemini-3.7-flash", "gemini/gemini-3.7-flash")]
    pick = ind.choose_reviewer_lane("openai/Qwen3.8-27B", tiers, INDEX)
    assert ":" not in pick["lane"]
