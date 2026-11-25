"""Every `rigcore/dispatcher/*.py` module names only what it defines, imports, or Python provides.

`rig/rigcore-move` cuts a def out of `rig-autodispatch` and leaves a bare name it cannot resolve (`os`, `time`, a stdlib module, an alias of the
script's own imports) exactly as written, and says "verify by hand" on stderr. A bare name that nothing binds is a `NameError` on the one branch
of the tick that reaches it - the dispatcher runs every three minutes and says "fell over" for the rest of the day. This reads each module's
symbol table (`symtable`, no import, no network) and fails on any global a function, class or comprehension reads that the module itself never
binds. What the script still owns is reached as `_legacy_dispatcher.<name>`, which is an attribute and so never a bare global.

It also holds the modules to the size rule (under the 1,200-line soft limit) and checks that each one names, in its `__all__`, only things it
defines or imports, and that no two modules import one name from two different modules (the alias bug review-server's slim 1 met).
"""
import ast
import builtins
import os
import symtable

import conftest

DISPATCHER = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "dispatcher")


def _modules():
    return sorted(name[:-3] for name in os.listdir(DISPATCHER) if name.endswith(".py") and name != "__init__.py")


def _read(name):
    with open(os.path.join(DISPATCHER, name + ".py"), encoding="utf-8") as handle:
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


def test_the_slim_1_modules_exist():
    assert _modules() == ["branches", "eligibility", "explain", "knobs", "lanereact", "laneread", "optional", "panelio", "picking", "rooms",
                          "scouting", "taskstate", "warmup"]


def test_no_dispatcher_module_reads_a_global_it_never_binds():
    bad = {name: _unbound(name) for name in _modules()}
    bad = {name: found for name, found in bad.items() if found}
    assert not bad, "bare names nothing binds (an import the move tool left for the hand, or a script global that needs `_legacy_dispatcher.`):\n  " + \
        "\n  ".join("%s: %s" % (name, found) for name, found in sorted(bad.items()))


def test_no_dispatcher_module_reads_the_scripts_globals_while_it_is_being_imported():
    """The script star-imports these modules in the middle of the file, before most of its own names exist. A module-level statement that reads
    `_legacy_dispatcher.<name>` runs too early and raises on the first import; a function body is safe, it runs when called."""
    early = []
    for name in _modules():
        for node in ast.parse(_read(name)).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)):
                continue
            for sub in ast.walk(node):
                if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name) and sub.value.id == "_legacy_dispatcher":
                    early.append("%s:%d _legacy_dispatcher.%s" % (name, node.lineno, sub.attr))
    assert not early, "module-level reads of the script's globals (they run before those globals exist):\n  " + "\n  ".join(early)


def test_no_dispatcher_module_binds_one_import_name_to_two_modules():
    """The move tool names a module's alias after its last path part. `import urllib.error` and `import urllib.request` both bind `urllib`
    (the same package), but `_lanes` for `rigcore.lanes` and for `rigcore.dispatcher.lanes` would be one name for two modules, and a function
    that used both would read whichever import came last."""
    clash = []
    for name in _modules():
        bound = {}
        for node in ast.parse(_read(name)).body:
            if isinstance(node, ast.Import):
                pairs = [(alias.asname or alias.name.split(".")[0], alias.name if alias.asname else alias.name.split(".")[0])
                         for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                pairs = [(alias.asname or alias.name, (node.module or "") + "." + alias.name) for alias in node.names]
            else:
                continue
            for bound_name, target in pairs:
                if bound.setdefault(bound_name, target) != target:
                    clash.append("%s: %s is %s and %s" % (name, bound_name, bound[bound_name], target))
    assert not clash, "\n  ".join(clash)


def test_no_dispatcher_module_is_over_the_soft_limit():
    for name in _modules():
        assert len(_read(name).splitlines()) < 1200, "%s is over the 1,200-line soft limit" % name


def test_what_a_dispatcher_module_exports_it_defines_or_imports():
    for name in _modules():
        tree = ast.parse(_read(name))
        known = set()
        exported = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                known.add(node.name)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                known |= {(alias.asname or alias.name).split(".")[0] for alias in node.names}
            elif isinstance(node, ast.Try):                  # optional.py binds each name in a try/except
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
                        known.add(sub.id)
                    elif isinstance(sub, (ast.Import, ast.ImportFrom)):
                        known |= {(alias.asname or alias.name).split(".")[0] for alias in sub.names}
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        known.add(target.id)
                        if target.id == "__all__":
                            exported = [element.value for element in node.value.elts]
        assert exported, "%s has no __all__" % name
        assert not set(exported) - known, "%s exports names it neither defines nor imports: %s" % (name, sorted(set(exported) - known))


def test_every_name_moved_to_the_dispatcher_is_exported_by_the_module_moves_json_names():
    """`moves.json` says where a name went; the script re-exports it with `import *`, which reads `__all__`. A name recorded for a module that does
    not export it is one `ad.<name>` cannot reach and a patch cannot be forwarded to."""
    import json
    with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "moves.json"), encoding="utf-8") as handle:
        moves = json.load(handle)
    exported = {}
    for name in _modules():
        for node in ast.parse(_read(name)).body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
                exported[name] = {element.value for element in node.value.elts}
    wrong = sorted("%s -> %s" % (name, target) for name, target in moves.items()
                   if target.startswith("dispatcher.") and name not in exported.get(target.split(".", 1)[1], ()))
    assert not wrong, "moves.json names a dispatcher module that does not export the name: %s" % wrong
