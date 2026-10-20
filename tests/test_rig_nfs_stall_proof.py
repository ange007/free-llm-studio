# -*- coding: utf-8 -*-
"""rig-host-2026-09-27-rooms-run-their-tests-on-a-soft-nfs-mount-that-stalls: the 7-day proof is computed, not hand-counted.

The hypervisor script's logic against a fake journal and a fake state directory (nothing reads a host), and the rows rig-ship
ships it with.
"""
import importlib.machinery
import importlib.util
import os
import time

import pytest

import conftest

ROOT = conftest.REPO_ROOT
SCRIPT = os.path.join(ROOT, "devtools-stacks", "host-scripts", "rig-nfs-stall-proof")
DAY = 86400


@pytest.fixture
def proof(tmp_path, monkeypatch):
    for key in ("RIG_NFS_STALL_DIR", "RIG_CONF"):
        monkeypatch.delenv(key, raising=False)
    mod = conftest._load_module_from_path(SCRIPT, "rig_nfs_stall_proof", {})
    mod.STATE_DIR = str(tmp_path)
    return mod


def _line(epoch, text="not responding, timed out", server="192.168.1.247"):
    return "%.6f serv1 kernel: nfs: server %s %s" % (epoch, server, text)


NOW = time.mktime(time.strptime("2026-10-19 12:00:00", "%Y-%m-%d %H:%M:%S"))


def test_parse_kernel_counts_stalls_and_ok_lines_and_ignores_the_rest(proof):
    text = "\n".join([_line(NOW - 3 * DAY), _line(NOW - 2 * DAY, "OK"), _line(NOW - DAY, server="10.0.0.9"),
                      "%.6f serv1 kernel: something else entirely" % (NOW - 5 * DAY), "-- No entries --"])
    first, stalls, ok = proof.parse_kernel(text)
    assert first == pytest.approx(NOW - 3 * DAY) and ok == 1
    assert [s for _e, s in stalls] == ["192.168.1.247", "10.0.0.9"]


def test_per_day_buckets_by_local_day_and_server(proof):
    days = proof.per_day([(NOW, "a"), (NOW + 60, "a"), (NOW + 60, "b"), (NOW - DAY, "a")])
    assert days[("2026-10-19", "a")] == 2 and days[("2026-10-19", "b")] == 1 and days[("2026-10-18", "a")] == 1


def test_lever_summary_names_only_the_options_that_are_levers(proof):
    opts = "rw,noatime,vers=3,rsize=1048576,soft,proto=tcp,timeo=150,retrans=3,sec=sys,local_lock=none"
    assert proof.lever_summary(opts) == "vers=3,soft,timeo=150,retrans=3"
    assert proof.lever_summary("rw,hard,vers=4.2") == "vers=4.2,hard"


def test_verdict_is_not_proven_while_a_stall_is_inside_the_window(proof):
    first = NOW - 30 * DAY
    code, msg = proof.verdict(NOW, first, [(NOW - 5 * DAY, "s")], {}, 7)
    assert code == 1 and msg.startswith("NOT PROVEN") and "1 'not responding'" in msg


def test_verdict_is_proven_when_the_last_stall_is_older_than_the_window(proof):
    code, msg = proof.verdict(NOW, NOW - 30 * DAY, [(NOW - 8 * DAY, "s")], {}, 7)
    assert code == 0 and msg.startswith("PROVEN") and "8.0 days ago" in msg


def test_verdict_needs_history_as_long_as_the_window(proof):
    code, msg = proof.verdict(NOW, NOW - 3 * DAY, [], {}, 7)
    assert code == 2 and "NOT ENOUGH HISTORY" in msg
    assert proof.verdict(NOW, None, [], {}, 7)[0] == 2                         # no record at all is not a proof


def test_a_saved_day_counts_after_the_journal_has_rolled_past_it(proof):
    first = NOW - 5 * DAY                                                       # the journal now starts 5 days back
    saved = {((time.strftime("%Y-%m-%d", time.localtime(NOW - 6 * DAY))), "s"): 4,
             (time.strftime("%Y-%m-%d", time.localtime(NOW - 20 * DAY)), "s"): 9}
    code, msg = proof.verdict(NOW, first, [], saved, 7)
    assert code == 1 and "1 'not responding'" in msg                           # the 6-day-old saved day is in the window; the 20-day one is not
    code, _msg = proof.verdict(NOW, first, [], {k: v for k, v in saved.items() if v == 9}, 7)
    assert code == 0                                                           # the old day alone is older than the window, history reaches back 20 days


def test_a_saved_day_the_journal_still_covers_is_not_counted_twice(proof):
    day = time.strftime("%Y-%m-%d", time.localtime(NOW - 2 * DAY))
    code, msg = proof.verdict(NOW, NOW - 30 * DAY, [(NOW - 2 * DAY, "s")], {(day, "s"): 1}, 7)
    assert code == 1 and "1 'not responding'" in msg


