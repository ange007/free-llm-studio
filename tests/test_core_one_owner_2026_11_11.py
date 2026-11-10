"""The last "decided in more than one place" items (owner, 2026-11-11): their proof is the core's own plain scripts, run on the pinned core.

`core/tests/lane-pools-published.py` holds that guard.json `lane_roles.pools` / `lanes` IS the core's `lane_roles`, that guard.json `lane_order` and usage.json
`lead.queue` are the written order, that the paid switch has one reading (`lane_policy.paid_accounts`) and that `providers-state.json` publishes a money
ceiling's reset; `core/tests/store-keys-identity.py` that latency and cache share read the store key alone. The rig's readers of these documents are named in
docs/OPERATOR.md ("Lane pools, the written lane order and a money ceiling's reset are the core's, published"). Run it on CT 109 (`rig/slot-test`).
"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.parametrize("name", ["lane-pools-published.py", "store-keys-identity.py", "lane-floors-published.py"])
def test_the_pinned_core_holds_its_one_owner(name):
    script = os.path.join(ROOT, "core", "tests", name)
    assert os.path.isfile(script), "the pinned core has no tests/%s" % name
    done = subprocess.run([sys.executable, script], capture_output=True, text=True, timeout=300, cwd=ROOT)
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]


def test_the_rig_doc_names_what_the_rig_reads():
    text = open(os.path.join(ROOT, "docs", "OPERATOR.md"), encoding="utf-8").read()
    for name in ("lane_roles.pools", "lane_order", "money_ceiling", "lead.queue"):
        assert name in text, name
