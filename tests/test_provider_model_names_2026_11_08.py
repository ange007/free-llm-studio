"""free-llm-2026-11-08-ide-clients-call-a-provider-model-by-name-past-the-lanes.

A person in an IDE names one provider account's model, `<account>:<model>`, past the lanes. The config writer adds one `model_name` per enabled FREE
deployment (identity's account and `model_key`); the name routes to that one deployment (no fallbacks, no lane chain) and still goes through
`quota_gate`, a held deployment answers 429 with a retry-after and never another model; `workstation-key --refresh` grants the names (free only);
`/v1/models` lists what the key may call. Tier 1: the real rows, writer, gate, lane_wait and key tool; no gateway, no network.
"""
import asyncio
import copy
import importlib.machinery
import importlib.util
import json
import os

import pytest
import yaml

import conftest
import identity
from modelplan import rows

HETZNER = {"model": "openai/Qwen3.8-27B", "api_base": "https://inference.hetzner.com/v1", "api_key": "os.environ/HETZNER_INFERENCE_API_KEY"}
GROQ = {"model": "openai/Qwen3.8-27B", "api_base": "https://api.groq.com/openai/v1", "api_key": "os.environ/GROQ_API_KEY"}
NIM_PAID = {"model": "nvidia_nim/vendor/paid-one", "api_key": "os.environ/NVIDIA_NIM_API_KEY"}
OPENCODE = {"model": "openai/glm-5.3", "api_base": "https://opencode.ai/inference/go/openai/v1", "api_key": "os.environ/OPENCODE_GO_API_KEY"}


def _row(name, params, price="free", **info):
    return {"model_name": name, "litellm_params": dict(params), "model_info": dict({"price_class": price}, **info)}


def _cfg():
    """A written config: a lane with two links (one deployment twice: its head and its standby copy), a second account of the same upstream id, a paid
    row, a subscription row, and a public row left by an earlier write of a deployment that is gone."""
    return {"model_list": [
        _row("code", HETZNER, id="head", room_start=3), _row("code-fb1", GROQ), _row("code-fb2", HETZNER),
        _row("reasoning", NIM_PAID, "priced"), _row("review", OPENCODE, "included"),
        _row("bulk", {"model": "mystery/none"}, "unknown"),
        _row("hetzner:gone-model", HETZNER, public=True)],
        "router_settings": {"fallbacks": [{"code": ["code-fb1", "code-fb2"]}]}}


def _names(model_list):
    return [row["model_name"] for row in model_list]


# ---------------------------------------------------------------------------------------------- identity: the one name
def test_the_name_is_the_accounts_basket_and_identitys_model_key():
    reg = conftest.load_provider_map().load().registry
    who = identity.of_params(reg, HETZNER)
    name = identity.public_name(who, HETZNER["model"], reg)
    assert name == "%s:%s" % (identity.account_of(who), identity.model_key(HETZNER["model"], who, reg).product) and name == name.lower()
    other = identity.public_name(identity.of_params(reg, GROQ), GROQ["model"], reg)
    assert other != name and other.split(":")[0] != name.split(":")[0], "two accounts serving one upstream id are two names"
    assert identity.is_public_name(name) and not identity.is_public_name("code-fb1")


def test_a_deployment_no_account_owns_has_no_name():
    reg = conftest.load_provider_map().load().registry
    assert identity.public_name(identity.of_params(reg, {"model": "mystery/none"}), "mystery/none", reg) is None


# ---------------------------------------------------------------------------------------------- the rows
def test_one_row_per_free_deployment_and_none_for_money():
    named = rows.provider_model_rows(_cfg()["model_list"])
    names = _names(named)
    assert len(names) == 2 and names == sorted(names), names
    assert {n.split(":")[0] for n in names} == {"hetzner", "groq"}, "head and standby copy are one deployment: one name"
    assert all(n.endswith(":qwen3.8-27b") or "qwen3.8-27b" in n for n in names)
    assert not [n for n in names if n.startswith(("opencode", "nim"))], "a priced, included or unknown deployment has no name"


