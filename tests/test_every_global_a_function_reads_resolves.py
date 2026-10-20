"""Every global name a function in `bridge.py` or a `rigcore` module reads resolves in its own module (or is a builtin).

`rig/rigcore-move` leaves a name bare when it cannot place it ("NOT builtin, left bare ... VERIFY BY HAND": a stdlib import, a local, an
alias only `bridge.py` has), and the star re-exports into `bridge.py` hide an undefined name from pyflakes. A bare name nothing defines is a
NameError that only the one branch reading it ever raises - bridge slim 2 found one in a button handler no test presses. This reads the
bytecode of every function (and method, and nested function) of the modules, so a move that leaves one behind fails here.
"""
import builtins
import dis
import importlib
import os
import types

import conftest

RIGCORE = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore")


def _codes(code):
    yield code
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            yield from _codes(const)


def _functions(namespace, path):
    for value in list(namespace.values()):
        if isinstance(value, types.FunctionType) and value.__code__.co_filename == path:
            yield value
        elif isinstance(value, type) and getattr(value, "__module__", None) == namespace.get("__name__"):
            for member in list(vars(value).values()):
                if isinstance(member, types.FunctionType) and member.__code__.co_filename == path:
                    yield member


def _unresolved(namespace, path):
    missing = {}
    for function in _functions(namespace, path):
        for code in _codes(function.__code__):
            for instruction in dis.get_instructions(code):
                if instruction.opname in ("LOAD_GLOBAL", "LOAD_NAME"):
                    name = instruction.argval
                    if name not in namespace and not hasattr(builtins, name):
                        missing.setdefault(name, set()).add(function.__qualname__)
    return {name: sorted(users)[:4] for name, users in missing.items()}


def test_every_global_a_bridge_function_reads_resolves(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    missing = _unresolved(vars(module), module.__file__)
    assert not missing, "bridge.py functions read names nothing defines (name: functions): %s" % missing


def test_every_global_a_rigcore_function_reads_resolves(tmp_path):
    conftest.load_bridge(tmp_path)                     # puts this checkout's rigcore first on sys.path, freshly imported
    problems = {}
    for folder, dirs, names in os.walk(RIGCORE):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(names):
            if not name.endswith(".py") or name in ("__init__.py",):
                continue
            path = os.path.join(folder, name)
            dotted = "rigcore." + os.path.relpath(path, RIGCORE)[:-3].replace(os.sep, ".")
            module = importlib.import_module(dotted)
            missing = _unresolved(vars(module), module.__file__)
            if missing:
                problems[dotted] = missing
    assert not problems, "rigcore functions read names nothing defines (module: name: functions): %s" % problems
