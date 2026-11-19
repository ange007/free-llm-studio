# -*- coding: utf-8 -*-
"""rig/rig-ship: the fixes of the independent review of 567b8e4d (2026-10-19), one block per finding, each with a test of the behaviour:

  1 a rollback with no journal         2 a created new-target file after a rollback    3 the dead-man beats a ship longer than one window
  4 recovery starts the timer only while the dead-man waits, --close-stale             5 `git revert <rollback>` after the merge of installed
  6 a failed daemon-reload fails the ship, the write rollback's result is printed      7 --json on exit 5 and on a refused recovery
  8 a torn journal line does not eat the next entry       + a full ship against a real detached main checkout, and a rollback end to end

No host, no ssh (ScriptedTr); real git repositories under tmp_path where the record step or the rollback commit is the point.
"""
import json
import os
import shutil
import subprocess
import types

import pytest

from test_rig_ship import BASE_SHA, BASE_TABLE_SRC, DS, FILESTORE, NEW_SHA, FakeGit, _g, rs, run_main
from test_rig_ship_hardening import (GUARD_SCRIPT, IDLE, IDLE_LIVE, NEW, OLD, REVIEW, REVIEW_LIVE, Live, ScriptedTr, ShipGit, _bash, _failed_chain,
                                     _systemd, end_of, events, failed_ship, journal_of, j, needs_posix, ship, two_files_git)

INST = "1" * 40
TIMER, UNIT = "rig-autodispatch.timer", "rig-ship-deadman-cccccccc"
FILESTORE_104 = "/etc/litellm/filestore.py"


def rollback_git(changes, blobs, **kw):
    """The commit being shipped is a rollback: its tree is installed's (INST), and the base (--from) is the failed ship (BASE_SHA)."""
    return ShipGit(changes, blobs, installed=INST, rollback=True, **kw)


def lives(value):
    return lambda tr, items, tolerant=False: {(i.host, i.live): value for i in items}


# ---- 1. a rollback needs no journal --------------------------------------------------------------------------------------------------------

def test_a_rollback_with_no_journal_accepts_the_deletion_of_a_file_the_failed_ship_added_once_it_is_gone(monkeypatch, capsys, tmp_path):
    git = rollback_git([("D", IDLE)], {(BASE_SHA, IDLE): b"added by the failed ship\n"})
    argv = ["NEW", "--from", BASE_SHA, "--dry-run"]
    assert run_main(monkeypatch, git, argv, live=lives(None), state_dir=tmp_path) == 0                 # nothing in the journal: the commit says it
    out = capsys.readouterr().out
    assert "already removed" in out and "REFUSED" not in out
    assert run_main(monkeypatch, git, argv, live=lives(rs.md5_of(b"added by the failed ship\n")), state_dir=tmp_path) == 2
    out = capsys.readouterr().out
    assert "STILL THERE" in out and "devtools CT 109: rm -f -- %s" % IDLE_LIVE in out


def test_a_deletion_is_still_refused_when_the_commit_is_not_a_rollback_or_installed_had_the_file(monkeypatch, capsys, tmp_path):
    blobs = {(BASE_SHA, IDLE): b"x\n"}
    argv = ["NEW", "--from", BASE_SHA, "--dry-run"]
    plain = ShipGit([("D", IDLE)], blobs, installed=INST)                                              # tree differs from installed's
    assert run_main(monkeypatch, plain, argv, state_dir=tmp_path) == 2                                 # no host is asked
    assert "deleted in the commit: rig-ship never removes a live file" in capsys.readouterr().out
    had = rollback_git([("D", IDLE)], {**blobs, (INST, IDLE): b"x\n"})                           # installed HAD it: a real deletion
    assert run_main(monkeypatch, had, argv, state_dir=tmp_path) == 2
    assert "never removes a live file" in capsys.readouterr().out


# ---- 2. a created new-target file of an unchanged file ---------------------------------------------------------------------------------------

