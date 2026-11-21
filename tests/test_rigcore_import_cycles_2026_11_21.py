"""Ratchet: the module-level import cycles of `rigcore` may only fall.

docs/TASKS/rig-core-2026-11-21-module-level-import-cycles-of-rigcore-only-fall.md. rigcore carried 9
groups of modules that import each other at import time (measured 2026-11-21: an AST import graph over
the 325 modules of devtools-stacks/rig-core/rigcore, strongly connected components of more than one
module; 31 modules sat in them). A cycle works only because of the import order and breaks on an
unrelated import; no test noticed the last one appear.

What is counted: an import statement that runs at import time - directly in the module body, including
statements inside a top-level `if` / `try` / `with` (an import there still runs at import time) - but
never one inside a function, a class or a nested `if` under a function. `import a.b`, `from a import b`
and `from . import b` resolve to a rigcore module when the target is a file under the package
(`a/b.py`, `a/b/__init__.py`); every module prefix that exists is an edge, because importing a module
runs the package inits and the module itself. A cycle is a strongly connected component of more than
one module (iterative Tarjan); each is the sorted list of its dotted module names, and the whole set is
sorted too.

`tests/rigcore-import-cycles-ratchet.json` holds exactly the 9 cycles the walk finds on the base. The
test fails on a cycle the walk finds that the JSON does not name (a new cycle), and on an entry the
walk no longer finds (the allow-list must not outlive its reason - a fixing task deletes its entry in
the same commit that breaks the cycle).

This test reads only source with `ast` and never imports a rigcore module, so it runs where the rig
cannot (a bare sandbox, a CI box): the measurement is the measurement.
"""
# slot-test: reads every source file
import ast
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
RIGCORE_ROOT = os.path.join(os.path.dirname(HERE), "devtools-stacks", "rig-core", "rigcore")
RATCHET_PATH = os.path.join(HERE, "rigcore-import-cycles-ratchet.json")
SKIP_DIRS = {"__pycache__", ".git", ".venv"}


def _modules():
    """`(dotted_name, path, is_package)` for every `.py` under `rigcore/`; `"gate/tests.py"` ->
    `rigcore.gate.tests`, `"__init__.py"` -> its package's dotted name (a package, so relative
    `from . import x` resolves against it)."""
    for dirpath, dirnames, filenames in os.walk(RIGCORE_ROOT):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if not name.endswith(".py"):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, RIGCORE_ROOT).replace(os.sep, "/")
            parts = rel[:-3].split("/")
            if parts[-1] == "__init__":
                parts = parts[:-1]
            yield (".".join(["rigcore"] + parts) if parts else "rigcore"), path, name == "__init__.py"


def _is_module(dotted):
    """`rigcore.panel.rooms` -> True when a `rooms.py` or a `rooms/` package sits at that place in the tree."""
    parts = dotted.split(".")
    base = os.path.join(RIGCORE_ROOT, *parts[1:])
    return os.path.isfile(base + ".py") or os.path.isdir(base)


def _import_edges(tree, dotted, is_pkg):
    """Every rigcore module this file's import-time statements import: the targets plus the package
    prefixes that exist (importing a module runs its package inits first). An import of the file's own
    enclosing packages is not an edge: by the time a module runs, its packages are already in
    `sys.modules` (importing `rigcore.common` from inside `rigcore/common/config.py` is a
    no-op, not a re-entry), so the registry pattern - a package `__init__` importing its parsers,
    each parser naming the package - is not a cycle."""
    parts = dotted.split(".")
    own = parts[1:]                        # this file's package, under rigcore/
    edges = set()

    def add(candidate):
        if candidate != dotted and dotted.startswith(candidate + "."):
            return                          # own enclosing package: already imported
        edges.add(candidate)

    for statement in _import_time_statements(tree):
        if isinstance(statement, ast.Import):
            for alias in statement.names:
                if alias.name.split(".")[0] != "rigcore":
                    continue
                for prefix in _existing_prefixes(alias.name):
                    add(prefix)
        elif isinstance(statement, ast.ImportFrom):
            if statement.module is None:   # `from . import x` (and cousins): the base is the file's package
                keep = len(own) - statement.level + (1 if is_pkg else 0)
                base_parts = own[:max(0, keep)]
            else:
                if statement.module.split(".")[0] != "rigcore":
                    continue
                base_parts = statement.module.split(".")[1:]
            if base_parts and not _is_module(".".join(["rigcore"] + base_parts)):
                continue                    # not a module or package in the tree
            base = ".".join(["rigcore"] + base_parts)
            add(base)
            for alias in statement.names:
                if alias.name != "*":
                    target = ".".join(base_parts + [alias.name])
                    if _is_module(target):
                        add(target)         # `from a import b` where b is a module imports b
    return edges


