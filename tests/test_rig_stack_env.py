# -*- coding: utf-8 -*-
"""devtools-stacks/host-scripts/rig-stack-env (2026-10-25): a `fill` value follows rig.conf, a minted or declared one never moves, and the
last line names the stacks whose `.env` changed (rig-ship recreates the bridge from it).

Found on CT 109: rig.conf said APP_HOST_PROJECTS_ROOT=/opt/data/projects (the root rename), the bridge's `.env` kept the old root, and every
merge was refused. A value that was already set was never looked at again.

No host: the stacks are folders under tmp_path (STACKS_DIR), rig.conf's settings come from the environment (rigconf reads it first).
"""
import importlib.machinery
import importlib.util
import os
import sys

import pytest

import conftest

PATH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-stack-env")
OLD_ROOT, NEW_ROOT = "/opt/data/cloud/mega/Domains", "/opt/data/projects"
MINTED, TOKEN = "sk-minted-gateway-key", "123456:bot-token-value"


def load(monkeypatch, stacks, *flags):
    """The script as a module: STACKS_DIR and the flags are read when it loads."""
    monkeypatch.setenv("STACKS_DIR", str(stacks))
    monkeypatch.setattr(sys, "argv", ["rig-stack-env"] + list(flags))
    loader = importlib.machinery.SourceFileLoader("rig_stack_env_under_test", PATH)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def stack(stacks, name, **values):
    folder = stacks / name
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ".env"
    path.write_text("".join("%s=%s\n" % kv for kv in values.items()), encoding="utf-8")
    path.chmod(0o600)
    return path


def lines_of(path):
    return [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]


def last_line(out):
    return [ln for ln in out.splitlines() if ln.strip()][-1]


@pytest.fixture
def rig(monkeypatch, tmp_path):
    """A host with the bridge and the canvas stacks; rig.conf already says the NEW root, the bridge's .env holds the old one."""
    stacks = tmp_path / "stacks"
    monkeypatch.setenv("APP_HOST_PROJECTS_ROOT", NEW_ROOT)
    monkeypatch.setenv("PROJECTS_ROOT", "/mnt/mega")
    monkeypatch.setenv("WORKSPACE_ROOT", "/mnt/mega")
    canvas = stack(stacks, "agent-canvas", WORKSPACE_ROOT="/mnt/mega", PROJECTS_ROOT=NEW_ROOT, SHARED_ROOTS=NEW_ROOT, OPENROUTER_API_KEY="or-declared")
    bridge = stack(stacks, "studio-bridge", APP_HOST_PROJECTS_ROOT=OLD_ROOT, LITELLM_KEY=MINTED, TG_BOT_TOKEN=TOKEN, TG_ALLOWED_CHATS="42")
    return stacks, canvas, bridge


def test_a_stale_fill_value_is_rewritten_and_said_old_to_new(monkeypatch, capsys, rig):
    stacks, _canvas, bridge = rig
    mod = load(monkeypatch, stacks, "--apply")
    mod.main()
    out = capsys.readouterr().out
    assert "updated %s -> %s" % (OLD_ROOT, NEW_ROOT) in out
    assert "APP_HOST_PROJECTS_ROOT=%s" % NEW_ROOT in lines_of(bridge)
    assert [ln for ln in lines_of(bridge) if ln.startswith("APP_HOST_PROJECTS_ROOT=")] == ["APP_HOST_PROJECTS_ROOT=" + NEW_ROOT]     # one line, not two


def test_a_minted_key_and_a_declared_value_are_never_touched(monkeypatch, capsys, rig):
    stacks, canvas, bridge = rig
    mod = load(monkeypatch, stacks, "--apply")
    mod.main()
    out = capsys.readouterr().out
    lines = lines_of(bridge)
    assert "LITELLM_KEY=" + MINTED in lines and "TG_BOT_TOKEN=" + TOKEN in lines and "TG_ALLOWED_CHATS=42" in lines
    assert "OPENROUTER_API_KEY=or-declared" in lines_of(canvas)
    assert "already declared" in out
    # no secret is printed: names and lengths only
    assert MINTED not in out and TOKEN not in out and "or-declared" not in out


def test_changed_stacks_names_every_stack_whose_env_changed_and_nothing_after_a_quiet_run(monkeypatch, capsys, rig):
    stacks, _canvas, _bridge = rig
    load(monkeypatch, stacks, "--apply").main()
    first = last_line(capsys.readouterr().out)
    assert first.startswith("CHANGED-STACKS:") and "studio-bridge" in first.split()           # the stale root, and the values a fresh .env lacks
    load(monkeypatch, stacks, "--apply").main()                                             # the same rig.conf again: nothing to do
    second = capsys.readouterr().out
    assert last_line(second) == "CHANGED-STACKS:" and "updated" not in second and "written" not in second


