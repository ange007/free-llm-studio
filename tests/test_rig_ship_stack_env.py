# -*- coding: utf-8 -*-
"""rig/rig-ship, 2026-10-25: every ship runs `rig-stack-env --apply` on CT 109 from the kit checkout (the record step `stack_env`), so a stack's
.env follows rig.conf. The bridge is recreated when its .env changed; the canvas never is (live rooms), the ship only says what is owed.

No host: the scripted transport of the hardening tests answers the two new remote scripts, and records what was run.
"""
import test_rig_ship_hardening as hardening
from test_rig_ship import NEW_SHA, rs
from test_rig_ship_hardening import ScriptedTr, j, ship

STACK_ENV_SRC = b"#!/usr/bin/env python3\nprint('stack env')\n"
BRIDGE, CANVAS = "/opt/stacks/studio-bridge", "/opt/stacks/agent-canvas"


class StackEnvTr(ScriptedTr):
    """ScriptedTr plus rig-stack-env (it prints `reply`, exit `rc`) and docker compose (exit `compose_rc`)."""

    def __init__(self, reply="CHANGED-STACKS:\n", rc=0, compose_rc=0, **fail):
        super().__init__(**fail)
        self.reply, self.rc, self.compose_rc = reply, rc, compose_rc

    def run(self, host, script, stdin=None, timeout=0):
        if "rig-stack-env" in script:
            self.ran.append((host, script))
            return self.rc, self.reply
        if "docker compose" in script:
            self.ran.append((host, script))
            return self.compose_rc, "" if not self.compose_rc else "no such service\n"
        return super().run(host, script, stdin=stdin, timeout=timeout)

    def compose(self):
        return [s for _h, s in self.ran if "docker compose" in s]

    def stack_env(self):
        return [s for _h, s in self.ran if "rig-stack-env" in s]


def git():
    g = hardening.ship_git()
    g._blobs[(NEW_SHA, rs.STACK_ENV_REL)] = STACK_ENV_SRC            # the commit carries rig-stack-env
    return g


def go(monkeypatch, tmp_path, tr, argv=("NEW", "--yes")):
    return ship(monkeypatch, tmp_path, tr=tr, argv=argv, git=git(), stack_env="real")


def test_a_ship_runs_rig_stack_env_apply_from_the_kit_checkout_after_it_moved(monkeypatch, capsys, tmp_path):
    rc, tr = go(monkeypatch, tmp_path, StackEnvTr())
    out = capsys.readouterr().out
    assert rc == 0
    (script,) = tr.stack_env()
    assert rs.MEGA_CHECKOUT in script and "devtools-stacks/host-scripts/rig-stack-env" in script and script.rstrip().endswith('"$F" --apply 2>&1')
    assert rs.md5_of(STACK_ENV_SRC) in script                           # it waits for the shipped file, not an older one
    assert "stack env" in out and "no stack .env changed" in out


def test_the_bridge_is_recreated_with_up_d_only_when_its_env_changed(monkeypatch, capsys, tmp_path):
    rc, tr = go(monkeypatch, tmp_path, StackEnvTr("[->] studio-bridge APP_HOST_PROJECTS_ROOT updated /old -> /new\nCHANGED-STACKS: studio-bridge\n"))
    out = capsys.readouterr().out
    assert rc == 0 and [s.strip() for s in tr.compose()] == ["cd %s && docker compose up -d 2>&1" % BRIDGE]
    assert "studio-bridge: .env changed; `docker compose up -d`" in out and "updated /old -> /new" in out
    quiet_rc, quiet = go(monkeypatch, tmp_path / "quiet", StackEnvTr("CHANGED-STACKS:\n"))
    assert quiet_rc == 0 and quiet.compose() == []


