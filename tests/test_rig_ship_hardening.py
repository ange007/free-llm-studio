# -*- coding: utf-8 -*-
"""rig/rig-ship, 2026-10-19 hardening (docs/TASKS/done/rig-ship-2026-10-19-lock-journal-parity-and-a-real-rollback.md), one block per acceptance item:

  (1) the flock lock and the journal, a stale (dead) entry          (2) --parity
  (3) exit codes per phase and --json; record() returns a status    (4) the record step's refusals (moved HEAD, index.lock)
  (5) the dead-man restart of the dispatch timer                   (6) the rollback commit and the files a failed ship created
  (7) script_rollback takes the write's own date                   (+) after a failed ship the next one checks ALL its files

No host, no ssh: a scripted transport answers by what each remote script does, git is a fake (FakeGit) or a throwaway repo under tmp_path,
and systemctl / systemd-run are stand-ins on a PATH of their own.
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import types

import pytest

import conftest
from test_rig_ship import BASE_SHA, BASE_TABLE_SRC, DS, FILESTORE, NEW_SHA, RECORD_OK, SHA, FakeGit, _g, rs, run_main

j = rs.jr()
REVIEW, REVIEW_LIVE = DS + "host-scripts/review-server", "/usr/local/bin/review-server"
IDLE, IDLE_LIVE = DS + "host-scripts/rig-idle-alarm", "/usr/local/bin/rig-idle-alarm"
GUARD_SCRIPT, GUARD_LIVE = DS + "host-scripts/rig-apphost-guard", "/usr/local/bin/rig-apphost-guard"
OLD, NEW = b"old\n", b"new\n"
FAILED_SHA = "f" * 40
needs_posix = pytest.mark.skipif(shutil.which("git") is None or shutil.which("bash") is None or os.name == "nt",
                                 reason="needs git, bash and a POSIX file system")


def journal_of(state):
    return j.read_journal(str(state))


def failed_ship(state, ship="F1", sha=FAILED_SHA, code=1, created=False, end=True, host="109", path=REVIEW, live=REVIEW_LIVE):
    """A ship that began to write one file and did not end clean: in the journal as the real one writes it."""
    d = j.Journal(str(state), ship)
    d.add("begin", sha=sha, base=BASE_SHA)
    d.add("host_begin", host=host, installer=None, stage="/root/stage-ffffffff",
          targets=[{"path": path, "live": live, "created": created, "md5": rs.md5_of(b"failed\n")}])
    d.add("host_end", host=host, outcome="ok", wrote=[live], stamp="20261019")
    if end:
        d.add("end", exit=code, reached="verify", phases={})


class ShipGit(FakeGit):
    """FakeGit plus what a ship that writes a host asks of git."""

    def mode(self, rev, path):
        return "755"

    def archive_stream(self, sha, paths, prefix="", subtree=""):
        return types.SimpleNamespace(stdout=None)


def ship_git():
    return ShipGit([("M", REVIEW)], {(BASE_SHA, REVIEW): OLD, (NEW_SHA, REVIEW): NEW})


class ScriptedTr:
    """A transport that answers every remote script by what it does; `fail` names the ones that go wrong (a key -> its return code)."""

    def __init__(self, **fail):
        # a clock of the longest each call may take (its timeout): `deadline` is when the armed dead-man fires, `overran` the calls that could
        # still be running then
        self.ran, self.fail, self.clock, self.deadline, self.overran, self.record_sha = [], fail, 0, None, [], NEW_SHA

    def run(self, host, script, stdin=None, timeout=0):
        self.ran.append((host, script))
        f = self.fail
        timer_script = "systemd-run" in script or "SubState" in script or ("RESTARTED" in script and "w() {" not in script)
        if not timer_script and script != "date +%s":
            if self.deadline is not None and self.clock + timeout > self.deadline:
                self.overran.append((host, script.split("\n")[0][:60], self.clock + timeout - self.deadline))
            self.clock += timeout
        if script == "date +%s":
            return 0, "1700000000\n"
        if "echo HELD" in script:                                          # the library hold of a host's step (its own dead-man)
            return f.get("hold", 0), f.get("held", "HELD lib-user.timer\n")
        if "echo RELEASED" in script:
            return f.get("release", 0), "RELEASED\n" if not f.get("release") else "FAILED start lib-user.timer\n"
        if "SubState" in script:                                           # a later ship's look at the timer a dead ship left
            return (0 if "FAILED" not in f.get("recover", "") else 1), f.get("recover", "RESTARTED\n")
        if "REARMED" in script:
            self.deadline = self.clock + 30 * 60
            return f.get("rearm", 0), "REARMED\n" if not f.get("rearm") else "FAILED re-arm\n"
        if "rm -rf" in script:
            return f.get("reset", 0), "reset failed\n" if f.get("reset") else ""
        if "echo SYNTAX-OK" in script:
            return f.get("syntax", 0), "SYNTAX-OK\n" if not f.get("syntax") else "SYNTAX x\n"
        if script.startswith("for p in "):                                 # md5 of the staged copies
            paths = shlex.split(re.match(r"for p in (.*); do if", script).group(1))
            return 0, "".join("%s  %s\n" % (rs.md5_of(f.get("staged", NEW)), p) for p in paths)
        if "systemd-run" in script:
            if not f.get("arm"):
                self.deadline = self.clock + 30 * 60
            return f.get("arm", 0), "STOPPED\n" if not f.get("arm") else "FAILED dead-man not armed\n"
        if "RESTARTED" in script and "w() {" not in script:
            self.deadline = None                                           # started, dead-man cancelled
            return f.get("restart", 0), "RESTARTED\n"
        if "w() {" in script:
            if f.get("write_timeout"):
                raise subprocess.TimeoutExpired("ssh", 300)
            lives = [shlex.split(ln)[2] for ln in script.splitlines() if ln.startswith("w ")]       # what the script was asked to write, in order
            bad = len(lives) - 1 if f.get("write") else None                                          # `write` set: the LAST one fails
            lines = ["%s %s\n" % ("FAILED" if i == bad else "WROTE", live) for i, live in enumerate(lives) if bad is None or i <= bad]
            return f.get("write", 0), "STAMP %s\n%s" % (f.get("stamp", "20261019"), "".join(lines))
        if "RESTORED" in script and "bak-$D-$K" in script:
            return f.get("rollback", 0), "RESTORED %s\n" % REVIEW_LIVE
        if script.startswith("systemctl daemon-reload"):
            return f.get("reload", 0), "reloaded\n" if not f.get("reload") else "Failed to reload\n"
        if "NOW-HTTP" in script:
            return 0, "TB-oh-telegram 0\nTB-review-server 0\nNOW-HTTP 200\nRIGCORE /usr/local/lib/free-llm/rigcore-%s\n" % NEW_SHA[:12]
        if "GATEWAY-HTTP" in script:
            return 0, "GATEWAY-HTTP 200\nMODELPLAN /usr/local/lib/free-llm/modelplan-%s\n" % NEW_SHA[:12]
        return 0, ""

    def pipe(self, host, script, producer):
        if getattr(producer, "stdout", None):                              # a real git archive / bundle: drain it like the remote side would
            producer.stdout.read()
            producer.wait()
        if "inst.bundle" in script:                                        # the CT 109 half of the record step: its last line is the new HEAD
            return 0, self.record_sha[:7] + "\n"
        return self.fail.get("pipe", 0), ""

    def scripts(self, needle):
        return [s for _h, s in self.ran if needle in s]


class Live:
    """live_md5s for a ship of REVIEW: what is live before the ship, then what VERIFY reads back."""

    def __init__(self, before, after=None, fail_verify=False):
        self.before, self.after, self.fail_verify, self.calls = before, after if after is not None else before, fail_verify, 0

    def __call__(self, tr, items, tolerant=False):
        self.calls += 1
        if self.calls > 1 and self.fail_verify:
            raise SystemExit("cannot read md5s on devtools CT 109 (rc=255): ssh: connect timed out")
        md5 = self.before if self.calls == 1 else self.after
        return {(i.host, i.live): md5 for i in items}


def ship(monkeypatch, tmp_path, tr=None, live=None, argv=("NEW", "--yes"), record=None, git=None, **kw):
    tr = tr or ScriptedTr()
    monkeypatch.setattr(rs, "Transport", lambda: tr)
    live = live or Live(rs.md5_of(OLD), rs.md5_of(NEW))
    rc = run_main(monkeypatch, git or ship_git(), list(argv), live=live, record=record or (lambda *a, **k: dict(RECORD_OK)), state_dir=tmp_path, **kw)
    return rc, tr


def events(state, name=None, ship_id=None):
    return [e for e in journal_of(state) if (name is None or e["event"] == name) and (ship_id is None or e["ship"] == ship_id)]


def end_of(state):
    ends = events(state, "end")
    assert ends, journal_of(state)
    return ends[-1]


# ---- (1) the lock and the journal ----------------------------------------------------------------------------------------------------

def test_a_second_ship_cannot_take_the_lock_and_names_the_holder(tmp_path):
    first, second = j.ShipLock(str(tmp_path)), j.ShipLock(str(tmp_path))
    first.acquire({"pid": 4242, "ship": "S1", "sha": "a" * 40, "at": "2026-10-19T10:00:00"})
    with pytest.raises(j.Locked) as held:
        second.acquire({"pid": 1})
    assert held.value.holder["pid"] == 4242 and "pid 4242, ship S1 of aaaaaaaa" in j.describe_holder(held.value.holder)
    first.release()
    second.acquire({"pid": 1})                                 # released (the OS also drops it when the process dies): free again
    second.release()


def test_a_ship_that_finds_the_lock_held_exits_5_and_touches_nothing(monkeypatch, capsys, tmp_path):
    holder = j.ShipLock(str(tmp_path))
    holder.acquire({"pid": 4242, "ship": "S1", "sha": "a" * 40, "at": "t"})
    try:
        tr = ScriptedTr()
        monkeypatch.setattr(rs, "Transport", lambda: tr)
        rc = run_main(monkeypatch, ship_git(), ["NEW", "--yes"], state_dir=tmp_path)           # a host read or record would fail the test
    finally:
        holder.release()
    out = capsys.readouterr().out
    assert rc == j.LOCKED == 5 and "another rig-ship is running" in out and "pid 4242" in out
    assert tr.ran == [] and not os.path.exists(tmp_path / "journal.jsonl")


def test_a_ship_holds_the_lock_while_it_runs_and_frees_it_after(monkeypatch, tmp_path):
    seen = []

    def record(*a, **k):
        try:
            j.ShipLock(str(tmp_path)).acquire({"pid": 1})
            seen.append("free")
        except j.Locked:
            seen.append("held")
        return dict(RECORD_OK)

    rc, _ = ship(monkeypatch, tmp_path, record=record)
    assert rc == 0 and seen == ["held"]
    mine = j.ShipLock(str(tmp_path))
    mine.acquire({"pid": 1})                                   # and it is free once the ship has ended
    mine.release()


def test_dry_runs_parity_and_rollback_take_no_lock_and_write_no_journal(monkeypatch, tmp_path):
    holder = j.ShipLock(str(tmp_path))
    holder.acquire({"pid": 1})
    try:
        git = ship_git()
        assert run_main(monkeypatch, git, ["NEW", "--dry-run"], live=Live(rs.md5_of(OLD)), state_dir=tmp_path) == 0     # a held lock does not stop a read
    finally:
        holder.release()
    assert not os.path.exists(tmp_path / "journal.jsonl")


def test_a_ship_journals_begin_each_host_the_timer_and_end(monkeypatch, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path)
    assert rc == 0
    names = [e["event"] for e in journal_of(tmp_path)]
    assert names[0] == "begin" and names[-1] == "end"
    begin = events(tmp_path, "begin")[0]
    assert begin["sha"] == NEW_SHA and begin["base"] == BASE_SHA and begin["pid"] == os.getpid()
    hb, he = events(tmp_path, "host_begin")[0], events(tmp_path, "host_end")[0]
    assert hb["host"] == he["host"] == "109" and hb["targets"] == [{"path": REVIEW, "live": REVIEW_LIVE, "created": False, "md5": rs.md5_of(NEW)}]
    assert he["outcome"] == "ok" and he["wrote"] == [REVIEW_LIVE] and he["stamp"] == "20261019"
    assert [e.get("stopped") for e in events(tmp_path, "timer_stop")] == [None, True] and events(tmp_path, "timer_start")[0]["started"] is True
    assert names.index("host_begin") < names.index("host_end") < names.index("timer_start") < names.index("end")
    assert end_of(tmp_path)["exit"] == 0 and end_of(tmp_path)["reached"] == "record"


def test_a_truncated_journal_line_from_a_crash_is_skipped(tmp_path):
    failed_ship(tmp_path)
    with open(tmp_path / "journal.jsonl", "a", encoding="utf-8") as fh:
        fh.write('{"at": "x", "ship": "F2", "event": "beg')                                      # the machine died mid-write
    assert [s["id"] for s in j.ships_of(journal_of(tmp_path))] == ["F1"]


def test_a_ship_with_no_end_is_stale_and_a_clean_one_is_not(tmp_path):
    failed_ship(tmp_path, ship="DEAD", end=False)
    failed_ship(tmp_path, ship="DONE", code=0)
    assert [s["id"] for s in j.stale_ships(journal_of(tmp_path))] == ["DEAD"]


def test_the_next_ship_names_a_dead_one_restarts_the_timer_it_left_stopped_and_closes_it(monkeypatch, capsys, tmp_path):
    failed_ship(tmp_path, ship="DEAD", end=False)
    dead = j.Journal(str(tmp_path), "DEAD")
    dead.add("timer_stop", timer=rs.AUTODISPATCH_TIMER, deadman="rig-ship-deadman-ffffffff", stopped=None)     # intent, then the crash
    tr = ScriptedTr()
    git = FakeGit([("M", DS + "host-scripts/README.md")], {(BASE_SHA, REVIEW): OLD})
    rc, tr = ship(monkeypatch, tmp_path, tr=tr, live=Live(rs.md5_of(OLD)), git=git)             # the dead ship's file is back at the base: all is well
    out = capsys.readouterr().out
    assert rc == 0 and "PREVIOUS SHIP DID NOT END: DEAD" in out and "its dead-man was still waiting: started it again" in out
    start = tr.scripts("RESTARTED")[0]
    assert "T=rig-autodispatch.timer" in start and "U=rig-ship-deadman-ffffffff" in start
    closed = events(tmp_path, "end", "DEAD")
    assert closed[0]["exit"] == "interrupted" and closed[0]["closed_by"] == events(tmp_path, "begin")[-1]["ship"]
    assert events(tmp_path, "timer_start", "DEAD")[0]["started"] is True


def test_a_dead_ship_stays_open_when_its_timer_cannot_be_restarted(monkeypatch, capsys, tmp_path):
    failed_ship(tmp_path, ship="DEAD", end=False)
    j.Journal(str(tmp_path), "DEAD").add("timer_stop", timer=rs.AUTODISPATCH_TIMER, deadman="rig-ship-deadman-ffffffff", stopped=True)
    rc, tr = ship(monkeypatch, tmp_path, tr=ScriptedTr(recover="FAILED start\n"), git=FakeGit([], {}))
    assert rc == j.USAGE and "NOT restarted" in capsys.readouterr().out
    assert not events(tmp_path, "end", "DEAD")                                                  # still stale: the next ship tries again


def test_the_helper_knows_which_timer_a_ship_may_have_left_stopped(tmp_path):
    d = j.Journal(str(tmp_path), "S")
    d.add("begin", sha="a" * 40, base="b" * 40)
    assert j.timer_left_stopped(j.ships_of(journal_of(tmp_path))[0]) is None
    d.add("timer_stop", timer="t.timer", deadman="dm", stopped=None)
    assert j.timer_left_stopped(j.ships_of(journal_of(tmp_path))[0]) == ("dm", "t.timer")       # intent only: it may be stopped
    d.add("timer_stop", timer="t.timer", deadman="dm", stopped=False)
    assert j.timer_left_stopped(j.ships_of(journal_of(tmp_path))[0]) is None                    # it was not running: nothing to restore
    d.add("timer_stop", timer="t.timer", deadman="dm", stopped=True)
    d.add("timer_start", timer="t.timer", deadman="dm", started=True)
    assert j.timer_left_stopped(j.ships_of(journal_of(tmp_path))[0]) is None


# ---- (+) after a failed ship the next one checks every file of it -----------------------------------------------------------------------

def _live_of(review_md5, asked=None):
    def live(tr, items, tolerant=False):
        if asked is not None:
            asked.extend((i.host, i.live) for i in items)
        return {(i.host, i.live): rs.md5_of(b"idle old\n") if i.live == IDLE_LIVE else review_md5 for i in items}
    return live


def _sibling_git():
    """A candidate that touches only IDLE: it shares no file with the failed ship (which wrote REVIEW)."""
    return FakeGit([("M", IDLE)], {(BASE_SHA, REVIEW): OLD, (BASE_SHA, IDLE): b"idle old\n", (NEW_SHA, IDLE): b"idle new\n"})


def test_a_sibling_candidate_does_not_ship_green_over_a_failed_ships_unrecorded_file(monkeypatch, capsys, tmp_path):
    failed_ship(tmp_path)                                                     # VERIFY failed: review-server is still the failed version
    asked = []
    rc = run_main(monkeypatch, _sibling_git(), ["NEW", "--dry-run"], live=_live_of(rs.md5_of(b"failed\n"), asked), state_dir=tmp_path)
    out = capsys.readouterr().out
    assert rc == j.DRIFT == 3 and "UNRECORDED FILES OF A FAILED SHIP" in out and "F1 (ffffffff)" in out
    assert "109:/usr/local/bin/review-server" in out and "rig-ship %s --yes" % FAILED_SHA[:12] in out and "--rollback" in out
    assert ("109", REVIEW_LIVE) in asked                                     # asked although the candidate's own diff never names it


def test_the_failed_ships_file_is_fine_once_it_is_back_at_the_base_and_unknown_without_the_journal(monkeypatch, tmp_path):
    failed_ship(tmp_path)
    asked = []
    assert run_main(monkeypatch, _sibling_git(), ["NEW", "--dry-run"], live=_live_of(rs.md5_of(OLD), asked), state_dir=tmp_path) == 0
    assert ("109", REVIEW_LIVE) in asked
    asked.clear()
    assert run_main(monkeypatch, _sibling_git(), ["NEW", "--dry-run"], live=_live_of(rs.md5_of(b"failed\n"), asked), state_dir=tmp_path / "other") == 0
    assert ("109", REVIEW_LIVE) not in asked                                  # a clean journal: today's behaviour, only the diff is read


def test_a_clean_ship_clears_what_was_pending_before_it(tmp_path):
    failed_ship(tmp_path, ship="F1")
    assert [s["id"] for s in j.pending_ships(journal_of(tmp_path))] == ["F1"]
    failed_ship(tmp_path, ship="G1", code=0)
    assert j.pending_ships(journal_of(tmp_path)) == []
    failed_ship(tmp_path, ship="F2", code=7)
    assert [s["id"] for s in j.pending_ships(journal_of(tmp_path))] == ["F2"]
    j.Journal(str(tmp_path), "S3").add("begin", sha="a" * 40, base="b" * 40)                    # a ship that refused before writing is not pending
    j.Journal(str(tmp_path), "S3").add("end", exit=2)
    assert [s["id"] for s in j.pending_ships(journal_of(tmp_path))] == ["F2"]


def test_an_empty_diff_does_not_take_the_record_only_shortcut_past_a_failed_ships_files(monkeypatch, capsys, tmp_path):
    failed_ship(tmp_path)
    docs = FakeGit([("M", DS + "host-scripts/README.md")], {(BASE_SHA, REVIEW): OLD})
    asked = []
    rc = run_main(monkeypatch, docs, ["NEW", "--yes"], live=_live_of(rs.md5_of(b"failed\n"), asked), state_dir=tmp_path)    # record() would fail the test
    assert rc == 3 and ("109", REVIEW_LIVE) in asked and "UNRECORDED FILES" in capsys.readouterr().out


def test_a_failed_ship_that_created_a_file_expects_it_absent(monkeypatch, capsys, tmp_path):
    failed_ship(tmp_path, created=True, path=IDLE, live=IDLE_LIVE)
    git = FakeGit([("M", REVIEW)], {(BASE_SHA, REVIEW): OLD, (NEW_SHA, REVIEW): NEW})          # IDLE does not exist at the base
    live = lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(OLD) if i.live == REVIEW_LIVE else rs.md5_of(b"created\n") for i in items}   # noqa: E731
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"], live=live, state_dir=tmp_path) == 3
    assert rig_idle_listed(capsys.readouterr().out)
    live = lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(OLD) if i.live == REVIEW_LIVE else None for i in items}               # noqa: E731
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"], live=live, state_dir=tmp_path) == 0


def rig_idle_listed(out):
    return "109:" + IDLE_LIVE in out


# ---- (2) --parity --------------------------------------------------------------------------------------------------------------------

def _parity_git():
    return FakeGit([], {(BASE_SHA, REVIEW): OLD, (BASE_SHA, GUARD_SCRIPT): b"guard\n"}, files=[REVIEW, GUARD_SCRIPT, DS + "host-scripts/README.md",
                                                                                         "docs/x.md"])


def test_parity_lists_every_file_that_differs_or_is_missing(monkeypatch, capsys, tmp_path):
    asked = []

    def live(tr, items, tolerant=False):
        asked.append((sorted((i.host, i.live) for i in items), tolerant))
        return {(i.host, i.live): rs.md5_of(OLD) if i.live == REVIEW_LIVE else None for i in items}

    rc = run_main(monkeypatch, _parity_git(), ["--parity"], live=live, state_dir=tmp_path)
    out = capsys.readouterr().out
    assert rc == 3
    assert asked == [([("109", REVIEW_LIVE), ("serv1", GUARD_LIVE)], True)]                      # every table target, tolerant of an unreachable host
    assert "1 match, 1 DRIFT" in out and "DRIFT serv1:%s  live MISSING" % GUARD_LIVE in out and "review-server  live" not in out
    assert not os.path.exists(tmp_path / "journal.jsonl")                                        # it only reads


def test_parity_is_clean_when_every_target_equals_installed_and_names_what_it_leaves_out(monkeypatch, capsys, tmp_path):
    live = lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(OLD if i.live == REVIEW_LIVE else b"guard\n") for i in items}      # noqa: E731
    assert run_main(monkeypatch, _parity_git(), ["--parity"], live=live, state_dir=tmp_path) == 0
    out = capsys.readouterr().out
    assert "2 match, 0 DRIFT" in out and "baked-image files" in out


def test_parity_reports_a_changed_file_by_both_md5s_and_a_host_it_could_not_read(monkeypatch, capsys, tmp_path):
    live = lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(b"edited by hand\n") if i.host == "109" else rs.UNREACHABLE for i in items}   # noqa: E731
    assert run_main(monkeypatch, _parity_git(), ["--parity"], live=live, state_dir=tmp_path) == 3                  # the drift wins over the gap
    out = capsys.readouterr().out
    assert "DRIFT 109:%s  live %s  installed %s" % (REVIEW_LIVE, rs.md5_of(b"edited by hand\n")[:8], rs.md5_of(OLD)[:8]) in out
    assert "hosts NOT read: serv1" in out
    live = lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(OLD) if i.host == "109" else rs.UNREACHABLE for i in items}                # noqa: E731
    assert run_main(monkeypatch, _parity_git(), ["--parity"], live=live, state_dir=tmp_path) == 4                  # no drift, but a host was not read


def test_parity_checks_the_deployed_core_commit_when_the_ref_has_a_pin(monkeypatch, capsys, tmp_path):
    from test_rig_ship import CORE_COMMIT, PIN_TEXT
    git = FakeGit([], {(BASE_SHA, "core.pin"): PIN_TEXT}, files=[])
    pin_live = lambda tr, tolerant=False: "0" * 40                                               # noqa: E731
    rc = run_main(monkeypatch, git, ["--parity"], live=lambda *a, **k: {}, pin_live=pin_live, state_dir=tmp_path)
    assert rc == 3 and "DRIFT 104:/etc/litellm/CORE_PIN" in capsys.readouterr().out
    assert run_main(monkeypatch, git, ["--parity"], live=lambda *a, **k: {}, pin_live=lambda tr, tolerant=False: CORE_COMMIT, state_dir=tmp_path) == 0


def test_parity_skips_files_the_table_sends_nowhere():
    both = {(BASE_SHA, REVIEW): OLD}
    items, want = rs.parity_targets(FakeGit([], both, files=[REVIEW, "devtools-stacks/no-such-dir/x", "core/README.md"]), BASE_SHA)
    assert [(i.host, i.live) for i in items] == [("109", REVIEW_LIVE)] and want == {("109", REVIEW_LIVE): {rs.md5_of(OLD): [REVIEW]}}


def test_parity_json_carries_the_drifts(monkeypatch, capsys, tmp_path):
    live = lambda tr, items, tolerant=False: {(i.host, i.live): None for i in items}             # noqa: E731
    assert run_main(monkeypatch, _parity_git(), ["--parity", "--json"], live=live, state_dir=tmp_path) == 3
    lines = [json.loads(ln) for ln in capsys.readouterr().out.splitlines()]
    result = lines[-1]
    assert result["event"] == "result" and result["exit"] == 3 and result["targets"] == 2 and len(result["drifts"]) == 2
    assert {d["kind"] for d in result["drifts"]} == {"missing"}


# ---- (3) exit codes per phase, --json, and record() returns a status ---------------------------------------------------------------------

def test_a_shipped_verified_and_recorded_ship_exits_0_and_runs_the_steps_in_order(monkeypatch, capsys, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path)
    assert rc == 0
    kinds = []
    for _h, s in tr.ran:
        kinds.append("stop" if "systemd-run" in s else "write" if "w() {" in s else "start" if "RESTARTED" in s else "verify" if "NOW-HTTP" in s else None)
    assert [k for k in kinds if k] == ["stop", "write", "start", "verify"]
    assert "shipped %s." % NEW_SHA[:8] in capsys.readouterr().out


def test_a_failed_reset_or_syntax_check_before_any_write_exits_6(monkeypatch, tmp_path):
    for fail in ({"reset": 1}, {"syntax": 1}, {"pipe": 1}):
        rc, tr = ship(monkeypatch, tmp_path / "-".join(fail), tr=ScriptedTr(**fail))
        assert rc == j.STAGE_FAILED == 6, fail
        assert not tr.scripts("w() {") and not tr.scripts("systemd-run")                          # nothing written, the timer never touched
        assert end_of(tmp_path / "-".join(fail))["reached"] == "stage"


def test_a_dead_man_timer_that_cannot_be_armed_stops_the_ship_before_a_write_with_the_timer_still_running(monkeypatch, capsys, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path, tr=ScriptedTr(arm=1))
    assert rc == 6 and "could not stop rig-autodispatch.timer behind a dead-man timer" in capsys.readouterr().out
    assert not tr.scripts("w() {") and not tr.scripts("RESTARTED")


def two_files_git():
    """A ship of two CT 109 files: review-server is written, then rig-idle-alarm fails."""
    return ShipGit([("M", REVIEW), ("M", IDLE)], {(BASE_SHA, REVIEW): OLD, (NEW_SHA, REVIEW): NEW, (BASE_SHA, IDLE): OLD, (NEW_SHA, IDLE): NEW})


def test_a_failed_write_exits_7_rolls_back_with_the_writes_own_date_and_starts_the_timer(monkeypatch, capsys, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path, tr=ScriptedTr(write=1, stamp="20261018"), git=two_files_git())     # the write began before midnight
    out = capsys.readouterr().out
    assert rc == j.WRITE_FAILED == 7 and "SHIP FAILED" in out and "rig-ship --rollback" in out
    undo = tr.scripts("RESTORED")[0]
    assert "D=20261018" in undo and "$(date" not in undo                                          # never today's date
    assert shlex.quote(REVIEW_LIVE) in undo and IDLE_LIVE not in undo                             # only what was written is undone
    assert tr.scripts("RESTARTED")                                                                # dispatch is running again
    assert end_of(tmp_path)["exit"] == 7 and [s["id"] for s in j.pending_ships(journal_of(tmp_path))] == [events(tmp_path, "begin")[0]["ship"]]
    assert events(tmp_path, "host_end")[0]["outcome"] == "write-failed" and events(tmp_path, "host_end")[0]["stamp"] == "20261018"


def test_a_write_that_never_printed_its_stamp_is_not_rolled_back_blind(monkeypatch, capsys, tmp_path):
    class NoStamp(ScriptedTr):
        def run(self, host, script, stdin=None, timeout=0):
            if "w() {" in script:
                self.ran.append((host, script))
                return 1, "ssh: connection reset\n"
            return ScriptedTr.run(self, host, script, stdin, timeout)

    rc, tr = ship(monkeypatch, tmp_path, tr=NoStamp())
    assert rc == 7 and not tr.scripts("RESTORED") and "NOT rolling back" in capsys.readouterr().out


def test_an_ssh_timeout_in_the_middle_of_a_write_exits_7_and_still_restarts_the_timer_and_ends_the_journal(monkeypatch, capsys, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path, tr=ScriptedTr(write_timeout=True))
    assert rc == 7 and "rig-ship crashed (TimeoutExpired" in capsys.readouterr().out
    assert tr.scripts("RESTARTED") and end_of(tmp_path)["exit"] == 7


def test_a_failed_verification_exits_1_moves_nothing_and_leaves_the_ships_files_pending(monkeypatch, capsys, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path, live=Live(rs.md5_of(OLD), rs.md5_of(OLD)), record=lambda *a, **k: pytest.fail("recorded after a failed VERIFY"))
    assert rc == j.VERIFY_FAILED == 1 and "VERIFY FAILED" in capsys.readouterr().out
    assert end_of(tmp_path)["reached"] == "verify" and len(j.pending_ships(journal_of(tmp_path))) == 1


def test_a_host_that_cannot_be_read_back_after_the_writes_is_a_failed_verification_not_a_usage_error(monkeypatch, capsys, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path, live=Live(rs.md5_of(OLD), fail_verify=True), record=lambda *a, **k: pytest.fail("recorded"))
    assert rc == 1 and "could not read the hosts back" in capsys.readouterr().out                  # it used to surface as exit 4 after the writes


@pytest.mark.parametrize("step", ["push", "main_checkout", "ct109", "installed"])
def test_a_failing_record_step_exits_8_and_is_named(monkeypatch, capsys, tmp_path, step):
    status = dict(RECORD_OK, **{step: "FAILED it did not work"})
    rc, _ = ship(monkeypatch, tmp_path, record=lambda *a, **k: status)
    out = capsys.readouterr().out
    assert rc == j.RECORD_FAILED == 8 and "RECORD FAILED" in out and "%s: FAILED it did not work" % step in out and "shipped %s." % NEW_SHA[:8] not in out
    assert end_of(tmp_path)["exit"] == 8 and end_of(tmp_path)["reached"] == "record"


def test_a_record_only_batch_whose_record_fails_exits_8(monkeypatch, tmp_path):
    docs = FakeGit([("M", DS + "host-scripts/README.md")], {})
    rc = run_main(monkeypatch, docs, ["NEW", "--yes"], record=lambda *a, **k: {"push": "FAILED no remote"}, state_dir=tmp_path)
    assert rc == 8


def test_the_exit_codes_are_distinct_and_each_has_a_meaning():
    codes = [getattr(j, n) for n in ("OK", "VERIFY_FAILED", "REFUSED", "DRIFT", "USAGE", "LOCKED", "STAGE_FAILED", "WRITE_FAILED", "RECORD_FAILED")]
    assert codes == list(range(9)) and set(j.EXIT_TEXT) == set(codes)


def test_json_prints_a_line_per_phase_and_a_result_that_says_how_far_it_got(monkeypatch, capsys, tmp_path):
    rc, _ = ship(monkeypatch, tmp_path, argv=("NEW", "--yes", "--json"))
    raw = capsys.readouterr().out.splitlines()
    lines = [json.loads(ln) for ln in raw]                                                       # every stdout line is JSON: the human text is in `log`
    assert rc == 0 and lines[-1]["event"] == "result"
    assert [(ln["phase"], ln["status"]) for ln in lines if ln["event"] == "phase"] == [
        ("plan", "running"), ("plan", "ok"), ("check", "running"), ("check", "ok"), ("stage", "running"), ("stage", "ok"), ("write", "running"),
        ("write", "ok"), ("verify", "running"), ("verify", "ok"), ("record", "running"), ("record", "ok")]
    res = lines[-1]
    assert res["exit"] == 0 and res["reached"] == "record" and set(res["phases"].values()) == {"ok"} and res["sha"] == NEW_SHA
    assert any("VERIFY" in ln for ln in res["log"]) and res["written"] == [{"host": "109", "live": REVIEW_LIVE, "created": False}]


def test_json_of_a_ship_that_stopped_says_where(monkeypatch, capsys, tmp_path):
    rc, _ = ship(monkeypatch, tmp_path, tr=ScriptedTr(write=1), argv=("NEW", "--yes", "--json"))
    res = [json.loads(ln) for ln in capsys.readouterr().out.splitlines()][-1]
    assert rc == 7 == res["exit"] and res["reached"] == "write" and res["phases"]["write"] == "failed" and res["phases"]["verify"] == "pending"
    assert res["meaning"] == j.EXIT_TEXT[7]


def test_json_never_prompts_and_a_refusal_is_in_the_result(monkeypatch, capsys, tmp_path):
    rc = run_main(monkeypatch, ship_git(), ["NEW", "--json"], live=Live(rs.md5_of(OLD)), state_dir=tmp_path)          # no --yes
    res = [json.loads(ln) for ln in capsys.readouterr().out.splitlines()][-1]
    assert rc == 4 == res["exit"] and any("--json never prompts" in ln for ln in res["log"])
    git = FakeGit([("A", DS + "host-scripts/a-brand-new-tool")], {})
    assert run_main(monkeypatch, git, ["NEW", "--json", "--yes"], state_dir=tmp_path) == 2
    res = [json.loads(ln) for ln in capsys.readouterr().out.splitlines()][-1]
    assert res["exit"] == 2 and res["phases"]["plan"] == "refused" and any("a-brand-new-tool" in ln for ln in res["log"])


def test_a_dry_run_prints_its_plan_as_json_and_keeps_its_exit_codes(monkeypatch, capsys, tmp_path):
    assert run_main(monkeypatch, ship_git(), ["NEW", "--dry-run", "--json"], live=Live(rs.md5_of(OLD)), state_dir=tmp_path) == 0
    res = [json.loads(ln) for ln in capsys.readouterr().out.splitlines()][-1]
    assert res["items"] == [{"host": "109", "live": REVIEW_LIVE, "path": REVIEW, "state": "ok"}] and res["reached"] == "check"
    assert run_main(monkeypatch, ship_git(), ["NEW", "--dry-run", "--json"], live=Live(rs.md5_of(b"edited\n")), state_dir=tmp_path) == 3


def test_a_git_failure_inside_a_ship_ends_the_journal_and_exits_4(monkeypatch, capsys, tmp_path):
    class Boom(ShipGit):
        def changes(self, base, sha):
            raise SystemExit("git diff failed: bad object")

    rc = run_main(monkeypatch, Boom([], {}), ["NEW", "--yes"], state_dir=tmp_path)
    assert rc == 4 and "git diff failed: bad object" in capsys.readouterr().out and end_of(tmp_path)["exit"] == 4


# ---- (4) the record step's refusals ---------------------------------------------------------------------------------------------------

def _repo(tmp_path):
    """A repo whose `installed` is commit one, HEAD detached there, and a second commit `two` (the ship). -> (repo, one, two)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _g(repo, "init", "-q", "-b", "main")
    (repo / "a.txt").write_text("1\n")
    _g(repo, "add", "-A")
    _g(repo, "commit", "-qm", "one")
    one = _g(repo, "rev-parse", "HEAD").decode().strip()
    (repo / "a.txt").write_text("2\n")
    _g(repo, "commit", "-qam", "two")
    two = _g(repo, "rev-parse", "HEAD").decode().strip()
    _g(repo, "branch", "installed", one)
    _g(repo, "checkout", "-q", "--detach", one)
    return repo, one, two


