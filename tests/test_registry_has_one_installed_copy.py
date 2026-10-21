"""The gateway reads ONE registry, the copy the install scripts put in /etc/litellm, and nothing overwrites it from a stale
checkout (rig-host-2026-10-05-the-registry-carry-reverts-every-edit-made-on-the-gateway).

Measured 2026-10-05: provider-request-carry pushed the owner's MEGA checkout's docs/providers-registry.json (a file of
2026-10-03) over /etc/litellm/providers-registry.json every two minutes, undoing every install that edited it. The carry no
longer moves the registry; litellm-usage-push carries the gateway's MERGED copy (provider_map.publish: shipped + overlay + hash) to the panel, and the panel reads that."""
import ast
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


def test_the_usage_push_carries_the_gateways_merged_registry_to_the_panel():
    code = _code(_read("litellm-usage-push"))
    loop = re.search(r"for f in ([^;]*); do", code)
    assert loop and "providers-registry.merged.json" in loop.group(1).split()
    assert "providers-registry.json" not in loop.group(1).split(), "the shipped copy is not what the panel reads"
    assert "pct pull \"$SRC_CT\" \"/etc/litellm/$f\"" in code      # pulled from the gateway, pushed into the mirror


def test_the_panel_reads_the_carried_merged_copy_and_nothing_else():
    text = _read("review-server")
    line = next(l for l in text.splitlines() if l.startswith("REGISTRY_FILE ="))
    assert line.split("#")[0].strip() == 'REGISTRY_FILE = os.path.join(MIRROR, "providers-registry.merged.json")', "no docs/ fallback, no second copy"
    with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "panel", "carried_registry.py"), encoding="utf-8") as handle:
        assert 'NAME = "providers-registry.merged.json"' in handle.read(), "the server's name for it is the reader's"


def _code_strings(path):
    """Every string constant of a python file that is code, not a docstring."""
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    docs = {id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body
            and isinstance(node.body[0], ast.Expr) and isinstance(getattr(node.body[0], "value", None), ast.Constant)}
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def test_nothing_in_the_panel_reads_another_registry_file():
    """The merged registry is the one the panel reads (rigcore.panel.carried_registry names it once, review-server names the same file once): no other
    file of a registry - the shipped copy, docs/providers-registry.json, a `.local` overlay - is named in the code of the panel server or of any rigcore panel module."""
    panel = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "panel")
    files = [os.path.join(panel, name) for name in sorted(os.listdir(panel)) if name.endswith(".py")]
    files.append(os.path.join(HOST, "review-server"))
    found = {os.path.basename(path): [s for s in _code_strings(path) if "providers-registry" in s] for path in files}
    named = {name: strings for name, strings in found.items() if strings}
    assert named == {"carried_registry.py": ["providers-registry.merged.json"], "review-server": ["providers-registry.merged.json"]}, named


def test_the_dispatcher_reads_the_same_carried_copy():
    code = _code(_read("rig-autodispatch"))
    assert 'os.path.join(os.path.dirname(ROUTER_CONFIG), "providers-registry.merged.json")' in code
    # TEMPORARY rollout fallback (removed with core C11): the old carried copy, read only when the merged one is not carried yet
    assert code.count('"providers-registry.json"') == 1 and "_OLD_MIRROR_REGISTRY" in code
    assert code.index("if os.path.isfile(_MIRROR_REGISTRY):") < code.index("elif os.path.isfile(_OLD_MIRROR_REGISTRY):"), "the merged copy first"


def test_the_two_repo_copies_stay_identical():
    a = os.path.join(conftest.REPO_ROOT, "docs", "providers-registry.json")
    b = os.path.join(conftest.REPO_ROOT, "core", "litellm", "providers-registry.json")
    with open(a, "rb") as first, open(b, "rb") as second:
        assert first.read() == second.read()
