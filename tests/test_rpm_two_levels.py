"""Owner decision, 2026-10-04: requests per minute are limited at two levels, and 0 means no limit at both.

`providers.yaml` has a provider level (`provider_rpm`, shared by all of that provider's models and lanes) and a
model level (`model_limits.<provider>.<model>.rpm`, else `model_rpm`). The effective ceiling of a route is the
smaller of the two; a level that is 0 or absent is no limit. When a model is at its limit the router stops
offering it (its own `rpm` filter) and `lane_wait` does the waiting - tier 1b proves that half against the real
router. These tests are the planner's arithmetic: `rpm_levels`, `effective_rpm`, `per_minute_limits`,
`share_account_rates`. Fixtures only.
"""
import conftest

NIM = "nvidia_nim/nvidia/nemotron-3-super-120b-a12b"
OTHER = "nvidia_nim/openai/gpt-oss-20b"


def _plan(tmp_path):
    return conftest.load_model_plan(tmp_path)


def test_no_limit_at_a_level_is_zero_or_absent_and_the_smaller_of_the_two_wins(tmp_path):
    module = _plan(tmp_path)
    nim = {"provider_rpm": {"nim": 40}, "model_limits": {"nim": {"nemotron-3-super": {"rpm": 3}}}}
    assert module.rpm_levels(nim, "nim", "nvidia/nemotron-3-super-120b-a12b") == (40, 3)
    assert module.effective_rpm(40, 3) == 3, "the model limit is tighter"
    assert module.effective_rpm(2, 3) == 2, "the provider limit is tighter"
    assert module.rpm_levels(nim, "nim", "openai/gpt-oss-20b") == (40, None)
    assert module.effective_rpm(40, None) == 40, "a model with no figure inherits the provider's"
    assert module.effective_rpm(None, 7) == 7
    assert module.effective_rpm(None, None) is None, "nothing set at either level: unlimited"
    for zero in (0, None, -1, "0", "x"):
        assert module.limit_of(zero) is None, zero
    zeros = {"provider_rpm": {"nim": 0}, "model_limits": {"nim": {"nemotron-3-super": {"rpm": 0}}}}
    assert module.rpm_levels(zeros, "nim", "nvidia/nemotron-3-super-120b-a12b") == (None, None)
    only_model = {"provider_rpm": {"nim": 0}, "model_limits": {"nim": {"nemotron-3-super": {"rpm": 9}}}}
    assert module.effective_rpm(*module.rpm_levels(only_model, "nim", "nvidia/nemotron-3-super-120b-a12b")) == 9
    only_provider = {"provider_rpm": {"nim": 5}, "model_limits": {"nim": {"nemotron-3-super": {"rpm": 0}}}}
    assert module.effective_rpm(*module.rpm_levels(only_provider, "nim", "nvidia/nemotron-3-super-120b-a12b")) == 5


def test_a_per_model_provider_has_no_shared_limit_its_figure_is_each_models_default(tmp_path):
    module = _plan(tmp_path)
    pol = {"provider_rpm": {"mistral": 30}, "per_model_providers": ["mistral"],
           "model_limits": {"mistral": {"codestral-2508": {"rpm": 125}, "free-model": {"rpm": 0}}},
           "model_rpm": {"mistral-small": 10}}
    assert module.rpm_levels(pol, "mistral", "codestral-2508") == (None, 125), "the model's own figure replaces it"
    assert module.rpm_levels(pol, "mistral", "free-model") == (None, None), "0 on the model: that model is unlimited"
    assert module.rpm_levels(pol, "mistral", "mistral-large") == (None, 30), "no figure: the per-model default"
    assert module.rpm_levels(pol, "mistral", "mistral-small-2506") == (None, 10), "a model_rpm pattern is a model figure"


def test_per_minute_limits_writes_the_effective_figure_on_a_new_row(tmp_path):
    module = _plan(tmp_path)
    pol = {"provider_rpm": {"nim": 40}, "provider_tpm": {"nim": 1000},
           "model_limits": {"nim": {"nemotron-3-super": {"rpm": 3}}}}
    item = {"provider": "nim", "id": "nvidia/nemotron-3-super-120b-a12b"}
    assert module.per_minute_limits(item, pol) == (1000, 3)
    assert module.per_minute_limits({"provider": "nim", "id": "openai/gpt-oss-20b"}, pol) == (1000, 40)
    pol["provider_rpm"]["nim"] = 0
    assert module.per_minute_limits({"provider": "nim", "id": "openai/gpt-oss-20b"}, pol) == (1000, None)
    assert module.per_minute_limits(item, pol) == (1000, 3), "only the model level is left"
    pol["provider_rpm"]["nim"] = 2
    assert module.per_minute_limits(item, pol) == (1000, 2), "the provider is now the tighter level"


def _entry(name, model):
    return {"model_name": name, "litellm_params": {"model": model, "api_key": "os.environ/NVIDIA_NIM_API_KEY"}}


def _share(module, pol, rows, plan=None):
    cfg = {"model_list": rows}
    module.share_account_rates(cfg, pol, plan or {})
    return {row["model_name"]: row["litellm_params"].get("rpm") for row in cfg["model_list"]}


def test_the_provider_limit_is_one_budget_shared_by_all_its_models_and_lanes(tmp_path):
    module = _plan(tmp_path)
    pol = {"enabled": ["nim"], "provider_rpm": {"nim": 40}, "tiers": {"reasoning": {}}}
    alone = _share(module, pol, [_entry("by-a", NIM), _entry("by-b", OTHER)])
    assert alone == {"by-a": 20, "by-b": 20}, "two groups share the 40 a minute"
    with_lane = _share(module, pol, [_entry("by-a", NIM), _entry("by-b", OTHER), _entry("reasoning", NIM)])
    assert with_lane["by-a"] == with_lane["by-b"] == 13, "a lane is a consumer of the same budget"
    assert with_lane["reasoning"] is None, "lane rows carry no rpm: the chain and lane_wait are their limiter"
    assert sum(v for v in with_lane.values() if v) <= 40, with_lane


def test_a_model_limit_and_the_provider_share_both_apply_the_smaller_is_written(tmp_path):
    module = _plan(tmp_path)
    pol = {"enabled": ["nim"], "provider_rpm": {"nim": 40}, "tiers": {},
           "model_limits": {"nim": {"nemotron-3-super": {"rpm": 3}}}}
    got = _share(module, pol, [_entry("by-a", NIM), _entry("by-b", OTHER)])
    assert got == {"by-a": 3, "by-b": 20}, got
    pol["model_limits"]["nim"]["nemotron-3-super"]["rpm"] = 500
    got = _share(module, pol, [_entry("by-a", NIM), _entry("by-b", OTHER)])
    assert got == {"by-a": 20, "by-b": 20}, "a model figure over the provider's share cannot raise it"


def test_zero_at_either_level_is_no_limit_in_the_shares_too(tmp_path):
    module = _plan(tmp_path)
    pol = {"enabled": ["nim"], "provider_rpm": {"nim": 0}, "provider_tpm": {"nim": 100000}, "tiers": {},
           "model_limits": {"nim": {"nemotron-3-super": {"rpm": 4}}}}
    got = _share(module, pol, [_entry("by-a", NIM), _entry("by-b", OTHER)])
    assert got["by-a"] == 4, "the model level stands alone"
    assert got["by-b"] is None, "no provider limit and no model limit: no rpm on the row"
    pol["model_limits"]["nim"]["nemotron-3-super"]["rpm"] = 0
    assert _share(module, pol, [_entry("by-a", NIM), _entry("by-b", OTHER)]) == {"by-a": None, "by-b": None}
