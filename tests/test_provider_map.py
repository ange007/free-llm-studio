"""provider_map (core/litellm/provider_map.py): the one reader of providers-registry.json that the gateway's
gates, the planner and the tools name a provider through (rig-model-2026-10-04-provider-map-s01 / s02 / s03).

The tables this replaced are written out below as they were - the answers they gave are the spec - and compared with what
the registry now derives, for every provider the registry lists. Then the two things the old tables could not do: a
provider added to the registry is known everywhere at once, and a second local runtime is the local floor with no code
change. Tier 1: stdlib only, no host, no network."""
import asyncio
import importlib.util
import json
import os

import pytest

import conftest
from test_quota_gate import _dep, _gate

LITELLM = conftest.GATEWAY_DIR
REGISTRY = os.path.join(LITELLM, "providers-registry.json")

# ---- the tables this change deleted, as they were (quota_gate.PREFIX_OF, budget_gate / model-daily-cap / provider-state
# PROVIDER_BUCKET, tool_probe + model-context-bench PREFIX_TO_PROVIDER, model-usage-json AS_POLICY and AS_POLICY_BY_HOST,
# model-plan PREFIX / KEY_ENV / API_BASE, last_chance.SAME_ACCOUNT)
OLD_BUCKET = {"nvidia_nim": "nim", "openrouter": "openrouter", "gemini": "google", "ollama_chat": "ollama"}
OLD_AS_POLICY = {"gemini": "google", "google": "google", "nvidia_nim": "nim", "nim": "nim", "ollama": "ollama", "ollama_chat": "ollama", "openrouter": "openrouter",
                 "mistral": "mistral", "groq": "groq"}
OLD_HOST = {"opencode.ai": "opencode-go", "api.llm7.io": "llm7", "generativelanguage.googleapis.com": "google",
            "integrate.api.nvidia.com": "nim", "openrouter.ai": "openrouter", "api.mistral.ai": "mistral",
            "api.groq.com": "groq", "api.cloudflare.com": "cloudflare", "localhost:11434": "ollama",
            "127.0.0.1:11434": "ollama"}
OLD_PREFIX_OF = {"nim": "nvidia_nim", "google": "gemini", "openrouter-free": "openrouter", "openrouter": "openrouter",
                 "mistral": "mistral", "groq": "groq"}
OLD_ROUTE_PREFIX = {"google": "gemini/", "mistral": "mistral/", "nim": "nvidia_nim/", "ollama": "ollama_chat/",
                    "openrouter": "openrouter/", "openrouter-free": "openrouter/", "groq": "groq/", "opencode-go": "openai/"}
OLD_KEY_ENV = {"google": "GEMINI_API_KEY", "mistral": "MISTRAL_API_KEY", "nim": "NVIDIA_NIM_API_KEY",
               "openrouter": "OPENROUTER_API_KEY", "openrouter-free": "OPENROUTER_API_KEY",
               "opencode-go": "OPENCODE_GO_API_KEY", "groq": "GROQ_API_KEY"}
OLD_SAME_ACCOUNT = (("openrouter", "openrouter-free"), ("opencode", "opencode-go"), ("nvidia_nim", "nim"))


@pytest.fixture
def pm():
    module = conftest.load_provider_map()
    module.RECHECK_SECONDS = 0
    return module


def _registry(tmp_path, monkeypatch, providers, name="registry.json"):
    path = tmp_path / name
    path.write_text(json.dumps({"providers": providers}), encoding="utf-8")
    monkeypatch.setenv("LITELLM_REGISTRY", str(path))
    return path


