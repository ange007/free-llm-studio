"""The core's tools write through filestore and a provider is listed through its sign-in (free-llm-core-2026-11-10-the-core-tools-write-through-filestore).

The proof is the core's own plain script, `core/tests/core-writes-through-filestore.py`: no flock / replace / mkstemp left in the tools, a held lock answering
"another pass is running", a torn write leaving the old file, `provider-discover` taking the account path from the registry's `adapter.signin.listing`, and the
wizard's words from the registry. Run it on CT 109 (`rig/slot-test`). The registry copy in docs/ is the pinned core's.
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_the_pinned_core_writes_through_filestore():
    script = os.path.join(ROOT, "core", "tests", "core-writes-through-filestore.py")
    assert os.path.isfile(script), "the pinned core has no tests/core-writes-through-filestore.py"
    done = subprocess.run([sys.executable, script], capture_output=True, text=True, timeout=300, cwd=ROOT)
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    assert "all ok" in done.stdout


def test_the_docs_copy_of_the_registry_is_the_pinned_one():
    with open(os.path.join(ROOT, "core", "litellm", "providers-registry.json"), "rb") as pinned, \
            open(os.path.join(ROOT, "docs", "providers-registry.json"), "rb") as docs:
        assert pinned.read() == docs.read()
    registry = json.load(open(os.path.join(ROOT, "docs", "providers-registry.json"), encoding="utf-8"))
    assert not [item["id"] for item in registry["providers"] if "discover" in item]
