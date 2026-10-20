"""The canvas pre_tool_use hook `devtools-stacks/canvas-workspace/deny-main-tree-writes.py` and the dispatcher's
fail-closed rule for it (rig-canvas-2026-10-11-a-task-room-stages-files-in-the-main-tree).

Measured: room f87a8e05 had a worktree of its own and left 22 files staged in the project's main tree for six days. Its
tests could not run in its tree (`run_tests` refused the library), so it ran `docker run -v <main tree>:/app ... phpunit`
and pointed phpunit at the main tree: routes no older guard judged. This file fixes those routes and checks the old
carve-outs still hold: reads, the room's own tree, another project's `docs/TASKS/`, a room with no worktree.

Both hook files are loaded from disk with `importlib`, never copied.
"""
import importlib.util
import io
import itertools
import json
import os
import sys

import pytest

CANVAS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "devtools-stacks", "canvas-workspace")
_n = itertools.count()


def _load(file_name):
    name = "main_tree_test_%d" % next(_n)
    spec = importlib.util.spec_from_file_location(name, os.path.join(CANVAS, file_name))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A projects root: libs/php-foundation and vicus (main trees), and this room's worktree on php-foundation."""
    root = tmp_path / "ws"
    for rel in ("libs/php-foundation", "vicus", ".worktrees/abc12345-room/php-foundation"):
        (root / rel).mkdir(parents=True)
    (root / "libs/php-foundation/.git").mkdir()
    (root / "vicus/.git").mkdir()
    (root / "vicus/docs/TASKS").mkdir(parents=True)
    monkeypatch.setenv("SHARED_ROOTS", str(root))
    return {"root": str(root), "own": str(root / ".worktrees/abc12345-room/php-foundation"),
            "main": str(root / "libs/php-foundation"), "other": str(root / "vicus")}


def _run(mod, event):
    saved_in, saved_out = sys.stdin, sys.stdout
    sys.stdin = io.StringIO(json.dumps(event))
    out = io.StringIO()
    sys.stdout = out
    try:
        code = mod.main()
    finally:
        sys.stdin, sys.stdout = saved_in, saved_out
    text = out.getvalue().strip()
    return code, (json.loads(text) if text else None)


def shell(world, command, working_dir=None):
    return {"tool_name": "terminal", "working_dir": working_dir or world["own"], "tool_input": {"command": command}}


def edit(world, verb, path, tool="file_editor", working_dir=None):
    return {"tool_name": tool, "working_dir": working_dir or world["own"],
            "tool_input": {"command": verb, "path": path}}


def refused(world, event):
    code, out = _run(_load("deny-main-tree-writes.py"), event)
    return code == 2 and out and out["decision"] == "deny", out


# --- file edits ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("verb", ["create", "str_replace", "insert"])
def test_edit_in_own_main_tree_is_refused_and_names_the_same_path_in_the_room_tree(world, verb):
    ok, out = refused(world, edit(world, verb, world["main"] + "/tests/Feature/AuthTest.php"))
    assert ok
    assert world["own"] + "/tests/Feature/AuthTest.php" in out["reason"]


def test_any_edit_tool_is_judged_not_only_the_one_called_file_editor(world):
    ok, _ = refused(world, edit(world, "create", world["main"] + "/x.php", tool="str_replace_based_edit_tool"))
    assert ok


def test_edit_in_another_projects_main_tree_is_refused_but_its_task_files_are_not(world):
    assert refused(world, edit(world, "create", world["other"] + "/src/x.php"))[0]
    assert not refused(world, edit(world, "create", world["other"] + "/docs/TASKS/new-task.md"))[0]


def test_edits_in_own_tree_and_views_of_the_main_tree_pass(world):
    assert not refused(world, edit(world, "create", world["own"] + "/tests/x.php"))[0]
    assert not refused(world, edit(world, "view", world["main"] + "/composer.json"))[0]


# --- shell: directory options, mounts, interpreters -----------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "make -C {main} test",
    "npm --prefix {main} run build",
    "tar -xzf /tmp/a.tgz -C {main}",
    "unzip -o /tmp/a.zip -d {main}/tests",
    "curl -sL https://example.test/x -o {main}/x.json",
    "cd {own} && tar -xf a.tar -C {main}",
])
def test_a_directory_option_naming_the_main_tree_on_a_writing_verb_is_refused(world, command):
    ok, out = refused(world, shell(world, command.format(main=world["main"], own=world["own"])))
    assert ok and world["own"] in out["reason"]


