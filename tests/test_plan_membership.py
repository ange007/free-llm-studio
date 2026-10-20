"""rig-model-2026-10-05-lane-membership-is-one-setting: the plan's own account of which lanes each provider is in.

A write of `model-plan` also writes `plan-membership.json` (beside the config: /etc/litellm on the gateway), from the
FINAL model_list: per provider, the lanes the config gives it, and for one with none, why - a code from a fixed list
the /providers page words. A preview writes nothing. The pure function on a fixture config, and the real `main()`.
"""
import json
import os

import conftest
from test_last_chance import _catalogue, _model, _policy, _world                   # noqa: F401


def _entry(lane, model, **params):
    return {"model_name": lane, "litellm_params": dict({"model": model}, **params)}


CFG = {"model_list": [
    _entry("code", "nvidia_nim/vendor/a"), _entry("code-fb1", "nvidia_nim/vendor/b"), _entry("code-fb2", "groq/x"),
    _entry("lead", "nvidia_nim/vendor/a"), _entry("lead-fb1", "github_copilot/gpt-4.1"),
    _entry("vendor/a", "nvidia_nim/vendor/a"),                      # a by-name group is not a lane
    _entry("review-paid", "groq/x"),                                # nor is a hand-written alias the plan does not own
]}
LANES = {"code", "plan", "lead", "last-chance"}


def _facts(module, **over):
    facts = {"paused": {"google": {"retry_after": "2026-10-09", "reason": "a 402: the month is spent"}},
             "failing": {}, "enabled": {"nim", "groq", "github_copilot", "cloudflare", "opencode-go", "mistral", "llm7"},
             "spent": {"cloudflare": (1791849600.0, "day: 900 of 10000 neurons left", False)},
             "scarce": {"github_copilot"}, "members": {"github_copilot"},
             "pooled": [_model("opencode-go", "glm-x", quality=90), _model("llm7", "m1")],
             "plan": {"code": [_model("llm7", "m1")]},
             "tiers": [("code", {"want": "quality", "request_tokens": 70000})],
             "pol": _policy(deny={"glm-x": "denied for the test"})}
    facts.update(over)
    return facts


def _module(tmp_path, keys=("nim", "groq", "cloudflare", "opencode-go", "llm7", "google")):
    """model-plan with a `.env` holding the key variables of `keys` (and not of the others)."""
    module = conftest.load_model_plan(tmp_path)
    with open(module.ENV_FILE, "w", encoding="utf-8") as handle:
        for name in keys:
            handle.write("%s=x\n" % module.provider_map.env_of(name))
    return module


def test_the_lanes_come_from_the_final_model_list_and_only_lanes_count(tmp_path):
    module = _module(tmp_path)
    got = module.plan_membership(CFG, LANES, {"nim", "groq", "github_copilot"}, _facts(module), now=1790000000)
    assert got["version"] == 1 and got["written"] == 1790000000
    rows = got["providers"]
    assert rows["nim"] == {"lanes": {"code": ["code", "code-fb1"], "lead": ["lead"]}, "why_none": None}
    assert rows["groq"] == {"lanes": {"code": ["code-fb2"]}, "why_none": None}
    assert rows["github_copilot"] == {"lanes": {"lead": ["lead-fb1"]}, "why_none": None}


def test_a_provider_with_no_lane_says_why_with_a_code_from_the_fixed_list(tmp_path):
    module = _module(tmp_path)
    names = {"google", "cloudflare", "mistral", "opencode-go", "openrouter", "llm7"}
    rows = module.plan_membership(CFG, LANES, names, _facts(module))["providers"]
    assert rows["google"]["why_none"] == {"code": "paused", "vars": {"until": "2026-10-09"}}
    assert rows["cloudflare"]["why_none"] == {"code": "quota_spent",
                                              "vars": {"until": 1791849600, "why": "day: 900 of 10000 neurons left"}}
    assert rows["mistral"]["why_none"] == {"code": "no_key", "vars": {"env": module.provider_map.env_of("mistral")}}
    assert rows["opencode-go"]["why_none"] == {"code": "no_eligible_model",
                                               "vars": {"n": 1, "reason": "denied for the test"}}
    assert rows["openrouter"]["why_none"] == {"code": "not_enabled", "vars": {}}
    assert rows["llm7"]["why_none"] == {"code": "refused_by_plan", "vars": {}}, \
        "planned, yet a pass of the write took it out of the file"
    for row in (rows[name] for name in names):
        assert row["lanes"] == {} and row["why_none"]["code"] in module.WHY_NONE_CODES


def test_a_scarce_provider_that_is_a_member_of_no_lane_and_a_failing_one(tmp_path):
    module = _module(tmp_path)
    facts = _facts(module, members=set(), failing={"groq": "HTTP 401 - the key is refused"})
    rows = module.plan_membership({"model_list": []}, LANES, {"github_copilot", "groq"}, facts)["providers"]
    assert rows["github_copilot"]["why_none"] == {"code": "scarce_not_member", "vars": {}}
    assert rows["groq"]["why_none"] == {"code": "failing", "vars": {"error": "HTTP 401 - the key is refused"}}


# ---------------------------------------------------------------------------------------------- the real run

def _run(tmp_path, monkeypatch, capsys, argv):
    pol = _policy(enabled=["nim", "groq"], paused={"groq": {"retry_after": "2999-01-01", "reason": "a 402"}})
    module, _calls = _world(tmp_path, monkeypatch, capsys, _catalogue(), pol, argv=argv)
    monkeypatch.delenv("PLAN_MEMBERSHIP_FILE", raising=False)
    code = module.main()
    out = capsys.readouterr().out
    return module, code, out, os.path.join(os.path.dirname(module.gateway_store.CONFIG), "plan-membership.json")


def test_a_write_writes_the_file_beside_the_config(tmp_path, monkeypatch, capsys):
    module, code, out, path = _run(tmp_path, monkeypatch, capsys, ("--apply", "--write", "--no-verify"))
    assert code == 0, out
    data = json.load(open(path, encoding="utf-8"))
    nim = data["providers"]["nim"]
    assert nim["why_none"] is None and {"plan", "code"} <= set(nim["lanes"])
    assert data["providers"]["groq"]["why_none"] == {"code": "paused", "vars": {"until": "2999-01-01"}}
    assert data["providers"]["openrouter"]["why_none"]["code"] == "not_enabled"
    assert all((row["why_none"] is None) == bool(row["lanes"]) for row in data["providers"].values())
    assert "Wrote %s" % path in out


def test_a_preview_writes_nothing(tmp_path, monkeypatch, capsys):
    for name, argv in (("apply", ("--apply", "--no-verify")), ("proposal", ("--no-verify",))):
        root = tmp_path / name
        root.mkdir()
        _module, code, out, path = _run(root, monkeypatch, capsys, argv)
        assert code == 0, out
        assert not os.path.exists(path), name
