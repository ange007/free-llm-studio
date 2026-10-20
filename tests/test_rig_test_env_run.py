"""Tier 1: `rig-test-env run` - the gate every suite run in a 109 slot goes through (2026-10-07: three pytest runs of
~2.5 GB each and a hung restic filled the 12 GB container; the "at most 2 at a time" rule lived only in agent briefs).

What is held here: the counting semaphore (N=2 admits two, the third waits and then refuses naming the holders), a slot
released on every exit path, memory admission, the memory-cap argument, a timeout that kills a grandchild, and that no
restic call in the backup-cycle tests can run without a timeout.
"""
import ast
import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import time

import pytest

import conftest

TOOL = conftest.REPO_ROOT + "/devtools-stacks/app-host-scripts/rig-test-env"
GiB = 1024 ** 3


@pytest.fixture
def rte(tmp_path, monkeypatch):
    mod = conftest._load_module_from_path(TOOL, "rig_test_env", {})
    monkeypatch.setattr(mod, "GATE_DIR", str(tmp_path / "gate"))
    monkeypatch.setenv("RIG_TEST_MAX_PARALLEL", "2")
    return mod


def gate(rte, n=2):
    return rte.Gate(rte.GATE_DIR, n)


def test_two_runs_are_admitted_and_the_third_waits_then_refuses_naming_the_holders(rte):
    a, b, c = gate(rte), gate(rte), gate(rte)
    a.acquire("slot alpha", wait=1)
    b.acquire("slot beta", wait=1)
    t0 = time.time()
    with pytest.raises(TimeoutError) as err:
        c.acquire("slot gamma", wait=0.6, poll=0.1)
    assert time.time() - t0 >= 0.5                          # it waited, it did not refuse at once
    text = str(err.value)
    assert "all 2 run slots busy" in text and "slot alpha" in text and "slot beta" in text and "started" in text
    a.release()                                             # a slot frees: the waiter gets in
    c.acquire("slot gamma", wait=1, poll=0.1)
    assert sorted(h["who"] for h in gate(rte).holders()) == ["slot beta", "slot gamma"]


def test_the_limit_comes_from_rig_conf_and_defaults_to_two(rte, monkeypatch):
    monkeypatch.delenv("RIG_TEST_MAX_PARALLEL")
    assert rte.max_parallel() == 2
    monkeypatch.setenv("RIG_TEST_MAX_PARALLEL", "1")
    assert rte.max_parallel() == 1
    monkeypatch.setenv("RIG_TEST_MAX_PARALLEL", "nonsense")
    assert rte.max_parallel() == 2
    monkeypatch.setenv("RIG_TEST_MAX_PARALLEL", "0")
    assert rte.max_parallel() == 1                          # never zero: that would be a gate nothing passes


def test_a_dead_holder_frees_its_slot_without_any_cleanup(rte):
    holder = subprocess.Popen([sys.executable, "-c",
                               "import sys,time; sys.argv=['x']; "
                               "import fcntl,os; os.makedirs(%r, exist_ok=True); "
                               "fd=os.open(%r, os.O_CREAT|os.O_RDWR); fcntl.flock(fd, fcntl.LOCK_EX); print('held', flush=True); time.sleep(60)"
                               % (rte.GATE_DIR, os.path.join(rte.GATE_DIR, "run-0.lock"))], stdout=subprocess.PIPE)
    try:
        assert holder.stdout.readline().strip() == b"held"
        g = gate(rte, 1)
        with pytest.raises(TimeoutError):
            g.acquire("slot x", wait=0.3, poll=0.1)
        holder.kill()                                       # kill -9: no finally block runs
        holder.wait()
        g.acquire("slot x", wait=2, poll=0.1)
    finally:
        holder.kill()
        holder.stdout.close()


def test_memory_admission_waits_for_the_cap_and_does_not_sit_on_a_run_slot(rte):
    g = gate(rte)
    with pytest.raises(TimeoutError) as err:
        g.acquire("slot m", need_bytes=3 * GiB, wait=0.4, poll=0.1, available=lambda: 1 * GiB)
    assert "only 1.0G of memory free" in str(err.value) and "capped at 3.0G" in str(err.value)
    assert g.holders() == [] and g.fd is None               # nothing stayed taken while it waited
    g.acquire("slot m", need_bytes=3 * GiB, wait=1, poll=0.1, available=lambda: 4 * GiB)
    assert [h["who"] for h in g.holders()] == ["slot m"]
    unknown = gate(rte)
    unknown.acquire("slot u", need_bytes=3 * GiB, wait=1, available=lambda: None)   # no reading: never a refusal