@pytest.mark.parametrize("command", [
    "docker run --rm -v {main}:/app -w /app php:8.3-cli ./vendor/bin/phpunit",
    "docker run --rm --volume {main}:/app php:8.3-cli true",
    "docker run --rm --mount type=bind,source={main},target=/app php:8.3-cli true",
])
def test_a_read_write_mount_of_the_main_tree_is_refused(world, command):
    assert refused(world, shell(world, command.format(main=world["main"])))[0]


def test_a_read_only_mount_and_a_mount_of_the_own_tree_pass(world):
    assert not refused(world, shell(world, "docker run --rm -v %s:/app:ro php:8.3-cli true" % world["main"]))[0]
    assert not refused(world, shell(world, "docker run --rm -v %s:/app php:8.3-cli true" % world["own"]))[0]


def test_an_interpreter_writing_a_main_tree_path_is_refused_but_running_a_script_from_it_is_not(world):
    code = "php -r 'file_put_contents(\"%s/tests/x.php\", \"<?php\");'" % world["main"]
    assert refused(world, shell(world, code))[0]
    assert not refused(world, shell(world, "php %s/vendor/bin/phpunit --configuration %s/phpunit.xml"
                                    % (world["main"], world["own"])))[0]


def test_reads_with_a_directory_option_pass(world):
    for command in ("git -C %s status --short" % world["main"], "find %s -name '*.php'" % world["main"],
                    "ls %s/tests" % world["main"], "grep -rn Auth %s/src" % world["main"]):
        assert not refused(world, shell(world, command))[0], command


# --- who is judged ----------------------------------------------------------------------------------------------------

def test_a_room_without_a_worktree_is_not_judged(world):
    event = shell(world, "make -C %s test" % world["main"], working_dir=world["main"])
    assert not refused(world, event)[0]


def test_an_unreadable_event_and_a_tool_with_no_arguments_pass(world):
    mod = _load("deny-main-tree-writes.py")
    sys.stdin = io.StringIO("not json")
    try:
        assert mod.main() == 0
    finally:
        sys.stdin = sys.__stdin__
    assert not refused(world, {"tool_name": "think", "working_dir": world["own"], "tool_input": {}})[0]


# --- the dispatcher ------------------------------------------------------------------------------------------------------

def test_the_dispatcher_runs_the_guard_between_the_canonical_and_git_guards():
    disp = _load("hooks-dispatch.py")
    order = list(disp.ORDER)
    assert order.index("deny-canonical-tree-writes") < order.index("deny-main-tree-writes") < order.index("deny-git-writes")


def test_the_dispatcher_refuses_a_plain_main_tree_write_when_the_guard_is_broken(world, capsys, monkeypatch):
    disp = _load("hooks-dispatch.py")
    monkeypatch.setattr(disp, "ROOTS", (world["root"],))

    def fake_run(name, payload):
        if name == disp.MAIN_GUARD:
            disp.BROKEN.add(name)
        return 0, ""

    monkeypatch.setattr(disp, "run", fake_run)
    event = edit(world, "create", world["main"] + "/tests/x.php")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(event)))
    assert disp.main() == 2
    assert "write refused by hook" in capsys.readouterr().out


def test_the_dispatcher_lets_reads_and_foreign_rooms_through_when_the_guard_is_broken(world, monkeypatch):
    disp = _load("hooks-dispatch.py")
    monkeypatch.setattr(disp, "ROOTS", (world["root"],))
    read = json.dumps(shell(world, "ls %s/tests" % world["main"]))
    no_tree = json.dumps(shell(world, "cp a %s/x" % world["main"], working_dir=world["main"]))
    own = json.dumps(shell(world, "cp a %s/x" % world["own"]))
    assert not disp.plainly_writes_main_tree(read)
    assert not disp.plainly_writes_main_tree(no_tree)
    assert not disp.plainly_writes_main_tree(own)
    assert disp.plainly_writes_main_tree(json.dumps(shell(world, "cp a %s/x" % world["main"])))
