# -*- coding: utf-8 -*-
"""The opencode web stack (devtools-stacks/opencode, 2026-11-09): where rig-ship puts its files, what rig-stack-env writes for it, what its
config names, and that a key is never taken from anything but the gateway's own output. No host."""
import importlib.machinery
import importlib.util
import json
import os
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
                    "OPENCODE_SERVER_PASSWORD": "generate", "FREE_LLM_KEY": "declare"}
    assert mod.is_secret("OPENCODE_SERVER_PASSWORD") and mod.is_secret("FREE_LLM_KEY")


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
