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
    assert calls == [("canvas-llm-profiles", True), ("canvas-mcp-servers", True), ("canvas-agent-profiles", True),
                     ("canvas-worker-profiles", True), ("oh-hooks-apply", True), ("oh-suffix-patch.py", True), ("oh-workspace-skill", True)]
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
    assert calls == [("canvas-mcp-servers", False), ("canvas-agent-profiles", False), ("canvas-worker-profiles", False)]   # the LLM profiles and hooks keep their own steps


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
            return {"profile": {"llm_profile_ref": "x", "enable_sub_agents": True, "enable_switch_llm_tool": True}}
        return {"profile": {"tools": [{"name": "terminal", "params": {}}], "mcp_server_refs": [], "condenser": None,
                            "verification": {"critic_enabled": False}, "enable_sub_agents": False, "enable_switch_llm_tool": False,
                            "tool_concurrency_limit": 1, "disabled_skills": [], "system_message_suffix": "s"}}

    monkeypatch.setattr(prof, "req", req)
    assert prof.main(["--check"]) == 0
    assert set(seen) == {"GET"} and "unchanged" in capsys.readouterr().out


def _agent_profiles_run(tmp_path, monkeypatch, default, info, argv=()):
    """canvas-agent-profiles against a fake canvas: `default` is what GET /agent-profiles/default answers, `info` what /server_info does
    (a dict, or None for 404). Returns (exit code, bodies POSTed)."""
    prof = _load("canvas-agent-profiles")
    conf = tmp_path / "canvas.json"
    conf.write_text(json.dumps({"agent_profiles": {"lite": {"tools": ["terminal", "task_tool_set"], "mcp": []}}}))
    monkeypatch.setattr(prof, "CANVAS_CONF", str(conf))
    posted = []

    def req(url, method="GET", body=None, tolerate=()):
        if url.endswith("/server_info"):
            return info or {}
        if url.endswith("/settings"):
            return {"agent_settings": {"agent_context": {"system_message_suffix": "s"}, "enable_sub_agents": True,
                                       "verification": {"critic_enabled": False}}}
        if method == "POST":
            posted.append(body)
            return {}
        if url.endswith("/agent-profiles"):
            return {"active_agent_profile_id": "pid", "profiles": []}
        if url.endswith("/agent-profiles/default"):
            return {"profile": dict(default)}
        return {}
    monkeypatch.setattr(prof, "req", req)
    monkeypatch.setattr(prof, "publish_room_window", lambda *a: None)
    return prof.main(list(argv)), posted


def test_the_agent_profiles_on_sdk_1_64_send_no_retired_field_and_keep_the_tools_from_canvas_json(tmp_path, monkeypatch):
    for default, info in (({"llm_profile_ref": "x"}, {"sdk_version": "1.64.1"}),                 # the server says so
                          ({"llm_profile_ref": "x", "schema_version": 4}, None)):                # or the profile does
        rc, posted = _agent_profiles_run(tmp_path, monkeypatch, default, info)
        body = posted[0]
        assert rc == 0 and not {"enable_sub_agents", "enable_switch_llm_tool"} & set(body)
        assert [t["name"] for t in body["tools"]] == ["terminal", "task_tool_set"]


def test_the_agent_profiles_on_sdk_1_49_keep_the_old_pair(tmp_path, monkeypatch):
    rc, posted = _agent_profiles_run(tmp_path, monkeypatch, {"llm_profile_ref": "x"}, {"sdk_version": "1.49.3"})     # a fresh default: no old keys to see
    assert rc == 0 and posted[0]["enable_sub_agents"] is True and "enable_classify_and_switch_llm_tool" not in posted[0]
    rc, posted = _agent_profiles_run(tmp_path, monkeypatch, {"llm_profile_ref": "x", "enable_sub_agents": False,
                                                               "enable_switch_llm_tool": False}, None)               # no server_info: the old keys are the signal
    assert rc == 0 and "enable_sub_agents" in posted[0]


def test_the_agent_profiles_refuse_to_write_when_the_schema_is_unknown(tmp_path, monkeypatch):
    import pytest
    with pytest.raises(SystemExit) as stop:
        _agent_profiles_run(tmp_path, monkeypatch, {"llm_profile_ref": "x"}, None)
    assert "cannot tell which agent-profile schema" in str(stop.value)
    with pytest.raises(SystemExit):
        _agent_profiles_run(tmp_path, monkeypatch, {"llm_profile_ref": "x"}, {"status": "ok"}, argv=["--check"])     # no sdk_version: still unknown