def _filestore_journal(tmp_path):
    failed_ship(tmp_path, sha=BASE_SHA, created=True, host="104", path=FILESTORE, live=FILESTORE_104)


def test_a_new_target_file_the_failed_ship_created_is_expected_absent_when_the_rollbacks_table_does_not_map_it(monkeypatch, capsys, tmp_path):
    _filestore_journal(tmp_path)
    blobs = {(BASE_SHA, FILESTORE): b"shared\n", (NEW_SHA, "rig/rig-ship"): BASE_TABLE_SRC.encode()}    # installed's table: filestore.py on 109 only
    argv = ["NEW", "--from", BASE_SHA, "--dry-run"]
    present = lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(b"shared\n") for i in items}      # noqa: E731
    assert run_main(monkeypatch, rollback_git([], blobs), argv, live=present, state_dir=tmp_path) == 3         # still there: the one `--rollback` said to rm
    out = capsys.readouterr().out
    assert "UNRECORDED FILES OF A FAILED SHIP" in out and "104:%s" % FILESTORE_104 in out
    assert run_main(monkeypatch, rollback_git([], blobs), argv, live=lives(None), state_dir=tmp_path) == 0     # removed by hand: fine


def test_a_created_target_the_commits_table_does_map_keeps_the_blob_at_the_base_as_its_expectation(monkeypatch, tmp_path):
    _filestore_journal(tmp_path)
    mapped = ('from collections import namedtuple\nT = namedtuple("T", "host live role")\nR = namedtuple("R", "kind targets installers reason")\n'
              'def resolve(path):\n    return R("files", [T("104", "%s", "write")], (), "")\n' % FILESTORE_104)
    blobs = {(BASE_SHA, FILESTORE): b"shared\n", (NEW_SHA, "rig/rig-ship"): mapped.encode()}
    argv = ["NEW", "--from", BASE_SHA, "--dry-run"]
    same = lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(b"shared\n") for i in items}          # noqa: E731
    other = lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(b"edited\n") for i in items}         # noqa: E731
    assert run_main(monkeypatch, ShipGit([], blobs), argv, live=same, state_dir=tmp_path) == 0
    assert run_main(monkeypatch, ShipGit([], blobs), argv, live=other, state_dir=tmp_path) == 3


# ---- 3. the dead-man beats a ship longer than one window -------------------------------------------------------------------------------------

MEGA_SCRIPT, STALE = DS + "host-scripts/mega-revert-watch", DS + "host-scripts/rig-stale-holds"
RIGCORE_FILE, PLANNER_FILE = DS + "rig-core/rigcore/__init__.py", DS + "litellm/modelplan/planner.py"


def long_git():
    """Every host written, and both installers run: 300 s a host + modelplan 600 + rigcore 900 = 2700 s of timeouts, 1.5 dead-man windows."""
    paths = [GUARD_SCRIPT, MEGA_SCRIPT, STALE, RIGCORE_FILE, PLANNER_FILE]
    blobs = {}
    for p in paths:
        blobs[(BASE_SHA, p)], blobs[(NEW_SHA, p)] = OLD, NEW
    return ShipGit([("M", p) for p in paths], blobs)


def test_a_ship_longer_than_the_dead_mans_window_is_never_outlived_by_it(monkeypatch, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path, git=long_git())
    assert rc == 0
    assert tr.clock > 30 * 60                                                                    # it really is longer than the first window
    assert tr.overran == []                                                                      # and no call could still run when the dead-man fires
    assert len(tr.scripts("REARMED")) >= 3 and [e["ok"] for e in events(tmp_path, "deadman_rearm")] == [True] * len(tr.scripts("REARMED"))
    assert not tr.scripts("systemd-run") or tr.deadline is None                                  # the clean finish cancelled it


def test_without_the_re_arm_the_same_ship_outlives_the_dead_man(monkeypatch, tmp_path):
    monkeypatch.setattr(j, "script_deadman_rearm", lambda *a, **k: "echo no-re-arm\n")           # what the code did before
    rc, tr = ship(monkeypatch, tmp_path, git=long_git())
    assert rc == 0 and tr.overran                                                                # the harness does see the window being overrun


