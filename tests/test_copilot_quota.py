"""`copilot_quota.py` after rig-model-2026-10-05-lane-membership-is-one-setting: the signed-in account's token reader,
the listing through it (`provider-discover`), and the per-model verdict call `model-plan` makes for a provider whose
registry quota says `verify: "call"`. What is LEFT of the allowance, the owner's reserve and the daily spread are no
longer here: they are the quota state's (`quota-watch` -> quota_state.py; test_quota_state.py), and providers.yaml
carries no figure for Copilot - only its lane membership.

The real modules, fixtures under `tmp_path`; no network, no host, no token of a real account.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import time
import types

import pytest
import yaml

import conftest

LITELLM = conftest.GATEWAY_DIR
RESET = 1791849600                      # 2026-10-13 00:00 UTC, the reset date of the measured free account
DAY = 86400
NOW = RESET - 10 * DAY


def _load(path, name):
    if LITELLM not in sys.path:
        sys.path.insert(0, LITELLM)
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def cq(tmp_path):
    module = _load(os.path.join(LITELLM, "copilot_quota.py"), "t_copilot_quota")
    module.TOKEN_FILE = str(tmp_path / "api-key.json")
    return module


def _token(sku="free_limited_copilot", chat=200, reset=RESET, **extra):
    """The plan fields of the cached token, in the shape the real file has (measured 2026-10-04)."""
    quotas = {"chat": chat, "completions": 1919} if chat is not None else None
    body = dict({"sku": sku, "limited_user_quotas": quotas, "limited_user_reset_date": reset,
                 "expires_at": 1789600514, "token": "SECRET-DO-NOT-LEAK",
                 "endpoints": {"api": "https://api.individual.githubcopilot.com"}}, **extra)
    return {key: value for key, value in body.items() if value is not None}


def _write(cq, **kw):
    with open(cq.TOKEN_FILE, "w", encoding="utf-8") as handle:
        json.dump(_token(**kw), handle)


# ------------------------------------------------------------------------------------------- the token

def test_no_token_is_no_answer_and_the_secret_never_leaves_the_reader(cq):
    assert cq.read_token() is None
    _write(cq, chat=200)
    token = cq.read_token()
    assert token == {"sku": "free_limited_copilot", "expires_at": 1789600514}
    assert "SECRET-DO-NOT-LEAK" not in json.dumps(token)


def test_the_quota_arithmetic_is_not_here_any_more(cq):
    """One quota source: the reserve, the plan table and the daily spread moved to the registry and quota_state."""
    for gone in ("summary", "derive", "reserve", "allowance_for", "per_day_for", "PLAN_DEFAULTS", "OWNER_RESERVE",
                 "read_state", "write_state", "STATE_FILE", "POLICY_KEY"):
        assert not hasattr(cq, gone), gone


# ------------------------------------------------------------------------------------- the listing

def _model(id_, **over):
    item = {"id": id_, "object": "model", "vendor": "Moonshot AI",
            "capabilities": {"type": "chat", "supports": {"tool_calls": True},
                             "limits": {"max_context_window_tokens": 1048576, "max_prompt_tokens": 917504,
                                        "max_output_tokens": 131072}}}
    item.update(over)
    return item


PAYLOAD = {"object": "list", "data": [
    _model("kimi-k3", billing={"is_premium": True, "multiplier": 1.5}, policy={"state": "enabled"}),
    _model("gpt-5-mini", vendor="Azure OpenAI", supported_endpoints=["/chat/completions", "/responses"],
           capabilities={"type": "chat", "supports": {"tool_calls": True},
                         "limits": {"max_prompt_tokens": 128000, "max_output_tokens": 16000}}),
    _model("claude-opus-5", policy={"state": "disabled"}),
    _model("gpt-5.4-mini-free-auto", supported_endpoints=["/responses"]),
    _model("no-tools", capabilities={"type": "chat", "supports": {"tool_calls": False}, "limits": {}}),
    _model("text-embedding-3-small", capabilities={"type": "embeddings", "supports": {}}),
    _model("gpt-41-copilot", capabilities={"type": "completion", "supports": {}}),
    _model("exec-agent-a", preview=True),
    {"object": "model"}, "junk",
]}


@pytest.fixture
def pd(tmp_path):
    module = _load(os.path.join(LITELLM, "provider-discover"), "t_provider_discover_copilot")
    module.CATALOGUE = str(tmp_path / "model-catalog.json")
    module.QUALITY_INDEX = str(tmp_path / "quality-index.json")
    return module


def test_the_listing_keeps_chat_models_with_tools_the_account_may_use_and_their_context(pd):
    rows = {row["id"]: row for row in pd.copilot_rows(PAYLOAD)}
    assert sorted(rows) == ["exec-agent-a", "gpt-5-mini", "kimi-k3"], \
        "disabled, /responses-only, no-tools, embeddings and completion-type models are not routable"
    kimi = rows["kimi-k3"]
    assert kimi["context"] == 1048576 and kimi["tool_call"] is True and kimi["tools_claimed"] is True
    assert kimi["provider"] == "github_copilot" and kimi["claimed"] is True and kimi["vendor"] == "Moonshot AI"
    assert kimi["premium_multiplier"] == 1.5 and kimi["premium"] is True
    assert rows["gpt-5-mini"]["context"] == 144000, "no stated window: the prompt and the output limits add up"
    assert "premium_multiplier" not in rows["gpt-5-mini"] and rows["exec-agent-a"]["preview"] is True
    assert pd.copilot_rows({}) == [] and pd.copilot_rows(None) == [] and pd.copilot_rows({"data": "x"}) == []


def _registry_item():
    return {"id": "github_copilot", "allowance": "github_copilot", "class": "subscription",
            "adapter": {"signin": {"auth_provider": "github_copilot", "listing": "copilot_quota"}},
            "api_base": "https://api.githubcopilot.com", "secret": False}


@pytest.fixture
def listed(pd, cq, monkeypatch, tmp_path):
    """provider-discover with the account faked at the two doors: the token file and the /models answer."""
    _write(cq, chat=200)
    monkeypatch.setattr(pd, "copilot_module", lambda name="copilot_quota": cq)
    monkeypatch.setattr(pd, "copilot_fetch", lambda quota: (PAYLOAD, "https://api.individual.githubcopilot.com"))
    monkeypatch.setattr(time, "time", lambda: NOW)
    (tmp_path / "model-catalog.json").write_text(json.dumps({"models": {"nim": [{"id": "x"}]}}))
    return pd


def test_a_dry_run_lists_the_models_and_writes_nothing(listed, capsys, tmp_path):
    rows, error = listed.discover(_registry_item(), {"subscription": {"discoverable": False}}, write=False)
    assert error is None and sorted(row["id"] for row in rows) == ["exec-agent-a", "gpt-5-mini", "kimi-k3"]
    out = capsys.readouterr().out
    assert "kimi-k3" in out and "1048k ctx" in out and "x1.5 premium" in out and "SECRET" not in out
    assert "github_copilot" not in json.loads((tmp_path / "model-catalog.json").read_text())["models"]
    assert all(row.get("free") is None for row in rows), "no price is stated for a model: the planner asks the account"


def test_write_puts_the_models_in_the_catalogue(listed, tmp_path):
    rows, error = listed.discover(_registry_item(), {"subscription": {"discoverable": False}}, write=True)
    assert error is None
    catalogue = json.loads((tmp_path / "model-catalog.json").read_text())
    assert [row["id"] for row in catalogue["models"]["github_copilot"]] == ["exec-agent-a", "gpt-5-mini", "kimi-k3"]
    assert [row["id"] for row in catalogue["models"]["nim"]] == ["x"] and catalogue["models"]["nim"][0].get("price_class"),         "another basket keeps its rows (and carries the stamp every write of the catalogue lays on all of them)"
    record = catalogue["discovered"]["github_copilot"]
    assert record["from"] == "https://api.individual.githubcopilot.com/models" and record["count"] == 3
    assert "SECRET" not in json.dumps(catalogue)


def test_merge_fills_blanks_without_replacing_a_measurement(listed, tmp_path):
    (tmp_path / "model-catalog.json").write_text(json.dumps({"models": {"github_copilot": [
        {"id": "kimi-k3", "provider": "github_copilot", "tools_ok": True, "context": 5}]}}))
    _rows, error = listed.discover(_registry_item(), {"subscription": {"discoverable": False}}, write=False,
                                   merge=True)
    assert error is None
    catalogue = json.loads((tmp_path / "model-catalog.json").read_text())
    kimi = [row for row in catalogue["models"]["github_copilot"] if row["id"] == "kimi-k3"][0]
    assert kimi["tools_ok"] is True and kimi["context"] == 5, "a measurement and a stated value are kept"
    assert kimi["premium_multiplier"] == 1.5 and kimi["tool_call"] is True


def test_a_provider_whose_registry_sign_in_names_a_listing_is_asked_through_its_account(pd):
    registry = json.load(open(os.path.join(conftest.REPO_ROOT, "docs", "providers-registry.json"), encoding="utf-8"))
    copilot = [item for item in registry["providers"] if item["id"] == "github_copilot"][0]
    assert "discover" not in copilot and copilot["adapter"]["signin"]["listing"] == "copilot_quota" and copilot["secret"] is False
    live = json.load(open(os.path.join(LITELLM, "providers-registry.json"), encoding="utf-8"))
    assert [i for i in live["providers"] if i["id"] == "github_copilot"][0]["adapter"]["signin"]["listing"] == "copilot_quota"


# ---------------------------------------------------------------------------- nothing written down in policy

def test_the_policy_carries_no_figure_for_copilot_only_its_lane_membership():
    policy = yaml.safe_load(open(os.path.join(conftest.RIG_GATEWAY_DIR, "providers.yaml"), encoding="utf-8"))
    assert "github_copilot" not in (policy.get("capacity") or {})
    assert "github_copilot" not in (policy.get("provider_rpm") or {})
    assert "github_copilot" not in (policy.get("model_capacity") or {})
    assert "copilot_owner_reserve" not in policy and "last_hope" not in policy
    assert policy["lanes"]["github_copilot"]["free"] == "strong_last" and policy["lanes"]["github_copilot"]["order"] == 1, "the strong lane and last-chance, first"
    registry = json.load(open(os.path.join(LITELLM, "providers-registry.json"), encoding="utf-8"))
    quota = [i for i in registry["providers"] if i["id"] == "github_copilot"][0]["adapter"]["quota"]
    assert quota["verify"] == "call" and quota["scarce_monthly"], "the quota's facts are registry data"
    assert not os.path.exists(os.path.join(conftest.REPO_ROOT, "rig",
                                           ".github-copilot-quota-is-monthly-not-daily.py")), \
        "the patch that wrote the numbers is gone with them"


# ------------------------------------------------------------------------------------- usability verdicts

NOT_SUPPORTED = "BadRequestError: Github_copilotException - The requested model is not supported."


def _plan(**kw):
    return dict({"sku": "free_limited_copilot", "reset": RESET, "usable": 140, "spent": False}, **kw)


@pytest.fixture
def asked(cq, tmp_path, monkeypatch):
    """The verdict file under tmp_path and a probe that answers from `asked.says` ({route: (ok, error)}, an
    answer by default); `asked.calls` lists what was asked."""
    monkeypatch.setattr(cq.plan_limits, "FILE", str(tmp_path / "model-limits.json"))
    log = types.SimpleNamespace(calls=[], says={})

    def probe(model, **_kw):
        log.calls.append(model)
        return log.says.get(model, (True, ""))
    monkeypatch.setattr(cq, "probe_call", probe)
    return log


def test_a_verdict_is_read_from_the_answer_not_from_the_listing(cq):
    assert cq.classify(True) is True
    assert cq.classify(False, NOT_SUPPORTED) is False
    assert cq.classify(False, "BadRequestError: model_not_supported") is False
    assert cq.classify(False, "RateLimitError: 429 too many requests") is None, "a 429 is no verdict"
    assert cq.classify(False, "TimeoutExpired") is None
    assert cq.classify(False, "") is None


def test_one_probe_per_model_best_first_and_only_until_two_are_usable(cq, asked):
    key = cq.plan_limits.KEYLESS
    asked.says["kimi-k3"] = (False, NOT_SUPPORTED)
    usable, refused, unknown = cq.verified(["kimi-k3", "gpt-5-mini", "gpt-4.1", "o4"], _plan())
    assert asked.calls == ["kimi-k3", "gpt-5-mini", "gpt-4.1"], "o4 is not asked: two are usable"
    assert (usable, refused, unknown) == (["gpt-5-mini", "gpt-4.1"], ["kimi-k3"], ["o4"])
    assert cq.verified(["kimi-k3", "gpt-5-mini", "gpt-4.1", "o4"], _plan()) == (usable, refused, unknown)
    assert asked.calls == ["kimi-k3", "gpt-5-mini", "gpt-4.1"], "kept: a second run asks nothing"
    rows = cq.plan_limits.load()["models"]
    assert sorted(m for m in ("kimi-k3", "gpt-5-mini", "gpt-4.1") if rows[key + "|" + m]["usable"]) == ["gpt-4.1", "gpt-5-mini"]
    assert rows[key + "|kimi-k3"]["usable"] is False, "a refusal is the same row a learned per-day limit of 0 writes"


def test_the_call_goes_through_the_providers_prefix_and_the_verdict_is_filed_under_its_key(cq, asked):
    """Generic: the route is the registry prefix and the model id; the row is the provider's key name and the id."""
    usable, _refused, _unknown = cq.verified(["m1"], _plan(), provider="acme", prefix="acme_route/", key="ACME_KEY")
    assert asked.calls == ["acme_route/m1"] and usable == ["m1"]
    row = cq.plan_limits.load()["models"]["ACME_KEY|m1"]
    assert row["usable"] is True and row["provider"] == "acme"


