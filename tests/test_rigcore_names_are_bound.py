"""Every name a rigcore module reads is bound somewhere in that module, or is a builtin.

2026-10-03: rigcore/room.py used `os`, `json` and `re` with no import, and rigcore/git.py used `datetime` and
`timezone` - both since the step-10 move (fd77e34). `deliver_review()` raised NameError on every call for three
days (2590 journal lines) and no fix round ever ran, so s1/s3/s4 and AUTO_FIX_ROUNDS_MAX never fired. A move
that drops an import is invisible to tests that never reach the line; this scan reads every module instead.

Deliberately coarse: a name counts as bound if it is bound anywhere in the module (import, def, class,
argument, assignment, loop/with/except target, comprehension). That is enough to catch a missing import.
"""
# slot-test: reads every source file
import ast
import builtins
import os

import conftest  # noqa: F401

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "devtools-stacks", "rig-core", "rigcore")
BUILTINS = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__spec__", "__package__", "__path__"}


def _bound(tree):
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add((alias.asname or alias.name).split(".")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            names.update(node.names)
        elif isinstance(node, ast.MatchAs) and node.name:
            names.add(node.name)
    return names


def _star_import(tree):
    return any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names) for n in ast.walk(tree))


def test_every_name_read_is_bound():
    missing = []
    for dirpath, _dirs, files in os.walk(ROOT):
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            path = os.path.join(dirpath, name)
            tree = ast.parse(open(path, encoding="utf-8").read(), path)
            if _star_import(tree):
                continue                      # names arrive by `import *`; cannot be checked this way
            bound = _bound(tree) | BUILTINS
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id not in bound:
                    missing.append("%s:%d %s" % (os.path.relpath(path, ROOT), node.lineno, node.id))
    assert not missing, "unbound names (a missing import?):\n" + "\n".join(sorted(set(missing)))
