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
    registry = {e["adapter"]["signin"]["auth_provider"]: e["adapter"]["signin"]["verbs"]
                for e in _registry()["providers"] if (e.get("adapter") or {}).get("signin")}
    assert set(module.COMMANDS) == {(action, account) for account, verbs in registry.items() for action in verbs}
    for (action, account), line in module.COMMANDS.items():
        assert line == [module.DISPATCH, registry[account][action], account], "rig-panel-75: the verb is the registry's, never derived from the action"


def test_no_rig_code_holds_the_signin_table():
    with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "review-server"), encoding="utf-8") as handle:
        assert "SIGNIN_AUTH_PROVIDER" not in handle.read()
    with open(os.path.join(LITELLM, "rig-run"), encoding="utf-8") as handle:
        run = handle.read()
    assert "github_copilot|chatgpt" not in run and "provider_map.signin" in run
    assert "copilot-login" not in run and "copilot-status" not in run and "copilot-forget" not in run, "the verbs are the registry's"
    with open(os.path.join(LITELLM, "rig-api"), encoding="utf-8") as handle:
        api = handle.read()
    assert '"github_copilot"' not in api and '"chatgpt"' not in api and "copilot-login" not in api


def _rig_run(tmp_path, *argv):
    """rig-run with the checkout's provider_map and a copy of the core registry, its sign-in helper a stub that prints its arguments."""
    import subprocess
    reg = tmp_path / "providers-registry.json"
    reg.write_text(json.dumps(_registry()))
    script = tmp_path / "rig-run"
    text = open(os.path.join(LITELLM, "rig-run"), encoding="utf-8").read()
    script.write_text(text.replace("BIN=/usr/local/bin", "BIN=%s" % tmp_path).replace("STATE_DIR=/var/lib/rig-check", "STATE_DIR=%s/state" % tmp_path))
    stub = tmp_path / "copilot-signin"
    stub.write_text("#!/bin/sh\necho helper \"$@\"\n")
    stub.chmod(0o755)
    env = dict(os.environ, RIG_RUN_LIB="%s:%s" % (conftest.GATEWAY_DIR, conftest.GATEWAY_LIB), PROVIDER_REGISTRY=str(reg))
    env.pop("SSH_ORIGINAL_COMMAND", None)
    return subprocess.run(["bash", str(script)] + list(argv), capture_output=True, text=True, env=env, timeout=60)


def test_rig_run_takes_the_registrys_verbs_and_nothing_else(tmp_path):
    flows = {e["adapter"]["signin"]["auth_provider"]: e["adapter"]["signin"]["verbs"]
             for e in _registry()["providers"] if (e.get("adapter") or {}).get("signin")}
    account, verbs = sorted(flows.items())[0]
    done = _rig_run(tmp_path, verbs["start"], account)
    assert done.returncode == 0 and done.stdout.strip() == "helper start %s" % account, done.stderr
    done = _rig_run(tmp_path, verbs["forget"], account)
    assert done.stdout.strip() == "helper forget %s" % account, done.stderr
    refused = _rig_run(tmp_path, "made-up-verb", account)
    assert refused.returncode == 2 and "DENIED" in refused.stderr
    refused = _rig_run(tmp_path, verbs["start"], "not-a-registry-account")
    assert refused.returncode == 2 and "DENIED" in refused.stderr
