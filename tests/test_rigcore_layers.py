"""Enforces the `rigcore` layering and size rules from
`docs/research/2026-09-29-rig-core-module-design.md` sections 3.2 and 7.

Written in step 00, before a single function has moved, so it is proven against an (almost) empty
package - `rigcore/__init__.py` and `rigcore/_legacy.py` only - and never has to be retrofitted once a
later step starts adding real modules. Every check below walks whatever `.py` files exist under
`devtools-stacks/rig-core/rigcore/` at the time it runs, so it keeps applying unchanged as the package
grows.
"""
# slot-test: reads every source file
import ast
import json
import os

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RIGCORE_PKG_ROOT = os.path.join(REPO_ROOT, "devtools-stacks", "rig-core")
RIGCORE_ROOT = os.path.join(RIGCORE_PKG_ROOT, "rigcore")
BRIDGE_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "studio-bridge", "bridge.py")
RATCHET_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rigcore-legacy-ratchet.json")
LEGACY_PANEL_RATCHET_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rigcore-legacy-panel-ratchet.json")

# Section 7: "A module over 1,200 lines is a signal to split it. Over 2,000 lines, this test fails
# unless the module is on its allow-list with a task id." No rigcore module is over either limit yet
# (step 00 moves nothing) - a later step adds its own entry, with the task id that justifies it, in the
# same commit that grows the module past 2,000 lines.
SIZE_ALLOWLIST = {
    # "gate/tests.py": ("rig-core-2026-09-29-step-NN-...", 2200),
}
HARD_LIMIT_LINES = 2000
SOFT_LIMIT_LINES = 1200


def _iter_modules():
    """`(rel_path, full_path)` for every `.py` file under `rigcore/`, `rel_path` rooted at `rigcore/`
    itself (e.g. `"gate/tests.py"`, `"__init__.py"`), forward slashes on every platform."""
    for dirpath, _dirnames, filenames in os.walk(RIGCORE_ROOT):
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, RIGCORE_ROOT).replace(os.sep, "/")
            yield rel, full


def _dotted_module(rel_path):
    """`"gate/tests.py"` -> `"rigcore.gate.tests"`; `"__init__.py"` -> `"rigcore"`."""
    parts = rel_path[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(["rigcore"] + parts) if parts else "rigcore"


def _top_level_package(dotted):
    """`"rigcore.gate.tests"` -> `"gate"`; the bare package `"rigcore"` -> `"rigcore"` (never a real
    layer - `__init__.py` and `_legacy.py` sit outside the LAYERS table on purpose)."""
    parts = dotted.split(".")
    return parts[1] if len(parts) > 1 else parts[0]


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def test_every_module_parses():
    for rel, path in _iter_modules():
        ast.parse(_read(path), filename=path)


def test_imports_point_only_downward():
    """Design section 3.2: a module may import only a module on a strictly lower LAYERS level."""
    import rigcore
    for rel, path in _iter_modules():
        dotted = _dotted_module(rel)
        pkg = _top_level_package(dotted)
        if pkg in ("rigcore", "_legacy", "_legacy_panel", "_legacy_dispatcher"):
            continue  # __init__.py and the three _legacy*.py shims are not layered
        level = rigcore.LAYERS.get(pkg)
        assert level is not None, (
            "%s: package %r is not in rigcore.LAYERS - add its level there first "
            "(design section 3.2)" % (rel, pkg))
        tree = ast.parse(_read(path), filename=path)
        for node in ast.walk(tree):
            imported = None
            if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "rigcore":
                imported = node.module
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] == "rigcore":
                        imported = alias.name
            if imported is None:
                continue
            other_pkg = _top_level_package(imported)
            if other_pkg in ("rigcore", pkg):
                continue
            other_level = rigcore.LAYERS.get(other_pkg)
            if other_level is None:
                continue  # not a real layer (e.g. rigcore._legacy) - handled by its own test below
            assert other_level < level, (
                "%s (level %d) imports %r (level %d) - a module may import only a strictly lower "
                "level (design section 3.2); a new upward need belongs behind a common.hooks hook "
                "instead" % (rel, level, imported, other_level))


def test_imports_are_modules_not_names():
    """Design section 3.2's coding rule: `from rigcore import x as _x`, never `from rigcore.x import
    name` - so a stub set on the owning module (`rigcore.records.recall_goal`) reaches every caller."""
    for rel, path in _iter_modules():
        if _top_level_package(_dotted_module(rel)) == "rigcore":
            continue
        tree = ast.parse(_read(path), filename=path)
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            if not node.module or not node.module.startswith("rigcore."):
                continue
            names = [alias.name for alias in node.names]
            if names == ["*"]:
                continue  # the re-export block into bridge.py, not a rigcore-internal import
            pytest.fail(
                "%s: 'from %s import %s' - import the module itself ('from rigcore import x as _x'), "
                "never a name out of it (design section 3.2)" % (rel, node.module, ", ".join(names)))