def test_memory_available_is_the_smaller_of_meminfo_and_the_cgroup_headroom(tmp_path, rte):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal: 12582912 kB\nMemAvailable:    5000000 kB\n")
    cg = tmp_path / "cg"
    cg.mkdir()
    assert rte.memory_available(str(cg), str(meminfo)) == 5000000 * 1024        # max=missing: meminfo alone
    (cg / "memory.max").write_text("max\n")
    assert rte.memory_available(str(cg), str(meminfo)) == 5000000 * 1024
    (cg / "memory.max").write_text("%d\n" % (12 * GiB))
    (cg / "memory.current").write_text("%d\n" % (10 * GiB))
    assert rte.memory_available(str(cg), str(meminfo)) == 2 * GiB                # headroom is the tighter one
    assert rte.memory_available(str(tmp_path / "none"), str(tmp_path / "none")) is None


@pytest.mark.parametrize("text,want", [("3G", 3 * GiB), ("3g", 3 * GiB), ("512M", 512 * 1024 ** 2), ("1024K", 1024 ** 2),
                                       ("2GiB", 2 * GiB), ("1073741824", GiB), (" 4G ", 4 * GiB)])
def test_the_memory_cap_argument_is_parsed_to_bytes(rte, text, want):
    assert rte.parse_size(text) == want


@pytest.mark.parametrize("text", ["", "G", "3X", "-3G", "1.5G", "lots", "100", "512K"])
def test_a_bad_or_absurdly_small_memory_cap_is_refused(rte, text):
    with pytest.raises(ValueError):
        rte.parse_size(text)


def test_run_main_refuses_a_bad_cap_or_timeout_before_taking_anything(rte, capsys):
    assert rte.run_main(["--slot", "x", "--memory-max", "lots", "--", "tests"]) == 2
    assert rte.run_main(["--slot", "x", "--timeout", "0", "--", "tests"]) == 2
    assert "not a size" in capsys.readouterr().err
    assert not os.path.exists(rte.GATE_DIR)