def test_the_agent_profiles_check_on_the_new_schema_is_clean_on_a_second_look(tmp_path, monkeypatch, capsys):
    prof = _load("canvas-agent-profiles")
    conf = tmp_path / "canvas.json"
    conf.write_text(json.dumps({"agent_profiles": {"lite": {"tools": ["terminal", "task_tool_set"], "mcp": []}}}))
    monkeypatch.setattr(prof, "CANVAS_CONF", str(conf))

    def req(url, method="GET", body=None, tolerate=()):
        assert method == "GET"
        if url.endswith("/server_info"):
            return {"sdk_version": "1.64.1"}
        if url.endswith("/settings"):
            return {"agent_settings": {"agent_context": {"system_message_suffix": "s"}, "verification": {"critic_enabled": False}}}
        if url.endswith("/agent-profiles"):
            return {"active_agent_profile_id": "pid", "profiles": []}
        if url.endswith("/agent-profiles/default"):
            return {"profile": {"llm_profile_ref": "x"}}
        return {"profile": {"tools": [{"name": "terminal", "params": {}}, {"name": "task_tool_set", "params": {}}],
                            "mcp_server_refs": [], "verification": {"critic_enabled": False}, "tool_concurrency_limit": 1,
                            "disabled_skills": [], "system_message_suffix": "s"}}

    monkeypatch.setattr(prof, "req", req)
    monkeypatch.setattr(prof, "publish_room_window", lambda *a: None)
    assert prof.main(["--check"]) == 0 and "unchanged" in capsys.readouterr().out


def test_the_worker_profiles_tell_the_schema_by_a_positive_signal_and_refuse_to_guess(monkeypatch):
    import pytest
    workers = _load("canvas-worker-profiles")
    monkeypatch.setattr(workers, "BASE", "http://c:8000/api")
    asked = []

    def info(answer):
        def get(url, tolerate=()):
            asked.append(url)
            if isinstance(answer, Exception):
                raise answer
            return answer
        return get
    assert workers.schema_is_legacy({}, info({"sdk_version": "1.64.1"})) is False
    assert workers.schema_is_legacy({}, info({"sdk_version": "1.49.3"})) is True
    assert workers.schema_is_legacy({"schema_version": 4}, info({})) is False
    assert workers.schema_is_legacy({"enable_sub_agents": True}, info({})) is True
    assert "http://c:8000/api/server_info" in asked and "http://c:8000/server_info" in asked          # both doors are tried
    with pytest.raises(SystemExit) as stop:
        workers.schema_is_legacy({"llm_profile_ref": "x"}, info(OSError("refused")))
    assert "refusing to write profiles on a guess" in str(stop.value)
    with pytest.raises(SystemExit):
        workers.schema_is_legacy({"llm_profile_ref": "x"}, info({"sdk_version": "unknown"}))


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


def test_the_llm_profile_check_names_a_wrong_lane_and_writes_nothing(monkeypatch, capsys):
    llm = _load("canvas-llm-profiles")
    monkeypatch.setattr(llm, "LANES", ["code", "fast", "plan"])
    monkeypatch.setattr(llm, "GATEWAY", "http://gw:4000")
    monkeypatch.setattr(llm._ladder, "lane_model", lambda _a, lane: "litellm_proxy/%s" % lane)
    seen = []

    def canvas(path, body=None, method=None, timeout=90):
        seen.append((method, body))
        if path.endswith("/code"):
            return 200, {"api_key_set": True, "config": {"model": "litellm_proxy/code", "base_url": "http://gw:4000"}}
        if path.endswith("/fast"):
            return 200, {"api_key_set": False, "config": {"model": "litellm_proxy/old", "base_url": "http://gw:4000"}}
        return 404, {}
    monkeypatch.setattr(llm, "canvas", canvas)
    monkeypatch.setattr(sys, "argv", ["canvas-llm-profiles", "--check"])
    assert llm.main() == 1
    out = capsys.readouterr().out
    assert "[ok] code" in out and "[ ? ] fast" in out and "wants litellm_proxy/fast" in out and "no key set" in out
    assert "[ ? ] plan" in out and "no such profile" in out and "2 differ" in out
    assert all(body is None for _m, body in seen)


def test_the_hooks_check_writes_nothing_and_says_what_a_run_would_change(tmp_path, monkeypatch, capsys):
    hooks = _load("oh-hooks-apply")
    project = tmp_path / "proj"
    (project / ".git" / "info").mkdir(parents=True)
    want = tmp_path / "hooks.json"
    want.write_text(json.dumps({"pre_tool_use": []}))
    monkeypatch.setattr(hooks, "ROOT", str(tmp_path))
    monkeypatch.setattr(hooks, "SOURCE", str(want))
    monkeypatch.setattr(hooks, "AGENTS_DIR", str(tmp_path / "no-agents"))
    monkeypatch.setattr(hooks, "projects", lambda: [str(project)])
    assert hooks.main(["--check"]) == 1
    out = capsys.readouterr().out
    assert "[ ? ] proj" in out and "hooks:written" in out and "git:excluded" in out
    assert not (project / ".openhands").exists() and not list((project / ".git" / "info").iterdir())
    assert hooks.main([]) == 0
    capsys.readouterr()
    assert hooks.main(["--check"]) == 0


def test_a_check_that_exits_one_for_a_difference_is_one_difference_and_no_failure(tmp_path, monkeypatch, capsys):
    apply = _load("canvas-apply")
    _conf(tmp_path, monkeypatch, apply)
    said = {"oh-hooks-apply": (["  [ ? ] proj    hooks:written  git:ok"], 1)}
    monkeypatch.setattr(apply, "run_step", lambda name, check: said.get(name, (["  [ok] fine"], 0)))
    assert apply.main(["--check"]) == 1
    assert "1 difference(s), 0 failure(s)" in capsys.readouterr().out
    monkeypatch.setattr(apply, "run_step", lambda name, check: (["  boom"], 1))
    assert apply.main(["--check"]) == 1
    assert "7 failure(s)" in capsys.readouterr().out
