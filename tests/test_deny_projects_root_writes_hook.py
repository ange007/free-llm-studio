"""The canvas pre_tool_use hook `devtools-stacks/canvas-workspace/deny-projects-root-writes.py`.

Audit 2026-11-25: the projects root held a route dump, a `test_setup/` scratch directory and a `node_modules/`; no rule forbade
a file directly in the root. The hook refuses creating or writing one (editor, redirection, touch/tee, cp/mv destinations,
interpreter one-liners) and leaves projects, room worktrees, reads and `mkdir` alone. Project names are made up.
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


def _load(root):
    name = "hook_root_writes_under_test_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, os.path.join(CW, "deny-projects-root-writes.py"))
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
    (root / "appone" / "docs").mkdir(parents=True)
    (root / "libs" / "@pkgs").mkdir(parents=True)
    (root / ".worktrees" / "room0001" / "src").mkdir(parents=True)
    (root / "README-mega-sync.md").write_text("x")
    (root / ".worktrees" / "room0001" / "a.txt").write_text("x")       # a file a room moves or copies around
    return {"root": str(root).replace("\\", "/"),
            "own": str(root / ".worktrees" / "room0001").replace("\\", "/"),
            "app": str(root / "appone").replace("\\", "/")}


def _shell(workdir, command):
    return {"tool_name": "execute_bash", "working_dir": workdir, "tool_input": {"command": command}}


def _edit(workdir, verb, path, key="path", tool="str_replace_editor"):
    return {"tool_name": tool, "working_dir": workdir, "tool_input": {"command": verb, key: path}}


REFUSED_SHELL = [
    "echo x > {root}/routes-vicus.json",
    "echo x >> {root}/OPEN_WORK.md",
    "cat <<EOF > {root}/PLAN-x.md\nbody\nEOF",
    "curl -s http://x/y &> {root}/dump.txt",
    "touch {root}/notes.md",
    "touch {app}/ok.md {root}/notes.md",
    "echo x | tee {root}/out.log",
    "cp {app}/README.md {root}/copy.md",
    "cp {app}/README.md {root}/",
    "mv {own}/a.txt {root}/a.txt",
    "mv {own}/a.txt -t {root}/",
    "install -m 0644 {own}/a.txt {root}/a.txt",
    "rsync -a {own}/a.txt {root}/a.txt",
    "dd if=/dev/zero of={root}/blob bs=1 count=1",
    "curl -o {root}/dump.json http://x/y",
    "wget -O {root}/page.html http://x/y",
    "truncate -s 0 {root}/log.txt",
    "sudo tee {root}/x",
    "bash -c 'echo x > {root}/x'",
    "cd {root} && echo x > notes.md",
    "cd {root} && touch .env.bak-1",
    "cd {app} && echo x > ../PLAN-y.md",
    "python3 -c \"open('{root}/routes.json', 'w').write('x')\"",
    "python3 -c \"from pathlib import Path; Path('{root}/r.json').write_text('x')\"",
    "node -e \"require('fs').writeFileSync('{root}/r.json', 'x')\"",
    "echo x > {root}/test_setup",                                  # a new name, even one that looks like a directory
]

ALLOWED_SHELL = [
    "echo x > {app}/notes.md",                                      # inside a project
    "echo x > {app}/docs/plans/PLAN-x.md",
    "echo x > {own}/notes.md",                                      # inside a room worktree
    "echo x >> {own}/src/a.txt",
    "touch {own}/src/b.txt",
    "cp {app}/README.md {own}/README.md",
    "mv {own}/a.txt {own}/b.txt",
    "cp {own}/a.txt {app}/",                                        # into an existing project directory
    "mv {own}/a.txt {root}/libs/",
    "ls {root}",                                                    # reading the root
    "cat {root}/README-mega-sync.md",
    "cat {root}/README-mega-sync.md > {own}/copy.md",
    "grep -rn x {root}/appone 2> /dev/null",
    "ls {root} 2>&1 | head",
    "echo x > /dev/null",
    "mkdir {root}/newproject",                                      # a new project is a directory
    "mkdir -p {root}/newproject/docs",
    "cp -r {own}/tpl {root}/newproject",                            # a recursive copy of a template directory
    "T=$(mktemp -d); echo x > $T/a",
    "echo x > /tmp/scratch.txt",
    "cd {root}/appone && echo x > notes.md",
    "cd {own} && echo x > ../../../elsewhere-not-root/x 2>/dev/null",
    "python3 -c \"open('{app}/r.json', 'w').write('x')\"",
    "python3 -c \"print(open('{root}/README-mega-sync.md').read())\"",   # reads a root file
    "python3 -c \"import urllib.request as u; open('{own}/r.json', 'w').write(u.urlopen('http://app{root}/list').read())\"",  # the root inside a URL is not the root (review 2026-11-25)
    "grep -rn 'tee' {root}",
    "git -C {app} status",
]


@pytest.mark.parametrize("template", REFUSED_SHELL)
def test_refuses_a_shell_write_directly_in_the_projects_root(tree, template):
    command = template.format(root=tree["root"], own=tree["own"], app=tree["app"])
    code, body = _run(_load(tree["root"]), _shell(tree["own"], command))
    assert code == 2, "expected a refusal for %r" % command
    assert body["decision"] == "deny"
    for hint in ("docs/plans", "mktemp -d", "own project tree"):
        assert hint in body["reason"]


@pytest.mark.parametrize("template", ALLOWED_SHELL)
def test_allows_writes_inside_projects_worktrees_and_reads(tree, template):
    command = template.format(root=tree["root"], own=tree["own"], app=tree["app"])
    code, body = _run(_load(tree["root"]), _shell(tree["own"], command))
    assert code == 0 and body is None, "unexpected refusal for %r: %r" % (command, body)


@pytest.mark.parametrize("verb", ["create", "write", "insert", "str_replace", "append"])
def test_refuses_the_file_editor_in_the_root(tree, verb):
    code, body = _run(_load(tree["root"]), _edit(tree["own"], verb, tree["root"] + "/PLAN-x.md"))
    assert code == 2 and body["decision"] == "deny"


def test_refuses_a_write_tool_that_is_not_called_editor_and_a_relative_path(tree):
    mod = _load(tree["root"])
    code, _ = _run(mod, _edit(tree["own"], "write", tree["root"] + "/x.json", key="file_path", tool="write_file"))
    assert code == 2
    code, _ = _run(mod, _edit(tree["root"], "create", "notes.md"))     # a conversation bound to the root itself
    assert code == 2
    code, _ = _run(mod, _edit(tree["app"], "create", "../notes.md"))
    assert code == 2


def test_allows_the_file_editor_inside_projects_worktrees_and_for_reads(tree):
    mod = _load(tree["root"])
    for workdir, verb, path in [
            (tree["own"], "create", tree["own"] + "/src/new.py"),
            (tree["own"], "create", tree["app"] + "/docs/plans/PLAN-x.md"),
            (tree["app"], "create", "notes.md"),
            (tree["own"], "view", tree["root"] + "/README-mega-sync.md"),
            (tree["own"], "view", tree["root"]),
            (tree["own"], "str_replace", tree["root"] + "/libs/@pkgs/a.txt")]:
        code, body = _run(mod, _edit(workdir, verb, path))
        assert code == 0 and body is None, (verb, path)


def test_an_unreadable_or_foreign_event_is_let_through(tree):
    mod = _load(tree["root"])
    assert _run(mod, {"tool_name": "execute_bash", "tool_input": "echo x > %s/x" % tree["root"]})[0] == 0
    assert _run(mod, {"tool_name": "finish", "tool_input": {"message": "echo x > %s/x" % tree["root"]}})[0] == 0
    sys.stdin = io.StringIO("not json")
    try:
        assert mod.main() == 0
    finally:
        sys.stdin = sys.__stdin__


def test_the_guard_is_in_the_dispatchers_order_and_provisioned():
    text = open(os.path.join(CW, "hooks-dispatch.py"), encoding="utf-8").read()
    assert '"deny-projects-root-writes"' in text