@needs_posix
def test_the_main_checkout_detached_on_the_old_installed_is_accepted(tmp_path):
    repo, one, _two = _repo(tmp_path)
    assert rs.record_refusal(rs.Git(str(repo)), one, str(repo)) == ""


@needs_posix
def test_a_main_checkout_with_a_branch_checked_out_is_refused(tmp_path):
    repo, one, _two = _repo(tmp_path)
    _g(repo, "checkout", "-q", "main")
    why = rs.record_refusal(rs.Git(str(repo)), one, str(repo))
    assert "branch refs/heads/main checked out" in why and "move that branch" in why


@needs_posix
def test_a_main_checkout_whose_head_is_not_the_old_installed_is_refused(tmp_path):
    repo, one, two = _repo(tmp_path)
    _g(repo, "checkout", "-q", "--detach", two)
    why = rs.record_refusal(rs.Git(str(repo)), one, str(repo))
    assert "not at the old installed %s" % one[:8] in why and two[:8] in why


@needs_posix
def test_a_main_checkout_with_an_index_lock_is_refused(tmp_path):
    repo, one, _two = _repo(tmp_path)
    (repo / ".git" / "index.lock").write_text("")
    assert "index.lock" in rs.record_refusal(rs.Git(str(repo)), one, str(repo))