def test_the_dead_man_is_re_armed_before_litellm_reload(monkeypatch, tmp_path):
    gate = DS + "litellm/budget_gate.py"

    class ProxyGit(ShipGit):
        def run(self, *args, check=True, input=None):
            if args[0] == "ls-tree" and "--name-only" in args:
                return types.SimpleNamespace(returncode=0, stdout=gate.encode(), stderr=b"")
            return ShipGit.run(self, *args, check=check, input=input)

    blobs = {(BASE_SHA, gate): OLD, (NEW_SHA, gate): NEW, (BASE_SHA, REVIEW): OLD, (NEW_SHA, REVIEW): NEW,
             (NEW_SHA, rs.LITELLM_CONFIG_PATH): b"callbacks:\n  - budget_gate.BudgetGate\n"}
    rc, tr = ship(monkeypatch, tmp_path, git=ProxyGit([("M", gate), ("M", REVIEW)], blobs))
    assert rc == 0
    at = [i for i, (_h, s) in enumerate(tr.ran) if "litellm-reload --force" in s]
    assert len(at) == 1 and "REARMED" in tr.ran[at[0] - 1][1]                                     # the line before the reload is a re-arm
    assert [e["why"] for e in events(tmp_path, "deadman_rearm")] == ["the writes on 109", "litellm-reload"]


def test_the_re_arm_script_cancels_the_old_dead_man_and_arms_the_same_unit_again(tmp_path):
    env, log = _systemd(tmp_path)
    assert _bash(j.script_deadman_rearm(TIMER, UNIT), env) == (0, "REARMED")
    calls = log.read_text().splitlines()
    assert calls[0] == "systemctl stop %s.timer" % UNIT
    assert calls[-1] == "systemd-run --quiet --on-active=30min --unit=%s systemctl start %s" % (UNIT, TIMER)
    env, log = _systemd(tmp_path / "bad", arm_rc=1)
    rc, out = _bash(j.script_deadman_rearm(TIMER, UNIT), env)
    assert rc == 1 and out == "FAILED re-arm"


def test_a_dead_man_that_cannot_be_re_armed_is_said_so_and_the_ship_goes_on(monkeypatch, capsys, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path, tr=ScriptedTr(rearm=1), git=long_git())
    out = capsys.readouterr().out
    assert rc == 0 and "was NOT re-armed before the writes on 105" in out
    assert [e["ok"] for e in events(tmp_path, "deadman_rearm")][0] is False


# ---- 4. recovery starts the timer only while the dead-man waits ---------------------------------------------------------------------------------

def _dead_with_stopped_timer(tmp_path, ship_id="DEAD"):
    failed_ship(tmp_path, ship=ship_id, end=False)
    j.Journal(str(tmp_path), ship_id).add("timer_stop", timer=TIMER, deadman="rig-ship-deadman-ffffffff", stopped=True)


@needs_posix
def test_the_recovery_starts_the_timer_while_the_dead_man_waits_and_cancels_it(tmp_path):
    env, log = _systemd(tmp_path, active=False, substate="waiting")
    assert _bash(j.script_timer_recover(TIMER, UNIT), env) == (0, "RESTARTED")
    calls = log.read_text().splitlines()
    assert "systemctl start %s" % TIMER in calls and "systemctl stop %s.timer" % UNIT in calls


@needs_posix
@pytest.mark.parametrize("state", ["elapsed", "dead", None])
def test_the_recovery_leaves_the_timer_alone_when_the_dead_man_fired_or_is_gone(tmp_path, state):
    env, log = _systemd(tmp_path, active=False, substate=state)                                 # None: no such unit
    rc, out = _bash(j.script_timer_recover(TIMER, UNIT), env)
    assert rc == 0 and out == "LEFT-ALONE dead-man was %s" % (state or "gone")
    calls = log.read_text().splitlines()
    assert "systemctl start %s" % TIMER not in calls                                             # dispatch may be stopped on purpose by now
    assert "systemctl stop %s.timer" % UNIT in calls                                             # and the dead-man is removed


