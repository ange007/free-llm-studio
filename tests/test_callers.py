"""`callers.py`: which key aliases a host lets through a gate or a wait - patterns the host sets, read at each decision."""
import importlib.util
import os

import conftest

LITELLM = conftest.GATEWAY_DIR


def _callers():
    spec = importlib.util.spec_from_file_location("t_callers_%d" % next(conftest._counter), os.path.join(LITELLM, "callers.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_setting_comes_from_the_environment_then_hooks_env_then_the_default(monkeypatch, tmp_path, live_lib):
    m = _callers()
    monkeypatch.delenv("X_CALLERS", raising=False)
    assert m.patterns("X_CALLERS", "a,b-*") == ("a", "b-*")
    etc = tmp_path / "etc"
    etc.mkdir()
    (etc / "hooks.env").write_text('X_CALLERS="c-* d"\n')
    monkeypatch.setenv("FREE_LLM_ETC", str(etc))
    assert m.patterns("X_CALLERS", "a") == ("c-*", "d")
    monkeypatch.setenv("X_CALLERS", "e, f")
    assert m.patterns("X_CALLERS", "a") == ("e", "f"), "the environment wins"
    monkeypatch.setenv("X_CALLERS", "")
    # core rule 11 (2026-10-23, `env.first_set`): an empty value is an unset one - it falls through to hooks.env, then to the default
    assert m.patterns("X_CALLERS", "a") == ("c-*", "d"), "an empty environment value is unset: hooks.env answers"
    (etc / "hooks.env").write_text("X_CALLERS=\n")
    assert m.patterns("X_CALLERS", "a") == ("a",), "an empty hooks.env line is unset too: the default stands"

def test_a_pattern_is_a_shell_glob_over_the_whole_alias_and_case_sensitive():
    m = _callers()
    assert m.fits(("room-*",), "room-abc") and not m.fits(("room-*",), "xroom-abc") and not m.fits(("room-*",), "Room-abc")
    assert m.fits(("job-[0-9][0-9]",), "job-42") and not m.fits(("job-[0-9][0-9]",), "job-421")
    assert m.fits(("*",), "") and m.fits(("*",), None), "`*` fits every alias, an empty one included"
    assert not m.fits((), "anything") and not m.fits(("a",), "")


def test_without_the_env_helper_the_process_environment_alone_answers(monkeypatch, tmp_path):
    m = _callers()
    monkeypatch.setattr(m, "_host_setting_reader", lambda: None)
    monkeypatch.setenv("X_CALLERS", "a-*")
    assert m.allowed("X_CALLERS", "*", "a-1") and not m.allowed("X_CALLERS", "*", "b-1")
    monkeypatch.delenv("X_CALLERS")
    assert m.allowed("X_CALLERS", "*", "b-1")
