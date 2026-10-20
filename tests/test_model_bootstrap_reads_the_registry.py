"""`model-bootstrap` carried its own tables of twelve providers (route prefix, key variable, endpoint); the registry is the one
table now, read through `provider_map`. The rows it writes for those twelve must be the rows it wrote before, and a provider
only the registry lists must be as usable as they are."""
import importlib.machinery
import importlib.util
import json
import os
import sys

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR

# The tables the tool carried until now: the oracle for "what it wrote before".
OLD_PREFIX = {
    "nim": "nvidia_nim/", "openrouter": "openrouter/", "google": "gemini/", "mistral": "mistral/",
    "groq": "groq/", "ollama": "ollama_chat/", "cerebras": "cerebras/", "sambanova": "sambanova/",
    "llm7": "openai/", "chutes": "openai/", "together": "together_ai/", "deepinfra": "deepinfra/",
}
OLD_KEY_ENV = {
    "nim": "NVIDIA_NIM_API_KEY", "openrouter": "OPENROUTER_API_KEY", "google": "GEMINI_API_KEY",
    "mistral": "MISTRAL_API_KEY", "groq": "GROQ_API_KEY", "cerebras": "CEREBRAS_API_KEY",
    "sambanova": "SAMBANOVA_API_KEY", "llm7": "LLM7_API_KEY", "chutes": "CHUTES_API_KEY",
    "together": "TOGETHER_API_KEY", "deepinfra": "DEEPINFRA_API_KEY",
}
OLD_API_BASE = {"llm7": "https://api.llm7.io/v1", "chutes": "https://llm.chutes.ai/v1"}


def _old_entry(row, alias, ollama_base):
    """`entry()` as it was written with the tables, copied from the commit before this change."""
    api_base = dict(OLD_API_BASE, ollama=ollama_base)
    prefix = OLD_PREFIX.get(row["basket"], "hosted_vllm/")
    if prefix == "openai/":
        prefix = "hosted_vllm/"
    params = {"model": prefix + row["id"], "timeout": 120}
    env = OLD_KEY_ENV.get(row["basket"])
    if env:
        params["api_key"] = "os.environ/" + env
    base = api_base.get(row["basket"])
    if base:
        params["api_base"] = base
    if row["basket"] == "ollama":
        params["num_ctx"] = 8192
        params["think"] = False
        params["input_cost_per_token"] = params["output_cost_per_token"] = 0
        return {"model_name": alias, "litellm_params": params, "model_info": {"max_input_tokens": 8192 - 2048}}
    return {"model_name": alias, "litellm_params": params}


def _load(tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    if LITELLM not in sys.path:
        sys.path.insert(0, LITELLM)
    loader = importlib.machinery.SourceFileLoader("t_model_bootstrap_%d" % next(conftest._counter), os.path.join(LITELLM, "model-bootstrap"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    env_file = tmp_path / "env"
    monkeypatch.setattr(module, "OLLAMA_ENV_FILE", str(env_file))
    monkeypatch.setattr(module, "ollama_listening", lambda: False)
    return module, env_file


def test_the_tool_carries_no_provider_tables(tmp_path, monkeypatch):
    module, _env = _load(tmp_path, monkeypatch)
    assert not [name for name in ("PREFIX", "KEY_ENV", "API_BASE") if hasattr(module, name)]


def test_the_rows_of_the_twelve_providers_are_the_rows_the_tables_gave(tmp_path, monkeypatch):
    module, _env = _load(tmp_path, monkeypatch)
    for basket in OLD_PREFIX:
        row = {"basket": basket, "id": "vendor/model-x"}
        assert module.entry(row, "code") == _old_entry(row, "code", module.OLLAMA_BASE), basket
    row = {"basket": "a-basket-the-registry-has-never-heard-of", "id": "m"}
    assert module.entry(row, "code") == _old_entry(row, "code", module.OLLAMA_BASE), "unknown: hosted_vllm, no key, no base"


def test_a_basket_is_configured_by_the_variable_the_registry_names(tmp_path, monkeypatch):
    module, env_file = _load(tmp_path, monkeypatch)
    env_file.write_text("".join('%s="sk-x"\n' % name for name in OLD_KEY_ENV.values()) + "OTHER=1\n")
    baskets = list(OLD_PREFIX)
    expect = {b for b in baskets if b in OLD_KEY_ENV}
    assert module.configured(baskets) == expect
    env_file.write_text("")
    assert module.configured(baskets) == set()


def test_a_provider_only_the_registry_lists_is_a_candidate_like_the_twelve(tmp_path, monkeypatch):
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"providers": [
        {"id": "acme", "allowance": "acme", "prefix": "acme/", "env": ["ACME_API_KEY"]},
        {"id": "gen1", "prefix": "openai/", "api_base": "https://gen1.example/v1", "env": ["GEN1_KEY"]},
        {"id": "gen2", "prefix": "openai/", "api_base": "https://gen2.example/v1", "env": ["GEN2_KEY"]},
    ]}))
    monkeypatch.setenv("LITELLM_REGISTRY", str(registry))
    module, env_file = _load(tmp_path, monkeypatch)
    module.provider_map.reset()
    env_file.write_text('ACME_API_KEY="k"\nGEN1_KEY="k"\n')
    assert module.configured(["acme", "gen1", "gen2"]) == {"acme", "gen1"}
    assert module.entry({"basket": "acme", "id": "m"}, "code")["litellm_params"] == {
        "model": "acme/m", "timeout": 120, "api_key": "os.environ/ACME_API_KEY"}
    assert module.entry({"basket": "gen1", "id": "m"}, "code")["litellm_params"] == {
        "model": "hosted_vllm/m", "timeout": 120, "api_key": "os.environ/GEN1_KEY", "api_base": "https://gen1.example/v1"}
