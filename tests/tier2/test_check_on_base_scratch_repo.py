"""rig-gate-2026-10-04-a-check-is-measurable-before-dispatch-and-fail-to-pass-after, rule 3 on a REAL scratch git repo.

`rigcore.gate.base.fail_to_pass` cuts a scratch worktree at the merge-base, lays the head's new test files over it,
runs the new test there and takes the tree away. Here the git is real (a temporary repository with a master and a task
branch, the canvas's `execute_bash_command` answered by a local `bash`), and ServerKit is a fake that "runs" a spec by
reading the tree it is pointed at: a spec that needs the change fails on a tree without it, a vacuous one passes.
Nothing but git and bash is needed. What is proved: the verdicts, and that the scratch tree and its registration are
gone afterwards, also when the run blows up.
"""
import importlib
import sys
import os
import subprocess

import pytest

PROJECT = "components/lib"
CID = "abcd1234-0000"


def _run(cwd, *args):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(cwd)] + list(args),
                          check=True, capture_output=True, text=True).stdout


def _write(root, rel, text):
    path = os.path.join(str(root), *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _spec(body):
    return "// " + body + "\n"


@pytest.fixture
def scene(tmp_path, monkeypatch):
    pkg_root = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "devtools-stacks", "rig-core")
    for name in list(sys.modules):
        if name == "rigcore" or name.startswith("rigcore."):
            del sys.modules[name]
    if pkg_root in sys.path:
        sys.path.remove(pkg_root)
    sys.path.insert(0, pkg_root)
    base = importlib.import_module("rigcore.gate.base")
    config = importlib.import_module("rigcore.common.config")
    git_mod = importlib.import_module("rigcore.git")
    canvas = importlib.import_module("rigcore.canvas")
    domains = tmp_path / "Domains"
    repo = domains / "components" / "lib"
    repo.mkdir(parents=True)
    _run(repo, "init", "-q", "-b", "master")
    _write(repo, "package.json", '{"scripts": {"test": "x"}, "devDependencies": {"vitest": "1"}}')
    _write(repo, "src/a.js", "export const a = 1\n")
    _run(repo, "add", "-A")
    _run(repo, "commit", "-qm", "base")
    _run(repo, "checkout", "-qb", "task/lib-x-abcd1234")
    _write(repo, "src/feature.js", "export const feature = 1\n")
    _write(repo, "tests/feature.test.js", _spec("needs-feature"))
    _write(repo, "tests/vacuous.test.js", _spec("always"))
    _write(repo, "tests/helper/fixture.js", "export const f = 1\n")
    _run(repo, "add", "-A")
    _run(repo, "commit", "-qm", "work")
    head = _run(repo, "rev-parse", "HEAD").strip()
    _run(repo, "checkout", "-q", "master")

    monkeypatch.setattr(config, "CANON_ROOT", str(domains))
    monkeypatch.setattr(git_mod, "base_branch_cmd", lambda root: "BASE=master\n")
    bash_log = []

    def oh_post(path, body):
        bash_log.append(body["command"])
        done = subprocess.run(["bash", "-c", body["command"]], capture_output=True, text=True, timeout=60)
        return {"stdout": done.stdout + done.stderr}
    monkeypatch.setattr(canvas, "oh_post", oh_post)

    class Sk:
        """ServerKit: reads the tree it is pointed at. `unit` of a spec: red when the spec says needs-feature and the tree has no
        src/feature.js, else green; every answer carries a test report."""
        def __init__(self):
            self.calls, self.removed, self.boom = [], [], False

        def __call__(self, tool, args, timeout=1000):
            self.calls.append((tool, dict(args)))
            if tool == "install_deps":
                return {"exit_code": 0, "output": "added 1 package"}
            if tool == "remove_room_tree":
                tree = os.path.join(str(domains), ".worktrees", args["worktree"])
                self.removed.append(tree)
                subprocess.run(["rm", "-rf", tree], check=True)
                return {"exit_code": 0, "output": "removed"}
            if self.boom:
                raise RuntimeError("serverkit fell over mid-run")
            tree = os.path.join(str(domains), ".worktrees", args["worktree"], "lib")
            assert os.path.isfile(os.path.join(tree, ".git")), "the run must be pointed at the scratch tree"
            spec = open(os.path.join(tree, args["spec"]), encoding="utf-8").read()
            if "needs-feature" in spec and not os.path.exists(os.path.join(tree, "src", "feature.js")):
                return {"exit_code": 1, "output": " FAIL feature\n Test Files  1 failed (1)\n      Tests  1 failed (1)"}
            return {"exit_code": 0, "output": " Test Files  1 passed (1)\n      Tests  1 passed (1)"}
    sk = Sk()
    monkeypatch.setattr(importlib.import_module("rigcore.serverkit"), "sk_call", sk)
    return {"base": base, "repo": repo, "head": head, "sk": sk, "domains": domains, "bash": bash_log}


def _row():
    return {"projects": [PROJECT]}


