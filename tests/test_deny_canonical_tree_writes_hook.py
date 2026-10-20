"""The canvas pre_tool_use hook for
rig-canvas-2026-09-29-a-room-can-write-into-the-live-project-tree:
`devtools-stacks/canvas-workspace/deny-canonical-tree-writes.py`.

Measured: room 00bb4905 ran `cd /workspace/vicus && composer install --no-dev` in the canonical
checkout instead of its own worktree, rewriting the live `vendor/` and crash-looping `vicus-queue`.
Two refusals, for a room with a worktree of its own: (1) a `cd`/`pushd` into the canonical checkout of
any project or another room's worktree, even when nothing else in the command names a path at all;
(2) composer/npm/yarn/pnpm install-family commands anywhere, own worktree included - dependencies go
through `sk-run install`.

Loads the real hook file with `importlib`, the same discipline every other hook test here uses -
never a copy. `_posix_paths` (autouse) substitutes `posixpath.normpath` so the hardcoded-`/` regexes
this file shares with `deny-shared-checkout-writes.py` read correctly on a non-Linux test runner too.
"""
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import posixpath
import sys

import pytest

HOOK_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "devtools-stacks", "canvas-workspace", "deny-canonical-tree-writes.py")


@pytest.fixture(autouse=True)
def _posix_paths(monkeypatch):
    monkeypatch.setattr(os.path, "normpath", posixpath.normpath)


_counter = itertools.count()


def _load_hook(shared_root):
    name = "deny_canonical_tree_writes_test_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, HOOK_PATH)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    module.ROOTS = (str(shared_root).replace("\\", "/"),)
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


def _make_tree(tmp_path, project_leaf, container="", other_leaf=None):
    """The canonical checkout(s) and a room's own worktree, the same layout
    `deny-shared-checkout-writes.py` was written against. `other_leaf`, when given, is a second,
    unrelated project's own checkout (for the cross-project `cd` case)."""
    root = tmp_path / "root"
    shared = root / container / project_leaf if container else root / project_leaf
    (shared / ".git").mkdir(parents=True)
    workdir = root / ".worktrees" / "room0001" / project_leaf
    workdir.mkdir(parents=True)
    workdir_posix = "/".join([str(root).replace("\\", "/"), ".worktrees", "room0001", project_leaf])
    shared_posix = "/".join([str(root).replace("\\", "/")] + ([container] if container else []) + [project_leaf])
    if other_leaf:
        (root / other_leaf / ".git").mkdir(parents=True)
    return root, workdir_posix, shared_posix


def _event(workdir, command, tool_name="execute_bash"):
    return {"tool_name": tool_name, "working_dir": workdir, "tool_input": {"command": command}}


# ------------------------------------------------------------------ install anywhere

def test_refuses_composer_install_in_its_own_worktree(tmp_path):
    root, workdir, _shared = _make_tree(tmp_path, "vicus")
    mod = _load_hook(root)
    code, body = _run(mod, _event(workdir, "composer install --no-dev"))
    assert code == 2
    assert body["decision"] == "deny"
    assert "sk-run install" in body["reason"]


def test_refuses_every_named_install_verb_anywhere(tmp_path):
    root, workdir, _shared = _make_tree(tmp_path, "vicus")
    mod = _load_hook(root)
    for command in ("composer install", "composer update", "composer require foo/bar",
                    "npm install", "npm ci", "npm add lodash", "yarn add lodash", "yarn install",
                    "pnpm add lodash", "pnpm install"):
        code, body = _run(mod, _event(workdir, command))
        assert code == 2, "expected %r to be refused" % command


def test_allows_ordinary_commands_in_its_own_worktree(tmp_path):
    root, workdir, _shared = _make_tree(tmp_path, "vicus")
    mod = _load_hook(root)
    for command in ("composer dump-autoload", "npm run build", "npm test", "php artisan test",
                    "ls -la", "git status"):
        code, body = _run(mod, _event(workdir, command))
        assert code == 0, "expected %r to pass through, got %r" % (command, body)


