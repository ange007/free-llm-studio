"""Every embedded agent of rig-update resolves every global name it uses, as the guest receives it (`agent_source`).

2026-11-25: DEVTOOLS' `compose_up` called `bridge_stack()`, which only the hypervisor side imports (rigguests); inside CT 109 it was a
NameError, so `rig-update canvas` and `rig-update image` failed at apply (and their rollback at restore) for a month unnoticed."""
import ast
import builtins
import os

import conftest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RIG_UPDATE = ROOT + "/devtools-stacks/host-scripts/rig-update"
AGENTS = ("GATEWAY", "DEVTOOLS", "OLLAMA", "APT")


def _ru():
    return conftest._load_module_from_path(RIG_UPDATE, "rig_update_agents_names", {})


def _unresolved(source):
    """Names loaded anywhere in `source` that are neither defined at its top level, imported, assigned, a parameter/local of the
    function they sit in, nor a builtin. Coarse on purpose: any name bound anywhere in the module counts as bound."""
    tree = ast.parse(source)
    bound = set(dir(builtins))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bound.add(node.id)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bound.add((alias.asname or alias.name).split(".")[0])
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound.add(node.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            bound.update(node.names)
    loaded = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    return sorted(loaded - bound)


def test_every_embedded_agent_resolves_its_names():
    ru = _ru()
    for name in AGENTS:
        source = ru.agent_source(getattr(ru, name))
        assert _unresolved(source) == [], "rig-update %s agent uses undefined names: %s" % (name, _unresolved(source))


def test_the_guest_gets_the_hypervisors_bridge_stack():
    ru = _ru()
    ns = {"__name__": "rig_update_agent"}
    exec(compile(ru.agent_source(ru.DEVTOOLS), "rig-update-devtools-agent", "exec"), ns)
    assert ns["bridge_stack"]() == ru.bridge_stack()


def test_the_name_check_catches_the_2026_11_25_bug():
    ru = _ru()
    assert "bridge_stack" in _unresolved(ru.COMMON + ru.DEVTOOLS), "without agent_source the DEVTOOLS agent misses bridge_stack"