def test_host_safe_modules_never_reference_legacy():
    """A HOST_SAFE module may not reach bridge.py's own, container-only globals through `_legacy`
    (design section 3.2). `rig-core-2026-09-29-the-move-tool-refuses-any-source-file-but-bridge-py`
    gave review-server its own, separate `_legacy_panel` - a bridge into review-server's *own*
    not-yet-moved host globals, never into bridge.py's - so this checks for the real name as a whole
    word (`\\b_legacy\\b`), not a bare substring: `_legacy_panel` must not trip a check aimed at
    `_legacy` itself, the same way `_legacy` must not be mistaken for some other module's own
    unrelated `_legacy_of_something` name (none exists today, but the word-boundary check costs
    nothing and is correct either way).
    """
    import re as _re
    import rigcore
    pattern = _re.compile(r"\b_legacy\b")
    for rel, path in _iter_modules():
        pkg = _top_level_package(_dotted_module(rel))
        if pkg not in rigcore.HOST_SAFE:
            continue
        assert not pattern.search(_read(path)), (
            "%s is HOST_SAFE but references _legacy - a host process may not depend on bridge.py's "
            "globals (design section 3.2)" % rel)


def test_module_size_limits():
    for rel, path in _iter_modules():
        with open(path, encoding="utf-8") as fh:
            n_lines = sum(1 for _ in fh)
        if n_lines <= HARD_LIMIT_LINES:
            continue
        allowed = SIZE_ALLOWLIST.get(rel)
        assert allowed is not None, (
            "%s is %d lines, over the %d-line hard limit, and not on SIZE_ALLOWLIST with a task id "
            "(design section 7)" % (rel, n_lines, HARD_LIMIT_LINES))
        _task_id, limit = allowed
        assert n_lines <= limit, "%s is %d lines, over its own allow-listed limit %d" % (rel, n_lines, limit)


def test_every_name_defined_once_across_bridge_and_rigcore():
    """A rigcore module must never define a name bridge.py still also defines - a real collision the
    move tool (design 4.1) refuses to produce, and step 00 has no rigcore-defined names yet to collide
    with anything, so this is a guard against a future move step doing a half-move by hand."""
    bridge_names = {
        node.name for node in ast.parse(_read(BRIDGE_PATH), filename=BRIDGE_PATH).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    seen = {}
    audit_seen = {}      # `audit/` has a namespace of its own: the room-outcome-audit script forwards a name to the audit module that lists it (`common.forward`), never through moves.json
    for rel, path in _iter_modules():
        if rel in ("__init__.py", "_legacy.py", "_legacy_panel.py", "_legacy_dispatcher.py"):
            continue
        seen_here = audit_seen if rel.startswith("audit/") else seen
        # A result parser (`actions/parsers/<name>.py`, toolchain packs design 2026-10-25) implements ONE interface - `summary`, `failing`,
        # `load_site`, ... - and is reached only through the registry (`parsers.get(name).summary`), never by a bare name: each module is a
        # namespace of its own. It may still not define a name bridge.py defines.
        if rel.startswith("actions/parsers/"):
            seen_here = {}
        tree = ast.parse(_read(path), filename=path)
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if node.name in bridge_names:
                pytest.fail(
                    "%s defines %r, which bridge.py still also defines - moves.json should record "
                    "this name as moved, and bridge.py's own def removed, before both exist" %
                    (rel, node.name))
            if node.name in seen_here and seen_here[node.name] != rel:
                pytest.fail("%r is defined in both %s and %s" % (node.name, seen_here[node.name], rel))
            seen_here[node.name] = rel


def test_only_records_reaches_state_bindings_directly():
    """Design 3.3 / step 08 (`docs/TASKS/proposed/rig-core-2026-09-29-step-08-goal-records-and-
    findings-move.md`): "The `bindings` STATE key is reached only through `records` from here on."
    `rigcore.records` owns `_bindings_of` and every accessor built on it; anything else that wants a
    binding calls into `records`, never `STATE["bindings"]`/`STATE.get("bindings")` directly - the
    same rule that already made `rooms` and `escalations` two-module-only in the design's own table
    (section 3.3), now enforced for the one key seven modules used to share.
    """
    for rel, path in _iter_modules():
        pkg = _top_level_package(_dotted_module(rel))
        if pkg == "records" or rel in ("__init__.py", "_legacy.py", "_legacy_panel.py", "_legacy_dispatcher.py"):
            continue
        tree = ast.parse(_read(path), filename=path)
        for node in ast.walk(tree):
            target = None
            if isinstance(node, ast.Subscript):
                target = node.slice
                if isinstance(target, ast.Index):  # py<3.9 compat, harmless elsewhere
                    target = target.value
                if not (isinstance(target, ast.Constant) and target.value == "bindings"):
                    continue
                base = node.value
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                  and node.func.attr == "get" and node.args
                  and isinstance(node.args[0], ast.Constant) and node.args[0].value == "bindings"):
                base = node.func.value
            else:
                continue
            base_name = base.attr if isinstance(base, ast.Attribute) else (
                base.id if isinstance(base, ast.Name) else None)
            if base_name == "STATE":
                pytest.fail(
                    "%s reaches STATE['bindings'] directly - only rigcore.records may (design 3.3, "
                    "step 08); call into rigcore.records instead" % rel)


