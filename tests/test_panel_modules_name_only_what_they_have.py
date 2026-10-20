"""Every `rigcore/panel/*.py` module names only what it defines, imports, or Python provides.

`rig/rigcore-move` cuts a def out of `review-server` and leaves a bare name it cannot resolve (`re`, `os`, a stdlib module, an alias of
review-server's own imports) exactly as written, and says "verify by hand" on stderr. A bare name that nothing binds is a `NameError` on
the one request that reaches it - the page loads, the button fails. This reads each module's symbol table (`symtable`, no import, no
network) and fails on any global a function, class or comprehension reads that the module itself never binds. What review-server still
owns is reached as `_legacy_panel.<name>`, which is an attribute and so never a bare global.

It also holds the review-server slim 1 modules to the size rule (under the 1,200-line soft limit) and checks that each one names, in its
`__all__`, only things it defines.
"""
import ast
import builtins
import os
import symtable

import conftest

PANEL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "panel")
SLIM_1 = ("throughput", "taskclose", "worktrees", "dash_rooms", "dash_tables", "roomsweeps", "roomguard", "dispatching", "brief",
          "taskwrite", "roomstops", "rooms", "roomadmission", "taskrelations", "taskrows", "taskdetail", "pageactions", "attemptlane")


def _modules():
    return sorted(name[:-3] for name in os.listdir(PANEL) if name.endswith(".py"))


def _read(name):
    with open(os.path.join(PANEL, name + ".py"), encoding="utf-8") as handle:
        return handle.read()


def _unbound_globals(table, bound, found):
    for child in table.get_children():
        for symbol in child.get_symbols():
            if symbol.is_global() and symbol.is_referenced() and symbol.get_name() not in bound:
                found.add((child.get_name(), symbol.get_name()))
        _unbound_globals(child, bound, found)


def _unbound(name):
    top = symtable.symtable(_read(name), name + ".py", "exec")
    bound = {symbol.get_name() for symbol in top.get_symbols() if symbol.is_assigned() or symbol.is_imported() or symbol.is_namespace()}
    bound |= set(dir(builtins))
    found = set()
    _unbound_globals(top, bound, found)
    return sorted(found)


def test_no_panel_module_reads_a_global_it_never_binds():
    bad = {name: _unbound(name) for name in _modules()}
    bad = {name: found for name, found in bad.items() if found}
    assert not bad, "bare names nothing binds (an import the move tool left for the hand, or a review-server global that needs `_legacy_panel.`):\n  " + \
        "\n  ".join("%s: %s" % (name, found) for name, found in sorted(bad.items()))


def test_no_panel_module_reads_review_servers_globals_while_it_is_being_imported():
    """review-server star-imports its panel modules in the middle of the file, before most of its constants exist. A module-level statement
    (a constant built from `_legacy_panel.STATE_DIR`) therefore runs too early and raises on the first import; a function body is safe,
    it runs when called. `INBOX_CLOSED_TOLD` was exactly this and stayed in review-server for it."""
    early = []
    for name in _modules():
        for node in ast.parse(_read(name)).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)):
                continue
            for sub in ast.walk(node):
                if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name) and sub.value.id == "_legacy_panel":
                    early.append("%s:%d _legacy_panel.%s" % (name, node.lineno, sub.attr))
    assert not early, "module-level reads of review-server globals (they run before those globals exist):\n  " + "\n  ".join(early)


def test_no_panel_module_binds_one_import_name_to_two_modules():
    """The move tool names a module's alias after its last path part (`rigcore.panel.admission` -> `_admission`). review-server already had
    `_admission` for `rigcore.admission`, so a moved function that used both read the wrong one from whichever import came last and every
    call to `task_hold_why` went to the panel's module. pyflakes calls a redefinition by an import fine; this does not."""
    clash = []
    for name in _modules():
        bound = {}
        for node in ast.parse(_read(name)).body:
            if isinstance(node, ast.Import):
                pairs = [(alias.asname or alias.name.split(".")[0], alias.name if alias.asname else alias.name.split(".")[0])
                         for alias in node.names]            # `import urllib.error` and `import urllib.request` both bind `urllib`
            elif isinstance(node, ast.ImportFrom):
                pairs = [(alias.asname or alias.name, (node.module or "") + "." + alias.name) for alias in node.names]
            else:
                continue
            for bound_name, target in pairs:
                if bound.setdefault(bound_name, target) != target:
                    clash.append("%s: %s is %s and %s" % (name, bound_name, bound[bound_name], target))
    assert not clash, "\n  ".join(clash)


def test_the_slim_1_modules_exist_and_stay_small():
    for name in SLIM_1:
        assert name in _modules(), name
        assert len(_read(name).splitlines()) < 1200, "%s is over the 1,200-line soft limit" % name


def test_what_a_slim_1_module_exports_it_defines():
    for name in SLIM_1:
        tree = ast.parse(_read(name))
        defined = set()
        exported = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                defined.add(node.name)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        defined.add(target.id)
                        if target.id == "__all__":
                            exported = [element.value for element in node.value.elts]
        assert exported, "%s has no __all__" % name
        assert not set(exported) - defined, "%s exports names it does not define: %s" % (name, sorted(set(exported) - defined))
