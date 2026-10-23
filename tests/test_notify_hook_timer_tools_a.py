"""W2 of docs/research/2026-10-18-core-as-a-dependency-design.md: `model-guard`, `model-health`, `model-refusals`,
`model-repair`, `model-autoroute` and `model-daily-cap` tell a human through `lib/notify.py` (the hook
`FREE_LLM_NOTIFY` names), never through `/usr/local/bin/rig-notify` itself.

Each tool is loaded whole and made to raise its notice. With a stub hook the notice arrives with the same argv the
direct `rig-notify` call carried (`--quiet`, the text) plus the tool's `--source`; with no hook it is recorded in the
local notices file and nothing else happens. `model-health`'s once-per-episode logic is checked across three passes.
"""
import os
import sys
import types

import pytest

import conftest
import hookstub

LITELLM = conftest.GATEWAY_DIR
HOST = os.uname().nodename
if LITELLM not in sys.path:                     # model-guard imports tool_probe from the install directory, which a test host may not have
    sys.path.append(LITELLM)

GUARDS = ["model-guard", "model-refusals", "model-repair"]


def _load(name):
    return conftest._load_module_from_path(conftest.gateway_file(name), name.replace("-", "_"), {})


def _guard_notice(name, monkeypatch):
    """The exit-time notice of a guard that printed one line worth a human's attention."""
    mod = _load(name)
    monkeypatch.setattr(sys, "argv", [name])
    mod._NOTABLE[:] = ["[!!] something broke"]
    try:
        mod._tell_a_human()
    finally:
        mod._NOTABLE[:] = []                     # the module's atexit hook must find nothing to say
    return [["--quiet", "--source", name, "%s on %s:\n[!!] something broke" % (name, HOST)]]


def _autoroute_notice(monkeypatch):
    mod = _load("model-autoroute")
    mod.notify("Autoroute: there is a better layout", "the body")
    return [["--quiet", "--source", "model-autoroute", "Autoroute: there is a better layout\n\nthe body"]]


def _health_notice(monkeypatch, tmp_path=None):
    mod = _load("model-health")
    monkeypatch.setattr(mod, "NOTIFY_STATE", str(tmp_path / "notify-state.json"))
    mod.notify_purposes({"by_purpose": {"liveness": {"share": 60.0}, "work": {"share": 10.0}}, "hours": 24})
    return [["--quiet", "--source", "model-health",
             "model-health on %s: [!!] liveness is again the largest share of the fleet's traffic "
             "(liveness 60.0%% vs work 10.0%% of the last 24h)" % HOST]]


def _daily_cap_notices(monkeypatch, tmp_path):
    """`main()` with every measurement stubbed: one loud relapse, one loud re-check and one removed model."""
    mod = _load("model-daily-cap")
    policy = tmp_path / "providers.yaml"
    policy.write_text("enabled: {}\ntiers: {}\n")
    monkeypatch.setattr(mod, "POLICY", str(policy))
    monkeypatch.setattr(sys, "argv", ["model-daily-cap", "--recheck"])
    monkeypatch.setattr(mod, "check_pauses", lambda text, day, dry_run=False, now=None: (text, []))
    monkeypatch.setattr(mod, "check_relapse", lambda text, day, dry_run=False: (text, ["[!!] relapse a/b", "DENY RESTORED a/b"]))
    monkeypatch.setattr(mod, "recheck_denies", lambda text, day, dry_run=False, limit=3, tools_limit=2: (text, ["[!!] recheck c/d"]))
    for name in ("probe_primaries", "refusal_storms", "owner_cap_pauses"):
        monkeypatch.setattr(mod, name, lambda text, today, dry_run=False: (text, []))
    for name in ("counts_today", "probe_tokens_today", "tokens_today", "token_caps", "learned_day_limits"):
        monkeypatch.setattr(mod, name, lambda *a, **k: {})
    monkeypatch.setattr(mod, "current_blocks", lambda text: {})
    monkeypatch.setattr(mod, "save", lambda text, original: True)
    monkeypatch.setattr(mod, "rebuild", lambda: "")
    monkeypatch.setattr(mod, "subprocess", types.SimpleNamespace(
        run=lambda *a, **k: types.SimpleNamespace(returncode=0, stdout="", stderr="")))
    assert mod.main() == 0
    return [["--quiet", "--source", "model-daily-cap", "deny probation on %s:\n[!!] relapse a/b" % HOST],
            ["--quiet", "--source", "model-daily-cap", "deny re-check on %s:\n[!!] recheck c/d" % HOST],
            ["--quiet", "--source", "model-daily-cap",
             "model-daily-cap on %s:\nDENY RESTORED a/b" % HOST]]


def _raise(tool, monkeypatch, tmp_path):
    if tool in GUARDS:
        return _guard_notice(tool, monkeypatch)
    if tool == "model-autoroute":
        return _autoroute_notice(monkeypatch)
    if tool == "model-health":
        return _health_notice(monkeypatch, tmp_path)
    return _daily_cap_notices(monkeypatch, tmp_path)


TOOLS = GUARDS + ["model-autoroute", "model-health", "model-daily-cap"]


@pytest.mark.parametrize("tool", TOOLS)
def test_the_notice_reaches_the_hook_with_the_same_argv_and_the_tools_source(tool, tmp_path, monkeypatch):
    hookstub.expect_hook(tmp_path, monkeypatch, lambda: _raise(tool, monkeypatch, tmp_path))


@pytest.mark.parametrize("tool", TOOLS)
def test_with_no_hook_the_notice_is_recorded_locally_and_nothing_else_happens(tool, tmp_path, monkeypatch):
    hookstub.expect_local(tmp_path, monkeypatch, lambda: _raise(tool, monkeypatch, tmp_path))


@pytest.mark.parametrize("tool", TOOLS)
def test_no_tool_names_the_rig_notify_path_any_more(tool):
    with open(conftest.gateway_file(tool), encoding="utf-8") as fh:
        assert "rig-notify" not in fh.read()


def test_a_guard_says_nothing_on_a_dry_run_or_when_nothing_was_notable(tmp_path, monkeypatch):
    stub = hookstub.Hook(tmp_path, monkeypatch)
    mod = _load("model-guard")
    monkeypatch.setattr(sys, "argv", ["model-guard", "--dry-run"])
    mod._NOTABLE[:] = ["[!!] something broke"]
    try:
        mod._tell_a_human()
    finally:
        mod._NOTABLE[:] = []
    mod._tell_a_human()
    assert stub.calls() == []


def test_model_health_notifies_on_the_change_only_once_per_episode(tmp_path, monkeypatch):
    stub = hookstub.Hook(tmp_path, monkeypatch)
    mod = _load("model-health")
    monkeypatch.setattr(mod, "NOTIFY_STATE", str(tmp_path / "notify-state.json"))
    bad = {"by_purpose": {"liveness": {"share": 60.0}, "work": {"share": 10.0}}, "hours": 24}
    worse = {"by_purpose": {"liveness": {"share": 70.0}, "work": {"share": 5.0}}, "hours": 24}
    good = {"by_purpose": {"liveness": {"share": 5.0}, "work": {"share": 50.0}}, "hours": 24}
    mod.notify_purposes(bad)
    mod.notify_purposes(worse)                       # still bad, different numbers: the same episode
    assert len(stub.calls()) == 1 and "[!!] liveness is again" in stub.calls()[0][3]
    mod.notify_purposes(good)
    mod.notify_purposes(good)
    assert len(stub.calls()) == 2 and "recovered" in stub.calls()[1][3]
    assert all(call[:3] == ["--quiet", "--source", "model-health"] for call in stub.calls())
