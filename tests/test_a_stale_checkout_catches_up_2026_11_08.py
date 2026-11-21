"""A canonical checkout its base moved away from catches up (free-llm-2026-11-08-a-checkout-left-behind-by-its-base-catches-up).

2026-11-07/08, a component project: an agent advanced `future` by ref while the canonical tree stood on it. The tree kept the files of the older
commit, `git status` read as ~200 staged changes undoing the batch, and the dispatcher held the project (`canon_dirty`) for ~21 h. When the index
stands for an older first-parent commit of HEAD, the working tree equals it, the state stood unchanged `CATCH_UP_SETTLE_S`, and nothing untracked
stands where HEAD writes, the dispatcher switches the tree to HEAD (`git read-tree -m -u`) and says so in one line. Everything else - a person's
staged work, a one-file revert, an untracked file in HEAD's way, assume-unchanged entries, an operation in progress - holds as before.
Real throwaway git repositories in tmp_path.
"""
import importlib
import os
import subprocess

import conftest

import rigcore.common.basebranch as basebranch

BATCH = 12          # files the moved base changed: the 2026-11-08 shape is many staged files


def _git(root, *args):
    return subprocess.run(["git", "-c", "safe.directory=*", "-C", str(root)] + list(args), capture_output=True, text=True, check=True).stdout.strip()


