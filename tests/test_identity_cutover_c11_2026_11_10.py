"""Identity cutover C11 (docs/TASKS/proposed/free-llm-2026-10-27-finish-the-identity-cutover-c6-to-c8c.md): the `owns_bare_prefix` flag and the
`GENERIC_PREFIX` literal are gone from the core; `host_owner` is the one flag, and which prefix words name no provider is the registry's
`endpoint.generic_prefixes` (plus a word two entries share). The pinned core's own scripts prove the identity answers did not move."""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, "core")


@pytest.mark.parametrize("name", ["identity-corpus.py", "view-endpoint.py", "identity-shadow.py", "bench-key.py", "spend-row-identity.py"])
def test_the_pinned_cores_identity_scripts_pass(name):
    done = subprocess.run([sys.executable, os.path.join(CORE, "tests", name)], capture_output=True, text=True, timeout=300, cwd=CORE)
    assert done.returncode == 0, (done.stdout + done.stderr)[-4000:]


def test_no_core_file_reads_or_carries_the_retired_flag():
    with open(os.path.join(CORE, "litellm", "providers-registry.json"), encoding="utf-8") as fh:
        registry = json.load(fh)
    assert not [e["id"] for e in registry["providers"] if "owns_bare_prefix" in e]
    assert len([e for e in registry["providers"] if e.get("host_owner")]) == 1
    for rel in ("lib/identity.py", "litellm/provider_map.py"):
        with open(os.path.join(CORE, rel), encoding="utf-8") as fh:
            assert "owns_bare_prefix" not in fh.read(), rel