def test_the_old_tables_answer_the_same_from_the_registry(pm):
    for head, basket in OLD_BUCKET.items():
        assert pm.basket_of(head) == basket, head
    for sdk, basket in OLD_AS_POLICY.items():
        assert pm.basket_of(sdk) == basket, sdk
    for host, basket in OLD_HOST.items():
        assert pm.basket_of(host) == basket, host
        assert pm.basket_of("https://%s/v1/chat/completions" % host) == basket, host
    for basket, word in OLD_PREFIX_OF.items():
        assert pm.prefix_of(basket) == word, basket
    assert pm.prefix_of("cloudflare") is None and pm.prefix_of("opencode-go") is None, "a generic prefix names no provider"
    for basket, prefix in OLD_ROUTE_PREFIX.items():
        assert pm.route_prefix(basket) == prefix, basket
    for basket, env in OLD_KEY_ENV.items():
        assert pm.env_of(basket) == env, basket
    assert pm.env_of("ollama") is None, "a local runtime holds no key"
    assert pm.base_of("opencode-go") == "https://opencode.ai/inference/go/openai/v1"
    assert pm.base_of("nim") is None and pm.base_of("google") is None, "a native SDK brings its own endpoint"
    for pair in OLD_SAME_ACCOUNT:
        assert pm.same_account(*pair) and pm.account_names(pair[0]) == set(pair)


def test_every_registry_entry_is_known_by_every_name_it_goes_by(pm):
    registry = json.load(open(REGISTRY, encoding="utf-8"))
    view = pm.load()
    for item in registry["providers"]:
        basket = item.get("allowance") or item["id"]
        assert pm.basket_of(basket) == basket and pm.basket_of(item["id"]) == basket, item["id"]
        for key in ("prefix", "route_prefix"):
            word = (item.get(key) or "").rstrip("/")
            if word and word not in view.generic:
                assert pm.basket_of(word + "/some-model") == basket, (item["id"], key)
        base = item.get("api_base") or ""
        if base and not base.startswith("os.environ/") and view.at(base) is not None:
            assert pm.basket_of(base) == basket, item["id"]
    assert pm.basket_of("openai/some-model") is None, "the generic prefix names no provider"


def test_a_deployment_is_told_by_its_endpoint_before_its_prefix(pm):
    assert pm.deployment_basket({"model": "openai/glm-5.3", "api_base": "https://api.llm7.io/v1"}) == "llm7"
    assert pm.deployment_basket({"model": "openai/x", "api_base": "os.environ/CLOUDFLARE_API_BASE"}) == "cloudflare"
    assert pm.deployment_basket({"model": "openai/x", "api_base": "https://unknown.example/v1"}) == ""
    assert pm.deployment_basket({"model": "nvidia_nim/nvidia/x"}) == "nim"
    assert pm.deployment_basket({"model": "ollama_chat/qwen3:4b", "api_base": "http://192.168.1.112:11434"}) == "ollama"
    assert pm.deployment_basket({"model": "somevendor/x"}) == "somevendor", "an unknown prefix stays as written"
    assert pm.names_of_params({"model": "gemini/x"}) == {"gemini", "google"}
    assert pm.names_of_params({"model": "openai/x", "api_base": "https://opencode.ai/inference/go/openai/v1"}) == {"opencode", "opencode-go", "opencode_go"}, "the endpoint names it: every spelling, the prefix word too"


def test_the_local_floor_is_the_registry_flag_and_not_a_name(pm):
    registry = json.load(open(REGISTRY, encoding="utf-8"))
    local = {item["id"] for item in registry["providers"] if item.get("access") == "local"}
    assert {"ollama", "lmstudio", "llamacpp"} <= local
    for item in registry["providers"]:
        assert pm.is_local(item["id"]) == (item["id"] in local), item["id"]
    for route in ("ollama_chat/qwen3:8b", "ollama/qwen3:8b"):
        assert pm.is_local(route), route
    for route in ("nvidia_nim/x", "openai/gpt", "gemini/flash", "openrouter/free", "", None, "qwen3:8b"):
        assert not pm.is_local(route), route
    assert pm.is_local("openai/anything", "http://127.0.0.1:1234/v1"), "a local runtime behind the generic prefix: by its endpoint"
    assert pm.written_route("ollama/x") == "ollama_chat/x" and pm.written_route("ollama_chat/x") == "ollama_chat/x"


