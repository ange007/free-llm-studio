"""A provider whose access is free credits charged against a dollar budget is free to us, but a call costs list price.

Measured 2026-10-07 on the gateway: every deployment of such a provider was written with `input_cost_per_token: 0`, so all 3,582 calls
of the month had spend 0 and the USD estimate had nothing to measure. The rule reads the registry (`billing: free` plus a meter of
`unit: usd`), never a provider name; the `free` flag the lane rules read does not change. Fixtures only.
"""
import conftest

from test_model_plan_quality_first import _row


def _budget_provider():
    """The first registry entry the rule calls a dollar budget: the test follows the registry, not a name."""
    import lane_policy, provider_map
    names = [e["id"] for e in provider_map.load().entries if lane_policy.is_usd_budget(e["id"])]
    assert names, "the registry lists no dollar-budget provider"
    return names[0]


def _params(module, **extra):
    return module.as_entry("code", _row(_budget_provider(), "some-model", **extra))["litellm_params"]


def test_a_dollar_budget_row_is_not_written_as_free(tmp_path):
    params = _params(conftest.load_model_plan(tmp_path))
    assert "input_cost_per_token" not in params and "output_cost_per_token" not in params, \
        "no zero override: LiteLLM's model map prices it, and an unknown model stays unpriced"


def test_a_dollar_budget_row_carries_the_catalogue_list_price(tmp_path):
    params = _params(conftest.load_model_plan(tmp_path), price_in=2.0, price_out=6.0)
    assert params["input_cost_per_token"] == 2.0e-6 and params["output_cost_per_token"] == 6.0e-6


def test_a_plain_free_row_is_still_priced_at_zero(tmp_path):
    entry = conftest.load_model_plan(tmp_path).as_entry("code", _row("nim", "some-model"))
    assert entry["litellm_params"]["input_cost_per_token"] == 0 and entry["litellm_params"]["output_cost_per_token"] == 0


def test_the_dollar_budget_row_still_counts_as_free_to_the_lane_rules(tmp_path):
    plan = conftest.load_model_plan(tmp_path)
    import last_chance
    entry = plan.as_entry("code", _row(_budget_provider(), "some-model"))
    assert last_chance.entry_is_free(entry), "free to us stays the lane rules' flag even with no zero price written"