@needs_posix
def test_the_recovery_fails_when_the_waiting_dead_mans_timer_will_not_start(tmp_path):
    env, log = _systemd(tmp_path)
    (tmp_path / "bin" / "systemctl").write_text("#!/bin/sh\necho \"systemctl $*\" >> %s\ncase \"$1\" in show) echo waiting ;; start) exit 1 ;; esac\nexit 0\n" % log)
    rc, out = _bash(j.script_timer_recover(TIMER, UNIT), env)
    assert rc == 1 and out == "FAILED start" and "systemctl stop %s.timer" % UNIT not in log.read_text()


@needs_posix
@pytest.mark.skipif(shutil.which("pgrep") is None, reason="needs pgrep")
def test_the_recovery_waits_for_a_stop_of_the_dead_ship_that_is_still_running_before_it_judges(tmp_path):
    env, log = _systemd(tmp_path, active=False, substate="waiting")
    # the dead ship's own script, still on the host: it ends by the dead-man having fired (state: elapsed) - judging at once would start dispatch
    still = subprocess.Popen(["bash", "-c", "sleep 2; echo elapsed > %s/STATE # systemd-run --quiet --on-active=30min" % tmp_path])
    try:
        import time
        time.sleep(0.4)
        rc, out = _bash(j.script_timer_recover(TIMER, UNIT), env)
    finally:
        still.wait()
    assert (rc, out) == (0, "LEFT-ALONE dead-man was elapsed") and "systemctl start %s" % TIMER not in log.read_text().splitlines()


def test_a_ship_after_a_dead_ship_whose_dead_man_already_fired_leaves_the_timer_alone_and_closes_the_entry(monkeypatch, capsys, tmp_path):
    _dead_with_stopped_timer(tmp_path)
    docs = FakeGit([("M", DS + "host-scripts/README.md")], {(BASE_SHA, REVIEW): OLD})
    rc, tr = ship(monkeypatch, tmp_path, tr=ScriptedTr(recover="LEFT-ALONE dead-man was elapsed\n"), live=Live(rs.md5_of(OLD)), git=docs)
    out = capsys.readouterr().out
    assert rc == 0 and "left alone (LEFT-ALONE dead-man was elapsed)" in out
    started = events(tmp_path, "timer_start", "DEAD")[0]
    assert started["started"] is False and started["left_alone"] is True
    assert events(tmp_path, "end", "DEAD")[0]["exit"] == "interrupted"


def test_close_stale_closes_a_dead_entry_by_hand_so_a_masked_timer_cannot_block_every_ship(monkeypatch, capsys, tmp_path):
    _dead_with_stopped_timer(tmp_path)
    docs = FakeGit([("M", DS + "host-scripts/README.md")], {(BASE_SHA, REVIEW): OLD})
    rc, _ = ship(monkeypatch, tmp_path, tr=ScriptedTr(recover="FAILED start\n"), live=Live(rs.md5_of(OLD)), git=docs)
    assert rc == 4 and "--close-stale" in capsys.readouterr().out and not events(tmp_path, "end", "DEAD")
    assert run_main(monkeypatch, FakeGit([], {}), ["--close-stale"], state_dir=tmp_path) == 0                     # no host is read
    out = capsys.readouterr().out
    assert "closed the dead ship DEAD" in out and "no host was touched" in out
    assert events(tmp_path, "end", "DEAD")[0]["exit"] == "abandoned"
    rc, _ = ship(monkeypatch, tmp_path, tr=ScriptedTr(recover="FAILED start\n"), live=Live(rs.md5_of(OLD)), git=docs)
    assert rc == 0                                                                               # no longer stale: the ship goes on
    assert [s["id"] for s in j.pending_ships(journal_of(tmp_path)) if s["id"] == "DEAD"] == []   # (a clean ship ended 0 after it)