def test_a_slot_that_was_never_loaded_is_refused_before_the_gate(rte, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(rte.slotenv, "slot_dir", lambda project, key: str(tmp_path / "no-such-slot"))
    assert rte.run_main(["--slot", "ghost"]) == 3
    assert "no slot 'ghost'" in capsys.readouterr().err
    assert not os.path.exists(rte.GATE_DIR)


@pytest.fixture
def fake_slot(rte, tmp_path, monkeypatch):
    slot = tmp_path / "slot"
    slot.mkdir()
    monkeypatch.setattr(rte.slotenv, "slot_dir", lambda project, key: str(slot))
    monkeypatch.setattr(rte.slotenv, "slot_lock", lambda *a, **k: contextlib.nullcontext())
    monkeypatch.setattr(rte.slotenv, "write_meta", lambda *a, **k: None)
    monkeypatch.setattr(rte, "_cache_env", lambda d: dict(os.environ, UV_BIN="uv"))
    monkeypatch.setattr(rte, "memory_available", lambda *a: 64 * GiB)    # the host's real free memory is not under test here
    return slot


def _free_both(rte):
    g1, g2 = gate(rte), gate(rte)
    g1.acquire("a", wait=0.2)
    g2.acquire("b", wait=0.2)            # raises if the failed run left a slot taken
    g1.release()
    g2.release()


def test_the_run_slot_is_released_when_the_run_raises(rte, fake_slot, monkeypatch):
    def boom(*a, **k):
        raise OSError("uv is not there")
    monkeypatch.setattr(rte, "run_confined", boom)
    with pytest.raises(OSError):
        rte.run_suite("k", [], 3 * GiB, 60, 5)
    _free_both(rte)


def test_the_run_slot_is_released_after_a_failed_a_killed_and_a_passed_run(rte, fake_slot, monkeypatch, capsys):
    got = {}

    def fake(argv, cwd, env, out, memory_max, timeout, unit="x"):
        got["argv"], got["memory"], got["timeout"] = argv, memory_max, timeout
        out.write(b"x" * 9000 + b"\n== 1 failed, 3 passed ==\n")
        return got["result"]

    monkeypatch.setattr(rte, "run_confined", fake)
    for result, rc, word in [((1, "ok"), 1, "FAILED"), ((-9, "memory"), 137, "KILLED BY MEMORY CAP"),
                             ((-9, "timeout"), 124, "TIMEOUT"), ((0, "ok"), 0, "PASSED")]:
        got["result"] = result
        assert rte.run_suite("k", ["tests/x.py", "-q"], 3 * GiB, 60, 5) == rc
        out = capsys.readouterr().out
        assert word in out and "--- rig-test-env run slot=k" in out
        assert "== 1 failed, 3 passed ==" in out and len(out) < 6400          # the tail, not the whole log
        _free_both(rte)
    assert got["argv"][1:] == ["run", "--with", "pytest", "--with", "pyyaml", "--with", "requests", "--",
                               "python", "-m", "pytest", "tests/x.py", "-q"]
    assert got["memory"] == 3 * GiB and got["timeout"] == 60


def test_no_pytest_args_means_the_usual_whole_suite(rte, fake_slot, monkeypatch):
    seen = {}

    def fake(argv, *a, **k):
        seen["argv"] = argv
        return 0, "ok"
    monkeypatch.setattr(rte, "run_confined", fake)
    assert rte.run_suite("k", [], GiB, 60, 5) == 0
    assert seen["argv"][-6:] == ["tests", "-q", "-rf", "-p", "no:cacheprovider", "--ignore=tests/tier3"]


def test_a_run_that_cannot_get_a_slot_exits_4_without_starting_anything(rte, fake_slot, monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(rte, "run_confined", lambda *a, **k: ran.append(1) or (0, "ok"))
    held = [gate(rte), gate(rte)]
    held[0].acquire("one", wait=1)
    held[1].acquire("two", wait=1)
    assert rte.run_main(["--slot", "k", "--wait", "1", "--", "tests"]) == rte.RC_BUSY
    assert ran == [] and "all 2 run slots busy" in capsys.readouterr().err


def _alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        return open("/proc/%d/stat" % pid).read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def _gone_within(pid, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if not _alive(pid):
            return True
        time.sleep(0.1)
    return False


def _grandchild_run(rte, tmp_path, timeout):
    pidfile = tmp_path / "grandchild.pid"
    with tempfile.TemporaryFile() as out:
        t0 = time.time()
        result = rte.run_confined(["sh", "-c", "sleep 300 & echo $! > %s; wait" % pidfile], str(tmp_path), dict(os.environ), out,
                                  GiB, timeout, unit="rig-test-unit-%d" % os.getpid())
    return result, time.time() - t0, int(pidfile.read_text())


def test_a_timeout_kills_the_whole_tree_including_a_grandchild(rte, tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_TEST_ENV_NO_SYSTEMD", "1")
    (rc, state), took, pid = _grandchild_run(rte, tmp_path, 1.5)
    assert state == "timeout" and rc != 0 and 1.4 <= took < 15
    assert _gone_within(pid), "the grandchild `sleep 300` outlived the timeout"


def _systemd_scope_works():
    if not shutil.which("systemd-run") or not os.path.isdir("/run/systemd/system") or os.geteuid() != 0:
        return False
    return subprocess.run(["systemd-run", "--scope", "--quiet", "--collect", "-p", "MemoryMax=64M", "true"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


@pytest.mark.skipif(not _systemd_scope_works(), reason="no usable systemd-run here (the fallback test above covers the kill)")
def test_a_timeout_kills_the_whole_scope_including_a_grandchild_under_systemd(rte, tmp_path, monkeypatch):
    monkeypatch.delenv("RIG_TEST_ENV_NO_SYSTEMD", raising=False)
    (rc, state), took, pid = _grandchild_run(rte, tmp_path, 1.5)
    assert state == "timeout" and 1.4 <= took < 20
    assert _gone_within(pid), "the grandchild `sleep 300` outlived the scope kill"


def test_a_run_over_its_memory_cap_is_killed_and_reported_as_memory(rte, tmp_path, monkeypatch):
    if _systemd_scope_works():
        pytest.skip("under systemd the kernel enforces the cap; the polled fallback is what this exercises")
    monkeypatch.setenv("RIG_TEST_ENV_NO_SYSTEMD", "1")
    with tempfile.TemporaryFile() as out:
        rc, state = rte.run_confined([sys.executable, "-c", "import time; x = b'x' * (200 << 20); time.sleep(60)"],
                                     str(tmp_path), dict(os.environ), out, 64 * 1024 ** 2, 60)
    assert state == "memory"


def test_the_ordinary_run_returns_the_command_exit_status(rte, tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_TEST_ENV_NO_SYSTEMD", "1")
    with tempfile.TemporaryFile() as out:
        assert rte.run_confined(["sh", "-c", "echo hi; exit 3"], str(tmp_path), dict(os.environ), out, GiB, 30) == (3, "ok")
        out.seek(0)
        assert out.read() == b"hi\n"


def test_every_restic_call_in_the_backup_cycle_tests_has_a_timeout():
    """A restic that hangs in D state under memory pressure must fail one test, not hold the run (and its memory) for
    hours: each subprocess.run in that file needs a timeout, and the tool's own restic() is wrapped by the fixture."""
    path = conftest.REPO_ROOT + "/tests/test_rig_backup_cycle.py"
    source = open(path).read()
    bad = []
    for node in ast.walk(ast.parse(source)):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "run"
                and getattr(node.func.value, "id", "") == "subprocess"
                and not any(k.arg == "timeout" for k in node.keywords)):
            bad.append(node.lineno)
    assert bad == [], "subprocess.run without timeout in test_rig_backup_cycle.py at lines %s" % bad
    assert "RESTIC_TIMEOUT" in source and "mod.restic = lambda" in source
