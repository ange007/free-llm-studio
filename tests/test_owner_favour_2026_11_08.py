"""The owner's favour (core `litellm/favours.py`, `modelplan/favour.py`, `model-favour`): its proof is the core's own plain script, run on the pinned core.

`core/tests/owner-favour.py` plans a lane with and without a favour, with several favours, with lanes, with the hard checks refusing, with an ended and a
removed one, and drives the CLI; this test runs it and fails with its output when a check does not hold. Run it on CT 109 (`rig/slot-test`).
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_the_pinned_core_holds_the_owners_favour():
    script = os.path.join(ROOT, "core", "tests", "owner-favour.py")
    assert os.path.isfile(script), "the pinned core has no tests/owner-favour.py"
    done = subprocess.run([sys.executable, script], capture_output=True, text=True, timeout=300, cwd=ROOT)
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    assert "owner-favour: all checks hold" in done.stdout


def test_a_favour_is_a_core_file_of_this_rig():
    bound = open(os.path.join(ROOT, "rig", "core-bound.txt"), encoding="utf-8").read().splitlines()
    for name in ("core/litellm/favours.py", "core/litellm/model-favour", "core/litellm/modelplan/favour.py"):
        assert name in bound, name
