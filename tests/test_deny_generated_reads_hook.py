"""rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context, item (2):
`devtools-stacks/canvas-workspace/deny-generated-reads.py`.

Rooms on small models ran 41-52k prompt tokens per call; generated files a room can land in are 8-28k
lines each (vicus/_ide_helper.php 28,134, kontrl/_ide_helper.php 21,375, pie-js examples/pie-core.js
8,488). The hook refuses a whole read of a generated/vendored file, lets bounded slices through, and
steers `grep -r` to exclude them. Loads the real hook file (never a copy), and also drives it through
hooks-dispatch.py's own loader the way the canvas SDK does.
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

HOOK_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "devtools-stacks", "canvas-workspace")
HOOK_PATH = os.path.join(HOOK_DIR, "deny-generated-reads.py")
_counter = itertools.count()


@pytest.fixture(autouse=True)
def _posix_paths(monkeypatch):
    monkeypatch.setattr(os.path, "normpath", posixpath.normpath)


def _load(path=HOOK_PATH, prefix="deny_generated_reads_test"):
    name = "%s_%d" % (prefix, next(_counter))
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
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


def _view(path, **extra):
    args = {"command": "view", "path": path}
    args.update(extra)
    return {"tool_name": "file_editor", "tool_input": args, "working_dir": "/workspace/vicus"}


def _term(command, working_dir="/workspace/vicus"):
    return {"tool_name": "terminal", "tool_input": {"command": command}, "working_dir": working_dir}


@pytest.mark.parametrize("path", [
    "/workspace/vicus/_ide_helper.php", "/workspace/kontrl/_ide_helper_models.php",
    "/workspace/kontrl/.phpstorm.meta.php", "/workspace/site/public/app.min.js",
    "/workspace/pie-js/examples/pie-core.js", "/workspace/pie-js/dist/index.js",
    "/workspace/x/build/out.js", "/workspace/vicus/vendor/laravel/framework/src/A.php",
    "/workspace/x/node_modules/p/index.js"])
def test_a_whole_view_of_a_generated_or_vendored_file_is_refused_with_a_reason(path):
    code, out = _run(_load(), _view(path))
    assert code == 2
    assert out["decision"] == "deny"
    assert path in out["reason"]


def test_a_ranged_view_passes_and_ordinary_files_pass():
    mod = _load()
    assert _run(mod, _view("/workspace/vicus/_ide_helper.php", view_range=[1, 40]))[0] == 0
    assert _run(mod, _view("/workspace/vicus/app/Models/User.php"))[0] == 0
    assert _run(mod, _view("/workspace/pie-js/examples/README.md"))[0] == 0


@pytest.mark.parametrize("command", [
    "cat _ide_helper.php", "cat /workspace/vicus/vendor/a/b.php", "grep -n Foo _ide_helper.php",
    "cd app && less dist/bundle.js", "rg Foo node_modules/pkg/index.js", "wc -l x.min.js"])
def test_shell_reads_of_generated_files_are_refused(command):
    code, out = _run(_load(), _term(command))
    assert code == 2, command
    assert "Refused" in out["reason"]


@pytest.mark.parametrize("command", [
    "cat app/Models/User.php", "head -50 _ide_helper.php", "sed -n '1,40p' vendor/a/b.php",
    "tail -n 20 dist/bundle.js", "grep -n vendor app/config.php", "ls vendor", "echo cat _ide_helper.php"])
def test_bounded_slices_and_ordinary_commands_pass(command):
    assert _run(_load(), _term(command))[0] == 0, command


def test_recursive_grep_is_steered_to_exclude_vendored_and_generated_files():
    mod = _load()
    code, out = _run(mod, _term("grep -rn getUser ."))
    assert code == 2
    assert "--exclude-dir" in out["reason"] and "_ide_helper" in out["reason"]
    assert _run(mod, _term("grep -Rin foo"))[0] == 2
    ok = "grep -rn getUser --exclude-dir={vendor,node_modules,dist,build} --exclude='_ide_helper*' app"
    assert _run(mod, _term(ok))[0] == 0


def test_per_project_readignore_adds_patterns(tmp_path):
    proj = tmp_path / "proj"
    (proj / ".freellm").mkdir(parents=True)
    (proj / ".freellm" / "readignore").write_text("# generated\ndocs/generated/\n*.snap\n")
    (proj / "docs" / "generated").mkdir(parents=True)
    (proj / "docs" / "generated" / "a.txt").write_text("x")
    root = str(proj).replace("\\", "/")
    mod = _load()
    assert _run(mod, _view(root + "/docs/generated/a.txt"))[0] == 2
    assert _run(mod, _view(root + "/tests/x.snap"))[0] == 2
    assert _run(mod, _view(root + "/docs/guide.md"))[0] == 0
    assert _run(mod, _term("cat docs/generated/a.txt", working_dir=root))[0] == 2


def test_unreadable_events_and_other_tools_pass():
    mod = _load()
    saved = sys.stdin
    sys.stdin = io.StringIO("not json")
    try:
        assert mod.main() == 0
    finally:
        sys.stdin = saved
    assert _run(mod, {"tool_name": "think", "tool_input": {"command": "cat _ide_helper.php"}})[0] == 0


def test_the_dispatcher_runs_it_and_a_refusal_wins(monkeypatch):
    dispatch = _load(os.path.join(HOOK_DIR, "hooks-dispatch.py"), "hooks_dispatch_test")
    monkeypatch.setattr(dispatch, "HOOK_DIR", HOOK_DIR)
    assert "deny-generated-reads" in dispatch.ORDER
    assert dispatch.ORDER.index("deny-generated-reads") < dispatch.ORDER.index("big-read-guard")
    code, out = dispatch.run("deny-generated-reads", json.dumps(_view("/workspace/vicus/_ide_helper.php")))
    assert code == 2 and "deny" in out
