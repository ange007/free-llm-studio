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
    for name in ("Dockerfile", "compose.yaml", "opencode.json", "entrypoint.sh"):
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
    import yaml

    text = open(os.path.join(STACK, "compose.yaml"), encoding="utf-8").read()
    assert "- 4096:4096" in text and "env_file:" in text and "- .env" in text
    # The bearer of the rig-ops server route is a 0600 file `rig-ops-mcp.service` mints, and it is the SECOND env_file so its
    # RIG_OPS_TOKEN wins over the empty one rig-stack-env declares in `.env` (measured on the host that runs the route: the
    # later env_file wins).
    files = yaml.safe_load(text)["services"]["opencode"]["env_file"]
    assert files[0] == ".env"
    assert files[1]["path"] == "/etc/rig-ops/token.env"
    # optional, not required: compose refuses to start on an env_file that is not there, so a host that runs this stack before
    # the service has ever minted the file (or that does not publish the route at all) still comes up - with no bearer the
    # rig-ops MCP client answers what it is: a route that was never minted.
    assert files[1]["required"] is False
    assert "${WORKSPACE_ROOT}:/workspace" in text and "${PROJECTS_ROOT}:${PROJECTS_ROOT}" in text and "opencode-data:/home/opencode" in text


def test_rig_stack_env_plans_the_opencode_env_and_fixes_the_password_to_opencode(monkeypatch, tmp_path):
    mod = load(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-stack-env"), "rig_stack_env_oc")
    # a bare checkout reads no rig.conf of the host's own, and the address the host derives is the documentation one: the plan is
    # the host's fact, not this repository's rig, so nothing asserted below can depend on the machine the test runs on
    monkeypatch.setenv("RIG_CONF", str(tmp_path / "no-rig.conf"))
    monkeypatch.setattr(mod, "host_addr", lambda: "192.0.2.10")
    rows = {name: (how, value) for stack, name, how, value, _w in mod.plan() if stack == "opencode"}
    assert {n: h for n, (h, _v) in rows.items()} == {"FREE_LLM_URL": "fill", "WORKSPACE_ROOT": "fill", "PROJECTS_ROOT": "fill",
                                                     "OPENCODE_SERVER_PASSWORD": "fill", "FREE_LLM_KEY": "declare", "FREE_LLM_ASSESSMENT_TOKEN": "declare",
                                                     "MCP_PROXMOX_TOKEN": "declare", "MCP_SERVER_TOKEN": "declare", "MCP_HASS_TOKEN": "declare",
                                                     "RIG_OPS_TOKEN": "declare", "RIG_OPS_URL": "fill"}
    assert rows["OPENCODE_SERVER_PASSWORD"][1] == "opencode"        # a `fill` row: a host holding another (random) value is brought to it
    assert not mod.is_secret("OPENCODE_SERVER_PASSWORD") and mod.is_secret("FREE_LLM_KEY") and mod.is_secret("FREE_LLM_ASSESSMENT_TOKEN")
    assert mod.is_secret("SERVERKIT_PASSWORD") and mod.is_secret("TG_BOT_TOKEN")        # every other secret is still never printed
    assert all(mod.is_secret(n) and rows[n] == ("declare", "") for n in ("MCP_PROXMOX_TOKEN", "MCP_SERVER_TOKEN", "MCP_HASS_TOKEN"))      # the owner's bearers: never filled, never printed
    # the rig-ops server route (rig-ops-mcp.service, no WSL): its bearer is the owner's (declared, never filled, never printed) and its URL
    # is a fact this host derives, on the same shape as the other MCP endpoints
    assert mod.is_secret("RIG_OPS_TOKEN") and rows["RIG_OPS_TOKEN"] == ("declare", "")
    url = rows["RIG_OPS_URL"][1]
    assert rows["RIG_OPS_URL"][0] == "fill" and url.endswith(":%d/mcp" % mod.RIG_OPS_PORT)
    assert url == "http://192.0.2.10:%d/mcp" % mod.RIG_OPS_PORT        # rig.conf RIG_OPS_URL beats it, else the host's own address and the route port
    assert url.startswith("http://") and "192.168." not in url and "127.0.0.1" not in url            # routable from inside a container, never the repo's own rig (no literal of it in the source: the address ratchet test holds that)


def test_traefik_logs_in_for_the_browser_with_the_password_the_contract_fixes():
    import base64
    import yaml
    mod = load(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-stack-env"), "rig_stack_env_oc_login")
    password = next(v for s, n, _h, v, _w in mod.plan() if s == "opencode" and n == "OPENCODE_SERVER_PASSWORD")
    with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "proxy", "dynamic.yml"), encoding="utf-8") as fh:
        http = yaml.safe_load(fh)["http"]
    for router in ("opencode_local", "opencode_local_tls"):
        assert http["routers"][router]["middlewares"] == ["opencode-login"], router
    header = http["middlewares"]["opencode-login"]["headers"]["customRequestHeaders"]["Authorization"]
    assert header.startswith("Basic ")
    assert base64.b64decode(header[len("Basic "):]).decode("utf-8") == "opencode:" + password
    assert [n for n, r in http["routers"].items() if not n.startswith("opencode") and r.get("middlewares")] == []      # no other route gets the login


