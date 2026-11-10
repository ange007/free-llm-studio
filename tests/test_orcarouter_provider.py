"""OrcaRouter as a provider (docs.orcarouter.ai/routing/free-models), added as DATA in providers-registry.json.

Three facts the gateway has to get right with no code that names the provider:
  * the entry makes the `-free` ids free and every other id priced (`adapter.catalog.free_marker`), and is known by its endpoint,
    its prefix and its key variable everywhere at once; it is off until a key is pasted (`installed: false`);
  * a 429 `free_rate_limited` carries the exact wait in `Retry-After` (the header, or `retry_after_seconds` in the body): the model is
    held for exactly that, past the 15 minutes any other hint is capped at, and never for longer than a day;
  * a 400 `free_rate_limited` / `err_free_prompt_cap` is the size of OUR request (`adapter.size_refusal`): `model-health` files it as
    `too_big`, not as the model's failure.
Tier 1: stdlib only, no host, no network, no key."""
import json
import os

import pytest

import conftest
from test_quota_gate import NOW, _gate
from test_quota_gate_hold import _Err429, _failed

LITELLM = conftest.GATEWAY_DIR
REGISTRY = os.path.join(LITELLM, "providers-registry.json")
HEALTH = os.path.join(LITELLM, "model-health")
BASE = "https://api.orcarouter.ai/v1"

# The shapes the docs give (message localised, no numbers): the 429 of a full window, and the 400 of the prompt cap.
RATE_BODY = ('{"error":{"message":"Free rate limit reached","type":"rate_limit_error","code":"free_rate_limited",'
             '"metadata":{"reason":"err_free_rate","retry_after_seconds":%d,"buy_credits_url":"https://orcarouter.ai/topup"}}}')
CAP_BODY = ('{"error":{"message":"Prompt too long for the free tier","type":"invalid_request_error","code":"free_rate_limited",'
            '"metadata":{"reason":"err_free_prompt_cap","retryable":false,"buy_credits_url":"https://orcarouter.ai/topup"}}}')


@pytest.fixture
def pm():
    return conftest.load_provider_map()


@pytest.fixture
def entry():
    with open(REGISTRY, encoding="utf-8") as handle:
        return next(item for item in json.load(handle)["providers"] if item["id"] == "orcarouter")


def test_the_entry_is_off_until_a_key_exists_and_is_metered_with_a_free_marker(entry):
    assert entry["installed"] is False and entry["free"] is False
    assert entry["env"] == ["ORCAROUTER_API_KEY"] and entry["api_base"] == BASE
    assert entry["allowance"] == "orcarouter" and entry["class"] == "aggregator"
    assert entry["adapter"]["catalog"] == {"url": BASE + "/models", "auth": "bearer", "free_marker": "-free"}
    assert entry["adapter"]["quota"]["billing"] == "metered"


def test_the_free_ids_are_free_and_nothing_else_is(pm):
    for model in ("deepseek/deepseek-v4-flash-free", "deepseek/deepseek-v4-pro-free", "z-ai/glm-5.3-flash-free"):
        assert pm.row_price_class({"provider": "orcarouter", "id": model}) == ("free", "marker"), model
    assert pm.row_price_class({"provider": "orcarouter", "id": "deepseek/deepseek-v4-flash"})[0] != "free", "dropping the suffix bills"


def test_it_is_known_by_its_endpoint_prefix_and_key_everywhere(pm):
    assert pm.basket_of("orcarouter") == pm.basket_of("orcarouter/free") == "orcarouter"
    assert pm.basket_of(BASE) == "orcarouter"
    assert pm.deployment_basket({"model": "openai/deepseek/deepseek-v4-flash-free", "api_base": BASE}) == "orcarouter"
    assert pm.env_of("orcarouter") == "ORCAROUTER_API_KEY" and pm.route_prefix("orcarouter") == "openai/"


