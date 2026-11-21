# -*- coding: utf-8 -*-
"""The opencode web stack (devtools-stacks/opencode, 2026-11-09): where rig-ship puts its files, what rig-stack-env writes for it, what its
config names, and that a key is never taken from anything but the gateway's own output. No host."""
import importlib.machinery
import importlib.util
import json
import os
import re
import sys

import conftest
from test_rig_ship import rs

STACK = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "opencode")


def load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def test_the_stack_files_are_written_into_its_folder_on_ct_109_and_nothing_else_is_refused():
    for name in ("Dockerfile", "compose.yaml", "opencode.json"):
        res = rs.resolve("devtools-stacks/opencode/" + name)
        assert res.kind == "files" and [(t.host, t.live) for t in res.targets] == [("109", "/opt/stacks/opencode/" + name)]
    assert rs.resolve("devtools-stacks/host-scripts/rig-opencode").kind == "files"
    routes = rs.resolve("devtools-stacks/proxy/dynamic.yml")
    assert [t.live for t in routes.targets] == ["/opt/stacks/proxy/dynamic.yml"]
    assert any(host == "109" and p.match("/opt/stacks/proxy/dynamic.yml") for host, p, _u, _c in rs.RUN_ON_WRITE)


def test_the_config_reaches_the_gateway_through_env_names_and_holds_no_secret():
    with open(os.path.join(STACK, "opencode.json"), encoding="utf-8") as fh:
        conf = json.load(fh)
    free = conf["provider"]["free-llm"]
    assert free["options"] == {"baseURL": "{env:FREE_LLM_URL}/v1", "apiKey": "{env:FREE_LLM_KEY}"}
    assert sorted(free["models"]) == ["code", "fast", "lane", "review", "strong"]
    assert conf["model"] == "free-llm/lane" and conf["small_model"] == "free-llm/fast"


def test_the_compose_file_publishes_4096_and_mounts_the_projects_as_the_canvas_does():
    text = open(os.path.join(STACK, "compose.yaml"), encoding="utf-8").read()
    assert "- 4096:4096" in text and "env_file: .env" in text
    assert "${WORKSPACE_ROOT}:/workspace" in text and "${PROJECTS_ROOT}:${PROJECTS_ROOT}" in text and "opencode-data:/home/opencode" in text