def test_the_canvas_is_never_recreated_and_the_ship_says_what_is_owed(monkeypatch, capsys, tmp_path):
    rc, tr = go(monkeypatch, tmp_path, StackEnvTr("CHANGED-STACKS: studio-bridge agent-canvas\n"))
    out = capsys.readouterr().out
    assert rc == 0
    assert all("agent-canvas" not in s and "force-recreate" not in s for s in tr.compose())      # only the bridge is brought up
    assert len(tr.compose()) == 1 and BRIDGE in tr.compose()[0]
    assert "NOT recreated" in out and "docker compose up -d --force-recreate` runs in %s between rooms" % CANVAS in out


def test_a_canvas_only_change_runs_no_docker_at_all(monkeypatch, capsys, tmp_path):
    rc, tr = go(monkeypatch, tmp_path, StackEnvTr("CHANGED-STACKS: agent-canvas\n"))
    assert rc == 0 and tr.compose() == [] and "NOT recreated" in capsys.readouterr().out


def test_any_other_stack_gets_the_same_kind_of_note_and_no_recreate(monkeypatch, capsys, tmp_path):
    rc, tr = go(monkeypatch, tmp_path, StackEnvTr("CHANGED-STACKS: conversation-mcp\n"))
    out = capsys.readouterr().out
    assert rc == 0 and tr.compose() == []
    assert "conversation-mcp: .env changed; it keeps the old values until `docker compose up -d --force-recreate` runs in /opt/stacks/conversation-mcp" in out


def test_a_dry_run_runs_rig_stack_env_without_apply_and_recreates_nothing(monkeypatch, capsys, tmp_path):
    rc, tr = go(monkeypatch, tmp_path, StackEnvTr("WOULD-CHANGE-STACKS: studio-bridge agent-canvas\n"), argv=("NEW", "--dry-run"))
    out = capsys.readouterr().out
    assert rc == 0 and tr.compose() == []
    (script,) = tr.stack_env()
    assert "--apply" not in script and "md5sum" not in script
    assert "studio-bridge: .env would change; the ship would run `docker compose up -d` in %s" % BRIDGE in out
    assert "agent-canvas: .env would change; NOT recreated" in out and "dry run" in out


def test_no_changed_stacks_line_on_a_real_ship_is_a_failed_record_step_exit_8(monkeypatch, capsys, tmp_path):
    rc, tr = go(monkeypatch, tmp_path, StackEnvTr("boom\n", rc=1))
    out = capsys.readouterr().out
    assert rc == j.RECORD_FAILED and "stack_env: FAILED rig-stack-env printed no CHANGED-STACKS line (exit 1)" in out


def test_a_bridge_that_does_not_come_up_is_a_failed_record_step(monkeypatch, capsys, tmp_path):
    rc, tr = go(monkeypatch, tmp_path, StackEnvTr("CHANGED-STACKS: studio-bridge\n", compose_rc=1))
    out = capsys.readouterr().out
    assert rc == j.RECORD_FAILED and "stack_env: FAILED recreating studio-bridge" in out


def test_a_checkout_that_never_got_the_shipped_file_is_named_not_run_older(monkeypatch, capsys, tmp_path):
    rc, tr = go(monkeypatch, tmp_path, StackEnvTr("STALE-CHECKOUT\n", rc=3))
    out = capsys.readouterr().out
    assert rc == j.RECORD_FAILED and "does not hold the shipped rig-stack-env" in out and tr.compose() == []


def test_the_step_is_skipped_when_the_ct109_checkout_did_not_move(monkeypatch, capsys, tmp_path):
    rec = lambda *a, **k: {"installed": "ok", "ct109": "FAILED CT 109 is at deadbee"}               # noqa: E731
    tr = StackEnvTr()
    rc, _ = ship(monkeypatch, tmp_path, tr=tr, git=git(), stack_env="real", record=rec)
    assert tr.stack_env() == [] and rc == j.RECORD_FAILED


def test_rig_stack_env_is_a_skip_with_a_reason_not_a_refusal_and_not_a_not_live_file():
    res = rs.resolve("devtools-stacks/host-scripts/rig-stack-env")
    assert res.kind == "skip" and "kit checkout" in res.reason
    assert "host-scripts/rig-stack-env" not in rs._not_live()
