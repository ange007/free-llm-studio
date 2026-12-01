"""rig-tests-2026-10-19-a-test-worker-grows-to-two-gigabytes: every xdist worker imports every test module before it runs a test, so what
collecting the whole tree costs is paid three times at once on CT 109 (a 5 GB cap for the whole run). Measured 2026-10-19: ~150 MB. A test
module that loads a script or builds a table at import (instead of in a fixture) shows here first, long before a full run stalls at memory.high.

The bound is generous (2x what it was); the peak is read off the process's own /proc by tests/suitehealth.py, so the test is Linux only.
"""
import os
import subprocess
import sys

import pytest

import conftest

COLLECTION_PEAK_MB = 300


@pytest.mark.skipif(not os.path.exists("/proc/self/status"), reason="the peak RSS is read from /proc")
def test_collecting_the_whole_tree_stays_under_the_bound(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    env["TMPDIR"] = str(tmp_path)
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "-p", "no:xdist", "-p", "no:testmon",
         "--ignore=tests/tier2", "--ignore=tests/tier3", "--ignore=tests/mutation", "--ignore=tests/two-version",
         "--worker-rss-limit-mb=%d" % COLLECTION_PEAK_MB, "tests"],
        cwd=conftest.REPO_ROOT, env=env, capture_output=True, text=True, timeout=600)
    peak = [line for line in done.stdout.splitlines() if line.startswith("worker peak RSS")]
    assert peak, "the run printed no peak:\n%s\n%s" % (done.stdout[-1500:], done.stderr[-1500:])
    assert done.returncode == 0, "collecting the suite peaked over %d MB (%s):\n%s" % (COLLECTION_PEAK_MB, peak[0], done.stdout[-1500:])
