"""W8 of docs/research/2026-10-18-core-as-a-dependency-design.md: `model-score` reads SK_MCP_URL through lib/env.py, not
through the rig's `rigconf`. The setting is optional: unset (and no local node) means "no JS checks" - said once, the
other checks still score, the JS ones read as unchecked. `--dry-run` lists the JS checks and their runtime. No host."""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR
if LITELLM not in sys.path:
    sys.path.insert(0, LITELLM)


def _load(tmp_path, monkeypatch, hooks="", environ=None):
    etc = tmp_path / "etc"
    etc.mkdir(exist_ok=True)
    (etc / "hooks.env").write_text(hooks, encoding="utf-8")
    monkeypatch.setenv("FREE_LLM_ETC", str(etc))
    monkeypatch.delenv("SK_MCP_URL", raising=False)
    for k, v in (environ or {}).items():
        monkeypatch.setenv(k, v)
    path = os.path.join(LITELLM, "model-score")
    loader = importlib.machinery.SourceFileLoader("model_score_w8", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _no_node_ssh_ok(mod, monkeypatch, ssh_rc=0):
    seen = []

    def run(argv, **kw):
        seen.append(argv)
        script = argv[-1] if isinstance(argv, list) else ""
        return subprocess.CompletedProcess(argv, 1 if "command -v" in script else ssh_rc, b"", b"")

    monkeypatch.setattr(mod.subprocess, "run", run)
    return seen


def test_the_devtools_host_is_the_host_of_sk_mcp_url_from_hooks_env_or_the_environment(tmp_path, monkeypatch):
    assert _load(tmp_path, monkeypatch).DEVTOOLS_HOST == ""
    m = _load(tmp_path, monkeypatch, hooks="SK_MCP_URL=http://devtools.example:8933/mcp\n")
    assert m.DEVTOOLS_HOST == "devtools.example"
    m = _load(tmp_path, monkeypatch, hooks="SK_MCP_URL=http://devtools.example:8933/mcp\n",
              environ={"SK_MCP_URL": "http://other.example/x"})
    assert m.DEVTOOLS_HOST == "other.example"
    assert _load(tmp_path, monkeypatch, hooks="SK_MCP_URL=\n").DEVTOOLS_HOST == ""


def test_unset_means_no_js_checks_said_once_and_nothing_is_dialled(tmp_path, monkeypatch, capsys):
    m = _load(tmp_path, monkeypatch)
    seen = _no_node_ssh_ok(m, monkeypatch)
    assert m.js_runner() is None and m.js_runner() is None
    err = capsys.readouterr().err
    assert err.count("no JS checks") == 1 and "SK_MCP_URL" in err
    assert not any("ssh" in " ".join(a) for a in seen), "no ssh without a host"


def test_with_a_host_the_remote_runtime_is_probed_over_ssh_at_that_host(tmp_path, monkeypatch):
    m = _load(tmp_path, monkeypatch, hooks="SK_MCP_URL=http://devtools.example:8933/mcp\n")
    seen = _no_node_ssh_ok(m, monkeypatch, ssh_rc=0)
    assert m.js_runner() == ("remote", "agent-canvas")
    assert any("root@devtools.example" in " ".join(a) for a in seen)
    seen = _no_node_ssh_ok(m, monkeypatch, ssh_rc=255)
    assert m.js_runner() is None


def test_without_a_runtime_exactly_the_js_checks_read_as_unchecked(tmp_path, monkeypatch):
    m = _load(tmp_path, monkeypatch)
    m.RUNNER = ("none", "")
    unchecked = sorted(name for name, check in m.CHECKS.items() if check("anything with function and =>") is None)
    assert unchecked == sorted(m.JS_CHECKS) == ["algo", "code", "fim", "patch"]


def test_dry_run_lists_the_js_checks_and_calls_no_provider(tmp_path, monkeypatch, capsys):
    m = _load(tmp_path, monkeypatch, hooks="SK_MCP_URL=http://devtools.example:8933/mcp\n")
    _no_node_ssh_ok(m, monkeypatch, ssh_rc=0)

    def boom(*a, **k):
        raise AssertionError("a provider was asked")

    monkeypatch.setattr(m, "ask", boom)
    monkeypatch.setattr(m.gateway_store, "update_json", boom)
    monkeypatch.setattr(sys, "argv", ["model-score", "--dry-run", "nim:some-model"])
    assert m.main() == 0
    out = capsys.readouterr().out
    assert "JS checks: code algo fim patch" in out
    assert "JS runtime: agent-canvas on devtools.example (over ssh)" in out
    assert "would score nim:some-model on 7 tasks" in out


def test_dry_run_says_no_js_checks_when_nothing_can_run_them(tmp_path, monkeypatch, capsys):
    m = _load(tmp_path, monkeypatch)
    _no_node_ssh_ok(m, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["model-score", "--dry-run", "nim:x"])
    assert m.main() == 0
    assert "JS runtime: none - no JS checks" in capsys.readouterr().out


def test_the_tool_no_longer_reads_rigconf_or_names_an_address_and_the_rig_value_is_in_hooks_env():
    with open(os.path.join(LITELLM, "model-score"), encoding="utf-8") as fh:
        text = fh.read()
    assert "rigconf" not in text and "rig.conf" not in text
    import re
    assert not re.search(r"\b(192\.168|10\.\d+|172\.(1[6-9]|2\d|3[01]))\.\d+\.\d+", text)
    sys.path.insert(0, conftest.GATEWAY_LIB)
    import env
    with open(os.path.join(conftest.RIG_GATEWAY_DIR, "hooks.env"), encoding="utf-8") as fh:
        url = env.parse(fh.read())["SK_MCP_URL"]
    assert url.startswith("http://") and url.endswith(":8933/mcp")