def test_close_stale_leaves_the_dead_ships_files_pending_and_does_not_run_while_a_ship_does(monkeypatch, capsys, tmp_path):
    _dead_with_stopped_timer(tmp_path)
    assert run_main(monkeypatch, FakeGit([], {}), ["--close-stale"], state_dir=tmp_path) == 0
    assert [s["id"] for s in j.pending_ships(journal_of(tmp_path))] == ["DEAD"]
    holder = j.ShipLock(str(tmp_path))
    holder.acquire({"pid": 1})
    try:
        assert run_main(monkeypatch, FakeGit([], {}), ["--close-stale"], state_dir=tmp_path) == 5
    finally:
        holder.release()


# ---- 5. after a rollback: git revert <rollback sha> after the merge of installed --------------------------------------------------------------------

@needs_posix
def test_the_merge_of_installed_after_a_rollback_reverts_the_feature_and_the_printed_revert_brings_it_back(monkeypatch, capsys, tmp_path):
    repo, inst, f1, f2 = _failed_chain(tmp_path)
    assert run_main(monkeypatch, rs.Git(str(repo)), ["--rollback", f2], state_dir=tmp_path / "state") == 0
    out = capsys.readouterr().out
    rb = out.split("rollback commit: ")[1].split()[0]
    assert "git rebase installed && git revert --no-edit %s" % rb in out and "silently GONE" in out
    feature_tree = _g(repo, "rev-parse", f2 + "^{tree}")
    _g(repo, "branch", "-f", "installed", rb)                                                    # the rollback was shipped: installed is the rollback commit
    _g(repo, "rebase", "-q", "installed")                                                           # what ancestry_refusal asks the feature branch for
    assert _g(repo, "rev-parse", "HEAD^{tree}") == _g(repo, "rev-parse", inst + "^{tree}")        # the feature is gone from the branch...
    _g(repo, "revert", "--no-edit", rb)
    assert _g(repo, "rev-parse", "HEAD^{tree}") == feature_tree                                  # ...and the revert puts it back


def test_the_ancestry_refusal_names_the_revert_too():
    why = rs.ancestry_refusal(True, False, "b" * 40, "i" * 40, "c" * 40)
    assert "git rebase installed" in why and "rollback commit" in why and "git revert" in why


# ---- 6. a failed daemon-reload fails the ship; the write rollback's result is printed ---------------------------------------------------------------

def test_a_failed_daemon_reload_fails_the_ship_instead_of_exiting_0(monkeypatch, capsys, tmp_path):
    unit = DS + "systemd/mega-revert-watch.service"
    git = ShipGit([("M", unit)], {(BASE_SHA, unit): OLD, (NEW_SHA, unit): NEW})
    rc, tr = ship(monkeypatch, tmp_path, tr=ScriptedTr(reload=1), git=git, record=lambda *a, **k: pytest.fail("recorded after a failed reload"))
    out = capsys.readouterr().out
    assert rc == 7 and "105: daemon-reload FAILED Failed to reload" in out and "SHIP FAILED" in out
    rc, tr = ship(monkeypatch, tmp_path / "ok", git=git)
    assert rc == 0                                                                               # the same ship with a working reload is fine


def test_the_per_host_write_rollback_says_what_it_did(monkeypatch, capsys, tmp_path):
    rc, _ = ship(monkeypatch, tmp_path, tr=ScriptedTr(write=1), git=two_files_git())
    out = capsys.readouterr().out
    assert rc == 7 and "109: write rollback ok:" in out and "RESTORED %s" % REVIEW_LIVE in out
    rc, _ = ship(monkeypatch, tmp_path / "bad", tr=ScriptedTr(write=1, rollback=1), git=two_files_git())
    assert rc == 7 and "109: write rollback FAILED (rc=1)" in capsys.readouterr().out


# ---- 7. --json on exit 5 and on a refused recovery -------------------------------------------------------------------------------------------------