@needs_posix
def test_record_moves_nothing_when_the_main_checkout_is_refused(tmp_path):
    repo, one, two = _repo(tmp_path)
    _g(repo, "checkout", "-q", "main")                                                           # a branch is checked out: reset --mixed would move it
    got = rs.record(rs.Git(str(repo)), two, one, types.SimpleNamespace(pipe=lambda *a, **k: pytest.fail("CT 109 was told")))
    assert list(got) == ["main_checkout"] and got["main_checkout"].startswith("REFUSED")
    assert _g(repo, "rev-parse", "installed").decode().strip() == one and _g(repo, "rev-parse", "main").decode().strip() == two
    assert rs.record_failures(got)


@needs_posix
def test_record_returns_each_steps_status_and_a_failed_push_is_a_failure(tmp_path, capsys):
    repo, one, two = _repo(tmp_path)

    def pipe(host, script, producer):
        producer.stdout.read()
        producer.wait()
        return 0, two[:7] + "\n"

    got = rs.record(rs.Git(str(repo)), two, one, types.SimpleNamespace(pipe=pipe))
    assert got["installed"] == "ok" and got["main_checkout"] == "ok" and got["ct109"] == two[:7]
    # the repo has no origin: both pushes fail (installed and main, which follows it), each named
    assert got["push"].startswith("FAILED") and got["main"].startswith("FAILED push") and list(rs.record_failures(got)) == ["push", "main"]
    assert _g(repo, "rev-parse", "main").decode().strip() == two                                 # main moved with installed (fast-forward)
    assert _g(repo, "rev-parse", "installed").decode().strip() == two and _g(repo, "rev-parse", "HEAD").decode().strip() == two
    assert rs.finish_record(j.Run(), got, "done") == j.RECORD_FAILED