def test_a_provider_added_to_the_registry_is_known_everywhere_at_once(tmp_path, monkeypatch, pm):
    _registry(tmp_path, monkeypatch, [
        {"id": "acme", "allowance": "acme-free", "prefix": "acme_ai/", "api_base": "https://api.acme.test/v1",
         "env": ["ACME_API_KEY"], "access": "free_tier"},
        {"id": "shared_a", "prefix": "shared/", "api_base": "https://a.test/v1", "env": ["A_KEY"], "hosts": ["both.test"]},
        {"id": "shared_b", "prefix": "shared/", "api_base": "https://b.test/v1", "env": ["B_KEY"], "hosts": ["both.test"]}])
    assert pm.basket_of("acme_ai/model") == "acme-free" and pm.basket_of("acme") == "acme-free"
    assert pm.basket_of("https://api.acme.test/v1/chat/completions") == "acme-free"
    assert pm.prefix_of("acme-free") == "acme_ai" and pm.route_prefix("acme-free") == "acme_ai/"
    assert pm.env_of("acme-free") == "ACME_API_KEY" and not pm.is_local("acme_ai/x")
    assert pm.basket_of("shared/x") is None and pm.is_generic("shared"), "a prefix two providers carry names neither"
    assert pm.basket_of("https://both.test/v1") is None, "a host two providers serve names neither"
    assert pm.basket_of("https://a.test/v1") == "shared_a"


def test_a_registry_that_cannot_be_read_is_a_loud_error_and_a_good_copy_survives_a_bad_one(tmp_path, monkeypatch, pm):
    monkeypatch.setenv("LITELLM_REGISTRY", str(tmp_path / "missing.json"))
    pm.reset()
    with pytest.raises(pm.RegistryError):
        pm.basket_of("nvidia_nim/x")
    path = _registry(tmp_path, monkeypatch, [])
    pm.reset()
    with pytest.raises(pm.RegistryError):
        pm.basket_of("nvidia_nim/x")
    path.write_text(json.dumps({"providers": [{"id": "acme", "prefix": "acme/"}]}), encoding="utf-8")
    assert pm.basket_of("acme/x") == "acme"
    path.write_text("{ not json", encoding="utf-8")
    assert pm.basket_of("acme/x") == "acme", "the last good copy is kept when the file turns unreadable"
    path.write_text(json.dumps({"providers": [{"id": "other", "prefix": "other/"}]}), encoding="utf-8")
    os.utime(path, (1, 1))
    assert pm.basket_of("other/x") == "other" and pm.basket_of("acme/x") is None, "a changed file is read again"


