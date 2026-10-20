"""`devtools-stacks/canvas-workspace/deny-test-runner.py` (docs/research/2026-10-12-nfs-and-room-tests.md, P1): a test runner
started from a room's tree in the canvas container is refused with the exact ServerKit call to use instead - but only when a
verb exists for the tree's toolchain, and never for a reviewer room, a read, or a tree outside a project.

Loads the real hook file; the trees are real directories under tmp_path (the hook looks at package.json, artisan, ...).
"""
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import sys

import pytest

HOOK_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "devtools-stacks", "canvas-workspace", "deny-test-runner.py")
_counter = itertools.count()
_FILESTORE = importlib.machinery.SourceFileLoader(
    "filestore_for_deny_test_runner",
    os.path.join(os.path.dirname(HOOK_PATH), "..", "rig-core", "rigcore", "common", "filestore.py")).load_module()


def _load(root, state_dir):
    name = "deny_test_runner_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, HOOK_PATH)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    module.ROOTS = (str(root),)
    module.STATE_DIR = str(state_dir)
    module.store = lambda: _FILESTORE            # installed next to the hook on the canvas; the rig's own copy here
    return module


def _run(mod, event):
    saved_in, saved_out = sys.stdin, sys.stdout
    sys.stdin = io.StringIO(json.dumps(event))
    captured = io.StringIO()
    sys.stdout = captured
    try:
        code = mod.main()
    finally:
        sys.stdin, sys.stdout = saved_in, saved_out
    out = captured.getvalue().strip()
    return code, (json.loads(out) if out else None)


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "root"
    state = tmp_path / "state"
    return root, state, _load(root, state)


def _tree(root, leaf="vicus", files=None, room="abcd1234-room", container=""):
    """A room's worktree `<root>/.worktrees/<room>/<leaf>` with the given files ({name: text})."""
    tree = root / ".worktrees" / room / leaf
    tree.mkdir(parents=True, exist_ok=True)
    for name, text in (files or {}).items():
        (tree / name).write_text(text, encoding="utf-8")
    return str(tree)


def _event(workdir, command, tool="terminal", session="sess1"):
    return {"tool_name": tool, "working_dir": workdir, "session_id": session, "tool_input": {"command": command}}


NODE = {"package.json": json.dumps({"scripts": {"test": "vitest run", "test:coverage": "vitest run --coverage"}})}
PHP_APP = {"artisan": "<?php", "composer.json": "{}", "phpunit.xml": "<phpunit/>"}
PHP_PKG = {"composer.json": "{}", "phpunit.xml": "<phpunit/>"}


@pytest.mark.parametrize("command, tool, args", [
    ("npx vitest run src/a.test.ts", "run_unit_spec", 'spec="src/a.test.ts"'),
    ("vitest run src/a.test.ts", "run_unit_spec", 'spec="src/a.test.ts"'),
    ("npx vitest", "run_npm_script", 'script="test"'),
    ("npx jest", "run_npm_script", 'script="test"'),
    ("npm test", "run_npm_script", 'script="test"'),
    ("npm run test", "run_npm_script", 'script="test"'),
    ("pnpm test", "run_npm_script", 'script="test"'),
    ("yarn test", "run_npm_script", 'script="test"'),
    ("npm run test:coverage", "run_npm_script", 'script="test:coverage"'),
    ("CI=1 timeout 300 npm test 2>&1 | tail -20", "run_npm_script", 'script="test"'),
])
def test_node_runner_forms_are_refused_with_the_call(env, command, tool, args):
    root, _state, mod = env
    code, body = _run(mod, _event(_tree(root, files=NODE), command))
    assert code == 2 and body["decision"] == "deny"
    reason = body["reason"]
    assert tool + "(" in reason and args in reason and 'app="vicus"' in reason and 'worktree="abcd1234"' in reason


@pytest.mark.parametrize("command, tool, extra", [
    ("php artisan test", "run_tests", ""),
    ("php artisan test --filter=FooTest", "run_tests", 'filter="FooTest"'),
    ("php artisan test tests/Feature/FooTest.php", "run_tests", 'filter="FooTest"'),
    ("vendor/bin/pest", "run_tests", ""),
    ("vendor/bin/phpunit --filter FooTest", "run_phpunit", 'filter="FooTest"'),
    ("./vendor/bin/phpunit", "run_phpunit", ""),
    ("php vendor/bin/phpunit", "run_phpunit", ""),
])
def test_php_runner_forms_are_refused_with_the_call(env, command, tool, extra):
    root, _state, mod = env
    code, body = _run(mod, _event(_tree(root, files=PHP_APP), command))
    assert code == 2
    assert tool + "(" in body["reason"] and extra in body["reason"]


def test_phpunit_in_a_php_package_without_artisan_uses_run_phpunit(env):
    root, _state, mod = env
    code, body = _run(mod, _event(_tree(root, "poster-gen", PHP_PKG), "vendor/bin/phpunit"))
    assert code == 2 and "run_phpunit(" in body["reason"]