def _leftovers(scene):
    listed = _run(scene["repo"], "worktree", "list", "--porcelain")
    return [ln for ln in listed.splitlines() if ln.startswith("worktree ") and ln != "worktree %s" % scene["repo"]], \
        os.path.isdir(os.path.join(str(scene["domains"]), ".worktrees", "f2p-abcd1234"))


def test_a_test_that_needs_the_change_is_red_on_the_base_and_the_scratch_tree_is_gone(scene):
    cmd = "npx vitest run tests/feature.test.js"
    state, line = scene["base"].fail_to_pass(CID, _row(), cmd, ["tests/feature.test.js"], scene["head"])
    assert state == "red" and "перевіряє зміну" in line
    kinds = [c[0] for c in scene["sk"].calls]
    assert kinds == ["install_deps", "run_unit_spec", "remove_room_tree"], "a component gets its dependencies, then the run, then tree-rm"
    run = scene["sk"].calls[1][1]
    assert run["worktree"] == "f2p-abcd1234" and run["app"] == "lib" and run["spec"] == "tests/feature.test.js"
    assert _leftovers(scene) == ([], False), "no registered worktree and no directory is left"


def test_a_vacuous_test_that_passes_on_the_base_is_refused_with_a_ukrainian_sentence(scene):
    cmd = "npx vitest run tests/vacuous.test.js"
    state, line = scene["base"].fail_to_pass(CID, _row(), cmd, ["tests/vacuous.test.js"], scene["head"])
    assert state == "passes" and "проходить і на коді без змін" in line and "не перевіряє зміну" in line
    assert _leftovers(scene) == ([], False)


def test_the_scratch_tree_is_base_code_plus_the_head_test_files_only(scene):
    seen = {}

    def peek(tool, args, timeout=1000):
        if tool == "run_unit_spec":
            tree = os.path.join(str(scene["domains"]), ".worktrees", args["worktree"], "lib")
            seen["files"] = sorted(os.path.relpath(os.path.join(d, f), tree) for d, _s, fs in os.walk(tree)
                                   for f in fs if ".git" not in d.split(os.sep) and f != ".git")
        return scene["sk"](tool, args, timeout)
    importlib.import_module("rigcore.serverkit").sk_call = peek
    scene["base"].fail_to_pass(CID, _row(), "npx vitest run tests/feature.test.js", ["tests/feature.test.js"], scene["head"])
    assert "src/feature.js" not in seen["files"], "the change itself is not on the base"
    assert "tests/feature.test.js" in seen["files"] and "tests/helper/fixture.js" in seen["files"], "its test and helper are laid over it"
    assert "src/a.js" in seen["files"] and "package.json" in seen["files"]


def test_a_run_that_blows_up_still_takes_the_scratch_tree_away(scene):
    scene["sk"].boom = True
    with pytest.raises(RuntimeError):
        scene["base"].fail_to_pass(CID, _row(), "npx vitest run tests/feature.test.js", ["tests/feature.test.js"], scene["head"])
    assert _leftovers(scene) == ([], False)
    assert scene["sk"].removed, "sk-run's tree-rm was asked for it too"


def test_a_stale_scratch_tree_of_an_earlier_crash_is_replaced_not_stacked(scene):
    stale = os.path.join(str(scene["domains"]), ".worktrees", "f2p-abcd1234", "lib")
    _run(scene["repo"], "worktree", "add", "--detach", stale, "master")
    state, _line = scene["base"].fail_to_pass(CID, _row(), "npx vitest run tests/feature.test.js", ["tests/feature.test.js"], scene["head"])
    assert state == "red" and _leftovers(scene) == ([], False)


def test_a_check_that_names_a_test_already_on_the_base_has_nothing_to_prove_here(scene):
    # a.js stands in for an existing spec: it is on the base, so red-on-base (before dispatch) covered it, not this
    state, line = scene["base"].fail_to_pass(CID, _row(), "npx vitest run src/a.js", ["src/a.js"], scene["head"])
    assert (state, line) == ("", "") and scene["sk"].calls == []
    assert scene["base"].fail_to_pass(CID, _row(), "npm test", [], scene["head"]) == ("", "")      # a bare suite: regression only
    assert scene["base"].fail_to_pass(CID, _row(), "npx vitest run tests/feature.test.js", ["tests/feature.test.js"], "h1") == ("", "")
    assert scene["sk"].calls == []


def test_a_run_with_no_test_report_on_the_base_is_unmeasured_not_a_proof(scene):
    original = scene["sk"].__call__

    def crash(tool, args, timeout=1000):
        if tool == "run_unit_spec":
            scene["sk"].calls.append((tool, dict(args)))
            return {"exit_code": 1, "output": "SyntaxError: Unexpected token"}
        return original(tool, args, timeout)
    importlib.import_module("rigcore.serverkit").sk_call = crash
    state, line = scene["base"].fail_to_pass(CID, _row(), "npx vitest run tests/feature.test.js", ["tests/feature.test.js"], scene["head"])
    assert state == "unmeasured" and "звіту про тести" in line
    assert _leftovers(scene) == ([], False)