def _result(capsys):
    return [json.loads(ln) for ln in capsys.readouterr().out.splitlines()][-1]


def test_json_on_a_held_lock_ends_in_a_result_line(monkeypatch, capsys, tmp_path):
    holder = j.ShipLock(str(tmp_path))
    holder.acquire({"pid": 4242, "ship": "S1", "sha": "a" * 40, "at": "t"})
    try:
        rc = run_main(monkeypatch, ShipGit([("M", REVIEW)], {}), ["NEW", "--yes", "--json"], state_dir=tmp_path)
    finally:
        holder.release()
    res = _result(capsys)                                                                        # every stdout line is JSON, the last is the result
    assert rc == 5 == res["exit"] and res["event"] == "result" and any("another rig-ship is running" in ln for ln in res["log"])
    assert res["sha"] == NEW_SHA


def test_json_on_a_refused_recovery_ends_in_a_result_line(monkeypatch, capsys, tmp_path):
    _dead_with_stopped_timer(tmp_path)
    rc, _ = ship(monkeypatch, tmp_path, tr=ScriptedTr(recover="FAILED start\n"), argv=("NEW", "--yes", "--json"), git=FakeGit([], {}))
    res = _result(capsys)
    assert rc == 4 == res["exit"] and res["event"] == "result" and any("--close-stale" in ln for ln in res["log"])


# ---- 8. a torn journal line does not eat the next entry --------------------------------------------------------------------------------------------

def test_an_entry_after_a_torn_line_starts_a_line_of_its_own(tmp_path):
    failed_ship(tmp_path, ship="F1")
    with open(tmp_path / "journal.jsonl", "ab") as fh:
        fh.write(b'{"at": "x", "ship": "TORN", "event": "beg')                                    # the machine died mid-write: no newline at the end
    j.Journal(str(tmp_path), "NEXT").add("begin", sha="a" * 40, base="b" * 40)
    j.Journal(str(tmp_path), "NEXT").add("end", exit=0)
    ids = [s["id"] for s in j.ships_of(journal_of(tmp_path))]
    assert ids == ["F1", "NEXT"] and end_of(tmp_path)["ship"] == "NEXT"                           # the old code glued `begin` to the torn text and lost it
    raw = (tmp_path / "journal.jsonl").read_bytes()
    assert raw.endswith(b"\n") and b'"beg\n{' in raw


# ---- a standalone clone is refused with its cause ----------------------------------------------------------------------------------------------------

def _repo_on_branch(tmp_path):
    repo = tmp_path / "clone"
    repo.mkdir()
    _g(repo, "init", "-q", "-b", "main")
    (repo / "a.txt").write_text("1\n")
    _g(repo, "add", "-A")
    _g(repo, "commit", "-qm", "one")
    one = _g(repo, "rev-parse", "HEAD").decode().strip()
    _g(repo, "branch", "installed", one)
    return repo, one


@needs_posix
def test_a_ship_from_a_standalone_clone_is_refused_with_its_cause_and_the_fix(tmp_path):
    repo, one = _repo_on_branch(tmp_path)                                                         # `main` is checked out, in the very tree rig-ship runs from
    why = rs.record_refusal(rs.Git(str(repo)), one)
    assert "branch refs/heads/main checked out" in why
    assert "running from this very checkout" in why and "not a worktree of the main repository" in why and "worktree add --detach" in why


@needs_posix
def test_a_ship_from_a_worktree_of_the_main_repo_is_refused_without_that_note_and_accepted_when_detached(tmp_path):
    repo, one = _repo_on_branch(tmp_path)
    wt = tmp_path / "wt"
    _g(repo, "worktree", "add", "-q", "--detach", str(wt), one)
    why = rs.record_refusal(rs.Git(str(wt)), one)                                                  # the main checkout still has `main` checked out
    assert "branch refs/heads/main checked out" in why and "very checkout" not in why
    _g(repo, "checkout", "-q", "--detach", one)
    assert rs.record_refusal(rs.Git(str(wt)), one) == ""