@needs_posix
def test_record_names_a_ct109_checkout_that_ended_somewhere_else(tmp_path):
    repo, one, two = _repo(tmp_path)

    def pipe(host, script, producer):
        producer.stdout.read()
        producer.wait()
        return 0, "deadbee\n"

    got = rs.record(rs.Git(str(repo)), two, one, types.SimpleNamespace(pipe=pipe))
    assert got["ct109"].startswith("FAILED CT 109 is at deadbee")


def test_a_refused_record_stops_the_ship_before_it_writes_a_host(monkeypatch, capsys, tmp_path):
    tr = ScriptedTr()
    monkeypatch.setattr(rs, "Transport", lambda: tr)
    rc = run_main(monkeypatch, ship_git(), ["NEW", "--yes"], live=Live(rs.md5_of(OLD)), state_dir=tmp_path,
                  record_refusal=lambda g, old, mc=None: "the main checkout /x has branch refs/heads/work checked out")
    out = capsys.readouterr().out
    assert rc == 2 and "REFUSED - nothing was touched" in out and "refs/heads/work" in out and tr.ran == []


def test_a_dry_run_only_warns_that_the_record_would_be_refused(monkeypatch, capsys, tmp_path):
    rc = run_main(monkeypatch, ship_git(), ["NEW", "--dry-run"], live=Live(rs.md5_of(OLD)), state_dir=tmp_path,
                  record_refusal=lambda g, old, mc=None: "index.lock exists")
    out = capsys.readouterr().out
    assert rc == 0 and "the record step would be REFUSED now: index.lock exists" in out


