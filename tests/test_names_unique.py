"""A top-level name of the model planner is defined once across `model-plan` (the launcher, what is left of it) and every module of
`modelplan/` (design 4.3, "test shim" of docs/research/2026-10-12-model-plan-split-design.md).

Why: the test shim writes a patch to the launcher AND to "the owner" of the name (`modelplan/moves.json`). The owner is only well defined
while a name lives in one place. A name that two modules define (a copy left behind by a move, or a second helper of the same name) would be
patched in one and not the other, and the test would stay green while the stub reached half the callers.

What counts as a definition: a `def`, a `class`, and an assignment to a plain name or a tuple of names at the top level of the file (an
import, a name bound inside a `try`/`if`, and `__all__` are not).
"""
# slot-test: reads every source file
import ast
import os

import conftest

LITELLM = conftest.GATEWAY_DIR
LAUNCHER = os.path.join(LITELLM, "model-plan")
PACKAGE = os.path.join(LITELLM, "modelplan")


def defined_names(source):
    """[top-level names defined by `source`], in order, repeats kept."""
    names = []
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                for elt in (target.elts if isinstance(target, (ast.Tuple, ast.List)) else [target]):
                    if isinstance(elt, ast.Name):
                        names.append(elt.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.append(node.target.id)
    return [name for name in names if name != "__all__"]


def sources():
    """{label: text} for the launcher and every module of the package."""
    out = {}
    with open(LAUNCHER, encoding="utf-8") as fh:
        out["model-plan"] = fh.read()
    if os.path.isdir(PACKAGE):
        for base, dirs, names in os.walk(PACKAGE):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for name in sorted(names):
                if name.endswith(".py") and name != "__init__.py":
                    path = os.path.join(base, name)
                    with open(path, encoding="utf-8") as fh:
                        out["modelplan/" + os.path.relpath(path, PACKAGE).replace(os.sep, "/")] = fh.read()
    return out


def repeated(texts):
    """{name: [labels]} for a name defined in more than one place, or twice in one."""
    where = {}
    for label, text in texts.items():
        for name in defined_names(text):
            where.setdefault(name, []).append(label)
    return {name: labels for name, labels in sorted(where.items()) if len(labels) > 1}


def test_a_top_level_name_is_defined_once_across_the_launcher_and_the_package():
    found = repeated(sources())
    assert not found, "defined more than once (the shim would patch one copy): %s" % "; ".join(
        "%s in %s" % (name, ", ".join(labels)) for name, labels in found.items())


def test_the_check_bites():
    texts = {"model-plan": "def a():\n    pass\n\nB = 1\nC, D = 1, 2\n",
             "modelplan/x.py": "def a():\n    pass\n\nclass E:\n    pass\n",
             "modelplan/y.py": "D = 3\ntry:\n    import q\nexcept ImportError:\n    q = None\n__all__ = ['D']\n"}
    assert repeated(texts) == {"a": ["model-plan", "modelplan/x.py"], "D": ["model-plan", "modelplan/y.py"]}
    assert repeated({"one": "def a():\n    pass\n", "two": "def b():\n    pass\n"}) == {}
    assert repeated({"one": "X = 1\nX = 2\n"}) == {"X": ["one", "one"]}
