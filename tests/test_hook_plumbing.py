"""W1 of docs/research/2026-10-18-core-as-a-dependency-design.md: `lib/env.py` (settings: environment > hooks.env > default),
`lib/notify.py` (the core's only way to speak - through a hook the consumer names), the rig-ship rows that carry both
and `hooks.env` to the gateway host, and the `rig-health` check that the hook resolves. No host, no network: the hook
process is a stub."""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys

import pytest

import conftest

LIB = conftest.GATEWAY_LIB
LITELLM = conftest.GATEWAY_DIR
DS = "devtools-stacks/"

if LIB not in sys.path:
    sys.path.insert(0, LIB)
import env  # noqa: E402


def _load(path, stem):
    loader = importlib.machinery.SourceFileLoader(stem, path)
    spec = importlib.util.spec_from_loader(stem, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


notify = _load(os.path.join(LIB, "notify.py"), "notify_under_test")


@pytest.fixture
def etc(tmp_path, monkeypatch):
    """An empty /etc/litellm of its own, and none of the settings these tests read in the environment."""
    d = tmp_path / "etc"
    d.mkdir()
    monkeypatch.setenv("FREE_LLM_ETC", str(d))
    for name in ("FREE_LLM_NOTIFY", "FREE_LLM_NOTICES", "FREE_LLM_LIB", "WIDGET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FREE_LLM_NOTICES", str(tmp_path / "notices.jsonl"))
    return d


# ---- env.py -------------------------------------------------------------------------------------------

def test_a_setting_is_the_environment_then_hooks_env_then_the_default(etc, monkeypatch):
    assert env.setting("WIDGET", "dflt") == "dflt"
    assert env.setting("WIDGET") is None
    (etc / "hooks.env").write_text("WIDGET=from-file\n")
    assert env.setting("WIDGET", "dflt") == "from-file"
    monkeypatch.setenv("WIDGET", "from-env")
    assert env.setting("WIDGET", "dflt") == "from-env"


def test_an_empty_value_is_an_unset_one_in_the_environment_and_in_hooks_env(etc, monkeypatch):
    """Core rule 11 (2026-10-23, `env.first_set`): `NAME=` never beats the next source or the default with "" (a hook is switched off by naming
    one that does nothing, `/bin/true`, not by an empty value)."""
    (etc / "hooks.env").write_text("WIDGET=from-file\n")
    monkeypatch.setenv("WIDGET", "")
    assert env.setting("WIDGET", "dflt") == "from-file"
    monkeypatch.delenv("WIDGET")
    (etc / "hooks.env").write_text("WIDGET=\n")
    assert env.setting("WIDGET", "dflt") == "dflt"
    assert env.setting("WIDGET") is None
    assert env.first_set(None, "", "x", "y") == "x" and env.first_set("", None) is None


def test_hooks_env_syntax_comments_export_quotes_and_the_last_line_win(etc):
    (etc / "hooks.env").write_text(
        "# a comment\n\nexport A=1\nB = two words \nC='quoted value'\nD=\"dq\"\nnot a setting\n=novalue\nA=3\nE=x=y\n")
    assert env.hooks() == {"A": "3", "B": "two words", "C": "quoted value", "D": "dq", "E": "x=y"}


def test_a_missing_or_unreadable_hooks_env_is_no_settings_not_an_error(etc):
    assert env.hooks() == {}
    (etc / "hooks.env").write_bytes(b"\xff\xfe\x00bad")
    assert env.setting("WIDGET", "dflt") == "dflt"


def test_the_two_directories_have_the_live_defaults_and_can_be_moved(monkeypatch, tmp_path):
    monkeypatch.delenv("FREE_LLM_ETC", raising=False)
    monkeypatch.delenv("FREE_LLM_LIB", raising=False)
    assert env.etc_dir() == "/etc/litellm" and env.lib_dir() == "/usr/local/lib/free-llm"
    assert env.hooks_path() == os.path.join("/etc/litellm", "hooks.env")
    monkeypatch.setenv("FREE_LLM_ETC", str(tmp_path))
    monkeypatch.setenv("FREE_LLM_LIB", str(tmp_path / "lib"))
    assert env.hooks_path() == str(tmp_path / "hooks.env") and env.lib_dir() == str(tmp_path / "lib")


def test_this_rigs_hooks_env_names_rig_notify():
    with open(os.path.join(conftest.RIG_GATEWAY_DIR, "hooks.env"), encoding="utf-8") as fh:
        assert env.parse(fh.read())["FREE_LLM_NOTIFY"] == "/usr/local/bin/rig-notify"


# ---- notify.py ----------------------------------------------------------------------------------------

def _hook(tmp_path, name="hook"):
    path = tmp_path / name
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)
    return str(path)