# ---- (5) the dead-man restart of the dispatch timer ---------------------------------------------------------------------------------------

def test_the_timer_stop_script_arms_the_dead_man_before_it_stops_the_timer():
    s = j.script_timer_stop(rs.AUTODISPATCH_TIMER, j.deadman_unit(NEW_SHA))
    assert "T=rig-autodispatch.timer" in s and "U=rig-ship-deadman-cccccccc" in s
    assert "systemd-run --quiet --on-active=30min --unit=\"$U\" systemctl start \"$T\"" in s
    assert s.index("systemd-run") < s.index("systemctl stop \"$T\"")
    assert j.deadman_unit(NEW_SHA) == "rig-ship-deadman-cccccccc" and j.DEADMAN_MINUTES == 30


def _systemd(tmp_path, active=True, arm_rc=0, substate=None):
    """Stand-ins for systemctl and systemd-run that log every call; -> (env, log path)."""
    bindir, log, flag, state = tmp_path / "bin", tmp_path / "calls.log", tmp_path / "ACTIVE", tmp_path / "STATE"
    bindir.mkdir(parents=True)
    if substate is not None:
        state.write_text(substate + "\n")                                                        # what `systemctl show <dead-man>.timer -p SubState` says
    if active:
        flag.write_text("")
    (bindir / "systemctl").write_text(
        "#!/bin/sh\necho \"systemctl $*\" >> %s\ncase \"$1\" in\n"
        "  is-active) if [ -f %s ]; then [ \"$2\" = --quiet ] || echo active; else [ \"$2\" = --quiet ] || echo inactive; exit 3; fi ;;\n"
        "  show) [ -f %s ] && cat %s; exit 0 ;;\n"
        "  start) touch %s ;;\n  stop) [ \"$2\" = rig-autodispatch.timer ] && rm -f %s; exit 0 ;;\nesac\n" % (log, flag, state, state, flag, flag))
    (bindir / "systemd-run").write_text("#!/bin/sh\necho \"systemd-run $*\" >> %s\nexit %d\n" % (log, arm_rc))
    for name in ("systemctl", "systemd-run"):
        os.chmod(bindir / name, 0o755)
    return dict(os.environ, PATH="%s:%s" % (bindir, os.environ["PATH"])), log


