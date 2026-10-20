"""The gateway reads ONE registry, the copy the install scripts put in /etc/litellm, and nothing overwrites it from a stale
checkout (rig-host-2026-10-05-the-registry-carry-reverts-every-edit-made-on-the-gateway).

Measured 2026-10-05: provider-request-carry pushed the owner's MEGA checkout's docs/providers-registry.json (a file of
2026-10-03) over /etc/litellm/providers-registry.json every two minutes, undoing every install that edited it. The carry no
longer moves the registry; litellm-usage-push carries the gateway's installed copy to the panel, and the panel reads that."""
import os
import re

import conftest

HOST = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts")


def _read(name):
    with open(os.path.join(HOST, name), encoding="utf-8") as handle:
        return handle.read()


def _code(text):
    """The script without its comment lines."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def test_the_request_carry_no_longer_pushes_a_registry_to_the_gateway():
    code = _code(_read("provider-request-carry"))
    assert "providers-registry" not in code, "the carry must not move the registry in any direction"
    assert "/etc/litellm/providers-registry.json" not in code


def test_the_usage_push_carries_the_gateways_own_registry_to_the_panel():
    code = _code(_read("litellm-usage-push"))
    loop = re.search(r"for f in ([^;]*); do", code)
    assert loop and "providers-registry.json" in loop.group(1).split()
    assert "pct pull \"$SRC_CT\" \"/etc/litellm/$f\"" in code      # pulled from the gateway, pushed into the mirror


def test_the_panel_reads_the_carried_copy_and_falls_back_to_the_checkout():
    text = _read("review-server")
    line = next(l for l in text.splitlines() if l.startswith("REGISTRY_FILE ="))
    assert "_CARRIED_REGISTRY" in line and "docs" in line


def test_the_two_repo_copies_stay_identical():
    a = os.path.join(conftest.REPO_ROOT, "docs", "providers-registry.json")
    b = os.path.join(conftest.REPO_ROOT, "core", "litellm", "providers-registry.json")
    with open(a, "rb") as first, open(b, "rb") as second:
        assert first.read() == second.read()