def test_record_keeps_the_larger_count_per_day_and_appends_a_sample(proof, monkeypatch, tmp_path):
    day = time.strftime("%Y-%m-%d", time.localtime(NOW - DAY))
    (tmp_path / "days.tsv").write_text("%s\ts\t7\n2026-01-01\ts\t3\n" % day, encoding="utf-8")
    monkeypatch.setattr(proof, "read_journal", lambda: (NOW - 9 * DAY, [(NOW - DAY, "s"), (NOW - DAY, "s")], 0))
    monkeypatch.setattr(proof, "meminfo", lambda: {"SwapTotal": 8192 * 1024, "SwapFree": 1024 * 1024, "MemAvailable": 5000 * 1024,
                                                   "allocstall_normal": 11, "pswpout": 22, "psi_some_avg300": 0.5})
    assert proof.record(now=NOW) == 0
    assert proof.read_days(str(tmp_path / "days.tsv")) == {(day, "s"): 7, ("2026-01-01", "s"): 3}   # 7 saved beats 2 seen; the old row stays
    sample = (tmp_path / "samples.tsv").read_text(encoding="utf-8").strip().split("\t")
    assert sample == [str(int(NOW)), "7168", "8192", "5000", "11", "22", "0.5"]


def test_status_exit_code_follows_the_verdict_and_prints_the_levers(proof, monkeypatch, capsys):
    monkeypatch.setattr(proof, "read_journal", lambda: (NOW - 30 * DAY, [(NOW - 9 * DAY, "s")], 0))
    monkeypatch.setattr(proof, "nfs_mounts", lambda: [("192.168.1.247", "/mnt/pve/mega-domains", "rw,vers=3,soft,timeo=150,retrans=3")])
    monkeypatch.setattr(proof, "meminfo", lambda: {"SwapTotal": 8192 * 1024, "SwapFree": 0, "MemAvailable": 1024 * 1024})
    assert proof.status(7, now=NOW) == 0
    out = capsys.readouterr().out
    assert "vers=3,soft,timeo=150,retrans=3" in out and "swap 8192 of 8192 MB (100%)" in out and "PROVEN" in out
    monkeypatch.setattr(proof, "read_journal", lambda: (NOW - 30 * DAY, [(NOW - DAY, "s")], 0))
    assert proof.status(7, now=NOW) == 1


def test_a_bus_error_in_a_room_fails_the_proof_but_a_stale_handle_does_not(proof, monkeypatch, capsys):
    monkeypatch.setattr(proof, "read_journal", lambda: (NOW - 30 * DAY, [], 0))
    monkeypatch.setattr(proof, "nfs_mounts", lambda: [])
    monkeypatch.setattr(proof, "meminfo", lambda: {})
    monkeypatch.setattr(proof, "room_events", lambda days: (True, {"bus": [], "stale": [("d6eb44ce", "00986", "2026-10-14")]}))
    assert proof.status(7, rooms=True, now=NOW) == 0
    assert "1 'Stale file handle'" in capsys.readouterr().out
    monkeypatch.setattr(proof, "room_events", lambda days: (True, {"bus": [("65c6e7df", "00995", "2026-10-13")], "stale": []}))
    assert proof.status(7, rooms=True, now=NOW) == 1
    assert "NOT PROVEN: a room saw a Bus error" in capsys.readouterr().out
    monkeypatch.setattr(proof, "room_events", lambda days: (False, "pct exec failed"))
    assert proof.status(7, rooms=True, now=NOW) == 2                           # a room scan that cannot run is not a pass


# ---- rig-ship ships it ----

def _ship():
    loader = importlib.machinery.SourceFileLoader("rig_ship_for_nfs_stall", os.path.join(ROOT, "rig", "rig-ship"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _targets(rs, path):
    res = rs.resolve("devtools-stacks/" + path)
    assert res.kind == "files", res
    return sorted((t.host, t.live, t.role) for t in res.targets)


def test_rig_ship_puts_the_script_and_its_units_on_serv1_and_nowhere_else():
    rs = _ship()
    assert _targets(rs, "host-scripts/rig-nfs-stall-proof") == [("serv1", "/usr/local/bin/rig-nfs-stall-proof", "write")]
    for unit in ("rig-nfs-stall-proof.service", "rig-nfs-stall-proof.timer"):
        assert _targets(rs, "systemd/" + unit) == [("serv1", "/etc/systemd/system/" + unit, "write")]


def test_the_service_carries_the_shared_failed_units_hook():
    rs = _ship()
    hooks = [t for t in rs.onfailure_targets() if "rig-nfs-stall-proof" in t.live]
    assert [(t.host, t.live) for t in hooks] == [("serv1", "/etc/systemd/system/rig-nfs-stall-proof.service.d/10-rig-onfailure.conf")]