def _bash(script, env):
    done = subprocess.run(conftest.bash_argv(script), env=env, capture_output=True, timeout=60)
    return done.returncode, done.stdout.decode().strip()


@needs_posix
def test_the_timer_stop_and_start_scripts_run_in_the_right_order_against_a_fake_systemd(tmp_path):
    env, log = _systemd(tmp_path)
    rc, out = _bash(j.script_timer_stop(rs.AUTODISPATCH_TIMER, "rig-ship-deadman-cccccccc"), env)
    assert (rc, out) == (0, "STOPPED")
    assert log.read_text().splitlines() == [
        "systemctl is-active --quiet rig-autodispatch.timer",
        "systemd-run --quiet --on-active=30min --unit=rig-ship-deadman-cccccccc systemctl start rig-autodispatch.timer",
        "systemctl stop rig-autodispatch.timer"]
    rc, out = _bash(j.script_timer_start(rs.AUTODISPATCH_TIMER, "rig-ship-deadman-cccccccc"), env)
    assert (rc, out) == (0, "RESTARTED")
    assert log.read_text().splitlines()[3:5] == ["systemctl start rig-autodispatch.timer", "systemctl is-active rig-autodispatch.timer"]
    assert "systemctl stop rig-ship-deadman-cccccccc.timer" in log.read_text().splitlines()      # the dead-man is cancelled by the clean finish