def test_legacy_reference_count_does_not_exceed_ratchet():
    """Design section 4.2: gate and merge (the first two move steps) are measured to leave 21 and 32
    `_legacy.` references respectively; every later step only lowers this count, on the way to 0 at
    step 18. `tests/rigcore-legacy-ratchet.json` holds the current ceiling - raised only by the commit
    that measures a new step's own count, never silently."""
    with open(RATCHET_PATH, encoding="utf-8") as fh:
        ratchet = json.load(fh)
    count = 0
    for rel, path in _iter_modules():
        if rel in ("_legacy.py", "_legacy_panel.py", "_legacy_dispatcher.py"):
            continue
        count += _read(path).count("_legacy.")
    assert count <= ratchet["max"], (
        "%d '_legacy.' references in rigcore, over the ratchet (%d) recorded in %s - a step may only "
        "lower this number or hold it, never raise it silently (design section 4.2)" %
        (count, ratchet["max"], RATCHET_PATH))


def _legacy_panel_aliases(tree):
    """Names a module binds the `_legacy_panel` shim to: `import rigcore._legacy_panel as X`,
    `from rigcore import _legacy_panel [as X]`, `from . import _legacy_panel [as X]`."""
    aliases = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "rigcore._legacy_panel" and a.asname:
                    aliases.add(a.asname)
        elif isinstance(node, ast.ImportFrom) and node.module in ("rigcore", None):
            for a in node.names:
                if a.name == "_legacy_panel":
                    aliases.add(a.asname or a.name)
    return aliases


def _legacy_panel_uses(source):
    """Number of `X.attr` uses of the `_legacy_panel` shim in `source`, through any alias (also the dotted
    `rigcore._legacy_panel.attr` form). Parsed, so comments and docstrings do not count."""
    tree = ast.parse(source)
    aliases = _legacy_panel_aliases(tree)
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        v = node.value
        if isinstance(v, ast.Name) and v.id in aliases:
            count += 1
        elif (isinstance(v, ast.Attribute) and v.attr == "_legacy_panel"
              and isinstance(v.value, ast.Name) and v.value.id == "rigcore"):
            count += 1
    return count


def _legacy_panel_reference_count():
    count = 0
    for rel, path in _iter_modules():
        if rel in ("_legacy.py", "_legacy_panel.py", "_legacy_dispatcher.py"):
            continue
        count += _legacy_panel_uses(_read(path))
    return count


def test_legacy_panel_count_follows_aliases():
    src = ("from rigcore import _legacy_panel as panel, canvas\n"
           "import rigcore._legacy_panel as lp\n"
           "from rigcore import _legacy_panel\n"
           "panel.a(); panel.b; lp.c; _legacy_panel.d; other.e; '_legacy_panel.x'  # _legacy_panel.y\n")
    assert _legacy_panel_uses(src) == 4


def test_legacy_panel_reference_count_does_not_exceed_ratchet():
    """The same ratchet as `_legacy.` for the review-server shim: a moved module that still reads
    `_legacy_panel.<name>` (or `panel.<name>` after `from rigcore import _legacy_panel as panel`) is a name that has not moved. `tests/rigcore-legacy-panel-ratchet.json` only falls."""
    with open(LEGACY_PANEL_RATCHET_PATH, encoding="utf-8") as fh:
        ratchet = json.load(fh)
    count = _legacy_panel_reference_count()
    assert count <= ratchet["max"], (
        "%d '_legacy_panel.' references in rigcore, over the ratchet (%d) in %s - lower it, never raise it"
        % (count, ratchet["max"], LEGACY_PANEL_RATCHET_PATH))


def test_legacy_panel_ratchet_equals_the_count_so_it_only_falls():
    with open(LEGACY_PANEL_RATCHET_PATH, encoding="utf-8") as fh:
        ratchet = json.load(fh)
    assert _legacy_panel_reference_count() == ratchet["max"], (
        "lower `max` in %s to the current count (it never rises)" % LEGACY_PANEL_RATCHET_PATH)