def test_a_public_row_is_that_deployment_alone_with_no_chain():
    cfg = _cfg()
    named = {row["model_name"]: row for row in rows.provider_model_rows(cfg["model_list"])}
    head = next(row for row in named.values() if row["model_name"].startswith("hetzner:"))
    assert head["litellm_params"] == HETZNER
    assert head["model_info"] == {"price_class": "free", "public": True}, "the lane's weight and id stay with the lane"
    assert "fallbacks" not in head and "fallbacks" not in head["litellm_params"]


def test_the_names_do_not_move_when_lanes_are_reordered_and_a_rewrite_replaces_them():
    cfg = _cfg()
    first = rows.with_provider_model_rows(cfg)
    assert "hetzner:gone-model" not in first, "a deployment that left every lane loses its name in the same write"
    again = copy.deepcopy(cfg)
    again["model_list"].reverse()
    assert rows.with_provider_model_rows(again) == first
    assert rows.with_provider_model_rows(cfg) == first and _names(cfg["model_list"]).count(first[0]) == 1, "no second copy per write"


def test_a_name_that_was_never_a_lane_is_not_a_guarded_lane():
    import gateway_store
    cfg = _cfg()
    rows.with_provider_model_rows(cfg)
    assert gateway_store.lane_names(cfg) == {"code", "reasoning", "review", "bulk"}
    gone = {"model_list": [r for r in cfg["model_list"] if not identity.is_public_name(r["model_name"])]}
    assert gateway_store.check_config(cfg, gone) == [], "dropping a public row empties no lane and moves no order"


# ---------------------------------------------------------------------------------------------- the planner writes them
def test_a_planner_write_has_them_beside_unchanged_lanes_and_chains(tmp_path, monkeypatch, capsys):
    from test_capability_carry import _lc_catalogue, _lc_policy
    from test_last_chance import _world, _written
    module, _run = _world(tmp_path, monkeypatch, capsys, _lc_catalogue(), _lc_policy(enabled=["nim"], default_lanes=False))
    assert module.main() == 0, capsys.readouterr().out
    cfg = _written(module)
    named = [r for r in cfg["model_list"] if identity.is_public_name(r["model_name"])]
    assert named, "a free deployment of the plan has a name"
    assert all(r["model_info"]["price_class"] == "free" and r["model_info"]["public"] is True for r in named)
    heads = {n for r in cfg["model_list"] for n in [r["model_name"]]} - set(_names(named))
    assert all(not identity.is_public_name(n) for n in heads)
    chained = {name for entry in cfg["router_settings"]["fallbacks"] for key, links in entry.items() for name in [key] + list(links)}
    assert not chained & set(_names(named)), "no lane chain names a public row and none starts at one"
    lane_rows = [r for r in cfg["model_list"] if not identity.is_public_name(r["model_name"])]
    module.main()                                                  # a second write over its own output: the same names, still one row each
    again = _written(module)
    assert _names([r for r in again["model_list"] if identity.is_public_name(r["model_name"])]) == _names(named)
    assert [r["litellm_params"]["model"] for r in again["model_list"] if not identity.is_public_name(r["model_name"])] == \
        [r["litellm_params"]["model"] for r in lane_rows]