@needs_posix
def test_a_timer_that_was_not_running_is_left_alone_and_a_dead_man_that_cannot_be_armed_leaves_it_running(tmp_path):
    env, log = _systemd(tmp_path / "a", active=False)
    assert _bash(j.script_timer_stop(rs.AUTODISPATCH_TIMER, "dm"), env) == (0, "INACTIVE")
    assert "systemd-run" not in log.read_text()
    env, log = _systemd(tmp_path / "b", arm_rc=1)
    rc, out = _bash(j.script_timer_stop(rs.AUTODISPATCH_TIMER, "dm"), env)
    assert rc == 1 and out.startswith("FAILED") and "systemctl stop rig-autodispatch.timer" not in log.read_text()


@needs_posix
def test_a_failed_start_keeps_the_dead_man(tmp_path):
    env, log = _systemd(tmp_path, active=False)
    (tmp_path / "bin" / "systemctl").write_text("#!/bin/sh\necho \"systemctl $*\" >> %s\n[ \"$1\" = start ] && exit 1\nexit 0\n" % log)
    rc, out = _bash(j.script_timer_start(rs.AUTODISPATCH_TIMER, "dm"), env)
    assert rc == 1 and "FAILED" in out and "systemctl stop dm.timer" not in log.read_text()


def test_a_ship_arms_the_dead_man_journals_the_stop_and_cancels_it_after(monkeypatch, tmp_path):
    rc, tr = ship(monkeypatch, tmp_path)
    stop, start = tr.scripts("systemd-run")[0], tr.scripts("RESTARTED")[0]
    assert "U=rig-ship-deadman-cccccccc" in stop and "U=rig-ship-deadman-cccccccc" in start
    assert [h for h, s in tr.ran if "systemd-run" in s or "RESTARTED" in s] == ["109", "109"]
    assert all(e["deadman"] == "rig-ship-deadman-cccccccc" for e in events(tmp_path, "timer_stop") + events(tmp_path, "timer_start"))


def test_a_ship_that_touches_no_ct109_file_does_not_stop_the_timer(monkeypatch, tmp_path):
    git = ShipGit([("M", GUARD_SCRIPT)], {(BASE_SHA, GUARD_SCRIPT): OLD, (NEW_SHA, GUARD_SCRIPT): NEW})
    live = Live(rs.md5_of(OLD), rs.md5_of(NEW))
    rc, tr = ship(monkeypatch, tmp_path, live=live, git=git)
    assert rc == 0 and not tr.scripts("systemd-run") and not events(tmp_path, "timer_stop")


# ---- (6) the rollback commit and the files a failed ship created ----------------------------------------------------------------------------

def _failed_chain(tmp_path):
    """installed = I; the failed ship was two commits: F1 adds new-tool and changes a.txt, F2 changes a.txt again. -> (repo, I, F1, F2)."""
    repo = tmp_path / "chain"
    repo.mkdir()
    _g(repo, "init", "-q", "-b", "main")
    (repo / "a.txt").write_text("installed\n")
    _g(repo, "add", "-A")
    _g(repo, "commit", "-qm", "installed")
    inst = _g(repo, "rev-parse", "HEAD").decode().strip()
    _g(repo, "branch", "installed", inst)
    (repo / "a.txt").write_text("f1\n")
    (repo / "new-tool").write_text("created by the failed ship\n")
    _g(repo, "add", "-A")
    _g(repo, "commit", "-qm", "f1")
    f1 = _g(repo, "rev-parse", "HEAD").decode().strip()
    (repo / "a.txt").write_text("f2\n")
    _g(repo, "commit", "-qam", "f2")
    return repo, inst, f1, _g(repo, "rev-parse", "HEAD").decode().strip()


@needs_posix
def test_the_rollback_commit_has_the_tree_of_installed_and_the_failed_sha_as_parent(tmp_path):
    repo, inst, f1, f2 = _failed_chain(tmp_path)
    g = rs.Git(str(repo))
    before = _g(repo, "for-each-ref").decode()
    rb = j.build_rollback_commit(lambda *a: g.run(*a).stdout.decode(), f2, inst)
    assert _g(repo, "rev-parse", rb + "^{tree}") == _g(repo, "rev-parse", inst + "^{tree}")
    assert _g(repo, "rev-parse", rb + "^").decode().strip() == f2 and _g(repo, "rev-list", "--parents", "-n", "1", rb).decode().split() == [rb, f2]
    assert _g(repo, "for-each-ref").decode() == before                                           # an object only: no ref moved
    assert (_g(repo, "diff", "--name-status", f2, rb).decode().split() == ["M", "a.txt", "D", "new-tool"])       # f2 -> rb undoes BOTH commits of the ship


@needs_posix
def test_rollback_builds_the_commit_and_lists_the_files_the_failed_ship_created(monkeypatch, capsys, tmp_path):
    repo, inst, f1, f2 = _failed_chain(tmp_path)
    d = j.Journal(str(tmp_path), "F")
    d.add("begin", sha=f2, base=inst)
    d.add("host_begin", host="109", installer="rigcore", stage="/root/stage-x",
          targets=[{"path": DS + "host-scripts/new-tool", "live": "/usr/local/bin/new-tool", "created": True, "md5": "m"},
                   {"path": DS + "host-scripts/review-server", "live": REVIEW_LIVE, "created": False, "md5": "m"}])
    d.add("end", exit=7)
    rc = run_main(monkeypatch, rs.Git(str(repo)), ["--rollback"], state_dir=tmp_path)           # no sha: the newest failed ship of the journal
    out = capsys.readouterr().out
    rb = re.search(r"^rollback commit: ([0-9a-f]{40})", out, re.M).group(1)
    assert rc == 0 and _g(repo, "rev-parse", rb + "^").decode().strip() == f2
    assert _g(repo, "rev-parse", rb + "^{tree}") == _g(repo, "rev-parse", inst + "^{tree}")
    assert "devtools CT 109: rm -f -- /usr/local/bin/new-tool" in out and "review-server" not in out.split("Files the failed ship CREATED")[1]
    assert "rig/rig-ship %s --from %s --yes" % (rb, f2) in out and "rig/rig-ship %s --from %s --dry-run" % (rb, f2) in out
    assert "rigcore on 109" in out
    assert _g(repo, "rev-parse", "installed").decode().strip() == inst                          # nothing was moved