def test_allows_when_room_has_no_worktree_of_its_own(tmp_path):
    root, _workdir, shared = _make_tree(tmp_path, "vicus")
    mod = _load_hook(root)
    code, body = _run(mod, _event(shared, "composer install"))
    assert code == 0
    assert body is None


def test_allows_when_tool_is_not_a_shell(tmp_path):
    root, workdir, _shared = _make_tree(tmp_path, "vicus")
    mod = _load_hook(root)
    event = {"tool_name": "file_editor", "working_dir": workdir,
             "tool_input": {"command": "create", "path": "composer install"}}
    code, body = _run(mod, event)
    assert code == 0
    assert body is None


# ------------------------------------------------------------------ cd into the canonical tree

def test_refuses_cd_into_the_canonical_checkout_then_install(tmp_path):
    """The exact measured shape: 00bb4905's `cd /workspace/vicus && composer install --no-dev`."""
    root, workdir, shared = _make_tree(tmp_path, "vicus")
    mod = _load_hook(root)
    code, body = _run(mod, _event(workdir, "cd %s && composer install --no-dev" % shared))
    assert code == 2
    assert body["decision"] == "deny"
    # either refusal (install-anywhere or cd-into-shared) is a correct answer for this exact command;
    # what matters is that at least one of them fires - this asserts to the more specific one.
    assert "install" in body["reason"] or "SHARED" in body["reason"]


def test_refuses_a_bare_cd_into_the_canonical_checkout_with_no_install_at_all(tmp_path):
    """No install verb anywhere - only the install-anywhere check could not have caught this; the
    cd-detection is the only thing that can."""
    root, workdir, shared = _make_tree(tmp_path, "vicus")
    mod = _load_hook(root)
    code, body = _run(mod, _event(workdir, "cd %s && ls -la" % shared))
    assert code == 2
    assert body["decision"] == "deny"
    assert "SHARED" in body["reason"]
    assert workdir in body["reason"]


def test_allows_cd_within_its_own_worktree(tmp_path):
    root, workdir, _shared = _make_tree(tmp_path, "vicus")
    mod = _load_hook(root)
    code, body = _run(mod, _event(workdir, "cd %s/database && ls" % workdir))
    assert code == 0
    assert body is None


def test_refuses_cd_into_another_rooms_worktree(tmp_path):
    root, workdir, _shared = _make_tree(tmp_path, "vicus")
    other_room = "/".join([str(root).replace("\\", "/"), ".worktrees", "room0002", "vicus"])
    os.makedirs(other_room, exist_ok=True)
    mod = _load_hook(root)
    code, body = _run(mod, _event(workdir, "cd %s && ls" % other_room))
    assert code == 2
    assert "room0002" in body["reason"] or "another room" in body["reason"]


def test_refuses_cd_into_a_different_project_checkout(tmp_path):
    root, workdir, _shared = _make_tree(tmp_path, "vicus", other_leaf="kontrl")
    mod = _load_hook(root)
    other = "/".join([str(root).replace("\\", "/"), "kontrl"])
    code, body = _run(mod, _event(workdir, "cd %s && ls" % other))
    assert code == 2
    assert "kontrl" in body["reason"]


def test_allows_cd_into_a_different_projects_docs_tasks(tmp_path):
    """The one cross-project exception `deny-shared-checkout-writes.py` also carves out."""
    root, workdir, _shared = _make_tree(tmp_path, "vicus", other_leaf="kontrl")
    mod = _load_hook(root)
    other_tasks = "/".join([str(root).replace("\\", "/"), "kontrl", "docs", "TASKS"])
    code, body = _run(mod, _event(workdir, "cd %s && ls" % other_tasks))
    assert code == 0
    assert body is None


def test_a_top_level_project_resolves_without_a_container(tmp_path):
    root, workdir, shared = _make_tree(tmp_path, "kontrl")
    mod = _load_hook(root)
    code, body = _run(mod, _event(workdir, "cd %s && ls" % shared))
    assert code == 2
    assert "kontrl" in body["reason"] or "SHARED" in body["reason"]
