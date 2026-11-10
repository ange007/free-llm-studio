"""`oh-model-audit` lists what each provider offers through the registry's listing description (`provider_map.listing`, `listing_price.listed_items`):
no parser of one provider (provider-map slice 7). The payloads are the core's recorded ones (core/tests/fixtures/listings, 2026-11-10, keys never
written) and `expected.json` beside them is what this tool's hand-written parsers made of them before they were deleted."""
import json
import os

import conftest

FIX = os.path.join(conftest.CORE_ROOT, "tests", "fixtures", "listings")
HOSTS = {"integrate.api.nvidia.com": "nim", "openrouter.ai": "openrouter", "generativelanguage.googleapis.com": "google",
         "api.mistral.ai": "mistral", "api.groq.com": "groq"}


def _payload(url, headers=()):
    name = next((n for host, n in HOSTS.items() if host in url), None)
    with open(os.path.join(FIX, name + ".json"), encoding="utf-8") as handle:
        return json.load(handle)


def _audit(monkeypatch):
    monkeypatch.syspath_prepend(conftest.GATEWAY_DIR)
    path = os.path.join(conftest.RIG_GATEWAY_DIR, "oh-model-audit")
    module = conftest._load_module_from_path(path, "oh_model_audit_listing", {})
    monkeypatch.setattr(module, "get", _payload)
    monkeypatch.setattr(module, "key", lambda name: "k-" + name)
    return module


def test_the_audit_lists_what_its_hand_parsers_listed_from_the_registry_alone(monkeypatch):
    module = _audit(monkeypatch)
    with open(os.path.join(FIX, "expected.json"), encoding="utf-8") as handle:
        expected = json.load(handle)["audit"]
    found = {name: fn()[0] for name, fn in module.providers().items()}
    assert {name: found.get(name) for name in expected} == expected
    assert not any(hasattr(module, name) for name in ("nim", "openrouter_all", "google", "mistral", "groq", "provider_of")), "no parser of one provider"


def test_a_configured_route_is_read_by_its_account_not_its_prefix(monkeypatch, tmp_path):
    module = _audit(monkeypatch)
    import provider_map
    config = tmp_path / "config.yaml"
    config.write_text("model_list:\n"
                      "- model_name: code\n  litellm_params:\n    model: nvidia_nim/vendor/m\n"
                      "- model_name: plan\n  litellm_params:\n    model: mistral/mistral-large\n    api_base: %s\n" % provider_map.base_of("mistral"),
                      encoding="utf-8")
    monkeypatch.setattr(module, "CONFIG", str(config))
    assert module.configured_models() == [("code", "nim", "vendor/m"), ("plan", "mistral", "mistral-large")]