def test_rollback_without_a_failed_ship_or_with_a_commit_that_does_not_contain_installed_is_refused(monkeypatch, capsys, tmp_path):
    assert run_main(monkeypatch, FakeGit([], {}), ["--rollback"], state_dir=tmp_path) == 4        # nothing pending, no sha
    assert "holds no failed ship" in capsys.readouterr().out
    assert run_main(monkeypatch, FakeGit([], {}, ancestor=False), ["--rollback", "e" * 40], state_dir=tmp_path) == 2
    assert "not a descendant of installed" in capsys.readouterr().out


def test_a_deletion_of_a_file_the_failed_ship_created_is_accepted_once_it_is_gone_from_every_host(monkeypatch, capsys, tmp_path):
    failed_ship(tmp_path, sha=BASE_SHA, created=True, path=IDLE, live=IDLE_LIVE)                 # the failed ship IS the base of the rollback
    git = FakeGit([("D", IDLE)], {(BASE_SHA, IDLE): b"created by the failed ship\n"})
    argv = ["NEW", "--from", BASE_SHA, "--dry-run"]
    gone = lambda tr, items, tolerant=False: {(i.host, i.live): None for i in items}            # noqa: E731
    assert run_main(monkeypatch, git, argv, live=gone, state_dir=tmp_path) == 0
    out = capsys.readouterr().out
    assert "created by the failed ship: already removed" in out and "REFUSED" not in out
    there = lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(b"created by the failed ship\n") for i in items}   # noqa: E731
    assert run_main(monkeypatch, git, argv, live=there, state_dir=tmp_path) == 2
    out = capsys.readouterr().out
    assert "STILL THERE" in out and "devtools CT 109: rm -f -- %s" % IDLE_LIVE in out


def test_a_deletion_the_journal_does_not_know_is_still_refused(monkeypatch, capsys, tmp_path):
    failed_ship(tmp_path, sha=BASE_SHA, created=False, path=IDLE, live=IDLE_LIVE)               # it did not create it
    git = FakeGit([("D", IDLE)], {(BASE_SHA, IDLE): b"x\n"})
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"], state_dir=tmp_path) == 2           # no host is asked
    assert "deleted in the commit: rig-ship never removes a live file" in capsys.readouterr().out
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"], state_dir=tmp_path / "empty") == 2


# ---- (7) script_rollback takes the write's own date --------------------------------------------------------------------------------------

def test_the_write_script_prints_the_date_it_names_its_backups_by_and_the_rollback_takes_it():
    s = rs.script_write(SHA, [("devtools-stacks/x", "/usr/local/bin/x", "755")])
    assert s.index("D=$(date +%Y%m%d)") < s.index('echo "STAMP $D"') < s.index("w()")
    assert rs.parse_stamp("STAMP 20261018\nWROTE /x\n") == "20261018" and rs.parse_stamp("ssh: no route\n") is None
    r = rs.script_rollback(SHA, [("r", "/usr/local/bin/x", "755")], "20261018")
    assert r.startswith("D=20261018\nK=01234567\n") and "$(date" not in r and "bak-$D-$K" in r


@needs_posix
def test_a_rollback_after_midnight_restores_the_backup_instead_of_deleting_the_live_file(tmp_path):
    live = tmp_path / "tool"
    live.write_text("written by the failed ship\n")
    (tmp_path / "tool.bak-20200101-01234567").write_text("what was installed\n")                 # the write's day, long past: not today
    rc, out = _bash(rs.script_rollback(SHA, [("r", str(live), "755")], "20200101"), os.environ)
    assert rc == 0 and out == "RESTORED %s" % live and live.read_text() == "what was installed\n"
    # the old code asked `date` again: any other day finds no backup and `rm -f`s the file - which is what this guards against
    rc, out = _bash(rs.script_rollback(SHA, [("r", str(live), "755")], "20200102", created=set()), os.environ)
    assert "NOBACKUP" in out and live.exists()


@needs_posix
def test_a_file_the_ship_created_has_no_backup_and_is_removed_but_an_existing_one_without_a_backup_is_not(tmp_path):
    made, kept = tmp_path / "made", tmp_path / "kept"
    made.write_text("x")
    kept.write_text("y")
    rc, out = _bash(rs.script_rollback(SHA, [("a", str(made), "755"), ("b", str(kept), "755")], "20200101", created={str(made)}), os.environ)
    assert not made.exists() and kept.exists() and "REMOVED %s" % made in out and "NOBACKUP %s" % kept in out
    assert _bash(rs.script_rollback(SHA, [], "tomorrow"), os.environ)[0] == 1                      # a date that is not a date refuses


# ---- G1 (toolchain packs design 2026-10-25): a baked file is installed by the ship -----------------------------------------------------

SK, SK_LIVE = DS + "serverkit-mcp/server.py", "/opt/stacks/serverkit-mcp/server.py"


class BakedTr(ScriptedTr):
    """ScriptedTr plus CT 109's `baked-files sync` (`fail` key `sync`: its return code)."""

    def run(self, host, script, stdin=None, timeout=0):
        if "baked-files sync" in script:
            self.ran.append((host, script))
            return self.fail.get("sync", 0), "rebuilt serverkit-mcp\n"
        return ScriptedTr.run(self, host, script, stdin, timeout)


def _baked(context, container):
    return [{"stack": "serverkit-mcp", "service": "serverkit-mcp", "file": "server.py", "container_path": "/app/server.py",
             "context_md5": rs.md5_of(context), "container_md5": rs.md5_of(container)}]


def _baked_ship(monkeypatch, tmp_path, tr, checks):
    git = ShipGit([("M", SK)], {(BASE_SHA, SK): OLD, (NEW_SHA, SK): NEW})
    return ship(monkeypatch, tmp_path, tr=tr, git=git, baked=lambda tr_, stacks: {s: next(checks) for s in stacks})


def test_the_ship_writes_a_baked_file_into_its_build_context_then_syncs_and_verifies_the_container(monkeypatch, capsys, tmp_path):
    rc, tr = _baked_ship(monkeypatch, tmp_path, BakedTr(), iter([_baked(OLD, OLD), _baked(NEW, NEW)]))
    out = capsys.readouterr().out
    scripts = [s for _h, s in tr.ran]
    write = next(i for i, s in enumerate(scripts) if "w() {" in s)
    sync = next(i for i, s in enumerate(scripts) if "baked-files sync --stack serverkit-mcp" in s)
    assert rc == 0 and write < sync, out
    assert SK_LIVE in scripts[write] and ("109", scripts[sync]) in tr.ran
    assert "OK (in the container)" in out and "MISMATCH" not in out


def test_a_baked_sync_that_fails_fails_the_ship(monkeypatch, capsys, tmp_path):
    rc, tr = _baked_ship(monkeypatch, tmp_path, BakedTr(sync=2), iter([_baked(OLD, OLD)]))
    out = capsys.readouterr().out
    assert rc == j.WRITE_FAILED and "baked-files sync --stack serverkit-mcp: rc=2" in out and "SHIP FAILED" in out