# ---- a full ship against a real detached main checkout, no stub of the record step ------------------------------------------------------------------

def _ship_world(tmp_path):
    """main checkout detached on `installed` (I); a ship worktree at the commit that changes review-server; an origin. -> (main, ship worktree, I, sha)"""
    main, origin, ship_dir = tmp_path / "main", tmp_path / "origin.git", tmp_path / "ship"
    (main / "devtools-stacks" / "host-scripts").mkdir(parents=True)
    _g(main, "init", "-q", "-b", "main")
    script = main / "devtools-stacks" / "host-scripts" / "review-server"
    script.write_bytes(OLD)
    _g(main, "add", "-A")
    _g(main, "commit", "-qm", "installed")
    inst = _g(main, "rev-parse", "HEAD").decode().strip()
    _g(main, "branch", "installed", inst)
    script.write_bytes(NEW)
    _g(main, "commit", "-qam", "the change")
    sha = _g(main, "rev-parse", "HEAD").decode().strip()
    _g(tmp_path, "init", "-q", "--bare", str(origin))
    # the studio's bare repository: the branch-model hook (rig/branch-guard) and the push options a rollback's record push carries
    shutil.copy(os.path.join(os.path.dirname(rs.__file__), "branch-guard"), str(origin / "hooks" / "pre-receive"))
    os.chmod(str(origin / "hooks" / "pre-receive"), 0o755)
    _g(origin, "config", "branchguard.model", "studio")
    _g(origin, "config", "receive.advertisePushOptions", "true")
    _g(main, "remote", "add", "origin", str(origin))
    _g(main, "push", "-q", "origin", "%s:refs/heads/future" % sha, "%s:refs/heads/installed" % inst)   # the change is on future, as rig-ship asks
    _g(main, "checkout", "-q", "--detach", inst)                                                  # where the main checkout normally is
    _g(main, "worktree", "add", "-q", "--detach", str(ship_dir), sha)
    return main, ship_dir, inst, sha


def _real_ship(monkeypatch, tmp_path, ship_dir, sha, **kw):
    tr = ScriptedTr()
    tr.record_sha = sha
    monkeypatch.setattr(rs, "Transport", lambda: tr)
    rc = run_main(monkeypatch, rs.Git(str(ship_dir)), [sha, "--yes"], live=Live(rs.md5_of(OLD), rs.md5_of(NEW)),
                  record="real", record_refusal="real", state_dir=tmp_path / "state", **kw)
    return rc, tr


@needs_posix
def test_a_full_ship_against_a_real_detached_main_checkout_records_everywhere(monkeypatch, capsys, tmp_path):
    main, ship_dir, inst, sha = _ship_world(tmp_path)
    rc, tr = _real_ship(monkeypatch, tmp_path, ship_dir, sha)
    out = capsys.readouterr().out
    assert rc == 0, out
    assert _g(main, "rev-parse", "installed").decode().strip() == sha                              # branch moved
    assert _g(tmp_path / "origin.git", "rev-parse", "installed").decode().strip() == sha           # pushed
    assert _g(main, "rev-parse", "HEAD").decode().strip() == sha
    assert subprocess.run(["git", "-C", str(main), "symbolic-ref", "-q", "HEAD"], capture_output=True).returncode != 0      # and it is still detached
    assert (main / "devtools-stacks" / "host-scripts" / "review-server").read_bytes() == NEW        # the working files followed, atomically
    assert _g(main, "status", "--porcelain").decode().strip() == ""
    assert "shipped %s." % sha[:8] in out and end_of(tmp_path / "state")["exit"] == 0


