"""rig-review-2026-10-11-a-review-reads-the-branch-or-it-is-not-a-round (docs/research/2026-10-11-why-rooms-do-not-merge.md, P1).

A tree a review, a preview or a merge still needs is `git worktree lock`ed with a reason that names its holder; a
reviewer that read nothing (a `diagnosis` with no finding) is a void round, not a verdict; and the diff a review reads
leaves out the files `gate.hygiene.path_is_generated` classifies, going to the agent reviewer when what is left is
still over the cut. Real git, real bash for the lock and the diff; stubs only where a canvas would answer.
"""
import os
import subprocess

import conftest  # noqa: F401
import pytest

from test_review_calibration_2026_10_06 import _stub_landing  # noqa: F401
from test_review_void_and_approval import _stub_retry  # noqa: F401


def _git(repo, *args):
    got = subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    return got.stdout


def _bash(command, timeout=None):
    got = subprocess.run(conftest.bash_argv(command), capture_output=True, text=True, timeout=timeout or 60)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


def _repo(tmp_path):
    repo = tmp_path / "projects" / "proj"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "master")
    for key, value in (("user.email", "t@local"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)
    return repo


def _commit(repo, rel, text, message="c"):
    path = os.path.join(str(repo), rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _locked(repo, tree):
    """The lock line `git worktree list --porcelain` prints for `tree`, or None when it is not locked."""
    for block in _git(repo, "worktree", "list", "--porcelain").split("\n\n"):
        lines = block.splitlines()
        if lines and lines[0] == "worktree " + str(tree):
            return next((ln for ln in lines if ln.startswith("locked")), None)
    return "missing"


def _tree(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, "a.txt", "a\n", "base")
    _git(repo, "branch", "task/x")
    tree = tmp_path / ".worktrees" / "abcd1234" / "proj"
    _git(repo, "worktree", "add", "-q", str(tree), "task/x")
    return repo, tree


# ------------------------------------------------------------------------------------------- 1. the lock

def test_a_tree_handed_to_a_review_is_locked_with_a_reason_naming_its_holder(tmp_path):
    import rigcore.git as G
    repo, tree = _tree(tmp_path)
    assert _locked(repo, tree) is None
    assert _bash(G.lock_tree_script(str(repo), str(tree), "review of abcd1234"))["exit_code"] == 0
    assert _locked(repo, tree) == "locked rig: review of abcd1234"
    _bash(G.lock_tree_script(str(repo), str(tree), "someone else"))            # a second lock is a silent no-op
    assert _locked(repo, tree) == "locked rig: review of abcd1234"


def test_a_missing_tree_is_not_locked_and_the_script_still_succeeds(tmp_path):
    import rigcore.git as G
    repo = _repo(tmp_path)
    _commit(repo, "a.txt", "a\n")
    out = _bash(G.lock_tree_script(str(repo), str(tmp_path / "nowhere"), "x"))
    assert out["exit_code"] == 0 and "worktree" not in out["stderr"]


def test_the_restore_script_locks_only_when_asked(tmp_path):
    import rigcore.git as G
    plain = G.restore_tree_script("/r", "/p", "task/x")
    held = G.restore_tree_script("/r", "/p", "task/x", lock="review of abcd1234")
    assert "worktree lock" not in plain and "worktree lock --reason 'rig: review of abcd1234'" in held
    assert held.startswith(plain), "the lock follows the unchanged restore"


def test_ensure_task_tree_sends_the_lock_with_the_restore(bridge, monkeypatch):
    import rigcore.git as G
    sent = []
    monkeypatch.setattr(G._canvas, "oh_post", lambda path, body: sent.append(body["command"]) or {"stdout": "RIG_TREE:healthy\n"})
    home = "%s/.worktrees/abcd1234/demo" % G._config.CANON_ROOT
    assert G.ensure_task_tree(home, ["demo"], "task/x", lock="review of abcd1234") == (True, "")
    assert G.ensure_task_tree(home, ["demo"], "task/x") == (True, "")
    assert "worktree lock --reason" in sent[0] and "worktree lock" not in sent[1]


def test_a_merge_or_an_abandon_lifts_the_rigs_own_lock_and_leaves_a_foreign_one(tmp_path):
    import rigcore.git as G
    repo, tree = _tree(tmp_path)
    _bash(G.lock_tree_script(str(repo), str(tree), "review of abcd1234"))
    out = _bash(G.unlock_tree_script(str(repo), str(tree)).strip() + "; git -C %s worktree remove --force %s" % (repo, tree))
    assert out["exit_code"] == 0 and not tree.exists(), out
    repo2, tree2 = _tree(tmp_path / "second")
    _git(repo2, "worktree", "lock", "--reason", "an agent stands here", str(tree2))
    _bash(G.unlock_tree_script(str(repo2), str(tree2)).strip() + "; git -C %s worktree remove --force %s" % (repo2, tree2))
    assert tree2.exists() and _locked(repo2, tree2) == "locked an agent stands here"


def test_every_merge_abandon_and_handover_removal_lifts_the_lock_first():
    root = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore")
    for rel in ("merge/finish.py", "merge/conflicts.py", "handover.py", "git.py"):
        with open(os.path.join(root, rel), encoding="utf-8") as fh:
            text = fh.read()
        assert "unlock_tree_script(" in text, rel


def test_a_retired_reviewer_gives_its_own_tree_back_but_not_the_tasks(bridge, monkeypatch):
    import rigcore.review.watch as watch
    import rigcore.review.tree as T
    bridge.module.save_goal("rev1", {"review_of": "par1"})
    bridge.module.save_goal("par1", {"projects": ["demo"], "branch": "task/x"})
    released = []
    monkeypatch.setattr(T, "release", lambda cid, projects: released.append((cid, projects)) or True)
    monkeypatch.setattr(watch._canvas, "oh_post", lambda *a, **k: {})
    monkeypatch.setattr(watch._canvas, "request", lambda *a, **k: type("R", (), {"status_code": 204})())
    watch.retire_reviewer("rev1")
    assert released == [("par1", ["demo"])]


def test_the_reviewers_own_tree_is_locked_when_made_and_released_by_its_script(tmp_path):
    import rigcore.review.tree as T
    import rigcore.git as G
    repo = _repo(tmp_path)
    _commit(repo, "a.txt", "a\n")
    _git(repo, "branch", "task/x")
    tree = tmp_path / ".worktrees" / "rev-abcd1234" / "proj"
    out = _bash(T.script(str(repo), str(tree), "task/x", lock="reviewer of abcd1234"))
    assert "RIG_TREE:made" in out["stdout"]
    assert _locked(repo, tree) == "locked rig: reviewer of abcd1234"
    _bash(G.unlock_tree_script(str(repo), str(tree)))
    assert _locked(repo, tree) is None


def test_the_sweeps_skip_a_locked_tree(tmp_path):
    """rig-worktree-gc and the shell prune (`safe_prune_command`) both leave a locked tree alone."""
    import rigcore.git as G
    repo, tree = _tree(tmp_path)
    _bash(G.lock_tree_script(str(repo), str(tree), "review of abcd1234"))
    # a view root that does not hold the tree and a directory that is gone is what makes an unlocked entry prunable
    moved = str(tree) + ".moved"
    os.rename(str(tree), moved)
    out = _bash(G.safe_prune_command(str(repo), view_roots=[str(tmp_path / "elsewhere")]))
    assert out["exit_code"] == 0
    assert _locked(repo, tree) == "locked rig: review of abcd1234", "the locked registration survived the prune"


# ------------------------------------------------------------------------------ 2. a reviewer that read nothing

def test_a_diagnosis_with_no_finding_is_a_void_round_retried_once_on_another_model(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    started = []
    _stub_retry(monkeypatch, started)
    bridge.module.save_goal("d1", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2"})
    pick = {"model": "nvidia_nim/moonshotai/kimi-k3", "lane": "strong", "reason": "independent"}
    verdict = bridge.module.land_review_round("d1", "strong", bridge.module.VERDICT_DIAGNOSIS, [], "not a git repository",
                                              pick=pick)
    saved = bridge.module.recall_goal("d1")
    assert verdict == bridge.module.VERDICT_NONE
    assert not saved.get("review_rounds") and saved["review_void_models"] == ["nvidia_nim/moonshotai/kimi-k3"]
    assert len(started) == 1 and saved["review_rounds_history"][-1]["void"] is True
    assert not saved.get("review_ok") and saved["review_verdict"] == bridge.module.VERDICT_NONE


def test_a_second_empty_diagnosis_stops_instead_of_retrying_again(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    started = []
    _stub_retry(monkeypatch, started)
    bridge.module.save_goal("d2", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2",
                                   "review_void": 1, "review_void_models": ["kimi-k3"]})
    bridge.module.land_review_round("d2", "plan", bridge.module.VERDICT_DIAGNOSIS, [], "t", pick={"model": "gemini/qwen3.8-27b"})
    saved = bridge.module.recall_goal("d2")
    assert not started and saved["review_stop"] and not saved.get("review_rounds")


def test_a_diagnosis_with_a_finding_is_still_a_counted_round(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("d3", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2"})
    findings = [{"severity": "blocker", "where": "app/b.py:2", "what": "the diff builds another feature -> do the task"}]
    verdict = bridge.module.land_review_round("d3", "strong", bridge.module.VERDICT_DIAGNOSIS, findings, "t")
    assert verdict == bridge.module.VERDICT_CHANGES and bridge.module.recall_goal("d3")["review_rounds"] == 1


# ------------------------------------------------------------------------ 3. the diff without generated files

def _branch_with_bundles(tmp_path, real_lines=3):
    repo = _repo(tmp_path)
    _commit(repo, "src/a.py", "a = 1\n", "base")
    _commit(repo, "examples/pie.js", "var x = 0;\n", "base bundle")
    _git(repo, "branch", "task/x")
    _git(repo, "checkout", "-q", "task/x")
    _commit(repo, "src/a.py", "a = 1\n" + "b = 2\n" * real_lines, "the change")
    _commit(repo, "examples/pie.js", "var x = %s;\n" % ("1" * 60000), "regenerated")
    _commit(repo, "dist/out.min.js", "y" * 60000 + "\n", "built")
    _git(repo, "checkout", "-q", "master")
    module, _router = conftest.load_bridge(tmp_path, env={"CANVAS_PROJECT_ROOT": str(repo.parent),
                                                          "RIG_GOAL_DIR": str(tmp_path / "snap")})
    module.oh_post = lambda path, body: _bash(body.get("command", ""), body.get("timeout"))
    return module


def test_the_static_diff_leaves_out_generated_files_and_says_which(tmp_path):
    _branch_with_bundles(tmp_path)
    import rigcore.review.static as S
    info = {}
    diff, touched = S._branch_diff_and_files("cid", "proj", "task/x", cap_chars=20000, info=info)
    assert "src/a.py" in diff and "b = 2" in diff
    assert "examples/pie.js" not in diff and "dist/out.min.js" not in diff and "1111" not in diff
    assert touched == ["src/a.py"]
    assert sorted(info["generated"]) == ["dist/out.min.js", "examples/pie.js"] and info["cut"] is False


def test_the_same_branch_cut_at_the_cap_without_the_rule_held_only_bundle_churn(tmp_path):
    """The measured failure, on a fixture: the bundles come first in the raw diff and fill the cap."""
    _branch_with_bundles(tmp_path)
    raw = _git(tmp_path / "projects" / "proj", "diff", "master...task/x")
    assert "src/a.py" in raw and len(raw) > 100000
    assert raw.index("src/a.py") > 20000, "the bundles lead the raw diff and fill a 20 KB cut"


def test_a_diff_still_over_the_cut_is_flagged_not_truncated_silently_and_the_bundle_goes_to_the_agent(tmp_path, monkeypatch):
    _branch_with_bundles(tmp_path, real_lines=4000)
    import rigcore.review.static as S
    info = {}
    diff, _touched = S._branch_diff_and_files("cid", "proj", "task/x", cap_chars=5000, info=info)
    assert len(diff) <= 5000 and info["cut"] is True
    monkeypatch.setattr(S, "_bundle_task_file_text", lambda cid, projects: "")
    monkeypatch.setattr(S._config, "STATIC_REVIEW_TOKEN_CAP", 10 ** 6)
    monkeypatch.setattr(S, "_branch_diff_and_files",
                        lambda cid, project, branch, **kw: (kw["info"].update(cut=True, generated=[]) or ("diff", [])))
    _bundle, over_cap = S.build_review_bundle("cid", {"branch": "task/x", "projects": ["proj"]})
    assert over_cap is True, "a cut diff makes the static bundle over the cap, so the round goes to the agent reviewer"


def test_a_diff_that_fits_once_the_bundles_are_gone_is_not_flagged_and_names_the_regenerated_files(tmp_path, monkeypatch):
    _branch_with_bundles(tmp_path)
    import rigcore.review.static as S
    monkeypatch.setattr(S, "_bundle_task_file_text", lambda cid, projects: "")
    bundle, over_cap = S.build_review_bundle("cid", {"branch": "task/x", "projects": ["proj"]})
    assert over_cap is False
    assert "## Regenerated files" in bundle and "examples/pie.js" in bundle
    assert "```diff" in bundle and "b = 2" in bundle and "1111" not in bundle


def test_a_project_readignore_on_the_base_is_honoured(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, "src/a.py", "a = 1\n")
    _commit(repo, ".freellm/readignore", "# comment\ngen/\n")
    _git(repo, "branch", "task/x")
    _git(repo, "checkout", "-q", "task/x")
    _commit(repo, "gen/table.txt", "x\n" * 50)
    _commit(repo, "src/a.py", "a = 2\n")
    _git(repo, "checkout", "-q", "master")
    module, _router = conftest.load_bridge(tmp_path, env={"CANVAS_PROJECT_ROOT": str(repo.parent), "RIG_GOAL_DIR": str(tmp_path / "s")})
    module.oh_post = lambda path, body: _bash(body.get("command", ""), body.get("timeout"))
    import rigcore.review.static as S
    info = {}
    diff, touched = S._branch_diff_and_files("cid", "proj", "task/x", info=info)
    assert info["generated"] == ["gen/table.txt"] and touched == ["src/a.py"] and "gen/table.txt" not in diff


def test_the_agent_brief_excludes_generated_files_from_its_diff_line_or_names_them():
    import rigcore.review.brief as B
    plain = B.build("main", "task/x", ["pie-js"], "it works", "green")
    assert "Read `git diff main...task/x`." in plain and "Regenerated" not in plain
    few = B.build("main", "task/x", ["pie-js"], "it works", "green", generated=["examples/a.js", "dist/b.js"])
    assert "git diff main...task/x -- . ':(exclude,literal)examples/a.js' ':(exclude,literal)dist/b.js'" in few
    many = ["examples/f%d.js" % n for n in range(B.GENERATED_SPEC_MAX + 5)]
    long = B.build("main", "task/x", ["pie-js"], "it works", "green", generated=many)
    assert "Read `git diff main...task/x`." in long and "Regenerated, never read: examples/f0.js" in long and "and 20 more" in long
