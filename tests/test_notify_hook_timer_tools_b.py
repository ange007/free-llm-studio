"""W3 of docs/research/2026-10-18-core-as-a-dependency-design.md: `provider-state`, `quota-replan`, `quota-watch`,
`last-chance-scrub`, `quality-index-build` and `litellm-unpin` tell a human through `lib/notify.py` (the hook
`FREE_LLM_NOTIFY` names), never through `/usr/local/bin/rig-notify` itself.

Each tool is loaded whole and made to raise its notice. With a stub hook the notice arrives with the flags the direct
`rig-notify` call carried (urgent, severity, kind, category, markdown, no-hold) and the tool's `--source`; with no hook
it is recorded in the local notices file and nothing else happens. `lib/notify.py` itself learns `--category` here: five
of these calls name one, and the category decides which of the panel's mute switches a notice answers to.
"""
import os
import sys

import pytest

import conftest
import hookstub

LITELLM = conftest.GATEWAY_DIR
LIB = conftest.GATEWAY_LIB
if LITELLM not in sys.path:                     # the tools import their siblings from the install directory, which a test host may not have
    sys.path.append(LITELLM)


def _load(name, env=None):
    return conftest._load_module_from_path(conftest.gateway_file(name), name.replace("-", "_"), env or {})


def _provider_state(tmp_path, monkeypatch):
    monkeypatch.setenv("KEY_HEALTH_FILE", str(tmp_path / "key-health.json"))
    tool = _load("provider-state")
    monkeypatch.setattr(tool.key_health, "notice_text", lambda name, row: "provider acme: its key is rejected")
    assert tool.tell_owner("acme", "acme", {}) is True
    return [["--quiet", "--source", "key-health", "--urgent", "--kind", "key-invalid-acme", "--category", "models",
             "provider acme: its key is rejected"]]


def _quota_replan(tmp_path, monkeypatch):
    monkeypatch.setenv("QUOTA_GATE_DIR", str(tmp_path))
    tool = _load("quota-replan", {"QUOTA_REPLAN_DIR": str(tmp_path), "QUOTA_REPLAN_LOCK": str(tmp_path / "lock"),
                                  "QUOTA_GATE_DIR": str(tmp_path)})
    tool.notify("info", "quota-replan-123", "quota-replan: openrouter is back")
    tool.notify("warning", "quota-replan-failed", "quota-replan: model-plan --apply --write failed 3 times")
    return [["--quiet", "--source", "quota-replan", "--severity", "info", "--kind", "quota-replan-123", "--category", "models",
             "quota-replan: openrouter is back"],
            ["--quiet", "--source", "quota-replan", "--severity", "warning", "--kind", "quota-replan-failed", "--category",
             "models", "quota-replan: model-plan --apply --write failed 3 times"]]


def _quota_watch(tmp_path, monkeypatch):
    monkeypatch.delenv("QUOTA_WATCH_NOTIFY", raising=False)
    tool = _load("quota-watch")
    tool.notify("warning", "quota-window-full", "openrouter's window is full")
    return [["--quiet", "--source", "quota-watch", "--severity", "warning", "--kind", "quota-window-full", "--category", "models",
             "openrouter's window is full"]]


def _scrub(tmp_path, monkeypatch):
    tool = _load("last-chance-scrub")
    tool._notify("last-chance-scrub found 1 deployment(s) of a last-chance provider")
    return [["--quiet", "--source", "last-chance-scrub", "--severity", "warning", "--kind", "last-chance-scrub", "--category",
             "models", "last-chance-scrub found 1 deployment(s) of a last-chance provider"]]


def _quality_index(tmp_path, monkeypatch):
    tool = _load("quality-index-build", {"QI_OUT": str(tmp_path / "quality-index.json"), "QI_RATINGS": str(tmp_path / "ratings"),
                                         "QI_ENV_FILE": str(tmp_path / "no.env"), "QI_CATALOG": str(tmp_path / "no-catalog.json")})
    tool.report_sources({"openrouter": {"status": "failed"}, "benchlm": {"status": "fetched"}})
    return [["--quiet", "--source", "quality-index-build",
             "quality-index-build: built with the previous copy of openrouter (failed)"]]


