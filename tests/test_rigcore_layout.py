"""Layout of the rigcore modules: two blank lines above every top-level def and class (and above whatever follows one).

docs/TASKS/proposed/rig-core-2026-10-18-the-move-tool-writes-modules-with-no-blank-lines-between-defs.md: `rig/rigcore-move` used to glue the
defs it appended together, so a reader could not see where a function ended. The tool is fixed (tests/test_rigcore_move_tool.py) and the
modules it had written were normalised once, whitespace only, `ast.dump` equal before and after.

`UNNORMALISED` lists the modules left alone on purpose: another branch was editing them when the pass ran, and a whitespace commit over a
file under edit is a merge conflict for nothing. A module on the list that already has the layout fails here (delete its entry); a module
off the list that lacks it fails too.
"""
import ast
import os

import conftest

RIGCORE = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore")
UNNORMALISED = {"preview.py", "gateway.py", "panel/mcp_demos.py", "panel/notices.py", "panel/providers.py", "panel/settings.py"}
HEAVY = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _modules():
    for folder, dirs, names in os.walk(RIGCORE):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(names):
            if name.endswith(".py"):
                path = os.path.join(folder, name)
                yield os.path.relpath(path, RIGCORE).replace(os.sep, "/"), path


def _crowded(path):
    """The lines of top-level defs/classes (and of what follows one) that have fewer than two blank lines above them."""
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    lines = text.split("\n")
    found = []
    prev = None
    for node in ast.parse(text).body:
        start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        lead = start
        while lead - 2 >= 0 and lines[lead - 2].startswith("#") and (prev is None or lead - 1 > prev.end_lineno):
            lead -= 1
        if prev is not None and (isinstance(node, HEAVY) or isinstance(prev, HEAVY)):
            blanks, k = 0, lead - 2
            while k >= 0 and not lines[k].strip():
                blanks += 1
                k -= 1
            if blanks < 2:
                found.append(node.lineno)
        prev = node
    return found


def test_every_module_has_two_blank_lines_around_its_defs():
    crowded = {rel: _crowded(path) for rel, path in _modules() if rel not in UNNORMALISED}
    crowded = {rel: lines for rel, lines in crowded.items() if lines}
    assert not crowded, "defs with fewer than two blank lines above them (module: first lines): %s" % {
        rel: lines[:5] for rel, lines in crowded.items()}


def test_a_module_left_alone_still_needs_it():
    paths = dict(_modules())
    done = sorted(rel for rel in UNNORMALISED if rel in paths and not _crowded(paths[rel]))
    assert not done, "%s already have the layout - delete them from UNNORMALISED" % done
    gone = sorted(rel for rel in UNNORMALISED if rel not in paths)
    assert not gone, "%s no longer exist - delete them from UNNORMALISED" % gone
