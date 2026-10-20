"""W4 of docs/research/2026-10-18-core-as-a-dependency-design.md: `litellm-engine-watch`, `litellm-memory-watch`,
`litellm-reload` (its failure notices) and `litellm-snapshot` (a shell script) tell a human through `lib/notify.py`
(the hook `FREE_LLM_NOTIFY` names), never through `/usr/local/bin/rig-notify` itself.

Python tools are loaded whole and made to raise their notice; the shell script is run for real on a scratch
`/etc/litellm`, with the notify CLI beside the tools (`FREE_LLM_LIB`). With a stub hook the notice arrives with the
argv the direct call carried (`--quiet`, the text) plus the tool's `--source`; with no hook it is recorded in the
local notices file. A watchdog that was told `--no-notify` stays silent in both.
"""
import os
import subprocess
import sys
import types

import pytest

import conftest
import hookstub

LITELLM = conftest.GATEWAY_DIR
LIB = conftest.GATEWAY_LIB
HOST = os.uname().nodename


def _load(name, env=None):
    return conftest._load_module_from_path(conftest.gateway_file(name), name.replace("-", "_"), env or {})


def _engine_watch(tmp_path):
    tool = _load("litellm-engine-watch")
    tool.tell("litellm-engine-watch on %s: LiteLLM's Prisma engine is at 900 MB" % HOST, enabled=True)
    tool.tell("an episode ended, in the journal only", enabled=False)
    return [["--quiet", "--source", "litellm-engine-watch", "litellm-engine-watch on %s: LiteLLM's Prisma engine is at 900 MB" % HOST]]


def _memory_watch(tmp_path):
    tool = _load("litellm-memory-watch")
    tool.subprocess = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(returncode=0, stdout="reloaded\n", stderr=""))
    assert tool.trigger_reload(91.0, 2800 * 1024 * 1024, 3072 * 1024 * 1024, notify=True) is True
    why = ("litellm-memory-watch: RSS at 91% of MemoryMax (2800 MB / 3072 MB) - reloading before the kernel does")
    return [["--quiet", "--source", "litellm-memory-watch", "litellm-memory-watch on %s: %s -> reloaded" % (HOST, why)]]


def _reload(tmp_path):
    tool = conftest.load_litellm_reload(tmp_path)
    tool.notify("litellm-reload could not restart the proxy: unit failed")
    return [["--quiet", "--source", "litellm-reload", "litellm-reload could not restart the proxy: unit failed"]]


RAISE = {"litellm-engine-watch": _engine_watch, "litellm-memory-watch": _memory_watch, "litellm-reload": _reload}


@pytest.mark.parametrize("tool", sorted(RAISE))
def test_the_notice_reaches_the_hook_with_the_same_argv_and_the_tools_source(tool, tmp_path, monkeypatch):
    hookstub.expect_hook(tmp_path, monkeypatch, lambda: RAISE[tool](tmp_path))


@pytest.mark.parametrize("tool", sorted(RAISE))
def test_with_no_hook_the_notice_is_recorded_locally_and_nothing_else_happens(tool, tmp_path, monkeypatch):
    hookstub.expect_local(tmp_path, monkeypatch, lambda: RAISE[tool](tmp_path))


@pytest.mark.parametrize("tool", sorted(RAISE) + ["litellm-snapshot"])
def test_no_tool_names_the_rig_notify_path_any_more(tool):
    with open(conftest.gateway_file(tool), encoding="utf-8") as fh:
        assert "rig-notify" not in fh.read()


def test_a_watchdog_told_no_notify_tells_nobody(tmp_path, monkeypatch):
    stub = hookstub.Hook(tmp_path, monkeypatch)
    tool = _load("litellm-memory-watch")
    tool.subprocess = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(returncode=0, stdout="reloaded\n", stderr=""))
    tool.trigger_reload(91.0, 2800 * 1024 * 1024, 3072 * 1024 * 1024, notify=False)
    assert stub.calls() == [] and hookstub.notices(tmp_path) == []


# ---- litellm-snapshot (sh) -------------------------------------------------------------------------------

def _git(where, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(where)] + list(args),
                          capture_output=True, text=True)


def _snapshot(tmp_path, config, policy, was_policy="b: 1\n"):
    """Run the real script on a scratch /etc/litellm: committed `providers.yaml` was_policy, then these files."""
    repo = tmp_path / "litellm"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "config.yaml").write_text("a: 1\n")
    (repo / "providers.yaml").write_text(was_policy)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "first")
    (repo / "config.yaml").write_text(config)
    (repo / "providers.yaml").write_text(policy)
    script = tmp_path / "snapshot"
    script.write_text(open(os.path.join(LITELLM, "litellm-snapshot"), encoding="utf-8").read().replace("/etc/litellm", str(repo)))
    done = subprocess.run(["sh", str(script)], capture_output=True, text=True, env=dict(os.environ, FREE_LLM_LIB=LIB))
    assert done.returncode == 0, done.stderr
    return repo


def _needs_yaml():
    if subprocess.run(["python3", "-c", "import yaml"], capture_output=True).returncode:
        pytest.skip("no python3 with yaml here: the script's own parse check cannot run")


def test_a_file_that_stopped_parsing_is_told_through_the_hook(tmp_path, monkeypatch):
    _needs_yaml()
    stub = hookstub.Hook(tmp_path, monkeypatch)
    repo = _snapshot(tmp_path, "a: [unclosed\n", "b: 1\n")
    calls = stub.calls()
    assert len(calls) == 1 and calls[0][:3] == ["--quiet", "--source", "litellm-snapshot"]
    assert calls[0][3].startswith("%s/config.yaml stopped parsing on %s: " % (repo, subprocess.run(
        ["hostname"], capture_output=True, text=True).stdout.strip()))


def test_a_policy_that_lost_its_comments_is_told_through_the_hook(tmp_path, monkeypatch):
    _needs_yaml()
    stub = hookstub.Hook(tmp_path, monkeypatch)
    commented = "".join("# why number %d is what it is\nn%d: 1\n" % (i, i) for i in range(12))
    _snapshot(tmp_path, "a: 2\n", "".join("n%d: 1\n" % i for i in range(12)), was_policy=commented)
    calls = stub.calls()
    assert len(calls) == 1 and calls[0][:3] == ["--quiet", "--source", "litellm-snapshot"]
    assert calls[0][3].startswith("providers.yaml lost 12 of its 12 comments on ")


def test_with_no_hook_the_snapshot_notice_is_recorded_locally(tmp_path, monkeypatch):
    _needs_yaml()
    hookstub.no_hook(tmp_path, monkeypatch)
    _snapshot(tmp_path, "a: [unclosed\n", "b: 1\n")
    rows = hookstub.notices(tmp_path)
    assert len(rows) == 1 and rows[0]["source"] == "litellm-snapshot" and "stopped parsing" in rows[0]["text"]


def test_a_healthy_snapshot_says_nothing(tmp_path, monkeypatch):
    _needs_yaml()
    stub = hookstub.Hook(tmp_path, monkeypatch)
    _snapshot(tmp_path, "a: 2\n", "b: 2\n")
    assert stub.calls() == [] and hookstub.notices(tmp_path) == []
