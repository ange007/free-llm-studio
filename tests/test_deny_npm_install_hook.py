"""The canvas pre-tool hook clause of rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel:
`devtools-stacks/canvas-workspace/deny-npm-install.py`. A parallel-safe project's rooms must not be
able to run `npm install`/`ci`/`i`, `yarn add`/`install` or `pnpm add`/`install` into the shared
`node_modules` every room's tree symlinks into - dependencies there are installed by the rig instead.
A project that is not marked parallel-safe is entirely unaffected: this file must never touch it.

Loads the real hook file with `importlib`, the same discipline `tests/conftest.py` uses for the host
scripts - never a copy, never a re-implementation.

The hook itself is Linux-only code (it runs inside the agent-canvas container): its `norm()` reasons
about `/workspace/.worktrees/<room>/<leaf>` with hardcoded forward slashes, the same as
`deny-shared-checkout-writes.py` it is modelled on. `os.path.normpath` is native-separator on any
platform this suite happens to run on, so `_posix_paths` (autouse) substitutes `posixpath.normpath`
for the duration of each test here - the one seam a non-Linux test runner needs, without changing one
line of the real file under test.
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
                         "devtools-stacks", "canvas-workspace", "deny-npm-install.py")


@pytest.fixture(autouse=True)
def _posix_paths(monkeypatch):
    monkeypatch.setattr(os.path, "normpath", posixpath.normpath)

_counter = itertools.count()


def _load_hook(shared_root):
    """A fresh import, then `ROOTS` is set directly on the module rather than through
    `SHARED_ROOTS` (which the real file splits on `:` - a Windows path's own drive-letter colon
    makes that env var unusable as a test seam here; the module attribute is the same value it
    would hold either way, and this changes no behaviour of the file itself)."""
    name = "deny_npm_install_test_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, HOOK_PATH)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    module.ROOTS = (str(shared_root).replace("\\", "/"),)
    return module


def _write_policy(mod, tmp_path, policy):
    path = tmp_path / "hook-settings.json"
    path.write_text(json.dumps({"projects": policy}), encoding="utf-8")
    mod.POLICY_FILE = str(path)


def _run(mod, event):
    """(exit_code, parsed_json_or_None) - mirrors hooks-dispatch.py's own stdin/stdout redirection."""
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


def _make_tree(tmp_path, project_leaf, container=""):
    """The shared checkout (`<root>/[<container>/]<leaf>`) and a room's own worktree
    (`<root>/.worktrees/<room>/<leaf>`, always flattened - the worktree never repeats the
    container), the same layout `deny-shared-checkout-writes.py` was written against. The returned
    `workdir` is always forward-slash (the event's own `working_dir`, matched by a hardcoded-`/`
    regex in the real file) - directory creation itself uses pathlib, which is separator-agnostic on
    every platform this may run on."""
    root = tmp_path / "root"
    shared = root / container / project_leaf if container else root / project_leaf
    shared.mkdir(parents=True)
    workdir = root / ".worktrees" / "room0001" / project_leaf
    workdir.mkdir(parents=True)
    workdir_posix = "/".join([str(root).replace("\\", "/"), ".worktrees", "room0001", project_leaf])
    return root, workdir_posix


def _event(workdir, command, tool_name="execute_bash"):
    return {"tool_name": tool_name, "working_dir": workdir, "tool_input": {"command": command}}


def test_refuses_npm_install_in_a_parallel_safe_project(tmp_path):
    root, workdir = _make_tree(tmp_path, "pie-js", "components")
    mod = _load_hook(root)
    _write_policy(mod, tmp_path, {"components/pie-js": {"parallel_safe": True}})
    code, body = _run(mod, _event(workdir, "npm install"))
    assert code == 2
    assert body["decision"] == "deny"
    assert "components/pie-js" in body["reason"]


def test_allows_npm_install_when_project_is_not_parallel_safe(tmp_path):
    root, workdir = _make_tree(tmp_path, "pie-js", "components")
    mod = _load_hook(root)
    _write_policy(mod, tmp_path, {})   # no entry at all: default is not parallel-safe
    code, body = _run(mod, _event(workdir, "npm install"))
    assert code == 0
    assert body is None


def test_allows_npm_install_when_policy_file_is_missing(tmp_path):
    """A rig with no settings store at all must fail open, not deny by default - the same "unknown means
    default" reading the registry's `project_entry()` uses."""
    root, workdir = _make_tree(tmp_path, "pie-js", "components")
    mod = _load_hook(root)
    mod.POLICY_FILE = str(tmp_path / "does-not-exist.json")
    code, body = _run(mod, _event(workdir, "npm install"))
    assert code == 0
    assert body is None


def test_refuses_every_named_install_verb(tmp_path):
    root, workdir = _make_tree(tmp_path, "pie-js", "components")
    mod = _load_hook(root)
    _write_policy(mod, tmp_path, {"components/pie-js": {"parallel_safe": True}})
    for command in ("npm install", "npm ci", "npm i", "yarn add lodash", "pnpm add lodash",
                   "pnpm install", "yarn install"):
        code, body = _run(mod, _event(workdir, command))
        assert code == 2, "expected %r to be refused" % command
        assert body["decision"] == "deny"


def test_allows_ordinary_npm_commands(tmp_path):
    root, workdir = _make_tree(tmp_path, "pie-js", "components")
    mod = _load_hook(root)
    _write_policy(mod, tmp_path, {"components/pie-js": {"parallel_safe": True}})
    for command in ("npm run build", "npm test", "npm run lint", "npm ls", "npm outdated"):
        code, body = _run(mod, _event(workdir, command))
        assert code == 0, "expected %r to pass through, got %r" % (command, body)


def test_allows_when_room_has_no_worktree_of_its_own(tmp_path):
    """A working directory outside `.worktrees/` (an ordinary conversation on the shared checkout) is
    not this guard's business at all, whatever the policy says - it cannot be one of the parallel
    rooms in the first place."""
    root, _workdir = _make_tree(tmp_path, "pie-js", "components")
    mod = _load_hook(root)
    _write_policy(mod, tmp_path, {"components/pie-js": {"parallel_safe": True}})
    shared_posix = "/".join([str(root).replace("\\", "/"), "components", "pie-js"])
    code, body = _run(mod, _event(shared_posix, "npm install"))
    assert code == 0
    assert body is None


def test_allows_when_tool_is_not_a_shell(tmp_path):
    root, workdir = _make_tree(tmp_path, "pie-js", "components")
    mod = _load_hook(root)
    _write_policy(mod, tmp_path, {"components/pie-js": {"parallel_safe": True}})
    event = {"tool_name": "file_editor", "working_dir": workdir,
             "tool_input": {"command": "create", "path": "npm install"}}
    code, body = _run(mod, event)
    assert code == 0
    assert body is None


def test_a_top_level_project_resolves_without_a_container(tmp_path):
    """`vicus`/`kontrl` sit directly under the projects root, not under `libs/`/`components/`."""
    root, workdir = _make_tree(tmp_path, "vicus")
    mod = _load_hook(root)
    _write_policy(mod, tmp_path, {"vicus": {"parallel_safe": True}})
    code, body = _run(mod, _event(workdir, "npm ci"))
    assert code == 2
    assert "vicus" in body["reason"]
