"""rig-apphost-2026-10-25-the-npm-script-allow-list-has-one-owner: `packspec.NPM_SCRIPTS` is THE list of npm scripts a room may run.

Three hand-kept lists differed (sk-run's `npm` verb had `lint:fix`, checkplan and the canvas hook did not). Now sk-run reads packspec on the
app host, checkplan's check list is `packspec.NPM_CHECKS` (the list minus `NPM_WRITES`), and the two copies that cannot import it (the
canvas hook, in a container with no rigcore; the run_npm_script tool's description, in a baked image) are held equal here.
"""
import ast
import os
import re

import conftest
import rigcore.common.checkplan as checkplan
import rigcore.common.packspec as packspec

ROOT = conftest.REPO_ROOT


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def test_checkplan_reads_the_one_list_and_a_writing_script_is_no_check():
    assert checkplan.NPM_SCRIPTS is packspec.NPM_CHECKS
    assert "lint:fix" in packspec.NPM_SCRIPTS and "lint:fix" not in checkplan.NPM_SCRIPTS
    assert set(packspec.NPM_CHECKS) | set(packspec.NPM_WRITES) == set(packspec.NPM_SCRIPTS)


def test_the_hook_copy_is_the_check_list():
    tree = ast.parse(_read("devtools-stacks", "canvas-workspace", "deny-test-runner.py"))
    copy = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "NPM_SCRIPTS" for t in n.targets)]
    assert copy == [packspec.NPM_CHECKS]


def test_the_tool_description_is_the_check_list():
    tree = ast.parse(_read("devtools-stacks", "serverkit-mcp", "server.py"))
    doc = [ast.get_docstring(n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_npm_script"][0]
    assert tuple(s.strip() for s in re.search(r"Allowed scripts: ([^.]+)\.", doc).group(1).split(",")) == packspec.NPM_CHECKS


def test_sk_run_names_no_script_and_reads_packspec():
    verbs = _read("devtools-stacks", "app-host-scripts", "sk-run-verbs.sh")
    body = verbs.split("verb_npm() {")[1].split("\n}\n")[0]
    assert "packspec.NPM_SCRIPTS" in body and "case " not in body
    for script in packspec.NPM_SCRIPTS:
        assert "%s)" % script not in body and "|%s|" % script not in body, script


def test_no_other_python_source_keeps_a_list_of_npm_scripts():
    """A tuple literal holding `type-check:checkjs` (a name only an npm list carries) lives only in packspec and the hook's copy."""
    allowed = {"devtools-stacks/rig-core/rigcore/common/packspec.py", "devtools-stacks/canvas-workspace/deny-test-runner.py"}
    found = set()
    for folder, dirs, names in os.walk(os.path.join(ROOT, "devtools-stacks")):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules", ".git")]
        for name in names:
            if name.endswith(".py") and ".bak" not in name:
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8", errors="replace") as handle:
                    if re.search(r"""\(\s*["']test["'],\s*["']build["'][^)]*["']type-check:checkjs["']""", handle.read()):
                        found.add(os.path.relpath(path, ROOT).replace(os.sep, "/"))
    assert found <= allowed, found - allowed