def _spy(monkeypatch, returncode=0, raises=None):
    calls = []

    def run(argv, **kw):
        calls.append((list(argv), kw))
        if raises:
            raise raises
        return subprocess.CompletedProcess(argv, returncode, b"", b"")

    monkeypatch.setattr(notify.subprocess, "run", run)
    return calls


def _notices(tmp_path):
    p = tmp_path / "notices.jsonl"
    return [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []


@pytest.mark.skipif(sys.platform == "win32", reason="the hook is a POSIX executable")
def test_with_a_hook_the_notice_goes_through_it_with_rig_notifys_command_line(etc, tmp_path, monkeypatch):
    hook = _hook(tmp_path)
    monkeypatch.setenv("FREE_LLM_NOTIFY", hook)
    calls = _spy(monkeypatch)
    assert notify.notify("the gateway is slow", "model-guard") is True
    assert [c[0] for c in calls] == [[hook, "--quiet", "--source", "model-guard", "the gateway is slow"]]
    assert calls[0][1]["stdin"] == subprocess.DEVNULL
    assert _notices(tmp_path) == []                       # delivered: no local copy


@pytest.mark.skipif(sys.platform == "win32", reason="the hook is a POSIX executable")
def test_urgent_and_the_optional_flags_are_passed_through_and_the_hook_may_come_from_hooks_env(etc, tmp_path, monkeypatch):
    hook = _hook(tmp_path)
    (etc / "hooks.env").write_text("FREE_LLM_NOTIFY=%s\n" % hook)
    calls = _spy(monkeypatch)
    notify.notify("t", "s", urgent=True, severity="critical", kind="k1", markdown=True, no_hold=True)
    assert calls[0][0] == [hook, "--quiet", "--source", "s", "--urgent", "--severity", "critical", "--kind", "k1",
                           "--markdown", "--no-hold", "t"]


def test_with_no_hook_nothing_is_run_and_the_notice_is_recorded_locally(etc, tmp_path, monkeypatch):
    calls = _spy(monkeypatch)
    assert notify.notify("quiet disk", "quota-watch", urgent=True, kind="disk") is True
    assert calls == []
    (row,) = _notices(tmp_path)
    assert (row["source"], row["text"], row["urgent"], row["kind"]) == ("quota-watch", "quiet disk", True, "disk")
    assert "hook_error" not in row


def test_an_empty_hook_in_the_environment_is_unset_so_hooks_env_names_the_hook(etc, tmp_path, monkeypatch):
    """Core rule 11 (2026-10-23): `FREE_LLM_NOTIFY= tool` no longer switches the hook off for one call; it falls through to hooks.env. To
    switch it off, name a hook that does nothing (`FREE_LLM_NOTIFY=/bin/true`)."""
    hook = _hook(tmp_path)
    (etc / "hooks.env").write_text("FREE_LLM_NOTIFY=%s\n" % hook)
    monkeypatch.setenv("FREE_LLM_NOTIFY", "")
    calls = _spy(monkeypatch)
    assert notify.notify("t", "s") is True
    assert [c[0][0] for c in calls] == [hook] and _notices(tmp_path) == []


def test_a_hook_that_does_not_exist_or_is_not_executable_is_recorded_with_the_reason(etc, tmp_path, monkeypatch):
    calls = _spy(monkeypatch)
    monkeypatch.setenv("FREE_LLM_NOTIFY", str(tmp_path / "nope"))
    assert notify.notify("a", "s") is True
    plain = tmp_path / "plain"
    plain.write_text("x")
    plain.chmod(0o644)
    monkeypatch.setenv("FREE_LLM_NOTIFY", str(plain))
    assert notify.notify("b", "s") is True
    assert calls == []
    rows = _notices(tmp_path)
    assert "does not exist" in rows[0]["hook_error"]
    if sys.platform != "win32":
        assert "not executable" in rows[1]["hook_error"]


@pytest.mark.skipif(sys.platform == "win32", reason="the hook is a POSIX executable")
def test_a_failing_or_slow_hook_does_not_lose_the_notice(etc, tmp_path, monkeypatch):
    monkeypatch.setenv("FREE_LLM_NOTIFY", _hook(tmp_path))
    _spy(monkeypatch, returncode=3)
    assert notify.notify("a", "s") is True
    _spy(monkeypatch, raises=subprocess.TimeoutExpired("hook", 60))
    assert notify.notify("b", "s") is True
    _spy(monkeypatch, raises=OSError("exec format error"))
    assert notify.notify("c", "s") is True
    rows = _notices(tmp_path)
    assert [r["text"] for r in rows] == ["a", "b", "c"]
    assert "exited 3" in rows[0]["hook_error"] and "failed" in rows[1]["hook_error"] and "failed" in rows[2]["hook_error"]


def test_an_unwritable_notices_file_falls_back_to_stderr_and_never_raises(etc, tmp_path, monkeypatch, capsys):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("FREE_LLM_NOTICES", str(blocker / "sub" / "notices.jsonl"))
    assert notify.notify("lost?", "s") is True
    assert "lost?" in capsys.readouterr().err


def test_the_command_line_is_the_delivery_check_and_accepts_rig_notifys_quiet(etc, tmp_path, monkeypatch):
    assert notify.main(["--quiet", "--source", "core-test", "hook", "test"]) == 0
    (row,) = _notices(tmp_path)
    assert (row["source"], row["text"]) == ("core-test", "hook test")


# ---- rig-ship -----------------------------------------------------------------------------------------

def _ship():
    return _load(os.path.join(conftest.REPO_ROOT, "rig", "rig-ship"), "rig_ship_w1")


def test_rig_ship_carries_the_helpers_and_hooks_env_to_the_gateway_host():
    rs = _ship()
    for path, live in (("litellm/lib/env.py", "/usr/local/lib/free-llm/env.py"),
                       ("litellm/lib/notify.py", "/usr/local/lib/free-llm/notify.py"),
                       ("litellm/hooks.env", "/etc/litellm/hooks.env")):
        res = rs.resolve(DS + path)
        assert res.kind == "files", (path, res)
        assert [(t.host, t.live, t.role) for t in res.targets] == [("104", live, "write")]


def test_the_helpers_never_restart_the_proxy_unless_a_callback_imports_them():
    rs = _ship()
    acts = rs.post_actions([("104", "/usr/local/lib/free-llm/env.py", False),
                            ("104", "/usr/local/lib/free-llm/notify.py", False),
                            ("104", "/etc/litellm/hooks.env", False)], set())
    assert acts["litellm"] is False


# ---- rig-health ---------------------------------------------------------------------------------------

def _health():
    if conftest.GATEWAY_DIR not in sys.path:      # rig-health imports gateway_store, which sat beside it before the pin and is core/litellm now
        sys.path.insert(0, conftest.GATEWAY_DIR)
    return _load(os.path.join(conftest.RIG_GATEWAY_DIR, "rig-health"), "rig_health_w1")


@pytest.mark.skipif(sys.platform == "win32", reason="the hook is a POSIX executable")
def test_rig_health_is_quiet_about_a_hook_that_resolves(etc, tmp_path, monkeypatch):
    monkeypatch.setenv("FREE_LLM_LIB", LIB)
    hook = _hook(tmp_path)
    (etc / "hooks.env").write_text("FREE_LLM_NOTIFY=%s\n" % hook)
    h = _health()
    h.notify_hook()
    assert h.problems == [] and h.notes == ["notify hook: %s" % hook]


def test_rig_health_names_an_unset_or_broken_hook(etc, tmp_path, monkeypatch):
    monkeypatch.setenv("FREE_LLM_LIB", LIB)
    h = _health()
    h.notify_hook()
    assert len(h.problems) == 1 and "FREE_LLM_NOTIFY is not set" in h.problems[0]
    h.problems.clear()
    (etc / "hooks.env").write_text("FREE_LLM_NOTIFY=%s\n" % (tmp_path / "gone"))
    h.notify_hook()
    assert len(h.problems) == 1 and "does not exist" in h.problems[0]