# ---------------------------------------------------------------------------------------------- the gate
def test_a_held_deployment_answers_with_nothing_to_route_to_and_the_walk_is_a_429_with_retry_after(tmp_path, monkeypatch):
    from test_lane_wait import T0, RateLimitError, _lane_wait, _router, _state
    from test_quota_gate_hold import _failed, _env, _held, _nim
    _env(monkeypatch)
    from test_quota_gate import _gate
    gate = _gate(tmp_path, monkeypatch)
    handler = gate.QuotaGate()
    glm = _nim("z-ai/glm-5.3")
    _failed(handler)                                               # a 429 from the provider holds that deployment
    group = rows.provider_model_rows([_row("code", {"model": "nvidia_nim/z-ai/glm-5.3", "api_key": "k-test-1"})])[0]
    assert group["model_name"].startswith("nim:")
    assert _held(handler, [glm]) == [], "the public group holds one deployment: held, it offers nothing - another model is never put in its place"
    m = _lane_wait(monkeypatch)
    name = group["model_name"]
    router = _router(m, {"d0": (T0, 300)}, groups={name: ["d0"], "code": ["x"], "code-fb1": ["y"]})
    router.fallbacks = _cfg()["router_settings"]["fallbacks"]       # the written chains: none names the public row
    assert m.chain_of(router, name) == [name], "no lane chain behind a public name"
    walked = asyncio.run(_walk(m, router, name, RateLimitError(status_code=429), _state()))
    assert isinstance(walked, m.LaneOutOfQuota) and walked.retry_after == 300 and walked.headers["retry-after"] == "300"


async def _walk(m, router, name, error, state):
    try:
        await m._walk_again(router, name, error, state, 1)
    except Exception as raised:                                    # noqa: BLE001 - the answer is the point
        return raised


def test_a_hold_of_unknown_length_still_says_when_to_ask_again(monkeypatch):
    from test_lane_wait import _lane_wait
    m = _lane_wait(monkeypatch)
    assert m.LaneHeldOut("nim:x", None, Exception("held")).headers == {"retry-after": str(m.HELD_RETRY_SECONDS)}


# ---------------------------------------------------------------------------------------------- the key
def _tool(monkeypatch, served):
    path = os.path.join(conftest.REPO_ROOT, "core", "litellm", "workstation-key")
    loader = importlib.machinery.SourceFileLoader("t_workstation_key_%d" % next(conftest._counter), path)
    tool = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(tool)
    sent = {}

    def call(path, body=None, method="GET"):
        if path == "/model/info":
            return {"data": [{"model_name": r["model_name"], "model_info": r["model_info"]} for r in served]}, ""
        if path.startswith("/key/list"):
            return {"keys": [{"key_alias": "workstation", "token": "tok", "models": list(tool.MODELS)}]}, ""
        sent[path] = body
        return {"key": "sk-new"}, ""

    monkeypatch.setattr(tool, "call", call)
    monkeypatch.setattr("sys.argv", ["workstation-key", "--refresh"])
    return tool, sent


def test_the_refresh_grants_every_free_name_and_never_a_paid_one(monkeypatch):
    cfg = _cfg()
    rows.with_provider_model_rows(cfg)
    served = cfg["model_list"] + [_row("openai:paid-model", NIM_PAID, "priced", public=True)]      # even a mislabelled paid row is refused by its class
    tool, sent = _tool(monkeypatch, served)
    assert tool.main() == 0
    models = sent["/key/update"]["models"]
    free = [r["model_name"] for r in cfg["model_list"] if identity.is_public_name(r["model_name"])]
    assert models[:len(tool.MODELS)] == tool.MODELS and models[len(tool.MODELS):] == sorted(free)
    assert "openai:paid-model" not in models and not [n for n in models if n.startswith(("opencode", "nim"))]


def test_the_models_listing_of_that_key_shows_the_names(monkeypatch):
    import gateway_store
    cfg = _cfg()
    rows.with_provider_model_rows(cfg)
    tool, sent = _tool(monkeypatch, cfg["model_list"])
    tool.main()
    listed = [name for name in sent["/key/update"]["models"] if name in gateway_store.served_names(cfg)]    # `/v1/models`: the key's models the proxy serves
    assert [n for n in listed if identity.is_public_name(n)] == sorted(n for n in _names(cfg["model_list"]) if identity.is_public_name(n))


def test_a_gateway_that_cannot_list_its_models_changes_no_key(monkeypatch):
    tool, sent = _tool(monkeypatch, [])
    monkeypatch.setattr(tool, "call", lambda path, body=None, method="GET": (None, "HTTP 500") if path == "/model/info" else ({"keys": [{"key_alias": "workstation", "token": "t"}]}, ""))
    with pytest.raises(SystemExit):
        tool.main()
    assert sent == {}