def test_a_retry_after_header_is_the_exact_hold_even_past_fifteen_minutes(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    assert module.hold_hint("orcarouter", "429", {"retry-after": "17"}, NOW) == NOW + 17
    assert module.hold_hint("orcarouter", "429", {"retry-after": "3600"}, NOW) == NOW + 3600, "a window that resets in an hour is held an hour"
    assert module.hold_hint("orcarouter", "429", {"retry-after": "9000000"}, NOW) == NOW + module.HOLD_DAY_MAX, "never longer than a day"
    assert module.hold_hint("orcarouter", "429", {"retry-after": "0"}, NOW) is None, "a zero says nothing: the 60 s start"


def test_the_body_carries_the_retry_after_where_the_header_did_not_arrive(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    assert module.hold_hint("orcarouter", RATE_BODY % 42, {}, NOW) == NOW + 42
    assert module.hold_hint("orcarouter", RATE_BODY % 5400, {}, NOW) == NOW + 5400
    assert module.hold_hint("orcarouter", RATE_BODY % 5400, {"retry-after": "30"}, NOW) == NOW + 30, "the header is the first word"
    saturated = RATE_BODY.replace('"retry_after_seconds":%d,', "")
    assert module.hold_hint("orcarouter", saturated, {}, NOW) is None, "a saturated upstream names no wait: the doubling hold"


def test_other_hints_keep_their_fifteen_minute_cap(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    body = '{"error":{"message":"Rate limit exceeded","code":429,"metadata":{"headers":{"X-RateLimit-Reset":"%d"}}}}' % ((NOW + 7200) * 1000)
    assert module.hold_hint("openrouter", body, {}, NOW) == NOW + 900
    assert module.hold_hint("groq", "429", {"x-ratelimit-reset": "7200"}, NOW) == NOW + 900


def test_a_429_from_a_free_model_holds_that_model_for_its_retry_after(tmp_path, monkeypatch):
    monkeypatch.setenv("ORCAROUTER_API_KEY", "k-test-orca")
    module = _gate(tmp_path, monkeypatch)
    handler = module.QuotaGate()
    error = _Err429(RATE_BODY % 1800)
    error.litellm_response_headers = {"Retry-After": "1800"}
    _failed(handler, model="openai/z-ai/glm-5.3-flash-free", key="k-test-orca", provider="openai", error=error)
    assert module.HOLDS[("ORCAROUTER_API_KEY", "z-ai/glm-5.3-flash-free")][0] == NOW + 1800


def _health(monkeypatch):
    module = conftest._load_module_from_path(HEALTH, "model_health_orcarouter", {})
    monkeypatch.setattr(module, "REGISTRY", REGISTRY)
    return module


def test_the_prompt_cap_400_is_the_size_of_our_request_not_the_models_failure(monkeypatch):
    module = _health(monkeypatch)
    assert module.size_markers() == ["err_free_prompt_cap"] and module.size_markers()[0] in CAP_BODY
    assert module.classify("BadRequestError", "400", BASE, size_fault=True) == "too_big"
    assert module.classify("BadRequestError", "400", BASE, size_fault=False) == "other", "a 400 with no size word is still counted, never acted on"
    assert module.classify("RateLimitError", "429", BASE, size_fault=False) == "throttled", "the rate window is a throttle, not a size"


def test_the_spend_log_query_asks_for_the_registry_marker(monkeypatch):
    # model-health reads the log once through core spend_window and counts in Python (core 8c5c7b0): the registry marker is in the size rule
    module = _health(monkeypatch)
    assert "err_free_prompt_cap" in module.size_markers_sql() and "%" not in module.size_markers_sql()
    module._CALLS.update(at=None, since=None, rows=None, error="")
    now = 1_800_000_000.0
    row = {"start_us": int((now - 60) * 1e6), "key_alias": "room-x", "status": "failure", "api_base": "https://orca.example/v1",
           "custom_llm_provider": "openai", "model": "m", "model_group": "code", "prompt_tokens": 10, "completion_tokens": 0,
           "error_information": {"error_class": "BadRequestError", "error_code": "400", "error_message": "err_free_prompt_cap"}}
    groups, error = module.rows_from_log(30, now=now, read=lambda columns, since: [dict(row)])
    assert error == "" and groups, "the stubbed read is the only source: no database, no network"
    assert any("1" in [str(cell) for cell in (g if isinstance(g, (list, tuple)) else g.values())] for g in groups), "the marker counts as a size refusal"


def test_a_marker_that_is_not_a_plain_word_never_reaches_the_query(monkeypatch):
    module = _health(monkeypatch)
    registry = {"providers": [{"adapter": {"size_refusal": ["ok_word", "x'); drop table y; --", "a|b", "ab"]}},
                              {"adapter": {"size_refusal": "not a list"}}, {"id": "none"}]}
    assert module.size_markers(registry) == ["ok_word"]
    assert module.size_markers_sql(registry) == "|ok_word"
