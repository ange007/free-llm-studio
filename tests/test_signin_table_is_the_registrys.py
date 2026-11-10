"""provider-map s08, rig side: the accounts connected by a sign-in (not a key) are the registry's `adapter.signin` - read by the panel (the carried
registry), `rig-api` (its allow-list of command lines) and `rig-run` (the providers it accepts). No table of them in the rig's code; a second
sign-in provider is registry data alone. The contract of rig-panel-75 is unchanged: the same six command lines, still an exact-match allow-list."""
import json
import os

import conftest

REGISTRY = os.path.join(conftest.GATEWAY_DIR, "providers-registry.json")
LITELLM = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "litellm")


def _registry():
    with open(REGISTRY, encoding="utf-8") as handle:
        return json.load(handle)


def test_the_panel_reads_the_signin_table_from_the_carried_registry():
    import rigcore.panel.carried_registry as carried
    data = _registry()
    assert carried.signin_providers(data) == {"github_copilot": "github_copilot", "openai_codex": "chatgpt"}
    data["providers"].append({"id": "another", "adapter": {"signin": {"auth_provider": "another-flow", "verbs": {}}}})
    assert carried.signin_providers(data)["another"] == "another-flow", "a second sign-in provider is registry data alone"
    assert carried.signin_providers({}) == {}


def test_rig_api_builds_its_allow_list_from_the_registry(monkeypatch):
    monkeypatch.syspath_prepend(conftest.GATEWAY_DIR)
    module = conftest._load_module_from_path(os.path.join(LITELLM, "rig-api"), "rig_api_signin", {})
    assert set(module.COMMANDS) == {(action, account) for account in ("chatgpt", "github_copilot") for action in ("start", "status", "forget")}
    assert module.COMMANDS[("start", "github_copilot")] == [module.DISPATCH, "copilot-login", "github_copilot"], "rig-panel-75: start is rig-run's copilot-login"
    assert module.COMMANDS[("forget", "chatgpt")] == [module.DISPATCH, "copilot-forget", "chatgpt"]


def test_no_rig_code_holds_the_signin_table():
    with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "review-server"), encoding="utf-8") as handle:
        assert "SIGNIN_AUTH_PROVIDER" not in handle.read()
    with open(os.path.join(LITELLM, "rig-run"), encoding="utf-8") as handle:
        run = handle.read()
    assert "github_copilot|chatgpt" not in run and "provider_map.signin" in run
    with open(os.path.join(LITELLM, "rig-api"), encoding="utf-8") as handle:
        api = handle.read()
    assert '"github_copilot"' not in api and '"chatgpt"' not in api