def _existing_prefixes(dotted):
    """`rigcore.panel.rooms` yields `rigcore`, `rigcore.panel`, `rigcore.panel.rooms` - the ones that exist as modules."""
    parts = dotted.split(".")
    for i in range(1, len(parts) + 1):
        candidate = ".".join(parts[:i])
        if _is_module(candidate):
            yield candidate


def _import_time_statements(tree):
    """The statements that run at import time: the module body, plus the bodies of top-level
    `if` / `try` / `with` (recursively); nothing inside a function or a class, ever."""
    def walk(nodes):
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                yield node
            if isinstance(node, (ast.If, ast.While, ast.Try)):
                for block in _conditional_blocks(node):
                    yield from walk(block)
            elif isinstance(node, ast.With):
                yield from walk(node.body)

    yield from walk(tree.body)


def _conditional_blocks(node):
    """The statement lists of an `if` / `try` / `while` that run at import time."""
    if isinstance(node, (ast.If, ast.While)):
        yield node.body
        yield node.orelse
    else:  # ast.Try (3.11+ folds in except/else/finally)
        yield node.body
        for handler in node.handlers:
            yield handler.body
        yield node.orelse
        yield node.finalbody


def find_cycles():
    """The cycles of the import-time graph: a sorted list of sorted member lists, `rigcore.`-dotted."""
    modules = {dotted for dotted, _path, _pkg in _modules()}
    edges = {dotted: _import_edges(ast.parse(open(path, encoding="utf-8").read(), filename=path), dotted, is_pkg) & modules
             for dotted, path, is_pkg in _modules()}
    cycles = set()
    for component in _strongly_connected(modules, edges):
        if len(component) > 1:
            cycles.add(frozenset(component))
    return sorted(sorted(cycle) for cycle in cycles)


def _strongly_connected(nodes, edges):
    """Iterative Tarjan: every strongly connected component, as a set of node names."""
    index, low, stack, on_stack = {}, {}, [], set()
    counter = [0]
    components = []
    for start in sorted(nodes):
        if start in index:
            continue
        index[start] = low[start] = counter[0]
        counter[0] += 1
        stack.append(start)
        on_stack.add(start)
        work = [(start, iter(edges[start]))]
        while work:
            node, children = work[-1]
            descended = False
            for child in children:
                if child == node:
                    continue
                if child not in index:
                    index[child] = low[child] = counter[0]
                    counter[0] += 1
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(edges[child])))
                    descended = True
                    break
                if child in on_stack:
                    low[node] = min(low[node], index[child])
            if descended:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                component = set()
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.add(member)
                    if member == node:
                        break
                components.append(component)
    return components


def test_no_cycle_appears_beyond_the_ratchet():
    """A cycle the walk finds that the ratchet does not name is a new cycle: it breaks on the import
    order of the day it appeared, and the ratchet is the only thing that says it exists."""
    found = {frozenset(cycle) for cycle in find_cycles()}
    with open(RATCHET_PATH, encoding="utf-8") as handle:
        ratchet = {frozenset(entry) for entry in json.load(handle)}
    new = sorted(sorted(cycle) for cycle in found - ratchet)
    assert not new, ("new module-level import cycle(s) in rigcore beyond the ratchet %s - "
                     "a cycle works only because of the import order; break it (or add it with a task "
                     "that breaks it in the same commit):\n  " % os.path.basename(RATCHET_PATH)
                     + "\n  ".join(", ".join(cycle) for cycle in new))


def test_every_ratchet_entry_is_still_a_cycle():
    """An entry the walk no longer finds is a cycle somebody broke: its entry outlived its reason, and
    a fixing task deletes it in the same commit that broke the cycle."""
    found = {frozenset(cycle) for cycle in find_cycles()}
    with open(RATCHET_PATH, encoding="utf-8") as handle:
        ratchet = [entry for entry in json.load(handle)]
    stale = [entry for entry in ratchet if frozenset(entry) not in found]
    assert not stale, ("ratchet entries that are no longer cycles - the cycle was broken, delete the "
                       "entry from %s:\n  " % os.path.basename(RATCHET_PATH)
                       + "\n  ".join(", ".join(entry) for entry in stale))
