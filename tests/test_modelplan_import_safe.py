"""Importing a `modelplan` module has no effect (design 2.1): no network, no thread, no write, no exec of another file, no environment or
registry read. What `model-plan` does at import time today (it loads two modules from disk, reads the provider registry for the local window,
reads four environment variables) becomes a lazy accessor, and this holds each module to it from the day it exists.

The check is on the syntax tree: every statement at module level must be an import, a def or class, a docstring, a constant built from literals
and a short list of pure calls, or a guard that only does those (`try:`/`if` around an optional import). A call that is not on the list, a use
of `os.environ`/`os.getenv`, `open`, `exec`, a process, a socket or a thread, at module level, fails. A package that is empty today (the
`__init__` and its table) passes; the scratch cases at the bottom prove the checker rejects each kind.
"""
import ast
import os

import conftest

PACKAGE = os.path.join(conftest.REPO_ROOT, "core", "litellm", "modelplan")

PURE_CALLS = {"frozenset", "set", "dict", "list", "tuple", "sorted", "len", "range", "enumerate", "zip", "min", "max", "sum", "any", "all",
              "str", "int", "float", "bool", "repr", "isinstance", "re.compile", "os.path.join", "os.path.dirname", "os.path.abspath",
              "os.path.basename", "collections.namedtuple", "namedtuple", "dataclasses.field", "field", "object", "type", "dataclass",
              "dataclasses.dataclass", "types.SimpleNamespace", "textwrap.dedent", "tuple.__new__",
              # path arithmetic of the one gateway store (the named store's file, from its table and the process's own environment: no file is
              # opened), and the role table's list of lanes that need no tool calls (a pure lookup of `lane_roles`, the initial value of a singleton)
              "gateway_store.store_path", "lane_roles.lanes_where"}
FORBIDDEN_NAMES = {"open", "exec", "eval", "__import__", "input", "print"}
FORBIDDEN_ROOTS = {"subprocess", "socket", "threading", "urllib", "http", "requests", "sqlite3", "shutil", "tempfile", "multiprocessing",
                   "asyncio", "signal", "ctypes", "importlib", "runpy", "yaml", "json", "pathlib", "glob", "fcntl"}
FORBIDDEN_ATTRS = {"os.environ", "os.getenv", "os.putenv", "os.system", "os.popen", "os.listdir", "os.walk", "os.scandir", "os.stat", "os.remove",
                   "os.rename", "os.replace", "os.makedirs", "os.mkdir", "os.getcwd", "os.chdir", "os.getpid", "time.time", "time.sleep",
                   "sys.stdout", "sys.stderr", "sys.argv"}


def _dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return ""


def effects_at_import(source, filename="<module>"):
    """Sentences, one per module-level effect found. Function bodies and class bodies' methods are not run at import and are not looked at;
    a class body, a default argument, a decorator and a base class are."""
    tree = ast.parse(source, filename=filename)
    found = []

    def walk_run_at_import(node):
        """ast.walk, but not into a lambda: its body runs when it is called, not when it is defined."""
        todo = [node]
        while todo:
            sub = todo.pop()
            yield sub
            if not isinstance(sub, ast.Lambda):
                todo += list(ast.iter_child_nodes(sub))

    def expression(node, where):
        for sub in walk_run_at_import(node):
            if isinstance(sub, ast.Call):
                name = _dotted(sub.func)
                if isinstance(sub.func, ast.Attribute) and sub.func.attr == "join" and isinstance(sub.func.value, ast.Constant) \
                        and isinstance(sub.func.value.value, str):
                    continue                                    # `"|".join(...)`: a string built from its arguments, no effect (its arguments are walked on)
                if name in FORBIDDEN_NAMES or name.split(".")[0] in FORBIDDEN_ROOTS:
                    found.append("%s:%d: calls %s at import" % (where, sub.lineno, name or "<expr>"))
                elif name not in PURE_CALLS:
                    found.append("%s:%d: calls %s at import - not on the list of pure calls" % (where, sub.lineno, name or "<expr>"))
            elif isinstance(sub, ast.Attribute):
                name = _dotted(sub)
                if name in FORBIDDEN_ATTRS or name.split(".")[0] in FORBIDDEN_ROOTS:
                    found.append("%s:%d: reads %s at import" % (where, sub.lineno, name))

    def statement(node):
        where = os.path.basename(filename)
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Pass)):
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in node.args.defaults + [d for d in node.args.kw_defaults if d is not None] + node.decorator_list:
                expression(default, where)
            return
        if isinstance(node, ast.ClassDef):
            for base in node.bases + node.decorator_list:
                expression(base, where)
            for inner in node.body:
                statement(inner)
            return
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            return                                                    # a docstring
        if isinstance(node, ast.Expr):
            expression(node.value, where)                              # say what it calls, then that a statement of this kind has no place here
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            if node.value is not None:
                expression(node.value, where)
            return
        if isinstance(node, ast.Try):
            for inner in node.body + node.orelse + node.finalbody + [s for h in node.handlers for s in h.body]:
                statement(inner)
            return
        if isinstance(node, ast.If):
            expression(node.test, where)
            for inner in node.body + node.orelse:
                statement(inner)
            return
        found.append("%s:%d: a %s at module level" % (where, node.lineno, type(node).__name__))

    for node in tree.body:
        statement(node)
    return found


def test_every_module_of_the_package_is_import_safe():
    problems = []
    for base, dirs, names in os.walk(PACKAGE):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for fn in sorted(names):
            if fn.endswith(".py"):
                path = os.path.join(base, fn)
                with open(path, encoding="utf-8") as fh:
                    problems += effects_at_import(fh.read(), path)
    assert not problems, "\n".join(problems)


def test_the_checker_rejects_what_it_exists_to_reject():
    bad = {
        "open('/etc/litellm/x')": "calls open",
        "import os\nX = os.environ.get('Y')": "reads os.environ",
        "import subprocess\nsubprocess.run(['ls'])": "calls subprocess.run",
        "import time\nT = time.time()": "reads time.time",
        "def f():\n    pass\nf()": "a Expr at module level",
        "X = load_registry()": "not on the list of pure calls",
        "import threading\nthreading.Thread(target=None).start()": "calls threading.Thread",
        "class C:\n    X = open('f')": "calls open",
        "def f(x=os.getenv('A')):\n    pass": "reads os.getenv",
        "try:\n    import yaml\nexcept ImportError:\n    yaml = None\nVALUE = yaml.safe_load('a')": "reads yaml.safe_load",
        "if True:\n    print('hi')": "a Expr at module level",
    }
    for source, expected in bad.items():
        got = effects_at_import(source)
        assert got and any(expected in line for line in got), (source, got)
    good = '''"""doc"""
import os
import re
from collections import namedtuple
try:
    import yaml
except ImportError:
    yaml = None
LEVELS = {"a": 1, "b": 2}
PATTERN = re.compile(r"-fb\\d+$")
HERE = os.path.dirname(os.path.abspath(__file__))
ROW = namedtuple("Row", "a b")
SETTINGS = frozenset({"x", "y"})
if yaml is None:
    NOTE = "no yaml"


def read(path):
    with open(path) as fh:
        return os.environ.get("A"), fh.read()


class Run:
    FIELDS = ("a", "b")

    def go(self):
        return open("f")
'''
    assert effects_at_import(good) == []


def test_a_lambda_is_not_run_at_import():
    assert effects_at_import("HEADERS = {'a': lambda: open('x').read()}") == []
    assert effects_at_import("HEADERS = {'a': open('x')}")
