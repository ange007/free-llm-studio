"""A room's test suite (sk-run heavy_guard -s) takes one of the host's test seats, the same files proj-test's slotenv takes.

2026-11-08: suites took only sk-run's shared lock, so any number ran at once; VM 105 (4 vCPU) sat at load 22 and the timing tests
went red for no fault of the branch. The seats are SLOTENV_HEAVY_JOBS (or half the CPUs) for both tools.
"""
import os
import subprocess
import sys
import textwrap

import pytest

import conftest  # noqa: F401

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SK_RUN = os.path.join(REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-run")
LINUX = pytest.mark.skipif(sys.platform.startswith("win"), reason="runs sk-run's shell functions under bash on Linux")


def _functions():
    text = open(SK_RUN, encoding="utf-8").read()
    return text[text.index('HEAVY_SEAT_DIR="${HEAVY_SEAT_DIR'):text.index("heavy_guard() {")]


def _run(tmp_path, body, jobs="1", wait="0"):
    conf = tmp_path / "slotenv.conf"
    conf.write_text("SLOTENV_HEAVY_JOBS=%s\n" % jobs)
    script = textwrap.dedent("""
        set -u
        HEAVY_SEAT_DIR=%s; SLOTENV_CONF=%s; HEAVY_SEAT_WAIT_S=%s
        deny() { echo "DENIED: $*"; exit 2; }
        log() { echo "LOG: $*"; }
        %s
        %s
    """) % (tmp_path / "seats", conf, wait, _functions(), body)
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)


@LINUX
def test_a_suite_waits_for_a_seat_and_is_refused_when_none_frees(tmp_path):
    (tmp_path / "seats").mkdir()
    holder = subprocess.Popen(["bash", "-c", "exec 5>%s/heavy.0.lock; flock 5; sleep 30" % (tmp_path / "seats")])
    try:
        for _ in range(50):
            probe = subprocess.run(["bash", "-c", "exec 5>%s/heavy.0.lock; flock -n 5" % (tmp_path / "seats")])
            if probe.returncode != 0:
                break
        out = _run(tmp_path, "heavy_seat; echo GOT")
        assert out.returncode == 2 and "all 1 test seats" in out.stdout and "GOT" not in out.stdout, out.stdout + out.stderr
    finally:
        holder.kill()
    out = _run(tmp_path, "heavy_seat; echo GOT")
    assert out.returncode == 0 and "GOT" in out.stdout and "heavy seat 1 of 1" in out.stdout, out.stdout + out.stderr


@LINUX
def test_auto_is_half_the_cpus_and_a_number_is_taken_as_is(tmp_path):
    out = _run(tmp_path, "heavy_seats", jobs="auto")
    assert out.stdout.strip() == str(max(1, (os.cpu_count() or 2) // 2))
    assert _run(tmp_path, "heavy_seats", jobs="3").stdout.strip() == "3"
    assert _run(tmp_path, "heavy_seats", jobs="junk").stdout.strip() == "1"


def test_slotenv_counts_the_same_seats():
    sys.path.insert(0, os.path.join(REPO_ROOT, "devtools-stacks", "app-host-scripts"))
    import slotenv
    old = slotenv.conf
    try:
        slotenv.conf = lambda key: "auto" if key == "SLOTENV_HEAVY_JOBS" else old(key)
        assert slotenv.heavy_jobs() == max(1, (os.cpu_count() or 2) // 2)
        slotenv.conf = lambda key: "3" if key == "SLOTENV_HEAVY_JOBS" else old(key)
        assert slotenv.heavy_jobs() == 3
    finally:
        slotenv.conf = old
