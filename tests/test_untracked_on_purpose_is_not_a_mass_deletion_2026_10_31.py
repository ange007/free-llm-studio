"""The rig's commit untracks what the branch's .gitignore newly ignores; the hygiene gate does not call that a mass deletion (one predicate).

cdec7488 / ac0af175 (components/pie-js, pie-js-untrack-example-bundles, 2026-10-28): the task put the example bundles in `.gitignore`, the rig's
commit took the 7 tracked bundles out of the index (`git.untrack_newly_ignored_cmd`, feature 0eba3ea7), and the merge was refused by the
hygiene gate: "у гілці сміття (1): масове видалення: 1". Two rig rules contradicted each other. Now both ask `git.NEWLY_IGNORED_FN`: an index
removal of a file whose matching ignore rule the branch added is not a deletion of work. A real mass deletion is still one. Real git, real bash.
"""
import os
import subprocess

import conftest
import rigcore.git as rgit


def _git(repo, *args):
    got = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(repo)] + list(args), capture_output=True, text=True)
    assert got.returncode == 0, "git %s: %s" % (" ".join(args), got.stderr)
    return got.stdout


def _bash(command, timeout=None):
    got = subprocess.run(conftest.bash_argv(command), capture_output=True, encoding="utf-8", errors="replace", timeout=timeout or 60)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


def _write(path, text):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "wb") as fh:
        fh.write(text.encode("utf-8"))


def _setup(tmp_path):
    projects = tmp_path / "projects"
    repo = projects / "proj"
    os.makedirs(str(repo))
    _git(repo, "init", "-q", "-b", "master")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    _git(repo, "config", "commit.gpgsign", "false")
    _write(repo / ".gitignore", "node_modules/\n")
    _write(repo / "src" / "app.js", "export const a = 1;\n")
    for i in range(25):                          # over the 20-file cap, and big: a real deletion of these is a mass deletion
        _write(repo / "examples" / "dist" / ("bundle-%02d.js" % i), "x\n" * 2000)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    room = tmp_path / "room" / "proj"
    _git(repo, "worktree", "add", "-q", "-b", "task/untrack", str(room), "master")
    module, router = conftest.load_bridge(tmp_path, env={"CANVAS_PROJECT_ROOT": str(projects).replace("\\", "/")})
    router.routes["oh_post:/bash/execute_bash_command"] = lambda body: _bash(body["command"], body.get("timeout"))
    return module, repo, room


def test_the_rig_commit_untracks_newly_ignored_files_and_the_gate_does_not_call_it_a_mass_deletion(tmp_path):
    module, repo, room = _setup(tmp_path)
    _write(room / ".gitignore", "node_modules/\nexamples/dist/\n")          # the room's edit: the bundles are build output
    _write(room / "src" / "app.js", "export const a = 2;\n")
    said = _bash(rgit.untrack_newly_ignored_cmd(str(room).replace("\\", "/")))["stdout"]
    untracked = sorted(ln[len("UNTRACKED:"):] for ln in said.splitlines() if ln.startswith("UNTRACKED:"))
    assert untracked == ["examples/dist/bundle-%02d.js" % i for i in range(25)], said
    _git(room, "add", ".gitignore", "src/app.js")
    _git(room, "commit", "-q", "-m", "room work: ignore the bundles")
    assert os.path.exists(str(room / "examples" / "dist" / "bundle-00.js")), "the files stay on disk"

    findings, err = module.hygiene_scan_project(None, "proj", "task/untrack")

    assert err is None
    assert not [f for f in findings if f["kind"] == "mass_delete"], findings


def test_a_real_mass_deletion_is_still_one(tmp_path):
    module, repo, room = _setup(tmp_path)
    _git(room, "rm", "-q", "-r", "examples/dist")
    _write(room / "src" / "app.js", "export const a = 2;\n")
    _git(room, "add", "src/app.js")
    _git(room, "commit", "-q", "-m", "room work: delete the bundles")

    findings, err = module.hygiene_scan_project(None, "proj", "task/untrack")

    assert err is None
    assert [f["path"] for f in findings if f["kind"] == "mass_delete"] == ["examples"], findings


def test_a_rule_the_base_already_had_untracks_nothing(tmp_path):
    """A file tracked AND ignored on the base already is the base's business: the branch did not newly ignore it."""
    module, repo, room = _setup(tmp_path)
    _write(repo / "node_modules" / "kept.js", "tracked by force\n")
    _git(repo, "add", "-f", "node_modules/kept.js")
    _git(repo, "commit", "-q", "-m", "a forced file")
    _git(room, "merge", "-q", "--ff-only", "master")
    said = _bash(rgit.untrack_newly_ignored_cmd(str(room).replace("\\", "/")))["stdout"]
    assert "UNTRACKED:" not in said, said
