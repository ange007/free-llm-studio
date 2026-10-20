"""rig-bridge-2026-09-30-a-released-worktree-comes-back-as-an-empty-git-init, the hook half.

`devtools-stacks/canvas-workspace/deny-git-writes.py` used to let `git init` through everywhere ("a
scratch repository in /tmp is not the project's history"). Under /workspace it is exactly what cut a
released room's directory off from its branch, so it is now judged by WHERE it runs: refused under
/workspace, /projects and /opt/data (the event's `working_dir`, `cd`, `-C` and an explicit path all
count), allowed for an absolute scratch path elsewhere.

Loads the real hook file, never a copy - same discipline as the other hook tests.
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
                         "devtools-stacks", "canvas-workspace", "deny-git-writes.py")
_counter = itertools.count()
TREE = "/workspace/.worktrees/8d7a5ef7-d7cf-431d-a7a5-5ecb77d351b4/vicus"


def _load():
    name = "deny_git_writes_init_test_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, HOOK_PATH)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _run(command, working_dir=TREE):
    mod = _load()
    event = {"tool_name": "execute_bash", "working_dir": working_dir, "tool_input": {"command": command}}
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


@pytest.mark.parametrize("command", [
    "git init",
    "git init -q",
    "git init .",
    "git init -b main",
    "git init /workspace/vicus",
    "git init " + TREE,
    "git -C /workspace/vicus init",
    "git -C " + TREE + " init",
    "cd /workspace/vicus && git init",
    "mkdir -p /workspace/.worktrees/x/y && cd /workspace/.worktrees/x/y && git init",
    "cd /tmp && cd /workspace/vicus && git init",
    "git init /workspace/../workspace/vicus",
    "bash -c 'git init'",
    "git init /projects/vicus",
])
def test_git_init_inside_the_project_roots_is_refused(command):
    code, body = _run(command)
    assert code == 2, command
    assert body["decision"] == "deny"
    assert "git init refused" in body["reason"]


@pytest.mark.parametrize("command,working_dir", [
    ("git init /tmp/scratch", TREE),
    ("git init -q -b main /tmp/scratch", TREE),
    ("git -C /tmp/scratch init", TREE),
    ("mkdir -p /tmp/x && cd /tmp/x && git init", TREE),
    ("git init", "/tmp/somewhere"),
    ("git init sub", "/tmp/somewhere"),
    ("git status", TREE),
    ("git log --oneline -3", TREE),
    ("git diff --stat", TREE),
])
def test_scratch_repositories_and_reads_stay_allowed(command, working_dir):
    code, body = _run(command, working_dir)
    assert code == 0, (command, body)
    assert body is None


def test_a_path_the_hook_cannot_resolve_is_refused_rather_than_guessed():
    code, body = _run('git init "$TARGET"', "/tmp/somewhere")
    assert code == 2
    assert "git init refused" in body["reason"]


def test_the_other_writes_are_still_refused():
    code, body = _run("git commit -m x", "/tmp/somewhere")
    assert code == 2
    assert "git write refused" in body["reason"]