def test_the_gate_names_providers_through_the_registry(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    cf = _dep("openai/@cf/openai/gpt-oss-120b", api_base="https://api.cloudflare.com/client/v4/accounts/x/ai/v1")
    for route, params, provider in (("nvidia_nim/nvidia/x", {}, "nvidia_nim"), ("gemini/gemini-3.6-flash", {}, "gemini"),
                                    ("openrouter/qwen/x:free", {}, "openrouter"), ("mistral/codestral", {}, "mistral"),
                                    ("groq/llama", {}, "groq"), ("ollama_chat/qwen3:4b", {}, "ollama_chat"),
                                    ("openai/glm", {"api_base": "https://opencode.ai/inference/go/openai/v1"}, "opencode-go"),
                                    ("openai/x", {"api_base": "https://unknown.example/v1"}, "")):    # a generic prefix nobody proves names nobody
        assert module.provider_of(_dep(route, **params))[0] == provider, route
    assert module.provider_of(cf)[0] == "cloudflare"
    assert module._name("nim") == "nvidia_nim" and module._name("openrouter-free") == "openrouter"
    assert module._name("cloudflare") == "cloudflare" and module._name("opencode-go") == "opencode-go"
    assert module._monthly("mistral") and not module._monthly("nim"), "a monthly allowance is registry data (adapter.reset)"
    assert module.provider_map.adapter("gemini").get("day_zone") == "America/Los_Angeles"
    # one pool whether it is read from a deployment or from a failure event, even behind a generic prefix
    assert module.pool_of("llm7", "openai/gpt-x", "k")[1] == module.pool_of("openai", "gpt-x", "k")[1] == "gpt-x"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_small_gates_and_tools_use_the_same_answers(tmp_path):
    budget = _load(os.path.join(conftest.GATEWAY_LIB, "budget_gate.py"), "t_pmap_budget_gate")
    assert budget.provider_of("nvidia_nim/foo") == "nim" and budget.provider_of("mistral") == "mistral"
    assert budget.is_local("ollama_chat/qwen3:4b") and not budget.is_local("nvidia_nim/foo")
    prune = _load(os.path.join(conftest.GATEWAY_LIB, "prune_guard.py"), "t_pmap_prune_guard")
    cfg = {"model_list": [{"model_name": "agent", "litellm_params": {"model": "ollama_chat/qwen3:8b"}},
                          {"model_name": "code", "litellm_params": {"model": "nvidia_nim/x"}},
                          {"model_name": "lm", "litellm_params": {"model": "openai/x", "api_base": "http://127.0.0.1:1234/v1"}}]}
    assert prune.local_aliases(cfg) == {"agent", "lm"}
    probe = _load(os.path.join(conftest.GATEWAY_LIB, "tool_probe.py"), "t_pmap_tool_probe")
    assert probe.store_key_of("nvidia_nim/nvidia/x") == "nim|nvidia/x" and probe.store_key_of("gemini/g") == "google|g"
    assert probe.store_key_of("openrouter/qwen/x") == "openrouter|qwen/x", "the stores file OpenRouter under its own name"
    assert probe.store_key_of("openai/glm") is None and probe.store_key_of("nothing") is None, "a generic prefix with no endpoint names nobody (there is no owner of a bare route)"
    assert probe.store_key_of("openai/glm", "https://opencode.ai/inference/go/openai/v1") == "opencode-go|glm"
    assert probe.litellm_model_for("nim", "nvidia/x", path=str(tmp_path / "none"))[0] == "nvidia_nim/nvidia/x"
    last = _load(os.path.join(LITELLM, "last_chance.py"), "t_pmap_last_chance")
    assert {"openrouter", "openrouter-free"} <= last.names_of({"last_chance": {"openrouter-free": 1}})
    assert {"nim", "nvidia_nim"} <= last.names_of({"last_chance": {"nvidia_nim": 1}})


def _model(provider, id_, **extra):
    row = {"provider": provider, "id": id_, "quality": 70.0, "context": 100000, "latency": 1000, "capacity": 1000,
           "free": True, "tool_call": True, "categories": {}, "bench": None, "checked": None, "price_in": 0.0,
           "price_out": 0.0, "probe_slow": False}
    row.update(extra)
    return row


def _chain(tmp_path, monkeypatch, registry, local_provider):
    """The providers of a `fast` chain over three cloud models and one local one, which provider's rows are the local floor."""
    if registry is not None:
        _registry(tmp_path, monkeypatch, registry)
    module = conftest.load_model_plan(tmp_path)
    tier = {"want": "speed", "request_tokens": 2000, "min_quality": 30}
    pol = {"enabled": ["nim", local_provider], "paid": {}, "paid_tiers": [], "paid_fallback_only": [], "require_tool_calls": [],
           "midchain_unsafe": [], "capacity": {"nim": 57600}, "model_capacity": {}, "local_floor": "qwen3:4b", "chain_depth": 6,
           "deny": {}, "tiers": {"fast": tier}}
    local = _model(local_provider, "qwen3:4b", quality=95, context=262144, capacity=1000000)
    cloud = [_model("nim", "model-%d" % n, quality=40 + n, capacity=57600) for n in range(3)]
    picked, _full = module.plan_lane("fast", tier, [local] + cloud, pol)
    return module, tier, pol, local, [m["provider"] == local_provider for m in picked], [m["provider"] for m in picked]


def test_a_second_local_runtime_is_the_floor_with_no_code_change(tmp_path, monkeypatch):
    """LM Studio, as a synthetic `access: local` entry with no Ollama in the registry at all, is planned exactly as Ollama is:
    the same chain with the local row in the same place, never a head, never widened into a lane, and given its own runtime's
    window and parameters from its `adapter`."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    _m, _t, _p, _l, as_ollama, _providers = _chain(tmp_path / "a", monkeypatch, None, "ollama")
    synthetic = [
        {"id": "nvidia_nim", "allowance": "nim", "prefix": "nvidia_nim/", "env": ["NVIDIA_NIM_API_KEY"]},
        {"id": "lmstudio", "allowance": "lmstudio", "prefix": "lmx/", "access": "local", "env": ["LMX_BASE_URL"], "secret": False,
         "api_base": "http://127.0.0.1:1234/v1", "adapter": {"num_ctx": 4096, "output_reserve": 1024, "params": {"think": False}}}]
    module, tier, pol, local, as_lmstudio, providers = _chain(tmp_path / "b", monkeypatch, synthetic, "lmstudio")
    assert as_lmstudio == as_ollama and as_lmstudio.count(True) == 1 and not as_lmstudio[0], (as_ollama, providers)
    assert module.local_window() == (4096, 1024)
    assert module.head_blocked(dict(local), "fast", pol)
    assert "local floor" in module.widen_blocker(dict(local), tier, pol, "fast")
    cfg = {"model_list": [{"model_name": "bulk-fb6", "litellm_params": {"model": "lmx/qwen3:4b", "api_base": "http://127.0.0.1:1234/v1"}},
                          {"model_name": "x", "litellm_params": {"model": "nvidia_nim/y"}}]}
    [(entry, changed)] = module.local_window_rows(cfg)
    row = cfg["model_list"][0]
    assert changed == ["bulk-fb6"] and row["litellm_params"]["num_ctx"] == 4096 and row["litellm_params"]["think"] is False
    assert row["model_info"]["max_input_tokens"] == 3072 and "num_ctx" not in cfg["model_list"][1]["litellm_params"]
    assert module.local_endpoints(cfg) == [("lmstudio", "http://127.0.0.1:1234/v1", 1, 0)]


def test_two_plans_of_one_vendor_on_one_host_are_told_apart_by_their_endpoint(pm):
    """OpenCode Zen (metered, with free models) and Go (a subscription) are two registry entries on one host. A host alone still names the
    entry that owns the generic prefix (what it has always answered); an endpoint, or a request URL under it, names its own."""
    zen_base, go_base = "https://opencode.ai/zen/v1", "https://opencode.ai/inference/go/openai/v1"
    assert pm.basket_of("opencode.ai") == "opencode-go"
    assert pm.basket_of(zen_base) == "opencode-zen" and pm.basket_of(zen_base + "/chat/completions") == "opencode-zen"
    assert pm.basket_of(go_base) == "opencode-go" and pm.basket_of(go_base + "/chat/completions") == "opencode-go"
    assert pm.deployment_basket({"model": "openai/space-bunny-free", "api_base": zen_base}) == "opencode-zen"
    assert pm.deployment_basket({"model": "openai/glm-5.2", "api_base": go_base}) == "opencode-go"
    assert pm.env_of("opencode-zen") == "OPENCODE_ZEN_API_KEY" and pm.env_of("opencode-go") == "OPENCODE_GO_API_KEY", "two plans, two keys (2026-10-07: one shared name let removing Zen delete Go's key)"
    assert pm.basket_of("opencode_zen/some-model") == "opencode-zen"
    assert not pm.same_account("opencode-zen", "opencode-go"), "two plans are two allowances"
