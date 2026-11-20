"""rig-canvas-2026-10-10-a-reviewer-checkout-half-switches-the-main-tree.

Reviewer room e6d996a3 ran `git checkout task/<branch> 2>&1` in a project's canonical tree. The files and the index
switched; only git-guard's reference-transaction hook stopped HEAD. The git-writes guard parses that exact command
and refuses it, so the room's hook did not judge it at all: a guard that fails to load, raises, or runs out of time
was passed (fail-open). Two things are pinned here: the exact command shape is refused from the canonical tree, and
the dispatcher refuses a command that names git when the git-writes guard could not judge it.
"""
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import sys

import pytest

CW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "devtools-stacks", "canvas-workspace")
_counter = itertools.count()
CANONICAL = "/projects/vicus"
BRANCH = "task/vicus-vicus-prod-47-s3-cancel-hidd-46776e81"


def _load(filename):
    name = "hook_under_test_%d" % next(_counter)
    spec = importlib.util.spec_from_loader(name, importlib.machinery.SourceFileLoader(name, os.path.join(CW, filename)))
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
    return code, captured.getvalue()


def _event(command, tool="terminal", cwd=CANONICAL):
    return {"tool_name": tool, "working_dir": cwd, "tool_input": {"command": command}}


@pytest.mark.parametrize("tool", ["terminal", "execute_bash"])
@pytest.mark.parametrize("command", [
    "git checkout %s 2>&1" % BRANCH,
    "git switch %s" % BRANCH,
    "cd %s && git checkout %s 2>&1 | tail -3" % (CANONICAL, BRANCH),
    "git stash && git checkout %s" % BRANCH,
    "git restore --source=%s -- ." % BRANCH,
])
def test_a_git_write_from_the_canonical_tree_is_refused(tool, command):
    code, out = _run(_load("deny-git-writes.py"), _event(command, tool))
    assert code == 2 and "git write refused" in out


@pytest.mark.parametrize("command", ["git show %s:src/a.ts" % BRANCH, "git diff master...%s 2>&1" % BRANCH,
                                     "git branch --show-current", "git status"])
def test_reading_a_branch_stays_free(command):
    assert _run(_load("deny-git-writes.py"), _event(command))[0] == 0


@pytest.fixture
def dispatch(tmp_path, monkeypatch):
    mod = _load("hooks-dispatch.py")
    monkeypatch.setattr(mod, "HOOK_DIR", str(tmp_path))
    monkeypatch.setattr(mod, "ORDER", ("deny-git-writes",))
    mod.BROKEN.clear()
    mod.JUDGED.clear()
    return mod, tmp_path


def test_the_dispatcher_refuses_git_when_the_git_guard_cannot_load(dispatch):
    mod, hooks = dispatch
    (hooks / "deny-git-writes.py").write_text("def main(:\n")                     # a syntax error
    code, out = _run(mod, _event("git checkout %s 2>&1" % BRANCH))
    assert code == 2 and "git write refused" in out


def test_the_dispatcher_refuses_git_when_the_git_guard_raises(dispatch):
    mod, hooks = dispatch
    (hooks / "deny-git-writes.py").write_text("def main():\n    raise RuntimeError('boom')\n")
    code, _out = _run(mod, _event("git checkout %s" % BRANCH))
    assert code == 2


def test_a_command_that_names_no_git_still_passes_a_broken_git_guard(dispatch):
    mod, hooks = dispatch
    (hooks / "deny-git-writes.py").write_text("def main():\n    raise RuntimeError('boom')\n")
    assert _run(mod, _event("ls -la"))[0] == 0


def test_the_dispatcher_passes_a_read_when_the_git_guard_works(dispatch):
    mod, hooks = dispatch
    (hooks / "deny-git-writes.py").write_text(open(os.path.join(CW, "deny-git-writes.py"), encoding="utf-8").read())
    assert _run(mod, _event("git show %s:src/a.ts" % BRANCH))[0] == 0
    assert _run(mod, _event("git checkout %s 2>&1" % BRANCH))[0] == 2


def test_the_reviewer_brief_gives_the_read_only_way():
    import rigcore.review.brief as brief
    assert "git show %(branch)s:PATH" in brief.REVIEW_BRIEF and "Never `git checkout`" in brief.REVIEW_BRIEF


# --- the reviewer never stands in a project's main tree ---------------------------------------------

