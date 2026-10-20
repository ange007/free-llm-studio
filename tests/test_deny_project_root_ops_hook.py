"""The canvas pre_tool_use hook `devtools-stacks/canvas-workspace/deny-project-root-ops.py`.

Incident 2026-10-05: a room (worktree of a shared package) ran `mv /workspace/<app> /workspace/<app>_temp`.
Docker then created an empty directory where the app had been, the cloud sync switched itself off, and
the app's stack restart-looped for ~37 h. The guard that existed (`deny-shared-checkout-writes.py`)
looked only at a `mv`'s LAST argument, and `<app>_temp` matched nothing. Two things are tested here: the
new guard refuses moving, renaming, deleting or replacing a top-level project directory (names come
from the tree - the test uses made-up ones), and the old guard now also judges a move's sources.
"""
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import sys

import pytest

CW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                  "devtools-stacks", "canvas-workspace")
_counter = itertools.count()


def _load(filename, root):
    name = "hook_under_test_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, os.path.join(CW, filename))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    module.ROOTS = (root,)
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
def tree(tmp_path):
    root = tmp_path / "ws"
    (root / "appone" / ".git").mkdir(parents=True)
    (root / "apptwo" / ".git").mkdir(parents=True)
    (root / "libs" / "@pkgs" / "thing" / ".git").mkdir(parents=True)
    (root / "components" / "widget" / ".git").mkdir(parents=True)
    own = root / ".worktrees" / "room0001" / "@pkgs"
    own.mkdir(parents=True)
    return {"root": str(root).replace("\\", "/"), "own": str(own).replace("\\", "/")}


def _event(workdir, command, tool="execute_bash"):
    return {"tool_name": tool, "working_dir": workdir, "tool_input": {"command": command}}


def _guard(tree):
    return _load("deny-project-root-ops.py", tree["root"])


REFUSED = [
    "mv {root}/appone {root}/appone_temp",                       # the incident, verbatim shape
    "mv {root}/appone/ {root}/elsewhere",
    "mv -f {root}/apptwo /tmp/x",
    "mv {root}/libs/@pkgs /tmp/x",
    "mv {root}/components/widget {root}/components/widget2",
    "mv {root}/libs /tmp/libs-old",
    "mv {root} /tmp/whole",
    "cd {root} && mv appone appone_temp",
    "cd {root}/appone && mv . ../appone_temp",
    "cd {root} ; rm -rf apptwo",
    "rm -rf {root}/appone",
    "rm -r {root}/libs/@pkgs",
    "rm -rf {root}/*",
    "rm -rf {root}/app*",
    "rmdir {root}/apptwo",
    "sudo rm -rf {root}/appone",
    "env X=1 mv {root}/appone /tmp/x",
    "bash -c 'mv {root}/appone /tmp/x'",
    "cp -r {root}/appone {root}/appone_temp",
    "cp -a {root}/apptwo /tmp/copy",
    "cp -rT /tmp/x {root}/appone",
    "rsync -a --delete /tmp/x/ {root}/appone/",
    "rsync -a --delete-after /tmp/x/ {root}/appone",
    "find {root}/appone -delete",
    "find {root}/appone -type f -exec rm {{}} +",
    "ln -sfn /tmp/x {root}/appone",
    "ln -sT /tmp/x {root}/apptwo",
    "python3 -c \"import os; os.rename('{root}/appone', '{root}/appone_temp')\"",
    "python3 -c \"import shutil; shutil.rmtree('{root}/apptwo')\"",
    "node -e \"require('fs').renameSync('{root}/appone', '{root}/x')\"",
    "mv {root}/.worktrees /tmp/trees",
]

ALLOWED = [
    "mv {own}/a.txt {own}/b.txt",                                # inside the room's own tree
    "mv {own}/src {own}/src2",
    "rm -rf {own}/node_modules",
    "cp -r {own}/src {own}/src-copy",
    "cp {root}/appone/README.md {own}/README.md",                # a file out of a project, not the project
    "cp -r {root}/appone/docs {own}/docs",                       # a subdirectory, not the project
    "mv {own}/x.txt {root}/appone/x.txt",                        # a file INTO a project dir is not this guard's rule
    "mv {own}/x.txt -t {root}/appone/",
    "rm {root}/appone/tmp.txt",
    "rm -rf {root}/appone/node_modules",
    "rsync -a --delete {own}/dist/ {own}/out/",
    "find {own} -name '*.orig' -delete",
    "find {root}/appone -name '*.php'",                          # read-only find
    "ln -s {root}/appone {own}/link",
    "ls {root}",
    "grep -rn 'os.rename' {root}/appone",                        # mentions both, renames nothing
    "git -C {root}/appone status",
    "python3 -c \"print('hi')\"",
    "cd {root}/appone && ls",
    "mv {root}/newproject_that_does_not_exist /tmp/x",
]


