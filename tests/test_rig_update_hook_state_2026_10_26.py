"""2026-10-26 (third-party updates, t4): rig-update's verify and status read the per-start health files, `/run/litellm/hooks.json` (core
hooks) and `rig-shims.json` (canvas shims), and a configured hook that did not load or a patch that says FAILED fails verify and shows
FAILED in status. The agents' own code (embedded in rig-update) runs here with the host calls stubbed; the files are fixtures."""
import calendar
import json
import time
import types

import conftest

RIG_UPDATE = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-update"
CONFIG = "litellm_settings:\n  callbacks:\n  - strip_thinking.handler\n  - lane_wait.handler\n  - prometheus\n  num_retries: 2\n"


def _agent(which):
    mod = conftest._load_module_from_path(RIG_UPDATE, "rig_update_hooks_" + which, {})
    ns = {"__name__": "rig_update_agent"}
    exec(compile(mod.COMMON + getattr(mod, which), "rig-update-%s-agent" % which, "exec"), ns)
    return ns


def _gateway(tmp_path, hooks, instrumented=True, config=CONFIG):
    ns = _agent("GATEWAY")
    etc = tmp_path / "etc"
    etc.mkdir()
    (etc / "config.yaml").write_text(config)
    for name in ("strip_thinking", "lane_wait") + (("rig_hookstate",) if instrumented else ()):
        (etc / (name + ".py")).write_text("")
    path = tmp_path / "hooks.json"
    if hooks is not None:
        path.write_text(json.dumps(hooks))
    ns.update(ETC=str(etc), HOOKS=str(path))
    return ns


def _record(**over):
    body = {"pid": 1, "started_at": time.time(), "lock_sha": "x" * 64, "hooks": {
        "strip_thinking": {"loaded": True, "patches": {}},
        "lane_wait": {"loaded": True, "patches": {"router wrapper": {"state": "applied", "why": ""},
                                                  "fixed upstream": {"state": "inert", "why": "same"}}}}}
    body.update(over)
    return body


def test_every_configured_hook_loaded_and_no_patch_failed_is_clean(tmp_path):
    check = _gateway(tmp_path, _record())["hooks_check"](time.time() - 100)
    assert check["problems"] == [] and check["instrumented"] is True and check["hooks"] == 2


def test_a_planted_failed_patch_is_named_and_a_builtin_callback_is_not_a_missing_hook(tmp_path):
    record = _record()
    record["hooks"]["lane_wait"]["patches"]["router wrapper"] = {"state": "FAILED", "why": "no such attribute"}
    problems = _gateway(tmp_path, record)["hooks_check"](0)["problems"]
    assert problems == ["lane_wait: router wrapper FAILED (no such attribute)"]       # `prometheus` is no file in etc: not ours


def test_a_configured_hook_whose_module_never_loaded_is_a_problem(tmp_path):
    record = _record()
    del record["hooks"]["strip_thinking"]                                              # its import failed: it recorded nothing
    assert _gateway(tmp_path, record)["hooks_check"](0)["problems"] == ["callback strip_thinking is configured and did not load"]


def test_a_record_from_before_this_start_or_no_record_is_a_problem_only_where_the_core_records(tmp_path):
    old = _record(started_at=time.time() - 3600)
    assert "before the proxy's start" in _gateway(tmp_path, old)["hooks_check"](time.time() - 60)["problems"][0]
    missing = tmp_path / "other"
    missing.mkdir()
    assert "missing or unreadable" in _gateway(missing, None)["hooks_check"](0)["problems"][0]
    plain = tmp_path / "plain"
    plain.mkdir()
    assert _gateway(plain, None, instrumented=False)["hooks_check"](0) == {"instrumented": False, "problems": []}


def test_the_inline_callbacks_form_reads_too(tmp_path):
    ns = _gateway(tmp_path, _record(), config="litellm_settings:\n  callbacks: [strip_thinking.handler, 'lane_wait.handler']\n")
    assert ns["config_callbacks"]() == ["strip_thinking", "lane_wait"]


def test_verify_fails_on_a_failed_hook_and_passes_when_clean(tmp_path):
    record = _record()
    record["hooks"]["lane_wait"]["patches"]["router wrapper"] = {"state": "FAILED", "why": "x"}
    for body, want in ((record, False), (_record(), True)):
        sub = tmp_path / ("v%d" % want)
        sub.mkdir()
        ns = _gateway(sub, body)
        said = {}
        ns.update(readiness=lambda: (200, {"litellm_version": "1.99.0", "db": "connected"}), dburl=lambda: "", started_at=lambda: 0,
                  result=lambda **kw: said.update(kw), say=lambda text: None)
        ns["c_verify"]({})
        hook = [c for c in said["checks"] if c["check"].startswith("hooks.json")][0]
        assert hook["ok"] is want and said["ok"] is want


def _canvas(tmp_path, monkeypatch, record, instrumented=True, began="2026-10-26T10:00:00.5Z"):
    ns = _agent("DEVTOOLS")
    tool = tmp_path / "canvas_ui_tool.py"
    tool.write_text("SHIMS = 'rig-shims.json'\n" if instrumented else "pass\n")
    shims = tmp_path / "rig-shims.json"
    if record is not None:
        shims.write_text(json.dumps(record))
    monkeypatch.setenv("RIG_CANVAS_TOOL", str(tool))
    monkeypatch.setenv("RIG_SHIMS_FILE", str(shims))
    ns["run"] = lambda cmd, **kw: types.SimpleNamespace(returncode=0, stdout=began + "\n", stderr="")
    return ns


def test_shims_all_applied_is_clean_and_a_failed_shim_is_named(tmp_path, monkeypatch):
    began = calendar.timegm(time.strptime("2026-10-26 10:00:00", "%Y-%m-%d %H:%M:%S"))
    good = {"started_at": began + 5, "shims": {"a": {"state": "applied", "why": ""}, "b": {"state": "inert", "why": "no key"}}}
    assert _canvas(tmp_path, monkeypatch, good)["shims_check"]()["problems"] == []
    bad = dict(good, shims={"a": {"state": "failed", "why": "ImportError: gone"}})
    sub = tmp_path / "bad"
    sub.mkdir()
    assert _canvas(sub, monkeypatch, bad)["shims_check"]()["problems"] == ["a failed (ImportError: gone)"]


def test_shims_from_before_the_container_start_or_missing_are_problems_only_where_the_tool_records(tmp_path, monkeypatch):
    stale = {"started_at": 1000.0, "shims": {}}
    assert "before the container's start" in _canvas(tmp_path, monkeypatch, stale)["shims_check"]()["problems"][0]
    sub = tmp_path / "m"
    sub.mkdir()
    assert "missing or unreadable" in _canvas(sub, monkeypatch, None)["shims_check"]()["problems"][0]
    plain = tmp_path / "p"
    plain.mkdir()
    assert _canvas(plain, monkeypatch, None, instrumented=False)["shims_check"]() == {"instrumented": False, "problems": []}