def test_a_main_tree_is_not_a_reviewers_own_tree():
    import rigcore.review.tree as tree
    import rigcore.common.config as config
    own = config.CANON_ROOT + "/.worktrees/abcd1234/vicus"
    assert tree.is_own_tree(own)
    assert tree.is_own_tree(own + "/app")
    for main in ("", "/workspace/vicus", "/projects/vicus", config.CANON_ROOT + "/vicus"):
        assert not tree.is_own_tree(main), main


def test_the_script_makes_a_checkout_of_the_branch_and_never_touches_the_main_tree():
    import rigcore.review.tree as tree
    text = tree.script("/opt/vicus", "/opt/.worktrees/rev-abcd1234/vicus", BRANCH)
    assert "worktree add -f" in text and "/opt/.worktrees/rev-abcd1234/vicus" in text
    import re
    assert not re.search(r"git[^\n]*\b(checkout|switch|reset|stash|rm|restore)\b", text.replace("worktree add", ""))




def test_a_task_that_worked_in_the_main_tree_gets_a_reviewer_tree(monkeypatch):
    import rigcore.review.start as start
    import rigcore.common.config as config
    own = config.CANON_ROOT + "/.worktrees/rev-abcd1234/vicus"
    calls = []
    monkeypatch.setattr(start._revtree, "ensure", lambda cid, projects, branch: calls.append(1) or (own, ""))
    assert start.is_main_tree("/workspace/vicus") and start.is_main_tree("")
    assert not start.is_main_tree(config.CANON_ROOT + "/.worktrees/abcd1234/vicus")
    assert start._revtree.ensure("c", ["vicus"], BRANCH) == (own, "")


def test_dispatch_refuses_a_reviewer_started_in_a_main_tree(monkeypatch):
    import rigcore.dispatch as dispatch
    monkeypatch.setattr(dispatch._backend, "is_canvas", lambda: True)
    monkeypatch.setattr(dispatch._records, "parent_working_dir", lambda p: None)
    for given in (None, "/workspace/vicus"):
        with pytest.raises(RuntimeError, match="a reviewer without a tree of its own"):
            dispatch.start_conversation("brief", projects=["vicus"], reviewer=True, needs_claim=False,
                                        work_dir=given, role="reviewer", no_topic=True, force=True)


@pytest.fixture(autouse=True)
def _no_maintenance_hold_of_this_host(tmp_path, monkeypatch):
    """`start_conversation` answers a standing maintenance hold (`rig-layout quiesce`: /var/lib/rig/quiesce-hold.json, or /rig/ through the container mount) with
    `None` before it reaches the reviewer's-tree guard, so these tests failed with "DID NOT RAISE" whenever the host they ran on was in a window. They are about the
    guard, not the host: the hold's files are pointed at a place where none stands (tests/test_quiesce_hold_2026_10_26.py is the one that tests the hold)."""
    import rigcore.common.quiescehold as quiescehold
    monkeypatch.setattr(quiescehold, "QUIESCE_HOLD_FILE", str(tmp_path / "no-hold" / "quiesce-hold.json"))
    monkeypatch.setattr(quiescehold, "QUIESCE_HOLD_FILE_RO", str(tmp_path / "no-hold" / "ro" / "quiesce-hold.json"))


class _Reached(Exception):
    pass


def test_a_resolver_is_given_a_tree_of_its_own_by_the_server_not_refused(monkeypatch):
    """rig-merge-2026-10-24: the resolver is `reviewer=True` for admission and has no directory to hand over; the guard above refused it
    ("a reviewer without a tree of its own (no directory)", 2e79ccc0). Its tree is the server's native one, cut from the base."""
    import rigcore.dispatch as dispatch
    monkeypatch.setattr(dispatch._backend, "is_canvas", lambda: True)
    monkeypatch.setattr(dispatch._records, "parent_working_dir", lambda p: None)
    monkeypatch.setattr(dispatch._config, "NATIVE_WORKTREE", True)

    def reached(spec, *a, **k):
        assert spec.native_tree and spec.role == "resolver"
        raise _Reached()
    monkeypatch.setattr(dispatch, "create_room", reached)
    with pytest.raises(_Reached):
        dispatch.start_conversation("brief", projects=["vicus"], reviewer=True, needs_claim=False, no_topic=True, role="resolver", force=True)
    monkeypatch.setattr(dispatch._config, "NATIVE_WORKTREE", False)               # no native tree: nothing makes it a tree of its own
    with pytest.raises(RuntimeError, match="a reviewer without a tree of its own"):
        dispatch.start_conversation("brief", projects=["vicus"], reviewer=True, needs_claim=False, no_topic=True, role="resolver", force=True)
