"""canvas-apply: one front door over the writers that read etc-openhands/canvas.json (rig-canvas-2026-10-05-canvas-configuration-is-one-file).

`--check` is read-only and says what differs; the write form runs the writers in the order their references need. The retired
canvas-verify and the three timer-less oh-* units stay gone.
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOST = os.path.join(ROOT, "devtools-stacks", "host-scripts")


def _load(name):
    loader = importlib.machinery.SourceFileLoader("_" + name.replace("-", "_"), os.path.join(HOST, name))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def _conf(tmp_path, monkeypatch, apply):
    named = {key: str(tmp_path / key) for key in ("system_suffix_file", "worker_suffix_file", "worker_profiles_file")}
    for path in named.values():
        open(path, "w").close()
    conf = tmp_path / "canvas.json"
    conf.write_text(json.dumps(named))
    monkeypatch.setattr(apply, "CANVAS_CONF", str(conf))
    return named


def test_check_passes_the_flag_to_every_writer_in_order_and_is_clean_when_none_differs(tmp_path, monkeypatch, capsys):
    apply = _load("canvas-apply")
    _conf(tmp_path, monkeypatch, apply)
    calls = []
    monkeypatch.setattr(apply, "run_step", lambda name, check: (calls.append((name, check)) or ["  [ok] fine"], 0))
    assert apply.main(["--check"]) == 0
    assert calls == [("canvas-mcp-servers", True), ("canvas-agent-profiles", True), ("canvas-worker-profiles", True)]
    assert "0 difference(s), 0 failure(s)" in capsys.readouterr().out


def test_check_exits_one_and_names_a_difference(tmp_path, monkeypatch, capsys):
    apply = _load("canvas-apply")
    _conf(tmp_path, monkeypatch, apply)
    said = {"canvas-worker-profiles": ["  [ ? ] worker-lib  would change: disabled_skills"]}
    monkeypatch.setattr(apply, "run_step", lambda name, check: (said.get(name, ["  [ok] fine"]), 0))
    assert apply.main(["--check"]) == 1
    out = capsys.readouterr().out
    assert "would change: disabled_skills" in out and "1 difference(s)" in out and "[ok] fine" not in out


def test_a_file_the_canvas_json_names_but_is_missing_is_a_difference(tmp_path, monkeypatch, capsys):
    apply = _load("canvas-apply")
    named = _conf(tmp_path, monkeypatch, apply)
    os.remove(named["worker_suffix_file"])
    monkeypatch.setattr(apply, "run_step", lambda name, check: (["  [ok] fine"], 0))
    assert apply.main(["--check"]) == 1


def test_the_write_form_runs_the_writers_without_the_flag(tmp_path, monkeypatch):
    apply = _load("canvas-apply")
    _conf(tmp_path, monkeypatch, apply)
    calls = []
    monkeypatch.setattr(apply, "run_step", lambda name, check: (calls.append((name, check)) or ["  [->] written"], 0))
    assert apply.main([]) == 0
    assert [c[1] for c in calls] == [False, False, False]


def test_a_writer_that_fails_fails_the_apply(tmp_path, monkeypatch):
    apply = _load("canvas-apply")
    _conf(tmp_path, monkeypatch, apply)
    monkeypatch.setattr(apply, "run_step", lambda name, check: (["  [!!] x not saved"], 1))
    assert apply.main([]) == 1


def test_the_agent_profile_check_writes_nothing(tmp_path, monkeypatch, capsys):
    prof = _load("canvas-agent-profiles")
    conf = tmp_path / "canvas.json"
    conf.write_text(json.dumps({"agent_profiles": {"lite": {"tools": ["terminal"], "mcp": []}}}))
    monkeypatch.setattr(prof, "CANVAS_CONF", str(conf))
    seen = []

    def req(url, method="GET", body=None, tolerate=()):
        seen.append(method)
        if url.endswith("/settings"):
            return {"agent_settings": {"agent_context": {"system_message_suffix": "s"},
                                       "verification": {"critic_enabled": False, "critic_api_key": None}}}
        if url.endswith("/agent-profiles/default"):
            return {"profile": {"llm_profile_ref": "x"}}
        return {"profile": {"tools": [{"name": "terminal", "params": {}}], "mcp_server_refs": [], "condenser": None,
                            "verification": {"critic_enabled": False}, "enable_sub_agents": False, "enable_switch_llm_tool": False,
                            "tool_concurrency_limit": 1, "disabled_skills": [], "system_message_suffix": "s"}}

    monkeypatch.setattr(prof, "req", req)
    assert prof.main(["--check"]) == 0
    assert set(seen) == {"GET"} and "unchanged" in capsys.readouterr().out


def test_the_worker_profiles_take_their_file_names_from_canvas_json(tmp_path, monkeypatch):
    workers = _load("canvas-worker-profiles")
    conf = tmp_path / "canvas.json"
    conf.write_text(json.dumps({"worker_suffix_file": "/x/suffix.md"}))
    monkeypatch.setattr(workers, "CANVAS_CONF", str(conf))
    assert workers.canvas_file("worker_suffix_file", "/d") == "/x/suffix.md"
    assert workers.canvas_file("worker_profiles_file", "/d") == "/d"
    monkeypatch.setattr(workers, "CANVAS_CONF", str(tmp_path / "none.json"))
    assert workers.canvas_file("worker_suffix_file", "/d") == "/d"


def test_the_retired_canvas_tools_are_gone_and_nothing_live_names_them():
    dead = ("canvas-verify", "oh-pending-flush", "oh-sandbox-reap", "oh-conversation-monitor")
    for name in dead:
        assert not os.path.exists(os.path.join(HOST, name)), name
        for kind in ("service", "timer"):
            assert not os.path.exists(os.path.join(ROOT, "devtools-stacks", "systemd", "%s.%s" % (name, kind))), name
    tracked = subprocess.run(["git", "ls-files", "rig", "tests", "devtools-stacks"], cwd=ROOT, stdout=subprocess.PIPE,
                             universal_newlines=True).stdout.split()
    offenders = []
    for rel in tracked:
        base = os.path.basename(rel)
        if rel in ("devtools-stacks/litellm/rig-notify", "rig/state-backup-apphost.py", "rig/rig-ship", "devtools-stacks/rig-core/rigcore/panel/settings.py"):
            continue                       # rig-notify's caller-category table and a settings.py description still list oh-conversation-monitor (a text-only change there would restart the bridge; rig-notify is md5-pinned by four state-backup installers): dropped with the next rebuild of them; rig-ship keeps NOT_LIVE rows until the ship that carries the deletion has run
        if rel.endswith((".md", ".json")) and "manifest" not in rel or base.startswith(".") or base == os.path.basename(__file__):
            continue                       # records, applied patch scripts and this test name them on purpose
        try:
            text = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        except (OSError, UnicodeDecodeError):
            continue
        if any(name in text for name in dead):
            offenders.append(rel)
    assert not offenders, offenders