def test_playwright_with_a_compose_stack_is_refused_to_run_e2e(env):
    root, _state, mod = env
    files = dict(NODE, **{"compose.yaml": "services: {}"})
    code, body = _run(mod, _event(_tree(root, files=files), "npx playwright test e2e/a.spec.ts"))
    assert code == 2 and 'run_e2e(' in body["reason"] and 'spec="e2e/a.spec.ts"' in body["reason"]


def test_cd_into_a_subdirectory_still_resolves_the_project(env):
    root, _state, mod = env
    tree = _tree(root, files=NODE)
    code, body = _run(mod, _event(tree, "cd packages/core && npx vitest run src/x.test.ts"))
    assert code == 2 and "run_unit_spec(" in body["reason"]


def test_a_component_is_named_by_its_leaf(env):
    root, _state, mod = env
    code, body = _run(mod, _event(_tree(root, "pie-js", NODE), "npm test"))
    assert code == 2 and 'app="pie-js"' in body["reason"]


# ---- no verb: allowed ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("command, files", [
    ("pytest tests", {"pyproject.toml": ""}),
    ("python3 -m pytest -q", {"pyproject.toml": ""}),
    ("npm test", {"package.json": json.dumps({"scripts": {"build": "x"}})}),         # no test script
    ("npx jest", {}),                                                                # no package.json
    ("npm run test:e2e", NODE),                                                      # a script sk-run does not allow
    ("npx vitest run --config vitest.other.ts src/a.test.ts", NODE),                 # unit does not pass --config
    ("npx vitest run src/a.test.ts src/b.test.ts", NODE),                            # unit takes one spec
    ("vendor/bin/phpunit", {"composer.json": "{}"}),                                 # no phpunit config, no artisan
    ("php artisan test", {"composer.json": "{}"}),                                   # no artisan
    ("npx playwright test", NODE),                                                   # no compose stack
])
def test_a_runner_without_a_verb_is_allowed(env, command, files):
    root, state, mod = env
    code, body = _run(mod, _event(_tree(root, files=files), command))
    assert code == 0 and body is None
    assert not os.path.exists(str(state))          # nothing counted


# ---- outside room/project trees, reviewers, reads -------------------------------------------------------------

def test_a_runner_outside_any_project_tree_is_allowed(env, tmp_path):
    _root, _state, mod = env
    other = tmp_path / "elsewhere"
    other.mkdir()
    (other / "package.json").write_text(NODE["package.json"])
    assert _run(mod, _event(str(other), "npm test"))[0] == 0
    assert _run(mod, _event("/tmp", "npm test"))[0] == 0


def test_a_projects_own_checkout_is_a_project_tree_without_a_worktree_key(env):
    root, _state, mod = env
    tree = root / "vicus"
    tree.mkdir(parents=True)
    (tree / "package.json").write_text(NODE["package.json"])
    code, body = _run(mod, _event(str(tree), "npm test"))
    assert code == 2 and 'app="vicus"' in body["reason"] and "worktree=" not in body["reason"]


def test_a_reviewer_room_is_unaffected(env):
    root, _state, mod = env
    tree = _tree(root, files=NODE, room="rev-abcd1234")
    assert _run(mod, _event(tree, "npm test"))[0] == 0


@pytest.mark.parametrize("command", [
    "grep -rn vitest src", "cat package.json", "ls node_modules/.bin | grep jest", "git log --oneline -- vitest.config.ts",
    "echo npm test", "npx vitest --version", "npm test --help", "npm run build", "npm install",
])
def test_reads_and_other_commands_are_unaffected(env, command):
    root, _state, mod = env
    assert _run(mod, _event(_tree(root, files=NODE), command))[0] == 0


def test_non_shell_tools_are_unaffected(env):
    root, _state, mod = env
    event = _event(_tree(root, files=NODE), "npm test", tool="file_editor")
    assert _run(mod, event)[0] == 0


# ---- counting, and not stranding a room -----------------------------------------------------------------------

def test_refusals_are_counted_per_room_and_runner(env):
    root, state, mod = env
    tree = _tree(root, files=NODE)
    _run(mod, _event(tree, "npm test"))
    _run(mod, _event(tree, "npx vitest run src/a.test.ts"))
    _run(mod, _event(tree, "npm test"))
    counted = json.loads((state / "test-runner-guard-sess1.json").read_text())
    assert counted["refusals"] == 3 and counted["by_runner"] == {"npm test": 2, "vitest": 1}


def test_a_room_is_let_through_after_too_many_refusals(env):
    root, _state, mod = env
    tree = _tree(root, files=NODE)
    codes = [_run(mod, _event(tree, "npm test"))[0] for _ in range(mod.MAX_REFUSALS + 2)]
    assert codes[:mod.MAX_REFUSALS] == [2] * mod.MAX_REFUSALS and codes[mod.MAX_REFUSALS:] == [0, 0]


def test_the_guard_is_in_the_dispatchers_order():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(repo, "devtools-stacks", "canvas-workspace", "hooks-dispatch.py"), encoding="utf-8").read()
    assert '"deny-test-runner"' in text
