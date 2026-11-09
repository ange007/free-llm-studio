"""The review panel stops asking git the same question per card on every pass (measured 2026-11-09 on CT 109: load 20 on 8 cores,
review-server the parent of 36 of 55 git processes in 5 s: `status --porcelain`, `merge-base --is-ancestor`, `rev-list --left-right --count`,
`diff --numstat`, one set per goal record every 45 s, 571 worktrees under NFS).

What a branch holds against its base depends on two commit ids and nothing else, so it is asked once per pair of ids
(`rigcore.common.branchfacts`); a room nobody works in keeps its tree status for minutes. Real throwaway repositories, and a count of the
git processes the panel starts.
"""
import subprocess
import time

import conftest
import rigcore.common.branchfacts as branchfacts

GIT_ENV = ("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false")


def _git(cwd, *args):
    done = subprocess.run(("git",) + GIT_ENV + args, cwd=str(cwd), capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _repo(projects):
    root = projects / "demo"
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    (root / "a.txt").write_text("one\n")
    _git(root, "add", "a.txt")
    _git(root, "commit", "-q", "-m", "base")
    for name, ahead in (("task/ahead", True), ("task/merged", False)):
        tree = projects / ".worktrees" / name.split("/")[1] / "demo"
        _git(root, "worktree", "add", "-q", "-b", name, str(tree), "master")
        if ahead:
            (tree / "b.txt").write_text("x\ny\n")
            _git(tree, "add", "b.txt")
            _git(tree, "commit", "-q", "-m", "work")
    return root


class _Counter:
    def __init__(self, monkeypatch):
        self.calls = []
        real = subprocess.run

        def run(argv, *args, **kwargs):
            if isinstance(argv, (list, tuple)) and argv and argv[0] == "git":
                words = [str(a) for a in argv]
                self.calls.append(" ".join(words[words.index("-C") + 1:]) if "-C" in words else " ".join(words))
            return real(argv, *args, **kwargs)
        monkeypatch.setattr(subprocess, "run", run)

    def count(self, *words):
        return len([c for c in self.calls if all(w in c for w in words)])


def _rooms(prefix, status):
    return [("%s%d" % (prefix, i), {"branch": "task/" + name, "projects": ["demo"], "execution_status": status,
                                    "workdir": "/workspace/.worktrees/%s/demo" % name}, 0, 0)
            for i in range(3) for name in ("ahead", "merged")]


def _clock(monkeypatch):
    now = [time.time()]
    monkeypatch.setattr(time, "time", lambda: now[0])
    return now


def test_cards_on_unmoved_tips_cost_no_git_per_card(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    _repo(tmp_path / "projects")
    now = _clock(monkeypatch)
    rows = _rooms("r", "finished")
    first = [rs.item_of(*row) for row in rows]
    by_branch = {item["branch"]: item for item in first}
    assert (by_branch["task/ahead"]["ahead"], by_branch["task/ahead"]["files"], by_branch["task/ahead"]["added"]) == (1, 1, 2)
    assert by_branch["task/ahead"]["merged_into_base"] is False and by_branch["task/merged"]["merged_into_base"] is True
    assert by_branch["task/merged"]["ahead"] == 0 and by_branch["task/merged"]["files"] == 0
    counter = _Counter(monkeypatch)
    now[0] += 60                                       # every 45 s answer is old; the branches did not move
    again = [rs.item_of(*row) for row in rows]
    assert [i["ahead"] for i in again] == [i["ahead"] for i in first]
    for kind in ("rev-list", "diff --numstat", "merge-base", "rev-parse --verify"):
        assert counter.count(kind) == 0, (kind, counter.calls)
    assert counter.count("for-each-ref") <= 1, counter.calls            # the tips: one read per repository, not one per card


def test_a_moved_tip_is_asked_again_and_only_it(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    root = _repo(tmp_path / "projects")
    now = _clock(monkeypatch)
    row = _rooms("r", "finished")[0]
    assert rs.item_of(*row)["ahead"] == 1
    tree = tmp_path / "projects" / ".worktrees" / "ahead" / "demo"
    (tree / "c.txt").write_text("z\n")
    _git(tree, "add", "c.txt")
    _git(tree, "commit", "-q", "-m", "more")
    now[0] += 60
    counter = _Counter(monkeypatch)
    item = rs.item_of(*row)
    assert (item["ahead"], item["files"]) == (2, 2)
    assert counter.count("rev-list") == 1 and counter.count("diff --numstat") == 1, counter.calls
    assert root.exists()


def test_a_room_nobody_works_in_keeps_its_tree_status_for_minutes(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    _repo(tmp_path / "projects")
    now = _clock(monkeypatch)
    idle, active = _rooms("i", "finished")[0], _rooms("a", "running")[0]
    rs.item_of(*idle), rs.item_of(*active)
    now[0] += 120
    counter = _Counter(monkeypatch)
    rs.item_of(*idle)
    own = [c for c in counter.calls if "status --porcelain" in c and ".worktrees" in c]
    assert own == [], counter.calls                                      # its own tree is not asked again after two minutes
    rs.item_of(*active)
    own = [c for c in counter.calls if "status --porcelain" in c and ".worktrees" in c]
    assert own, counter.calls                                            # a running room's tree still is


def test_facts_are_kept_by_the_two_ids_and_a_contained_branch_has_no_diff(tmp_path, monkeypatch):
    root = _repo(tmp_path / "projects")
    tips = branchfacts.repo_branch_tips(str(root), ttl=0)
    base, ahead, merged = tips["refs/heads/master"], tips["refs/heads/task/ahead"], tips["refs/heads/task/merged"]
    counter = _Counter(monkeypatch)
    one = branchfacts.pair_facts(str(root), base, ahead)
    assert branchfacts.pair_facts(str(root), base, ahead) is one
    assert (one["ahead"], one["behind"], [f[2] for f in one["files"]]) == (1, 0, ["b.txt"])
    assert counter.count("rev-list") == 1 and counter.count("diff --numstat") == 1
    assert branchfacts.pair_facts(str(root), base, merged)["ahead"] == 0
    assert counter.count("diff --numstat") == 1, "a branch inside its base has an empty diff: not asked"
    assert branchfacts.tip_of(str(root), "no/such") == ""


def test_where_a_head_lives_is_asked_once_not_per_row(tmp_path, monkeypatch):
    import rigcore.common.endfacts as endfacts
    root = _repo(tmp_path / "projects")
    sha = _git(root, "rev-parse", "master").strip()
    counter = _Counter(monkeypatch)
    assert [endfacts.only_under_attempt_tag(str(root), sha) for _ in range(5)] == [False] * 5
    assert counter.count("branch -a --contains") == 1, counter.calls