def test_a_rig_conf_change_after_a_clean_run_changes_the_stacks_that_hold_the_old_value(monkeypatch, capsys, rig):
    stacks, canvas, bridge = rig
    load(monkeypatch, stacks, "--apply").main()
    capsys.readouterr()
    monkeypatch.setenv("APP_HOST_PROJECTS_ROOT", "/srv/renamed")                           # the next root rename
    load(monkeypatch, stacks, "--apply").main()
    out = capsys.readouterr().out
    assert "APP_HOST_PROJECTS_ROOT=/srv/renamed" in lines_of(bridge) and "PROJECTS_ROOT=/srv/renamed" in lines_of(canvas)
    assert last_line(out).split()[0] == "CHANGED-STACKS:" and set(last_line(out).split()[1:]) == {"agent-canvas", "studio-bridge"}
    assert "LITELLM_KEY=" + MINTED in lines_of(bridge)


def test_a_dry_run_writes_nothing_and_says_what_would_change(monkeypatch, capsys, rig):
    stacks, canvas, bridge = rig
    before = (canvas.read_text(encoding="utf-8"), bridge.read_text(encoding="utf-8"))
    load(monkeypatch, stacks).main()
    out = capsys.readouterr().out
    assert (canvas.read_text(encoding="utf-8"), bridge.read_text(encoding="utf-8")) == before
    assert "would update %s -> %s" % (OLD_ROOT, NEW_ROOT) in out
    assert last_line(out).startswith("WOULD-CHANGE-STACKS:") and "studio-bridge" in last_line(out) and not [ln for ln in out.splitlines() if ln.startswith("CHANGED")]


def test_a_stale_secret_fill_is_shown_by_length_only(monkeypatch, capsys, tmp_path):
    stacks = tmp_path / "stacks"
    env = stack(stacks, "studio-bridge", WEBHOOK_TOKEN="oldtok")
    mod = load(monkeypatch, stacks, "--apply")
    monkeypatch.setattr(mod, "plan", lambda: [("studio-bridge", "WEBHOOK_TOKEN", "fill", "a-newer-token", "the canvas's token")])
    mod.main()
    out = capsys.readouterr().out
    assert "updated (6 chars) -> (13 chars)" in out and "oldtok" not in out and "a-newer-token" not in out
    assert lines_of(env) == ["WEBHOOK_TOKEN=a-newer-token"]
    assert last_line(out) == "CHANGED-STACKS: studio-bridge"


def test_a_fill_that_derives_to_nothing_leaves_the_value_it_has(monkeypatch, capsys, tmp_path):
    stacks = tmp_path / "stacks"
    env = stack(stacks, "studio-bridge", SK_MCP_URL="http://kept")
    mod = load(monkeypatch, stacks, "--apply")
    monkeypatch.setattr(mod, "plan", lambda: [("studio-bridge", "SK_MCP_URL", "fill", "", "rig.conf SK_MCP_URL")])
    mod.main()
    out = capsys.readouterr().out
    assert lines_of(env) == ["SK_MCP_URL=http://kept"] and last_line(out) == "CHANGED-STACKS:"


def test_the_bridge_token_resolves_the_compose_reference_from_the_canvas_env(monkeypatch, tmp_path):
    """2026-10-25: the compose file says `"X-Bridge-Token":"${BRIDGE_TOKEN}"`; taken as written, the bridge's token became those 15
    characters and every canvas webhook was refused. The reference is resolved from agent-canvas/.env, as compose does."""
    canvas = tmp_path / "agent-canvas"
    canvas.mkdir()
    (canvas / "compose.yaml").write_text('      - OH_WEBHOOKS={"headers":{"X-Bridge-Token":"${BRIDGE_TOKEN}"}}\n')
    (canvas / ".env").write_text("BRIDGE_TOKEN=" + "t" * 32 + "\n")
    mod = load(monkeypatch, tmp_path)
    assert mod.bridge_token() == "t" * 32
    (canvas / ".env").write_text("OTHER=1\n")
    assert mod.bridge_token() == ""                                     # unresolved: a fill that derives nothing keeps its value
    (canvas / "compose.yaml").write_text('      - OH_WEBHOOKS={"headers":{"X-Bridge-Token":"plain-token"}}\n')
    assert mod.bridge_token() == "plain-token"