@needs_posix
@pytest.mark.parametrize("spoil", ["moved", "branch", "lock"])
def test_a_real_main_checkout_that_is_not_where_the_ship_started_refuses_it_before_any_host_is_written(monkeypatch, capsys, tmp_path, spoil):
    main, ship_dir, inst, sha = _ship_world(tmp_path)
    if spoil == "moved":
        _g(main, "checkout", "-q", "--detach", sha)
    elif spoil == "branch":
        _g(main, "checkout", "-q", "main")
    else:
        (main / ".git" / "index.lock").write_text("")
    rc, tr = _real_ship(monkeypatch, tmp_path, ship_dir, sha)
    out = capsys.readouterr().out
    assert rc == 2 and "REFUSED - nothing was touched" in out and tr.ran == []
    assert _g(main, "rev-parse", "installed").decode().strip() == inst                              # nothing moved


# ---- a rollback end to end, no journal ---------------------------------------------------------------------------------------------------------------

@needs_posix
def test_a_rollback_end_to_end_with_no_journal_removes_the_added_file_by_hand_and_ships(monkeypatch, capsys, tmp_path):
    """installed I has review-server; the failed ship F changed it and ADDED rig-idle-alarm; the journal is gone."""
    main, ship_dir, inst, failed = _ship_world(tmp_path)
    idle = main / "devtools-stacks" / "host-scripts" / "rig-idle-alarm"
    _g(main, "checkout", "-q", "--detach", failed)
    idle.write_bytes(NEW)
    _g(main, "add", "-A")
    _g(main, "commit", "-qm", "the failed ship adds a file")
    failed = _g(main, "rev-parse", "HEAD").decode().strip()
    _g(main, "push", "-q", "origin", "%s:refs/heads/future" % failed)                            # the failed ship was a commit of future
    _g(main, "checkout", "-q", "--detach", inst)
    git = rs.Git(str(ship_dir))
    state = tmp_path / "state"
    # 1. the rollback commit (nothing in the journal: the created-files list is empty - the commit knows better)
    assert run_main(monkeypatch, git, ["--rollback", failed], state_dir=state) == 0
    rb = capsys.readouterr().out.split("rollback commit: ")[1].split()[0]
    assert _g(main, "rev-parse", rb + "^{tree}") == _g(main, "rev-parse", inst + "^{tree}") and _g(main, "rev-parse", rb + "^").decode().strip() == failed
    # 2. the hosts hold the failed ship's state: review-server changed, the added file there -> refused until it is removed by hand
    present = lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(NEW) for i in items}       # noqa: E731
    argv = [rb, "--from", failed, "--dry-run"]
    assert run_main(monkeypatch, git, argv, live=present, state_dir=state) == 2
    assert "STILL THERE" in capsys.readouterr().out
    # 3. removed by hand: the dry run is clean, review-server is a write (back to installed's), the added file is "already removed"
    after_rm = lambda tr, items, tolerant=False: {(i.host, i.live): None if i.live == IDLE_LIVE else rs.md5_of(NEW) for i in items}   # noqa: E731
    assert run_main(monkeypatch, git, argv, live=after_rm, state_dir=state) == 0
    out = capsys.readouterr().out
    assert "already removed" in out and any("review-server" in ln and " write " in ln for ln in out.splitlines())
    # 4. shipped for real: restored, recorded on a real main checkout
    calls = iter([after_rm, lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(OLD) for i in items}])
    tr = ScriptedTr(staged=OLD)
    tr.record_sha = rb
    monkeypatch.setattr(rs, "Transport", lambda: tr)
    rc = run_main(monkeypatch, git, [rb, "--from", failed, "--yes"], live=lambda *a, **k: next(calls)(*a, **k), record="real", record_refusal="real",
                  state_dir=state)
    out = capsys.readouterr().out
    assert rc == 0, out
    assert _g(main, "rev-parse", "installed").decode().strip() == rb and _g(main, "rev-parse", "HEAD").decode().strip() == rb
    assert _g(tmp_path / "origin.git", "rev-parse", "installed").decode().strip() == rb            # the hook took it: `-o rig-rollback`
    assert "-o rig-rollback" in out
    assert (main / "devtools-stacks" / "host-scripts" / "review-server").read_bytes() == OLD
    assert not (main / "devtools-stacks" / "host-scripts" / "rig-idle-alarm").exists()