def test_rig_stack_env_plans_the_opencode_env_and_generates_the_password_once(monkeypatch, tmp_path):
    mod = load(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-stack-env"), "rig_stack_env_oc")
    rows = {name: how for stack, name, how, _v, _w in mod.plan() if stack == "opencode"}
    assert rows == {"FREE_LLM_URL": "fill", "WORKSPACE_ROOT": "fill", "PROJECTS_ROOT": "fill",
                    "OPENCODE_SERVER_PASSWORD": "generate", "FREE_LLM_KEY": "declare", "FREE_LLM_ASSESSMENT_TOKEN": "declare"}
    assert mod.is_secret("OPENCODE_SERVER_PASSWORD") and mod.is_secret("FREE_LLM_KEY") and mod.is_secret("FREE_LLM_ASSESSMENT_TOKEN")


def test_rig_opencode_places_the_doors_token_once_without_printing_it(monkeypatch, tmp_path, capsys):
    stacks = tmp_path / "stacks"
    (stacks / "opencode").mkdir(parents=True)
    env = stacks / "opencode" / ".env"
    env.write_text("FREE_LLM_URL=http://gw\nFREE_LLM_ASSESSMENT_TOKEN=\n", encoding="utf-8")
    env.chmod(0o600)
    monkeypatch.setenv("STACKS_DIR", str(stacks))
    sys.path.insert(0, os.path.join(conftest.REPO_ROOT, "core", "lib"))
    mod = load(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-opencode"), "rig_opencode_door")

    class In:
        def __init__(self, text):
            self.text = text

        def read(self):
            return self.text

    monkeypatch.setattr(sys, "stdin", In("\n"))
    assert mod.set_assessment_token() == 3
    secret = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    monkeypatch.setattr(sys, "stdin", In(secret + "\n"))
    assert mod.set_assessment_token() == 0
    assert secret not in capsys.readouterr().out
    assert "FREE_LLM_ASSESSMENT_TOKEN=" + secret in env.read_text(encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", In("another-token-value-0123456789\n"))
    assert mod.set_assessment_token() == 0 and "=" + secret in env.read_text(encoding="utf-8")
    assert mod.status() in (0, 1)
    assert "FREE_LLM_ASSESSMENT_TOKEN" in capsys.readouterr().out


def test_rig_opencode_takes_the_key_only_from_the_tools_key_line_and_keeps_one_it_has(monkeypatch, tmp_path, capsys):
    stacks = tmp_path / "stacks"
    (stacks / "opencode").mkdir(parents=True)
    env = stacks / "opencode" / ".env"
    env.write_text("FREE_LLM_URL=http://gw\nFREE_LLM_KEY=\n", encoding="utf-8")
    env.chmod(0o600)
    monkeypatch.setenv("STACKS_DIR", str(stacks))
    sys.path.insert(0, os.path.join(conftest.REPO_ROOT, "core", "lib"))
    mod = load(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-opencode"), "rig_opencode_t")

    class In:
        def __init__(self, text):
            self.text = text

        def read(self):
            return self.text

    monkeypatch.setattr(sys, "stdin", In("  a key aliased `devtools-opencode` already exists (sk-abc…)\n"))
    assert mod.set_key() == 3
    assert "FREE_LLM_KEY=\n" in env.read_text(encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", In("  key: sk-secret-value\n  models: 3\n"))
    assert mod.set_key() == 0
    out = capsys.readouterr().out
    assert "sk-secret-value" not in out and "(15 chars)" in out
    assert "FREE_LLM_KEY=sk-secret-value" in env.read_text(encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", In("  key: sk-other\n"))
    assert mod.set_key() == 0 and "FREE_LLM_KEY=sk-secret-value" in env.read_text(encoding="utf-8")


class _Answer:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return json.dumps(self.body).encode()


def _ctl():
    return load(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-opencode"), "rig_opencode_models")


def test_the_models_are_what_the_gateway_lists_for_the_key_without_the_claude_aliases_and_lane_first():
    mod = _ctl()
    seen = {}

    def opener(request, timeout):
        seen["auth"] = request.get_header("Authorization")
        seen["url"] = request.full_url
        return _Answer({"data": [{"id": "code"}, {"id": "claude-opus-5"}, {"id": "lane"}, {"id": "strong"}, {"id": "google:gemini-3.7-flash"}, {"id": "code"}]})
    assert mod.model_ids("http://gw:4000/", "sk-test", opener) == ["lane", "code", "strong", "google:gemini-3.7-flash"]
    assert seen["url"] == "http://gw:4000/v1/models" and seen["auth"] == "Bearer sk-test"
    assert mod.model_ids("http://gw", "k", lambda *a, **k: _Answer({"data": []})) is None


def test_the_generated_config_keeps_the_provider_and_swaps_only_the_models(monkeypatch, tmp_path):
    mod = _ctl()
    base = json.load(open(os.path.join(STACK, "opencode.json"), encoding="utf-8"))
    conf = mod.build_config(base, ["lane", "strong"])
    assert list(conf["provider"]["free-llm"]["models"]) == ["lane", "strong"]
    assert conf["provider"]["free-llm"]["options"] == base["provider"]["free-llm"]["options"] and conf["model"] == "free-llm/lane"
    assert len(base["provider"]["free-llm"]["models"]) == 5            # the shipped fallback is not touched
    (tmp_path / "opencode.json").write_text(json.dumps(base))
    monkeypatch.setattr(mod, "BASE", str(tmp_path / "opencode.json"))
    monkeypatch.setattr(mod, "GENERATED", str(tmp_path / "opencode.generated.json"))
    monkeypatch.setattr(mod, "held", lambda: {"FREE_LLM_URL": "http://gw", "FREE_LLM_KEY": "sk-x"})
    monkeypatch.setattr(mod, "model_ids", lambda url, key, opener=None: ["lane", "strong", "bulk"])
    assert mod.write_models() == (0, True)
    assert list(json.load(open(mod.GENERATED))["provider"]["free-llm"]["models"]) == ["lane", "strong", "bulk"]
    assert mod.write_models() == (0, False)                            # same list: nothing to restart
    monkeypatch.setattr(mod, "model_ids", lambda url, key, opener=None: None)
    assert mod.write_models() == (0, False)                            # the gateway silent: the file it has stands


def test_the_stack_reads_the_generated_config_and_the_devtools_key_is_a_client():
    assert "./opencode.generated.json:/etc/opencode/opencode.json:ro" in open(os.path.join(STACK, "compose.yaml"), encoding="utf-8").read()
    env = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "litellm", "hooks.env"), encoding="utf-8").read()
    line = next(l for l in env.splitlines() if l.startswith("CLIENT_CALLERS="))
    assert "devtools-opencode" in line.split("=", 1)[1].strip('"').split(",")


def test_a_directory_docker_made_of_the_missing_config_is_replaced_by_the_file(monkeypatch, tmp_path):
    mod = _ctl()
    base = json.load(open(os.path.join(STACK, "opencode.json"), encoding="utf-8"))
    (tmp_path / "opencode.json").write_text(json.dumps(base))
    (tmp_path / "opencode.generated.json").mkdir()
    monkeypatch.setattr(mod, "BASE", str(tmp_path / "opencode.json"))
    monkeypatch.setattr(mod, "GENERATED", str(tmp_path / "opencode.generated.json"))
    monkeypatch.setattr(mod, "held", lambda: {"FREE_LLM_URL": "http://gw", "FREE_LLM_KEY": "sk-x"})
    monkeypatch.setattr(mod, "model_ids", lambda url, key, opener=None: None)      # the gateway silent, as in the ship that met it
    assert mod.write_models() == (0, True)
    assert os.path.isfile(mod.GENERATED) and "lane" in json.load(open(mod.GENERATED))["provider"]["free-llm"]["models"]


# --- OpenCode 2.3 and the fl-orchestrate plugin (2026-11-21) -------------------------------------------------------------------------------------------
def test_the_image_pins_opencode_2_3_as_a_checked_release_binary_and_installs_the_plugin():
    text = open(os.path.join(STACK, "Dockerfile"), encoding="utf-8").read()
    assert "ARG OPENCODE_VERSION=2.3." in text                      # the pin is a 2.3 patch, not floating
    assert "opencode-ai@" not in text                               # 2.x is not on npm
    assert text.count("sha256sum -c") == 1 and "OPENCODE_SHA256_AMD64=" in text and "OPENCODE_SHA256_ARM64=" in text
    assert "COPY fl-orchestrate /opt/fl-orchestrate" in text and "npm install --omit=dev" in text
    assert '"opencode", "serve"' in text and "opencode web" not in text.split("CMD")[-1]


def test_the_shipped_config_registers_the_plugin_free_only_with_escalation_ask_and_no_secret():
    with open(os.path.join(STACK, "opencode.json"), encoding="utf-8") as fh:
        conf = json.load(fh)
    (path, options), = conf["plugin"]
    assert path == "/opt/fl-orchestrate" and options["schemaVersion"] == 1 and options["enabled"] is True
    gen = options["generation"]
    assert gen["providerId"] == "free-llm" and gen["escalation"] == {"mode": "ask"}
    assert gen["roleBands"] and all(bands == ["free"] for bands in gen["roleBands"].values())         # no paid band for any role
    assert options["assessment"] == {"mode": "heuristic", "tokenEnv": "FREE_LLM_ASSESSMENT_TOKEN"}              # the key by env name; the url is added per host
    assert "sk-" not in json.dumps(conf)
    # 2.x cannot create an agent from a plugin (it needs a model), and a config-defined agent overrides the plugin's edits: the four managed agents are declared
    # with a free-only key's lane and the plugin's own prompt, mode, steps, tools and permissions. Those are the pinned core's MANAGED_AGENTS (default-config.js):
    # a re-pin that moves them shows here, and in the plugin's own AGENTS_STALE log line.
    assert sorted(conf["agent"]) == ["fl-coordinator", "fl-implementer", "fl-planner", "fl-reviewer"]
    source = open(os.path.join(conftest.REPO_ROOT, "core", "agent-tools", "opencode", "fl-orchestrate", "default-config.js"), encoding="utf-8").read()
    managed = source[source.index("export const MANAGED_AGENTS"):source.index("export const MANAGED_COMMANDS")]
    for name, agent in conf["agent"].items():
        block = managed[managed.index('"%s": {' % name):].split("\n  },")[0]
        assert agent["model"] == "free-llm/lane"
        assert agent["mode"] == re.search(r'mode: "(\w+)"', block).group(1) and agent["steps"] == int(re.search(r"steps: (\d+)", block).group(1))
        for tool, allowed in agent.get("tools", {}).items():
            assert re.search(r"\b%s: %s\b" % (tool, "true" if allowed else "false"), block), (name, tool)
        for action, effect in agent.get("permission", {}).items():
            assert re.search(r'\b%s: "%s"' % (action, effect), block), (name, action)
        prompt = re.search(r'prompt: ("(?:[^"\\]|\\.)*")', block)
        assert (prompt is None and "prompt" not in agent) or json.loads(prompt.group(1)) == agent["prompt"], name
    assert not {"permission", "tools", "mcp"} & set(conf)                                             # no 1.x permission names (bash/task/apply_patch) or mcp block is written


def test_the_generated_config_carries_the_plugin_and_the_door_on_the_gateways_host():
    mod = _ctl()
    base = json.load(open(os.path.join(STACK, "opencode.json"), encoding="utf-8"))
    conf = mod.build_config(base, ["lane"], "http://192.168.1.162:4000")
    assert conf["plugin"][0][0] == "/opt/fl-orchestrate"
    assert conf["plugin"][0][1]["assessment"]["url"] == "http://192.168.1.162:4100/v1/task-assessment"
    assert conf["plugin"][0][1]["assessment"]["tokenEnv"] == "FREE_LLM_ASSESSMENT_TOKEN"
    assert "url" not in base["plugin"][0][1]["assessment"]                                           # the shipped base is not touched
    assert "url" not in mod.build_config(base, ["lane"], None)["plugin"][0][1]["assessment"]
    assert mod.door_url("https://gw.example/") == "https://gw.example:4100/v1/task-assessment"
    assert mod.door_url("http://[fd00::1]:4000") == "http://[fd00::1]:4100/v1/task-assessment" and mod.door_url("not a url") is None
    assert conf["provider"]["free-llm"]["models"] == {"lane": {"name": "lane"}}


def test_the_plugin_files_come_from_the_rigs_checkout_and_only_the_runtime_ones(tmp_path):
    mod = _ctl()
    source, target = tmp_path / "src", tmp_path / "ctx" / "fl-orchestrate"
    (source / "tests").mkdir(parents=True)
    for name in ("index.js", "v2.js", "package.json", "package-lock.json", "vite.config.js", "gui.tsx", "link-opencode.ps1", "README.txt"):
        (source / name).write_text(name)
    (source / "tests" / "t.js").write_text("x")
    assert mod.plugin_files(str(source)) == ["index.js", "package-lock.json", "package.json", "v2.js"]
    target.mkdir(parents=True)
    (target / "gone.js").write_text("a file the pin no longer carries")
    assert mod.sync_plugin(str(source), str(target)) == (0, True)
    assert sorted(os.listdir(target)) == ["index.js", "package-lock.json", "package.json", "v2.js"]
    assert mod.sync_plugin(str(source), str(target)) == (0, False)                                     # unchanged: nothing to rebuild
    (source / "v2.js").write_text("new")
    assert mod.sync_plugin(str(source), str(target)) == (0, True) and (target / "v2.js").read_text() == "new"
    assert mod.sync_plugin(str(tmp_path / "none"), str(target))[0] == 9                                # no plugin in the checkout: said, not guessed


def test_the_pinned_core_carries_the_plugin_the_image_installs():
    plugin = os.path.join(conftest.REPO_ROOT, "core", "agent-tools", "opencode", "fl-orchestrate")
    mod = _ctl()
    names = mod.plugin_files(plugin)
    assert {"index.js", "v2.js", "package.json", "package-lock.json"} <= set(names) and "vite.config.js" not in names
    assert json.load(open(os.path.join(plugin, "package.json")))["dependencies"]["@opencode/plugin"].startswith("2.3")


def test_up_lays_the_plugin_and_recreates_the_container_when_the_config_moved(monkeypatch):
    mod = _ctl()
    calls = []
    monkeypatch.setattr(mod, "status", lambda: 0)
    monkeypatch.setattr(mod, "sync_plugin", lambda: (0, False))
    monkeypatch.setattr(mod, "write_models", lambda: (0, True))
    monkeypatch.setattr(mod, "sh", lambda args, timeout: (calls.append(args) or (0, "")) if args[:2] == ["docker", "compose"] else (0, "healthy"))
    assert mod.up() == 0 and calls[0][-1] == "--force-recreate"
    calls.clear()
    monkeypatch.setattr(mod, "write_models", lambda: (0, False))
    assert mod.up() == 0 and "--force-recreate" not in calls[0]
    monkeypatch.setattr(mod, "sync_plugin", lambda: (9, False))
    assert mod.up() == 9                                                                                # no plugin: the stack is not built without it