def test_rig_opencode_places_the_doors_token_once_without_printing_it(monkeypatch, tmp_path, capsys):
    stacks = tmp_path / "stacks"
    (stacks / "opencode").mkdir(parents=True)
    env = stacks / "opencode" / ".env"
    env.write_text("FREE_LLM_URL=http://gw\nFREE_LLM_ASSESSMENT_TOKEN=\n", encoding="utf-8")
    env.chmod(0o600)
    monkeypatch.setenv("STACKS_DIR", str(stacks))
    sys.path.insert(0, os.path.join(conftest.REPO_ROOT, "core", "lib"))
    mod = load(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-opencode"), "rig_opencode_door")
    assert mod.ENV == str(env) and not mod.ENV.startswith("/opt/stacks")        # guard: a test that writes the .env never resolves the live stack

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
    monkeypatch.setattr(mod, "capability_snapshot", lambda gateway, token, opener=None: {"publicModels": []})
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
    assert "COPY --from=plugin-build /out /opt/fl-orchestrate" in text and "npm install --omit=dev" in text          # the old layout's branch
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
    # 2.x cannot create an agent from a plugin (it needs a model), so the four managed agents are declared with the free-only key's lane as their model and
    # NOTHING else: a config-defined agent overrides the plugin's edits (AGENTS_STALE), and the plugin owns prompt, mode, steps, tools and permissions
    # (default-config.js applyManagedAgentsV2), so any of those fields written here goes stale at the next re-pin.
    assert sorted(conf["agent"]) == ["fl-coordinator", "fl-implementer", "fl-planner", "fl-reviewer"]
    for name, agent in conf["agent"].items():
        assert agent == {"model": "free-llm/lane"}, name
    assert "command" not in conf                                                                      # /fl-run and /fl-resume are the plugin's own (ctx.command.transform)
    assert "tools" not in conf                                                                        # no 1.x top-level tools block; `mcp` and `permission` are the owner's setup (below)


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
    (source / "README.md").write_text("README.md")
    (source / "vite.server.config.js").write_text("vite.server.config.js")
    assert mod.plugin_files(str(source)) == ["README.md", "gui.tsx", "index.js", "package-lock.json", "package.json", "v2.js", "vite.config.js", "vite.server.config.js"]
    target.mkdir(parents=True)
    (target / "gone.js").write_text("a file the pin no longer carries")
    assert mod.sync_plugin(str(source), str(target)) == (0, True)
    assert sorted(os.listdir(target)) == ["README.md", "gui.tsx", "index.js", "package-lock.json", "package.json", "v2.js", "vite.config.js", "vite.server.config.js"]
    assert mod.sync_plugin(str(source), str(target)) == (0, False)                                     # unchanged: nothing to rebuild
    (source / "v2.js").write_text("new")
    assert mod.sync_plugin(str(source), str(target)) == (0, True) and (target / "v2.js").read_text() == "new"
    assert mod.sync_plugin(str(tmp_path / "none"), str(target))[0] == 9                                # no plugin in the checkout: said, not guessed


def test_the_pinned_core_carries_the_plugin_the_image_installs():
    plugin = os.path.join(conftest.REPO_ROOT, "core", "agent-tools", "opencode", "fl-orchestrate")
    mod = _ctl()
    names = mod.plugin_files(plugin)
    assert {"index.js", "v2.js", "package.json", "package-lock.json", "gui.tsx", "vite.config.js"} <= set(names)
    manifest = json.load(open(os.path.join(plugin, "package.json")))
    plugin_range = {**manifest.get("dependencies", {}), **manifest.get("peerDependencies", {}), **manifest.get("devDependencies", {})}["@opencode/plugin"]
    assert plugin_range.lstrip("^~").startswith("2.3")                  # a dependency (old layout), or a peer the host provides (packaged layout)


def test_up_lays_the_plugin_and_recreates_the_container_when_the_config_moved(monkeypatch):
    mod = _ctl()
    calls = []
    monkeypatch.setattr(mod, "status", lambda: 0)
    monkeypatch.setattr(mod, "sync_plugin", lambda: (0, False))
    monkeypatch.setattr(mod, "sync_home_config", lambda: (0, False))
    monkeypatch.setattr(mod, "write_models", lambda: (0, True))
    monkeypatch.setattr(mod, "sh", lambda args, timeout: (calls.append(args) or (0, "")) if args[:2] == ["docker", "compose"] else (0, "healthy"))
    assert mod.up() == 0 and calls[0][-1] == "--force-recreate"
    calls.clear()
    monkeypatch.setattr(mod, "write_models", lambda: (0, False))
    assert mod.up() == 0 and "--force-recreate" not in calls[0]
    monkeypatch.setattr(mod, "sync_plugin", lambda: (9, False))
    assert mod.up() == 9                                                                                # no plugin: the stack is not built without it
    monkeypatch.setattr(mod, "sync_plugin", lambda: (0, False))
    monkeypatch.setattr(mod, "sync_home_config", lambda: (9, False))
    assert mod.up() == 9                                                                                # no settings profile in the checkout: not built either


def _public(model_id, context, output, tools="measured", band="free", tool_call=True):
    return {"id": model_id, "band": band, "contextTokens": context, "outputTokens": output, "toolCall": tool_call,
            "basis": {"toolCall": tools, "contextTokens": "declared", "outputTokens": "declared"}}


SNAPSHOT = {"publicModels": [
    _public("hetzner:qwen3.8-27b", 262144, 16384),
    _public("nim:z-ai/glm-5.3-flash", 1048576, 131072),
    _public("opencode-go:beam-free", 1048576, 131072),
    _public("google:gemini-3.5-flash", 1048576, 65536),
    _public("google:gemini-3.7-flash", 1048576, 65536),                  # a second gemini: one model per maker
    _public("nim:minimaxai/minimax-m3.1-flash", 1048576, 512000, tools="declared"),     # tool calls only claimed
    _public("groq:openai/gpt-oss-120b", 7000, 8192),                     # window too small
    _public("llm7:codestral-latest", 20000, 0),                          # output unknown
    _public("nim:paid-thing", 1048576, 131072, band="priced"),
    _public("nim:no-tools", 1048576, 131072, tool_call=False),
]}
IDS = [row["id"] for row in SNAPSHOT["publicModels"]]


def test_the_roles_are_routed_to_measured_single_models_because_no_lane_card_clears_the_plugins_floors():
    mod = _ctl()
    picks = mod.direct_routes(SNAPSHOT, IDS)
    assert [p["id"] for p in picks] == ["nim:z-ai/glm-5.3-flash", "opencode-go:beam-free", "google:gemini-3.5-flash"]     # measured, largest first, one per maker
    assert mod.direct_routes(SNAPSHOT, ["hetzner:qwen3.8-27b"]) == [{"id": "hetzner:qwen3.8-27b", "context": 262144, "output": 16384}]    # only models the key lists
    assert mod.direct_routes(None, IDS) == [] and mod.direct_routes({"publicModels": []}, IDS) == []
    silent = {"nim:z-ai/glm-5.3-flash", "google:gemini-3.5-flash"}                                              # a model that holds a request is passed over
    assert [p["id"] for p in mod.direct_routes(SNAPSHOT, IDS, lambda model_id: model_id not in silent)] == ["opencode-go:beam-free", "google:gemini-3.7-flash",
                                                                                                           "hetzner:qwen3.8-27b"]
    base = json.load(open(os.path.join(STACK, "opencode.json"), encoding="utf-8"))
    conf = mod.build_config(base, ["lane", "plan-free"] + IDS, "http://192.168.1.162:4000", SNAPSHOT)
    models = conf["provider"]["free-llm"]["models"]
    assert models["nim:z-ai/glm-5.3-flash"] == {"name": "nim:z-ai/glm-5.3-flash", "tool_call": True, "limit": {"context": 1048576, "output": 131072},
                                                "cost": {"input": 0, "output": 0}}
    assert models["lane"] == {"name": "lane"} and "limit" not in models["hetzner:qwen3.8-27b"]                  # only the picked ones are written
    routes = conf["plugin"][0][1]["generation"]["roleRoutes"]
    assert sorted(routes) == sorted(mod.ROLES)
    names = lambda role: [r["modelID"] for r in routes[role]["free"]]
    assert names("implementer")[0] == "nim:z-ai/glm-5.3-flash" and names("reviewer")[0] == "opencode-go:beam-free"      # the reviewer starts elsewhere
    assert sorted(names("reviewer")) == sorted(names("implementer")) and all(r["providerID"] == "free-llm" for r in routes["tester"]["free"])
    assert "roleRoutes" not in base["plugin"][0][1]["generation"]                                              # the shipped base is not touched
    assert "roleRoutes" not in mod.build_config(base, ["lane"], "http://gw:4000", None)["plugin"][0][1]["generation"]    # no snapshot: no routes


def test_the_coordinator_runs_on_plan_free_when_the_key_lists_it_else_on_what_is_shipped():
    mod = _ctl()
    base = json.load(open(os.path.join(STACK, "opencode.json"), encoding="utf-8"))
    assert mod.build_config(base, ["lane", "plan-free"])["agent"]["fl-coordinator"]["model"] == "free-llm/plan-free"
    assert mod.build_config(base, ["lane", "plan-free"])["agent"]["fl-planner"]["model"] == "free-llm/lane"     # only the coordinator's own tokens need the guarantee
    assert mod.build_config(base, ["lane", "code"])["agent"]["fl-coordinator"]["model"] == "free-llm/lane"
    assert base["agent"]["fl-coordinator"]["model"] == "free-llm/lane"


def test_the_capabilities_are_read_from_the_door_with_its_bearer_and_a_silent_door_keeps_the_config(monkeypatch, tmp_path):
    mod = _ctl()
    seen = {}

    def opener(request, timeout):
        seen["url"], seen["auth"] = request.full_url, request.get_header("Authorization")
        return _Answer(SNAPSHOT)
    assert mod.capability_snapshot("http://192.168.1.162:4000", "door-token", opener) == SNAPSHOT
    assert seen == {"url": "http://192.168.1.162:4100/v1/task-capabilities", "auth": "Bearer door-token"}
    assert mod.capability_snapshot("http://gw:4000", "", opener) is None and mod.capability_snapshot("nope", "t", opener) is None
    assert mod.capability_snapshot("http://gw:4000", "t", lambda *a, **k: _Answer({"lanes": {}})) is None       # no public models: not a snapshot

    def broken(*a, **k):
        raise OSError("refused")
    assert mod.capability_snapshot("http://gw:4000", "t", broken) is None
    base = json.load(open(os.path.join(STACK, "opencode.json"), encoding="utf-8"))
    (tmp_path / "opencode.json").write_text(json.dumps(base))
    monkeypatch.setattr(mod, "BASE", str(tmp_path / "opencode.json"))
    monkeypatch.setattr(mod, "GENERATED", str(tmp_path / "opencode.generated.json"))
    monkeypatch.setattr(mod, "held", lambda: {"FREE_LLM_URL": "http://gw:4000", "FREE_LLM_KEY": "sk-x", "FREE_LLM_ASSESSMENT_TOKEN": "door-token"})
    monkeypatch.setattr(mod, "model_ids", lambda url, key, opener=None: ["lane", "plan-free"] + IDS)
    tokens = []
    monkeypatch.setattr(mod, "capability_snapshot", lambda gateway, token, opener=None: tokens.append(token) or SNAPSHOT)
    monkeypatch.setattr(mod, "answers", lambda gateway, key, model_id, opener=None: model_id != "nim:z-ai/glm-5.3-flash")        # the largest model is silent now
    assert mod.write_models() == (0, True) and tokens == ["door-token"]                                        # the door's own bearer, not the gateway key
    written = json.load(open(mod.GENERATED))
    assert written["plugin"][0][1]["generation"]["roleRoutes"]["implementer"]["free"][0]["modelID"] == "opencode-go:beam-free"      # not the silent one
    assert written["agent"]["fl-coordinator"]["model"] == "free-llm/plan-free"
    assert mod.write_models() == (0, False)                                                                    # same inputs: nothing to restart
    monkeypatch.setattr(mod, "capability_snapshot", lambda gateway, token, opener=None: None)
    assert mod.write_models() == (0, False) and json.load(open(mod.GENERATED)) == written                      # a silent door: the routes it has stand


def test_a_model_answers_when_the_gateway_returns_choices_within_the_probe_time():
    mod = _ctl()
    seen = {}

    def opener(request, timeout):
        seen.update(url=request.full_url, auth=request.get_header("Authorization"), timeout=timeout, body=json.loads(request.data))
        return _Answer({"choices": [{"message": {"content": "OK"}}]})
    assert mod.answers("http://gw:4000/", "sk-test", "opencode-go:beam-free", opener) is True
    assert seen["url"] == "http://gw:4000/v1/chat/completions" and seen["auth"] == "Bearer sk-test" and seen["timeout"] == mod.PROBE_SECONDS
    assert seen["body"]["model"] == "opencode-go:beam-free" and seen["body"]["max_tokens"] == 16
    assert mod.answers("http://gw", "k", "m", lambda *a, **k: _Answer({"error": "busy"})) is False

    def slow(*a, **k):
        raise TimeoutError("timed out")
    assert mod.answers("http://gw", "k", "m", slow) is False


# --- a plugin that must be whole to be built, and must have loaded to be called up (2026-11-21: consent.js missing after a MEGA-late copy) -----------------
def _plugin_ctl(monkeypatch, tmp_path):
    stacks = tmp_path / "stacks"
    (stacks / "opencode").mkdir(parents=True)
    monkeypatch.setenv("STACKS_DIR", str(stacks))
    sys.path.insert(0, os.path.join(conftest.REPO_ROOT, "core", "lib"))
    mod = load(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-opencode"), "rig_opencode_plugin_guard")
    assert mod.ENV.startswith(str(tmp_path))                       # never the live stack
    return mod


def test_a_build_context_with_an_import_that_names_no_file_is_refused_and_names_it(monkeypatch, tmp_path, capsys):
    mod = _plugin_ctl(monkeypatch, tmp_path)
    ctx = tmp_path / "ctx"
    ctx.mkdir()
    (ctx / "runner.js").write_text('import { ask } from "./consent.js";\nconst x = await import("./lifecycle.js");\nimport fs from "node:fs";\nimport "./side.js";\n')
    (ctx / "lifecycle.js").write_text("export const a = 1;\n")
    (ctx / "side.js").write_text("")
    assert mod.missing_imports(str(ctx)) == [("runner.js", "./consent.js")]
    assert mod.await_complete_plugin(str(ctx), sleep=lambda s: None, wait=0) == 10
    assert "runner.js imports ./consent.js" in capsys.readouterr().out
    (ctx / "consent.js").write_text("export const ask = 1;\n")
    assert mod.missing_imports(str(ctx)) == [] and mod.await_complete_plugin(str(ctx), sleep=lambda s: None, wait=0) == 0


def test_a_file_that_arrives_while_the_checkout_is_still_syncing_is_picked_up(monkeypatch, tmp_path):
    mod = _plugin_ctl(monkeypatch, tmp_path)
    ctx = tmp_path / "ctx"
    ctx.mkdir()
    (ctx / "runner.js").write_text('import "./consent.js";\n')
    calls = []

    def sync():
        calls.append(1)
        (ctx / "consent.js").write_text("")
        return 0, True
    assert mod.await_complete_plugin(str(ctx), sleep=lambda s: None, wait=30, sync=sync) == 0 and calls == [1]


def test_the_plugin_counts_as_loaded_only_when_the_command_list_has_fl_run(monkeypatch, tmp_path):
    mod = _plugin_ctl(monkeypatch, tmp_path)
    log = "x\nfailed to load plugin /opt/fl-orchestrate/index.js: Cannot find module './consent.js' imported from /opt/fl-orchestrate/runner.js\n"
    assert mod.plugin_decision(200, json.dumps([{"name": "init"}, {"name": "fl-run"}]), "") == (True, "")
    assert mod.plugin_decision(200, json.dumps({"commands": ["/fl-run", "fl-resume"]}), "") == (True, "")
    ok, why = mod.plugin_decision(200, json.dumps([{"name": "init"}]), log)
    assert not ok and why.startswith("failed to load plugin") and "consent.js" in why
    ok, why = mod.plugin_decision(401, "", "")
    assert not ok and "401" in why and "fl-run" in why
    assert not mod.plugin_decision(200, "not json fl-run", "")[0]


def test_verify_plugin_retries_then_fails_with_the_log_cause_and_never_prints_the_login(monkeypatch, tmp_path, capsys):
    mod = _plugin_ctl(monkeypatch, tmp_path)
    answers = iter([(None, ""), (200, "[]"), (200, json.dumps([{"name": "fl-run"}]))])
    assert mod.verify_plugin(ask=lambda: next(answers), sleep=lambda s: None) == 0
    cause = "failed to load plugin /opt/fl-orchestrate/index.js: Cannot find module './consent.js'"
    assert mod.verify_plugin(ask=lambda: (200, "[]"), logs=lambda: "noise\n" + cause + "\n", sleep=lambda s: None, wait=6) == 11
    out = capsys.readouterr().out
    assert "Cannot find module './consent.js'" in out and "Basic" not in out


# --- the owner's PC setup on the server (2026-11-22): profile, global rules, command, skills, MCP servers, permissions ---------------------------------------
HOME = ("fl-orchestrate-settings.json", "AGENTS.md", "commands/rig-scan.md")
SKILLS = ("brainstorming", "writing-plans", "test-driven-development", "systematic-debugging", "verification-before-completion", "requesting-code-review")
WINDOWS_PATH = re.compile(r"[A-Za-z]:\\")


def _base():
    with open(os.path.join(STACK, "opencode.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_the_profile_the_rules_the_command_and_the_skills_are_laid_into_the_containers_config_directory(tmp_path):
    docker = open(os.path.join(STACK, "Dockerfile"), encoding="utf-8").read()
    entry = open(os.path.join(STACK, "entrypoint.sh"), encoding="utf-8").read()
    assert "COPY home-config /opt/opencode-home" in docker and 'ENTRYPOINT ["/usr/local/bin/opencode-entrypoint"]' in docker
    assert "COPY entrypoint.sh /usr/local/bin/opencode-entrypoint" in docker and "chmod 0755 /usr/local/bin/opencode-entrypoint" in docker
    assert 'dest="${HOME:-/home/opencode}/.config/opencode"' in entry and 'cp -R -f /opt/opencode-home/. "$dest/"' in entry and 'exec "$@"' in entry
    assert "ENV HOME=/home/opencode" in docker                        # the plugin reads $HOME/.config/opencode/fl-orchestrate-settings.json (settingsProfilePath)
    mod = _ctl()
    for rel in HOME:
        assert os.path.isfile(os.path.join(STACK, *rel.split("/"))), rel
    # `up` lays them from the checkout into the build context the Dockerfile copies; what the checkout no longer carries goes.
    ctx = tmp_path / "home-config"
    (ctx / "skills" / "gone").mkdir(parents=True)
    (ctx / "skills" / "gone" / "SKILL.md").write_text("a skill the repository dropped")
    assert mod.sync_home_config(STACK, str(ctx)) == (0, True)
    for rel in HOME:
        assert (ctx / rel).read_bytes() == open(os.path.join(STACK, *rel.split("/")), "rb").read(), rel
    for name in SKILLS:
        assert (ctx / "skills" / name / "SKILL.md").is_file(), name
    assert not (ctx / "skills" / "gone").exists()
    assert mod.sync_home_config(STACK, str(ctx)) == (0, False)         # unchanged: nothing to rebuild
    assert mod.sync_home_config(str(tmp_path / "none"), str(ctx))[0] == 9
    shipped = rs.resolve("devtools-stacks/opencode/skills/brainstorming/SKILL.md")
    assert shipped.kind == "skip" and rs.resolve("devtools-stacks/opencode/skills/LICENSE-superpowers").kind == "skip"      # rig-opencode lays them, not the ship
    assert rs.resolve("devtools-stacks/opencode/commands/rig-scan.md").kind == "skip"


def test_the_profile_holds_no_secret_no_pc_path_and_no_provider_and_its_stage_skills_are_carried():
    text = open(os.path.join(STACK, "fl-orchestrate-settings.json"), encoding="utf-8").read()
    profile = json.loads(text)
    assert profile["schemaVersion"] == 1 and set(profile) <= {"schemaVersion", "generation", "limits", "language"}
    assert not re.search(r"sk-|Bearer|apiKey|token|/mnt/|/home/|Users", text, re.I) and not WINDOWS_PATH.search(text)
    wanted = {skill for skills in profile["generation"]["stageSkills"].values() for skill in skills}
    assert wanted == set(SKILLS)                                                  # every skill the profile names is a folder the image carries
    for name in wanted:
        assert os.path.isfile(os.path.join(STACK, "skills", name, "SKILL.md")), name
    assert "MIT" in open(os.path.join(STACK, "skills", "LICENSE-superpowers"), encoding="utf-8").read()
    for rel in ("AGENTS.md", "commands/rig-scan.md"):
        body = open(os.path.join(STACK, *rel.split("/")), encoding="utf-8").read()
        assert not WINDOWS_PATH.search(body) and not re.search(r"/mnt/c|sluggard|ange007", body), rel             # no PC-only path in the rules or the command
    assert "/workspace/free-llm-studio/claude-commands/rig-scan.md" in open(os.path.join(STACK, "commands", "rig-scan.md"), encoding="utf-8").read()


def test_the_mcp_headers_are_env_names_only_and_the_permission_rules_are_the_pcs():
    conf = _base()
    servers = conf["mcp"]["servers"]
    # The built-in console MCP of opencode.ai is carried disabled (2026-11-29, the server's 401 fix): the stack
    # has no credential for it and every start logged a rejected mcp-auth call. It is the one entry with no
    # header name to check and no oauth field - the rig servers stay as they were.
    console = servers.pop("opencode_console")
    assert console == {"type": "remote", "url": "https://opencode.ai/console/mcp", "disabled": True}
    assert sorted(servers) == ["hass", "proxmox", "rig-ops", "server"]                       # rig-ops joins the PC's list: on the server it is an http route now (2026-11-29)
    assert all(s["type"] == "remote" and s["oauth"] is False for s in servers.values())
    for name in ("hass", "proxmox", "server"):
        assert servers[name]["url"].startswith("http://"), name
        for value in servers[name]["headers"].values():
            assert re.fullmatch(r"(Bearer )?\{env:[A-Z][A-Z0-9_]*\}", value), "a header that is not an env name"
    # rig-ops: an env name for the route itself (rig-stack-env writes the URL into the stack's .env) and the bearer of
    # `/etc/rig-ops/token.env`, the one secret the server route asks for (never a literal in this file)
    assert servers["rig-ops"]["url"] == "{env:RIG_OPS_URL}"
    assert servers["rig-ops"]["headers"] == {"Authorization": "Bearer {env:RIG_OPS_TOKEN}"}
    permission = conf["permission"]
    assert permission["proxmox_*"] == "ask" and permission["server_*"] == "ask" and permission["hass_*"] == "ask"
    assert permission["proxmox_get_vms"] == "allow" and permission["proxmox_delete_vm"] == "deny" and permission["server_stack_logs"] == "allow"
    # the rig-ops door of the server route: reads are allowed, writes ask first
    assert permission["rig_ops_*"] == "ask"
    for name in ("rig_ops_rig_status", "rig_ops_rooms", "rig_ops_room"):
        assert permission[name] == "allow", name
    for name in ("rig_ops_task_propose", "rig_ops_task_hold", "rig_ops_task_release"):
        assert permission[name] == "ask", name
    assert set(permission.values()) == {"ask", "allow", "deny"}


def test_no_gateway_key_comes_from_the_pc_the_free_llm_provider_stays_the_servers_own():
    conf = _base()
    assert conf["provider"]["free-llm"]["options"] == {"baseURL": "{env:FREE_LLM_URL}/v1", "apiKey": "{env:FREE_LLM_KEY}"}
    assert list(conf["provider"]) == ["free-llm"]                                 # no other provider, so no credential of the PC's config travels with it
    blob = json.dumps(conf) + "".join(open(os.path.join(STACK, *rel.split("/")), encoding="utf-8").read() for rel in HOME)
    assert not re.search(r"sk-[A-Za-z0-9]|Bearer [A-Za-z0-9]|eyJ[A-Za-z0-9]", blob)      # no key, bearer or JWT literal anywhere in the carried files


# --- the plugin is installed as the prebuilt package (2026-11-22) ----------------------------------------------------------------------------------
def test_the_dockerfile_builds_and_packs_the_plugin_in_a_builder_stage_and_installs_only_the_pack():
    text = open(os.path.join(STACK, "Dockerfile"), encoding="utf-8").read()
    builder, final = text.split("FROM node:22-slim AS plugin-build")[1].split("# --- stage 2")
    assert "COPY fl-orchestrate/ ./" in builder and "npm ci --legacy-peer-deps" in builder                  # devDependencies included: vite builds
    assert "scripts?.build" in builder and "npm run build;" in builder and "npm run build:gui" in builder  # new layout: build; old layout: the GUI bundle only
    assert "npm pack" in builder and "tar -xzf" in builder and '= "dist/index.js"' in builder              # the layout branch on package.json main
    assert "cp package.json package-lock.json /out/" in builder and "cp -R dist /out/dist" in builder      # the old layout still gives a runnable plugin
    assert final.count("FROM node:22-slim") == 1 and "COPY --from=plugin-build /out /opt/fl-orchestrate" in final
    assert "COPY fl-orchestrate /opt/fl-orchestrate" not in text
    install = final.split("COPY --from=plugin-build /out /opt/fl-orchestrate")[1].split("RUN useradd")[0]
    assert '= "dist/index.js"' in install and "test -f dist/index.js" in install and "test -f dist/gui-experimental.cjs" in install
    assert "test ! -e node_modules" in install                                                                # the packed layout has no node_modules and no npm install
    assert install.index("test -f dist/index.js") < install.index("npm install --omit=dev")                  # npm install only in the old-layout branch (the else)
    assert "pin is past core d4a5aa5" in final                                                              # the old branch is marked as transitional


def test_the_bundle_is_not_a_missing_import_and_the_packed_layout_is_checked_in_the_container(monkeypatch, tmp_path, capsys):
    mod = _plugin_ctl(monkeypatch, tmp_path)
    ctx = tmp_path / "ctx"
    (ctx / "dist").mkdir(parents=True)
    (ctx / "index.js").write_text('import { plugin } from "@opencode/plugin";\nimport fs from "node:fs";\n')
    (ctx / "vite.server.config.js").write_text('import { defineConfig } from "vite";\n')
    (ctx / "dist" / "index.js").write_text('import("./chunk-abc.js"); // a minified internal of the bundle\n')
    assert mod.missing_imports(str(ctx)) == [] and mod.await_complete_plugin(str(ctx), sleep=lambda s: None, wait=0) == 0
    answers = {"main": (0, "dist/index.js\n")}

    def run(command):
        if command.startswith("node -p"):
            return answers["main"]
        return (1, "") if command.endswith(answers.get("missing", "-")) else (0, "")
    assert mod.verify_package(run) == 0 and "packed plugin in place" in capsys.readouterr().out
    answers["missing"] = "dist/gui-experimental.cjs"
    assert mod.verify_package(run) == 12 and "lacks /opt/fl-orchestrate/dist/gui-experimental.cjs" in capsys.readouterr().out
    answers["main"] = (0, "index.js\n")                                                                     # the old layout has nothing packed to check
    assert mod.verify_package(run) == 0
    answers["main"] = (1, "")
    assert mod.verify_package(run) == 0


def test_up_checks_the_packed_plugin_after_healthy_and_before_the_command_list(monkeypatch):
    mod = _ctl()
    order = []
    monkeypatch.setattr(mod, "status", lambda: 0)
    monkeypatch.setattr(mod, "sync_plugin", lambda: (0, False))
    monkeypatch.setattr(mod, "await_complete_plugin", lambda: 0)
    monkeypatch.setattr(mod, "sync_home_config", lambda: (0, False))
    monkeypatch.setattr(mod, "write_models", lambda: (0, False))
    monkeypatch.setattr(mod, "sh", lambda args, timeout: (0, "") if args[:2] == ["docker", "compose"] else (0, "healthy"))
    monkeypatch.setattr(mod, "verify_package", lambda: order.append("package") or 0)
    monkeypatch.setattr(mod, "verify_plugin", lambda: order.append("plugin") or 0)
    assert mod.up() == 0 and order == ["package", "plugin"]
    monkeypatch.setattr(mod, "verify_package", lambda: 12)
    assert mod.up() == 12
