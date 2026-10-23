"""The layering rules of the `modelplan` package (design 2.1 of docs/research/2026-10-12-model-plan-split-design.md), written before a line of
the planner moves - the way test_rigcore_layers was, so it never has to be retrofitted. Every check walks whatever `.py` files exist under
`devtools-stacks/litellm/modelplan/` when it runs and keeps applying as the package grows.

  * a module is in `modelplan.LAYERS` (a module nobody placed fails), and imports only a module of a strictly lower level;
  * modules are imported, never names out of them (`from modelplan import quota as _quota`), and never `from modelplan.settings import X`:
    a path is read through `_settings.X` at call time, so a test that patches it reaches every caller;
  * no module is over 800 lines (the biggest planned is 700: `ordering`);
  * the table agrees with the one the coverage list is cut by (tests/golden/modules.py).
"""
import ast
import os
import sys

import conftest

LITELLM = conftest.GATEWAY_DIR
PACKAGE = os.path.join(LITELLM, "modelplan")
MAX_LINES = 800
sys.path.insert(0, os.path.join(conftest.REPO_ROOT, "tests", "golden"))


def modules(root=PACKAGE):
    """`(name, path)` of every module directly in the package (`quota` for `quota.py`); the `__init__` is the table, not a layer."""
    out = []
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for fn in sorted(names):
            if fn.endswith(".py") and fn != "__init__.py":
                path = os.path.join(base, fn)
                out.append((os.path.relpath(path, root)[:-3].replace(os.sep, "/"), path))
    return out


def _layers():
    # the table, read from the file: this test must not import the package it judges
    with open(os.path.join(PACKAGE, "__init__.py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "LAYERS" for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("modelplan/__init__.py has no LAYERS")


def imports_of(path):
    """`[(line, kind, modules, names)]` for each import of the `modelplan` package: `from modelplan import a, b` (kind "from-package"),
    `from modelplan.a import x` ("from-module"), `import modelplan.a` ("import")."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=path)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "modelplan":
            found.append((node.lineno, "from-package", [a.name for a in node.names], [a.name for a in node.names]))
        elif isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("modelplan."):
            found.append((node.lineno, "from-module", [node.module.split(".")[1]], [a.name for a in node.names]))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "modelplan" or alias.name.startswith("modelplan."):
                    found.append((node.lineno, "import", [alias.name.split(".")[1]] if "." in alias.name else [], []))
    return found


def violations(name, path, layers):
    out = []
    level = layers.get(name)
    if level is None:
        return ["%s: not in modelplan.LAYERS - place it there first (design 2.1)" % name]
    for line, kind, mods, names in imports_of(path):
        if kind == "from-module":
            if names != ["*"]:
                out.append("%s:%d: a name imported out of %s - import the module (`from modelplan import %s as _%s`) so a patch of the owner "
                           "reaches every caller" % (name, line, mods[0], mods[0], mods[0]))
            if mods[0] == "settings":
                out.append("%s:%d: `from modelplan.settings import ...` binds a path at import: read `_settings.X` at call time" % (name, line))
        for other in mods:
            if other not in layers:
                out.append("%s:%d: imports modelplan.%s, which is not a layer" % (name, line, other))
            elif layers[other] >= level:
                out.append("%s (level %d) imports %s (level %d): a module may import only a strictly lower level" % (name, level, other, layers[other]))
    return out


def test_the_table_is_a_layering_of_twenty_five_modules_and_agrees_with_the_coverage_table():
    import modules as coverage_modules
    layers = _layers()
    assert len(layers) == 25 and all(isinstance(level, int) and level >= 0 for level in layers.values())
    assert set(layers) == set(coverage_modules.MODULES), \
        "tests/golden/modules.py (what the coverage list is cut by) and modelplan.LAYERS name different modules"
    assert max(layers.values()) == layers["cli"] and layers["settings"] == layers["state"] == 0


def test_every_module_is_placed_and_imports_only_downward():
    layers = _layers()
    problems = []
    for name, path in modules():
        problems += violations(name, path, layers)
    assert not problems, "\n".join(problems)


def test_no_module_is_over_the_size_limit():
    for name, path in modules():
        with open(path, encoding="utf-8") as fh:
            lines = sum(1 for _ in fh)
        assert lines <= MAX_LINES, "%s is %d lines (limit %d): split it" % (name, lines, MAX_LINES)


def test_the_rules_bite(tmp_path):
    """The checks above are vacuous while the package is empty; here they are run on a scratch package that breaks each rule."""
    layers = {"settings": 0, "stores": 1, "quota": 2, "scoring": 3}
    package = tmp_path / "modelplan"
    package.mkdir()
    cases = {
        "ok": "from modelplan import settings as _settings\nfrom modelplan import stores as _stores\n",
        "up": "from modelplan import scoring as _scoring\n",
        "same": "from modelplan import quota as _quota\n",
        "name": "from modelplan.stores import load_yaml\n",
        "bound": "from modelplan.settings import CATALOG\n",
        "plain": "import modelplan.scoring\n",
        "stranger": "from modelplan import nowhere as _n\n",
        "reexport": "from modelplan.stores import *  # noqa\n",
    }
    for name, text in cases.items():
        (package / (name + ".py")).write_text(text)
    for name in cases:
        layers.setdefault(name, 2)
    layers["scoring"] = 3
    got = {name: violations(name, str(package / (name + ".py")), dict(layers)) for name in cases}
    assert got["ok"] == []
    assert any("strictly lower" in v for v in got["same"] + got["plain"]) is True
    assert got["up"] and "strictly lower" in got["up"][0]
    assert got["name"] and "import the module" in got["name"][0]
    assert got["bound"] and any("call time" in v for v in got["bound"])
    assert got["stranger"] and "not a layer" in got["stranger"][0]
    assert got["reexport"] == [], "the re-export block the move tool writes into the launcher is `from modelplan.x import *`"
    assert violations("unplaced", str(package / "ok.py"), layers) and "not in modelplan.LAYERS" in violations("unplaced", str(package / "ok.py"), layers)[0]