def _write(root, rel, text):
    path = os.path.join(str(root), *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _read(root, rel):
    with open(os.path.join(str(root), *rel.split("/")), encoding="utf-8") as handle:
        return handle.read()


def _repo(tmp_path):
    """A project on its declared base `future`; then a batch of commits changing BATCH files and adding `src/new.ts`, the base moved over it by ref
    while the tree stayed on the old commit (index and files)."""
    root = tmp_path / "project"
    root.mkdir()
    _git(root, "init", "-q", "-b", "future")
    _git(root, "config", "user.email", "t@t")
    _git(root, "config", "user.name", "t")
    _write(root, ".freellm/branch", "future\n")
    for n in range(BATCH):
        _write(root, "src/f%02d.ts" % n, "v1\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "one")
    old = _git(root, "rev-parse", "HEAD")
    for n in range(BATCH):
        _write(root, "src/f%02d.ts" % n, "v2\n")
    _write(root, "src/new.ts", "new\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "two")
    _write(root, "src/f00.ts", "v3\n")
    _git(root, "commit", "-q", "-am", "three")
    new = _git(root, "rev-parse", "HEAD")
    _git(root, "reset", "-q", "--hard", old)
    _git(root, "update-ref", "refs/heads/future", new)
    return root, old, new


def _settled(root, **kw):
    """Passes over the same state every few minutes, the last past the settle time: what the dispatcher does across passes."""
    seen = {}
    first = basebranch.catch_up(str(root), seen=seen, now=1000.0, settle_s=600, **kw)
    basebranch.catch_up(str(root), seen=seen, now=1350.0, settle_s=600, **kw)
    last = basebranch.catch_up(str(root), seen=seen, now=1700.0, settle_s=600, **kw)
    return first, last, seen


def test_a_long_gap_between_passes_starts_the_clock_again(tmp_path):
    root, _old, _new = _repo(tmp_path)
    seen = {}
    basebranch.catch_up(str(root), seen=seen, now=1000.0, settle_s=600)
    caught, words = basebranch.catch_up(str(root), seen=seen, now=5000.0, settle_s=600)
    assert not caught and "once it has stood" in words, "nobody looked for an hour: what happened meanwhile is unknown"


def test_an_ignored_file_where_head_writes_is_never_overwritten(tmp_path):
    root, _old, _new = _repo(tmp_path)
    _write(root, ".git/info/exclude", "src/new.ts\n")                 # ignored, and HEAD adds a file there
    _write(root, "src/new.ts", "a local ignored file\n")
    _first, (caught, words), _seen = _settled(root)
    assert not caught and "untracked" in words and _read(root, "src/new.ts") == "a local ignored file\n"


def test_an_edit_a_cached_stat_hides_is_caught_by_hashing_the_files(tmp_path):
    """Over NFS `git diff --quiet` can answer from a stale stat: the run below makes it always say "clean", and the edit must still be seen."""
    root, _old, _new = _repo(tmp_path)
    real = basebranch._catch_up_runner(str(root), 120)

    def stale_stat(args):
        return (0, "") if list(args[:2]) == ["diff", "--quiet"] else real(args)
    _write(root, "src/f02.ts", "an edit of the last minute\n")
    _first, (caught, words), _seen = _settled(root, run=stale_stat)
    assert not caught and "no longer holds its index blob" in words
    assert _read(root, "src/f02.ts") == "an edit of the last minute\n"


def test_a_checkout_that_holds_an_older_commit_is_caught_up_once_it_stood_unchanged(tmp_path):
    root, old, new = _repo(tmp_path)
    (caught1, words1), (caught2, words2), seen = _settled(root)
    assert not caught1 and "once it has stood" in words1, "the first pass only notes it"
    assert caught2 and old[:12] in words2 and new[:12] in words2
    assert _git(root, "status", "--porcelain") == "" and _read(root, "src/f00.ts") == "v3\n" and _read(root, "src/new.ts") == "new\n"
    assert seen == {}


def test_a_state_that_changed_between_passes_starts_its_clock_again(tmp_path):
    root, _old, _new = _repo(tmp_path)
    seen = {}
    basebranch.catch_up(str(root), seen=seen, now=1000.0, settle_s=600)
    _git(root, "update-ref", "refs/heads/future", _git(root, "rev-parse", "HEAD~1"))       # HEAD moved meanwhile
    caught, words = basebranch.catch_up(str(root), seen=seen, now=1700.0, settle_s=600)
    assert not caught and "once it has stood" in words


def test_an_older_commit_plus_a_file_already_as_head_has_it_is_caught_up(tmp_path):
    root, _old, new = _repo(tmp_path)
    _write(root, "src/f00.ts", "v3\n")                     # one file identical to HEAD's, staged, among many staged
    _git(root, "add", "src/f00.ts")
    _first, (caught, words), _seen = _settled(root)
    assert caught, words
    assert _git(root, "status", "--porcelain") == "" and _git(root, "rev-parse", "HEAD") == new


def test_a_persons_staged_work_is_never_touched(tmp_path):
    root, _old, _new = _repo(tmp_path)
    _write(root, "src/f01.ts", "a person's edit\n")
    _git(root, "add", "src/f01.ts")
    before = _git(root, "status", "--porcelain")
    _first, (caught, words), seen = _settled(root)
    assert not caught and "left as it is" in words and seen["match"] == "none"
    assert _git(root, "status", "--porcelain") == before and _read(root, "src/f01.ts") == "a person's edit\n"


def test_a_one_file_revert_and_a_staged_removal_are_a_persons_and_stay(tmp_path):
    root, _old, new = _repo(tmp_path)
    _git(root, "reset", "-q", "--hard", new)
    _git(root, "checkout", "-q", "HEAD~2", "--", "src/f05.ts")      # a person undoes one file of the batch
    _first, (caught, words), _seen = _settled(root)
    assert not caught and "left as it is" in words and _read(root, "src/f05.ts") == "v1\n"
    _git(root, "reset", "-q", "--hard", new)
    _git(root, "rm", "-q", "src/new.ts")                            # a person removes a file the batch added two commits back
    _first, (caught, words), _seen = _settled(root)
    assert not caught and "left as it is" in words


def test_an_untracked_file_or_directory_where_head_writes_is_never_overwritten(tmp_path):
    root, _old, _new = _repo(tmp_path)
    _write(root, "src/new.ts", "someone's untracked text\n")         # HEAD added src/new.ts; here it is untracked and different
    _first, (caught, words), _seen = _settled(root)
    assert not caught and "untracked files stand where HEAD writes" in words and _read(root, "src/new.ts") == "someone's untracked text\n"
    os.remove(os.path.join(str(root), "src", "new.ts"))
    _write(root, "src/new.ts/inside.txt", "a directory where HEAD has a file\n")
    _first, (caught, words), _seen = _settled(root)
    assert not caught and "untracked" in words and _read(root, "src/new.ts/inside.txt").startswith("a directory")


def test_assume_unchanged_an_operation_in_progress_unstaged_edits_another_branch_or_no_base_leave_it_alone(tmp_path):
    root, _old, _new = _repo(tmp_path)
    _git(root, "update-index", "--assume-unchanged", "src/f03.ts")
    _write(root, "src/f03.ts", "private edit git does not look at\n")
    _first, (caught, words), _seen = _settled(root)
    assert not caught and "assume-unchanged" in words and _read(root, "src/f03.ts").startswith("private")
    _git(root, "update-index", "--no-assume-unchanged", "src/f03.ts")
    _git(root, "checkout", "-q", "--", "src/f03.ts")
    git_dir = _git(root, "rev-parse", "--absolute-git-dir")
    _write(git_dir, "MERGE_HEAD", _git(root, "rev-parse", "HEAD") + "\n")
    assert basebranch.catch_up(str(root), seen={})[1].startswith("an operation is in progress")
    os.remove(os.path.join(git_dir, "MERGE_HEAD"))
    _write(root, "src/f04.ts", "unstaged\n")
    assert basebranch.catch_up(str(root), seen={}) == (False, "the working tree has unstaged changes")
    _git(root, "checkout", "-q", "--", "src/f04.ts")
    _git(root, "checkout", "-q", "-b", "spike")
    assert "not on its base" in basebranch.catch_up(str(root), seen={})[1]
    _git(root, "checkout", "-q", "future")
    os.remove(os.path.join(str(root), ".freellm", "branch"))
    assert basebranch.catch_up(str(root), seen={}) == (False, "no declared base")


def test_the_dispatchers_passes_keep_what_they_saw_catch_up_once_and_hold_a_persons_work(tmp_path, monkeypatch):
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    eligibility = importlib.import_module("rigcore.dispatcher.eligibility")
    root, old, new = _repo(tmp_path)
    goals = tmp_path / "goals"
    goals.mkdir()
    monkeypatch.setattr(eligibility._knobs, "PROJECTS_ROOT", str(tmp_path), raising=False)
    monkeypatch.setattr(eligibility._knobs, "GOAL_DIR", str(goals), raising=False)
    said = []
    monkeypatch.setattr(eligibility._explain, "say_line", lambda line: said.append(line))
    assert "staged changes" in eligibility.canon_dirty_hold("project"), "the first pass holds and notes the state"
    store = goals / eligibility.CATCH_UP_FILE
    kept = eligibility._fs.read_json(str(store), {}, dict)
    assert kept["project"]["match"] == old
    kept["project"]["at"] -= 3600                                    # the state stood an hour
    eligibility._fs.write_json(str(store), kept)
    assert eligibility.canon_dirty_hold("project") == ""
    assert len(said) == 1 and old[:12] in said[0] and new[:12] in said[0]
    assert eligibility.canon_dirty_hold("project") == ""
    assert "project" not in eligibility._fs.read_json(str(store), {}, dict), "a clean index forgets what was seen: a later stale state settles anew"
    _write(root, "src/f01.ts", "a person's edit\n")
    _git(root, "add", "src/f01.ts")
    assert "staged changes" in eligibility.canon_dirty_hold("project"), "a person's staged work still holds the project"