@pytest.mark.parametrize("template", REFUSED)
def test_refuses_what_moves_or_destroys_a_project_directory(tree, template):
    command = template.format(root=tree["root"], own=tree["own"])
    code, body = _run(_guard(tree), _event(tree["own"], command))
    assert code == 2, "expected a refusal for %r" % command
    assert body["decision"] == "deny"
    # the model is told what was refused and what to do instead
    assert "Do this instead" in body["reason"]
    assert "own worktree" in body["reason"]
    assert "environment variable" in body["reason"]


@pytest.mark.parametrize("template", ALLOWED)
def test_allows_work_inside_the_room_and_ordinary_commands(tree, template):
    command = template.format(root=tree["root"], own=tree["own"])
    code, body = _run(_guard(tree), _event(tree["own"], command))
    assert code == 0, "expected %r to pass, got %r" % (command, body)


def test_applies_to_a_conversation_with_no_worktree_too(tree):
    command = "mv %s/appone %s/appone_temp" % (tree["root"], tree["root"])
    code, _ = _run(_guard(tree), _event(tree["root"] + "/appone", command))
    assert code == 2


def test_names_come_from_the_tree_not_the_code(tree):
    mod = _guard(tree)
    found = mod.protected_paths()
    for name in ("appone", "apptwo", "libs", "components", "libs/@pkgs",
                 "components/widget", ".worktrees"):
        assert tree["root"] + "/" + name in found
    assert tree["root"] in found
    # a room's own tree is not protected
    assert not [p for p in found if p.startswith(tree["root"] + "/.worktrees/")]
    # no project name appears in the guard itself
    text = open(os.path.join(CW, "deny-project-root-ops.py"), encoding="utf-8").read()
    for word in ("kontrl", "vicus"):
        code_lines = [l for l in text.splitlines() if word in l and not l.lstrip().startswith("#")]
        # the docstring tells the incident in generic words; code must hold no project name
        assert not [l for l in code_lines if "import" in l or "=" in l], code_lines


def test_editor_write_over_a_project_directory_is_refused(tree):
    event = {"tool_name": "file_editor", "working_dir": tree["own"],
             "tool_input": {"command": "create", "path": tree["root"] + "/appone", "file_text": "x"}}
    code, body = _run(_guard(tree), event)
    assert code == 2
    event["tool_input"]["path"] = tree["own"] + "/ok.txt"
    code, _ = _run(_guard(tree), event)
    assert code == 0


def test_a_non_shell_tool_is_untouched(tree):
    event = {"tool_name": "think", "working_dir": tree["own"], "tool_input": {"thought": "mv a b"}}
    assert _run(_guard(tree), event)[0] == 0


def test_garbage_event_fails_open(tree):
    mod = _guard(tree)
    saved = sys.stdin
    sys.stdin = io.StringIO("not json")
    try:
        assert mod.main() == 0
    finally:
        sys.stdin = saved


def test_registered_first_in_the_dispatcher_and_provisioned():
    text = open(os.path.join(CW, "hooks-dispatch.py"), encoding="utf-8").read()
    assert 'ORDER = ("deny-project-root-ops"' in text


# ---- root cause: the older guard looked only at a move's destination

def test_shared_checkout_guard_now_judges_the_sources_of_a_move(tree):
    mod = _load("deny-shared-checkout-writes.py", tree["root"])
    # the room works on project `@pkgs` (leaf of its worktree); `appone` is another project's checkout
    command = "mv %s/appone %s/appone_temp" % (tree["root"], tree["root"])
    code, body = _run(mod, _event(tree["own"], command))
    assert code == 2, "the source of a mv must be checked, not only its destination"
    assert body["decision"] == "deny"
    # a plain move inside the room is still fine
    code, _ = _run(mod, _event(tree["own"], "mv %s/a %s/b" % (tree["own"], tree["own"])))
    assert code == 0