def test_an_unclear_answer_is_asked_again_on_a_later_run_and_costs_a_probe(cq, asked):
    asked.says["gpt-4.1"] = (False, "RateLimitError: 429")
    assert cq.verified(["gpt-4.1"], _plan()) == ([], [], ["gpt-4.1"])
    asked.says.clear()
    assert cq.verified(["gpt-4.1"], _plan()) == (["gpt-4.1"], [], [])
    assert asked.calls == ["gpt-4.1", "gpt-4.1"]
    assert json.load(open(cq.plan_limits.FILE, encoding="utf-8"))["plans"][cq.plan_limits.KEYLESS]["probes"] == 2, \
        "both calls were spent"


def test_at_most_five_probes_per_sku_and_month(cq, asked):
    names = ["m%d" % n for n in range(9)]
    for name in names:
        asked.says[name] = (False, NOT_SUPPORTED)
    usable, refused, unknown = cq.verified(names, _plan())
    assert len(asked.calls) == 5 == cq.PROBES_PER_MONTH
    assert usable == [] and refused == names[:5] and unknown == names[5:]
    cq.verified(names, _plan())
    assert len(asked.calls) == 5, "the month's budget is spent, across runs too"


def test_probes_are_spent_only_from_the_rigs_share_of_the_quota(cq, asked):
    assert cq.verified(["a", "b"], _plan(spent=True, usable=0)) == ([], [], ["a", "b"])
    assert cq.verified(["a", "b"], _plan(usable=1)) == (["a"], [], ["b"]), "one request of share = one probe"
    assert asked.calls == ["a"]
    assert cq.verified(["a"], None) == ([], [], ["a"]), "no quota reading, no probe"


def test_a_changed_sku_or_a_new_month_asks_again(cq, asked):
    cq.verified(["a", "b"], _plan())
    assert asked.calls == ["a", "b"]
    cq.verified(["a", "b"], _plan(sku="copilot_pro"))
    assert asked.calls == ["a", "b", "a", "b"], "another plan, another set of verdicts"
    state = cq.plan_limits.load()["plans"][cq.plan_limits.KEYLESS]
    assert (state["plan"], state["probes"]) == ("copilot_pro", 2), "the old sku's record, probes included, is gone"
    cq.verified(["a", "b"], _plan(sku="copilot_pro", reset=RESET + 31 * DAY))
    assert asked.calls[-2:] == ["a", "b"] and len(asked.calls) == 6, "the month's reset drops the record"


def test_the_store_never_holds_a_secret_and_a_stale_verdict_is_asked_again(cq, asked):
    cq.verified(["a"], _plan())
    assert "SECRET" not in open(cq.plan_limits.FILE, encoding="utf-8").read()
    asked.calls.clear()
    cq.verified(["a"], _plan(), now=time.time() + cq.plan_limits.RECHECK + 1)
    assert asked.calls == ["a"], "a month old, so the plan may have changed: asked again"
