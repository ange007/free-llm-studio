"""The strict base-pin probe (`rigcore.common.basepin`): a fail-closed read of a repository against an explicit pin.

Real throwaway git repositories in tmp_path; an injectable tuple runner for the unit cases. The regressions the coordinator verified are
here: a branch fast-forward with the policy (branch name only) unchanged is a match, a moved branch with an operation's expected commit is
`stale`, a checkout behind a branch that moved across reads is also `stale` (never a mismatch, so it never pauses the sync), a parent
capture (a root that is not the repository top level) is `unavailable`, a falsy malformed record is `unavailable` (never a confirmed
unpin), and an expected commit must be an exact hex object id (`--end-of-options`, no symbolic ref, no abbreviation).
"""
import os
import subprocess

import rigcore.common.basepin as basepin


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root)] + list(args),
                          capture_output=True, text=True, check=True).stdout.strip()


def _repo(tmp_path, branch="future"):
    root = tmp_path / "project"
    root.mkdir()
    _git(root, "init", "-q", "-b", branch)
    _git(root, "config", "user.email", "t@t")
    _git(root, "config", "user.name", "t")
    (root / "f.txt").write_text("x\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "c")
    sha = _git(root, "rev-parse", "HEAD")
    return root, sha


def test_unpinned_returns_unpinned_without_touching_git(tmp_path):
    called = []

    def run(args):
        called.append(list(args))
        return 0, "/"

    res = basepin.probe(str(tmp_path), None, run=run)
    assert res["reason"] == basepin.UNPINNED
    assert called == []


def test_empty_pin_is_unpinned(tmp_path):
    res = basepin.probe(str(tmp_path), {}, run=lambda a: (0, "/"))
    assert res["reason"] == basepin.UNPINNED


def test_a_malformed_pin_is_not_unpinned(tmp_path):
    """A malformed policy must not fall back to the legacy resolution, even when it names nothing."""
    for bad in ("future", ["future", "a" * 40], 7, 0, False, "", [], {}, {"project": "p1"}):
        res = basepin.probe(str(tmp_path), bad, run=lambda a: (0, "/"))
        expected = basepin.UNPINNED if bad == {} else basepin.UNAVAILABLE
        assert res["reason"] == expected, bad


def test_falsy_values_are_not_a_confirmed_unpin(tmp_path):
    """Only `None` and an explicitly empty record confirm an unpinned project; a falsy malformed value does not."""
    root, sha = _repo(tmp_path)
    assert basepin.probe(str(root), None, run=lambda a: (0, "/"))["reason"] == basepin.UNPINNED
    assert basepin.probe(str(root), {}, run=lambda a: (0, "/"))["reason"] == basepin.UNPINNED
    for bad in (0, False, "", [], "pending"):
        assert basepin.is_unpinned(bad) is False, bad
        res = basepin.probe(str(root), bad, run=lambda a: (0, "/"))
        assert res["reason"] == basepin.UNAVAILABLE, bad


def test_invalid_pin_is_unavailable(tmp_path):
    res = basepin.probe(str(tmp_path), {"branch": "future"}, run=lambda a: (0, "/"))
    assert res["reason"] == basepin.UNAVAILABLE
    res2 = basepin.probe(str(tmp_path), {"expected_commit": "a" * 40}, run=lambda a: (0, "/"))
    assert res2["reason"] == basepin.UNAVAILABLE


def test_not_a_repo_is_unavailable(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    res = basepin.probe(str(root), {"branch": "future", "expected_commit": "a" * 40})
    assert res["reason"] == basepin.UNAVAILABLE


def test_parent_capture_is_unavailable_not_mismatch(tmp_path):
    outer = tmp_path / "outer"
    outer.mkdir()
    _git(outer, "init", "-q", "-b", "future")
    _git(outer, "config", "user.email", "t@t")
    _git(outer, "config", "user.name", "t")
    (outer / "f.txt").write_text("x\n", encoding="utf-8")
    _git(outer, "add", "-A")
    _git(outer, "commit", "-q", "-m", "c")
    sha = _git(outer, "rev-parse", "HEAD")
    sub = outer / "sub"
    sub.mkdir()
    pin = {"branch": "future", "expected_commit": sha}
    res = basepin.probe(str(sub), pin)
    assert res["reason"] == basepin.UNAVAILABLE
    assert res["reason"] != basepin.MISMATCH, "parent capture must never be a sync-pause mismatch"


def test_broken_worktree_pointer_is_unavailable(tmp_path):
    root = tmp_path / "wt"
    root.mkdir()
    (root / ".git").write_text("gitdir: /no/such/path\n", encoding="utf-8")
    res = basepin.probe(str(root), {"branch": "future", "expected_commit": "a" * 40})
    assert res["reason"] == basepin.UNAVAILABLE


def test_linked_worktree_accepted(tmp_path):
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-q", "-b", "future")
    _git(main, "config", "user.email", "t@t")
    _git(main, "config", "user.name", "t")
    (main / "f.txt").write_text("x\n", encoding="utf-8")
    _git(main, "add", "-A")
    _git(main, "commit", "-q", "-m", "c")
    sha = _git(main, "rev-parse", "HEAD")
    _git(main, "branch", "other")                                    # the main tree leaves the branch so the worktree can have it
    _git(main, "checkout", "-q", "other")
    wt = tmp_path / "wt"
    _git(main, "worktree", "add", "-q", str(wt), "future")
    pin = {"branch": "future", "expected_commit": sha, "project": "p1"}
    res = basepin.probe(str(wt), pin)
    assert res["reason"] == basepin.MATCH, res
    assert res["common_dir"]
    assert os.path.normpath(res["top_level"]) == os.path.normpath(str(wt))


def test_detached_head(tmp_path):
    root, sha = _repo(tmp_path)
    _git(root, "checkout", "-q", "--detach")
    pin = {"branch": "future", "expected_commit": sha}
    res = basepin.probe(str(root), pin)
    assert res["reason"] == basepin.DETACHED


def test_wrong_branch_on_head(tmp_path):
    root, sha = _repo(tmp_path)
    _git(root, "checkout", "-q", "-b", "other")
    pin = {"branch": "future", "expected_commit": sha}
    res = basepin.probe(str(root), pin)
    assert res["reason"] == basepin.MISMATCH


def test_missing_branch_ref(tmp_path):
    root, sha = _repo(tmp_path)
    pin = {"branch": "nope", "expected_commit": sha}
    res = basepin.probe(str(root), pin)
    assert res["reason"] == basepin.MISSING


def test_missing_commit(tmp_path):
    root, _sha = _repo(tmp_path)
    pin = {"branch": "future", "expected_commit": "0" * 40}
    res = basepin.probe(str(root), pin)
    assert res["reason"] == basepin.MISSING


def test_moved_branch_is_stale_not_a_mismatch(tmp_path):
    root, sha = _repo(tmp_path)
    (root / "g.txt").write_text("y\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "c2")
    pin = {"branch": "future", "expected_commit": sha}
    res = basepin.probe(str(root), pin)
    assert res["reason"] == basepin.STALE


def test_head_behind_the_moved_branch_is_stale_not_mismatch(tmp_path):
    root, sha = _repo(tmp_path)
    (root / "g.txt").write_text("y\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "c2")
    new = _git(root, "rev-parse", "HEAD")
    real = basepin.probe_runner(str(root))

    def run(args):
        # the branch read resolves `new`, the later HEAD read still sees the old SHA: a tip that moved across reads
        if args and args[0] == "rev-parse" and len(args) > 1 and args[1] == "--verify" and args[-1] == "HEAD^{commit}":
            return 0, sha + "\n"
        if args and args[0] == "rev-parse" and len(args) > 1 and args[1] == "--verify" and args[3] == "--end-of-options" and args[4] == "refs/heads/future^{commit}":
            return 0, new + "\n"
        return real(args)

    res = basepin.probe(str(root), {"branch": "future", "expected_commit": new}, run=run)
    assert res["reason"] == basepin.STALE, res
    assert res["reason"] != basepin.MISMATCH, "a checkout behind a fast-forwarded branch must never pause the sync"
    assert res["head_branch"] == "future", "still the same named branch"


def test_exact_match(tmp_path):
    root, sha = _repo(tmp_path)
    pin = {"project": "p1", "branch": "future", "expected_commit": sha}
    res = basepin.probe(str(root), pin)
    assert res["reason"] == basepin.MATCH
    assert res["ok"] is True
    assert res["project"] == "p1"
    assert res["branch"] == "future"
    assert res["commit"] == sha
    assert res["head_branch"] == "future"
    assert res["head_commit"] == sha
    assert os.path.normpath(res["top_level"]) == os.path.normpath(str(root))
    assert res["common_dir"]


def test_branch_fast_forward_with_unchanged_policy_is_a_match(tmp_path):
    root, sha = _repo(tmp_path)
    (root / "g.txt").write_text("y\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "c2")
    new = _git(root, "rev-parse", "HEAD")
    pin = {"project": "p1", "branch": "future"}
    res = basepin.probe(str(root), pin)
    assert res["reason"] == basepin.MATCH
    assert res["commit"] == new, "the pinned branch's tip is resolved afresh, not frozen into the policy"
    assert res["expected_commit"] is None


def test_injectable_runner_used(tmp_path):
    root, sha = _repo(tmp_path)
    calls = []
    real = basepin.probe_runner(str(root))

    def run(args):
        calls.append(list(args))
        return real(args)

    pin = {"branch": "future", "expected_commit": sha}
    res = basepin.probe(str(root), pin, run=run)
    assert res["reason"] == basepin.MATCH
    assert any("rev-parse" in " ".join(c) for c in calls)


def test_unborn_repo_missing(tmp_path):
    root = tmp_path / "newrepo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "future")
    pin = {"branch": "future", "expected_commit": "a" * 40}
    res = basepin.probe(str(root), pin)
    assert res["reason"] == basepin.MISSING


def test_invalid_branch_name_unavailable(tmp_path):
    root, sha = _repo(tmp_path)
    pin = {"branch": "../evil", "expected_commit": sha}
    res = basepin.probe(str(root), pin)
    assert res["reason"] == basepin.UNAVAILABLE


def test_reason_is_the_one_canonical_field(tmp_path):
    root, sha = _repo(tmp_path)
    res = basepin.probe(str(root), {"branch": "future", "expected_commit": sha})
    assert res["reason"] == basepin.MATCH
    assert res["ok"] is True
    assert set(res) == {"project", "branch", "commit", "expected_commit", "reason", "ok", "top_level",
                        "common_dir", "head_branch", "head_commit", "words"}, sorted(res)


def test_short_sha_expected_commit_is_unavailable(tmp_path):
    root, sha = _repo(tmp_path)
    res = basepin.probe(str(root), {"branch": "future", "expected_commit": sha[:12]})
    assert res["reason"] == basepin.UNAVAILABLE, "no contract asks for abbreviations: an exact hex object id only"


def test_symbolic_ref_expected_commit_is_unavailable(tmp_path):
    root, sha = _repo(tmp_path)
    for bad in ("HEAD", "future", "refs/heads/future", "HEAD^{commit}"):
        res = basepin.probe(str(root), {"branch": "future", "expected_commit": bad})
        assert res["reason"] == basepin.UNAVAILABLE, bad
