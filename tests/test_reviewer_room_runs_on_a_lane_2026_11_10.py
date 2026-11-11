"""A reviewer room runs on a lane, never on a public `<account>:<model>` name (room 955edbbf ran on `google:gemini-3.7-flash`, a day-paced
deployment with no chain behind it, and sent 42 of 49 lane failures in one hour)."""
import pytest

INDEX = {"qwen3.827b": {"agentic": 78.0, "overall": 76.0}, "gemini3.7flash": {"agentic": 66.7, "overall": 66.7}}


def row(alias, model):
    return {"alias": alias, "model": model, "costs": False, "weight": 1}


@pytest.fixture
def ind(bridge):
    import rigcore.review.independence as module
    return module


def test_other_lanes_never_include_a_public_name(ind):
    tiers = [row("code", "openai/Qwen3.8-27B"), row("fast", "gemini/gemini-3.7-flash"), row("fast-fb1", "x/f"),
             row("google:gemini-3.7-flash", "gemini/gemini-3.7-flash")]
    assert ind._other_lanes(tiers, ind.REVIEW_POOL) == ["fast"]


def test_other_lanes_never_include_a_lane_a_room_key_may_not_call(ind):
    """ede67fab and c75d0f96 started on `lead` (refused to a room key: LEAD_CALLERS) when the agent pool was headed by the author's model."""
    tiers = [row("review", "openai/Qwen3.8-27B"), row("lead", "gemini/gemini-3.7-flash"), row("plan-paid", "x/y"), row("last-chance", "x/z"),
             row("review-static", "x/s"), row("code-fb1", "x/c"), row("fast", "x/f"), row("fast-fb2", "x/g")]
    assert ind._other_lanes(tiers, ind.AGENT_POOL) == ["fast"]
    pick = ind.choose_reviewer_lane("openai/Qwen3.8-27B", tiers, INDEX, pool=ind.AGENT_POOL)
    assert pick["lane"] not in ("lead", "plan-paid", "last-chance", "review-static")


def test_a_pool_headed_by_the_author_falls_to_another_lane_not_a_public_name(ind):
    tiers = [row("review", "openai/Qwen3.8-27B"), row("google:gemini-3.7-flash", "gemini/gemini-3.7-flash")]
    pick = ind.choose_reviewer_lane("openai/Qwen3.8-27B", tiers, INDEX)
    assert ":" not in pick["lane"]


def test_other_lanes_never_include_a_group_with_no_chain(ind):
    """2afc9ece and 76261ab7 reviewed on `gemini36`, a one-deployment group: the gateway refused it every minute (`lane_wait: refused: gemini36`), with
    no link to walk to. A group is another lane only when the gateway lists a `-fbN` link of it."""
    tiers = [row("review", "openai/Qwen3.8-27B"), row("gemini36", "gemini/gemini-3.7-flash"), row("bulk", "x/b"), row("bulk-fb1", "x/c")]
    assert ind._other_lanes(tiers, ind.AGENT_POOL) == ["bulk"]
    pick = ind.choose_reviewer_lane("openai/Qwen3.8-27B", tiers, INDEX, pool=ind.AGENT_POOL)
    assert pick["lane"] != "gemini36"