def _unpin(tmp_path, monkeypatch):
    tool = _load("litellm-unpin")
    tool.tell("Pins lifted - the free window has closed:")
    return [["--quiet", "--source", "litellm-unpin", "--kind", "litellm-unpin/pins-lifted", "--category", "routing", "--markdown",
             "--no-hold", "Pins lifted - the free window has closed:"]]


RAISE = {"provider-state": _provider_state, "quota-replan": _quota_replan, "quota-watch": _quota_watch,
         "last-chance-scrub": _scrub, "quality-index-build": _quality_index, "litellm-unpin": _unpin}


@pytest.mark.parametrize("tool", sorted(RAISE))
def test_the_notice_reaches_the_hook_with_the_same_flags_and_the_tools_source(tool, tmp_path, monkeypatch):
    hookstub.expect_hook(tmp_path, monkeypatch, lambda: RAISE[tool](tmp_path, monkeypatch))


@pytest.mark.parametrize("tool", sorted(RAISE))
def test_with_no_hook_the_notice_is_recorded_locally_and_nothing_else_happens(tool, tmp_path, monkeypatch):
    hookstub.expect_local(tmp_path, monkeypatch, lambda: RAISE[tool](tmp_path, monkeypatch))


@pytest.mark.parametrize("tool", sorted(RAISE))
def test_no_tool_names_the_rig_notify_path_any_more(tool):
    with open(conftest.gateway_file(tool), encoding="utf-8") as fh:
        assert "rig-notify" not in fh.read()


def test_quality_index_build_tells_only_about_a_source_that_was_not_refreshed_and_only_when_asked(tmp_path, monkeypatch):
    stub = hookstub.Hook(tmp_path, monkeypatch)
    tool = _load("quality-index-build", {"QI_OUT": str(tmp_path / "quality-index.json"), "QI_RATINGS": str(tmp_path / "ratings"),
                                         "QI_ENV_FILE": str(tmp_path / "no.env"), "QI_CATALOG": str(tmp_path / "no-catalog.json")})
    tool.report_sources({"benchlm": {"status": "fetched"}, "aa": {"status": "cached", "stale": True, "age_days": 9}})
    tool.report_sources({"openrouter": {"status": "failed"}}, notify=False)
    assert stub.calls() == []


def test_quota_watch_keeps_its_own_override_command_and_the_hook_is_only_the_default(tmp_path, monkeypatch):
    stub = hookstub.Hook(tmp_path, monkeypatch)
    log = tmp_path / "override.log"
    override = tmp_path / "override"
    override.write_text("#!/bin/sh\necho \"$@\" >> '%s'\n" % log)
    override.chmod(0o755)
    monkeypatch.setenv("QUOTA_WATCH_NOTIFY", str(override))
    tool = _load("quota-watch")
    tool.notify("warning", "quota-guard", "paid use was switched off")
    assert log.read_text().strip() == ("--quiet --severity warning --kind quota-guard --source quota-watch --category models "
                                       "paid use was switched off")
    assert stub.calls() == []


def test_provider_state_tells_the_owner_once_per_episode_through_the_hook(tmp_path, monkeypatch):
    """The episode itself is tested in test_key_health.py; here, that the one notice is the hook's and a failing hook is
    not mistaken for a sent notice."""
    hookstub.no_hook(tmp_path, monkeypatch)
    monkeypatch.setenv("KEY_HEALTH_FILE", str(tmp_path / "key-health.json"))
    tool = _load("provider-state")
    monkeypatch.setattr(tool.key_health, "notice_text", lambda name, row: "key rejected")
    monkeypatch.setattr(tool.hook, "notify", lambda *a, **k: False)
    assert tool.tell_owner("acme", "acme", {}) is False


def test_notify_py_passes_a_category_to_the_hook_and_records_it_when_there_is_no_hook(tmp_path, monkeypatch):
    stub = hookstub.Hook(tmp_path, monkeypatch)
    sys.path.insert(0, LIB)
    try:
        import notify
    finally:
        sys.path.remove(LIB)
    assert notify.notify("t", "src", category="routing") is True
    assert notify.main(["--source", "src", "--event", "models", "text", "two"]) == 0
    assert stub.calls() == [["--quiet", "--source", "src", "--category", "routing", "t"],
                            ["--quiet", "--source", "src", "--category", "models", "text two"]]
    hookstub.no_hook(tmp_path, monkeypatch)
    assert notify.notify("t", "src", category="routing") is True
    assert hookstub.notices(tmp_path)[0]["category"] == "routing"
