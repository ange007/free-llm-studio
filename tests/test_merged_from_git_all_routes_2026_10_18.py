"""rig-records-2026-10-13-the-merged-flag-misses-merges-made-outside-the-merge-step, the readers.

`rigcore.common.mergetruth.merged_in_git` already answered for a merge commit; this adds the two merges that leave no head in the
base (a cherry-pick or rebase merge, a squash), a cache per head (`merged_cached`), the writer (`rigcore.merge.seen`) and the readers
that now take git's answer (panel rows, the dispatcher's room rows, `parked.ready_unmerged`, admission, model-outcomes, goal-watch).
Real git repositories throughout.

Measured on CT 109, 2026-10-18, 102 goal records of the last 21 days: flag and git agreed on 99, git alone said merged for 3
(vicus 46776e81, kontrl 8b06f9d7, pie-js a4094f83), the flag alone for none; of 86 panel rows 2 read unmerged that git shows merged.
"""
import os
import subprocess

import conftest
import rigcore.common.mergetruth as truth
import rigcore.common.parked as parked
import rigcore.common.places as places
import rigcore.merge.seen as seen
import rigcore.records as records
from test_a_merge_leaves_a_record_of_its_gate import _branch_and_merge, _git, _repo

HERE = os.path.dirname(os.path.abspath(__file__))
CREATED = "2026-10-01T00:00:00Z"
RUN = lambda script: subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout


def _stamp(when):
    return {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}


def _probe(root, row, slug="", cid=""):
    return truth.merged_in_git(row, str(root), RUN, "BASE=master; ", slug, cid)


def _work(root, branch, names, when="2026-10-02T10:00:00"):
    """A branch of one commit per file name, cut from master's tip; master is checked out again. Returns the commit ids."""
    _git(root, "checkout", "-q", "-b", branch)
    shas = []
    for name in names:
        (root / name).write_text(name + branch)
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", "work " + name, env=_stamp(when))
        shas.append(_git(root, "rev-parse", "HEAD"))
    _git(root, "checkout", "-q", "master")
    return shas


def _base_moves_on(root, when="2026-10-03T10:00:00"):
    (root / "other.txt").write_text("someone else's change")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "an unrelated base commit", env=_stamp(when))


# ---- the routes that leave no head in the base
def test_a_cherry_picked_branch_is_merged_though_its_head_is_not_in_the_base(tmp_path):
    root = _repo(tmp_path)
    shas = _work(root, "task/picked", ["one.txt", "two.txt"])
    _base_moves_on(root)
    row = {"created": CREATED, "branch": "task/picked", "review_head": shas[-1]}
    assert _probe(root, row) == (False, "no")                                   # not yet
    _git(root, "cherry-pick", *shas, env=_stamp("2026-10-04T10:00:00"))
    assert subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", shas[-1], "master"]).returncode != 0
    assert _probe(root, row) == (True, "same")
    _git(root, "branch", "-q", "-D", "task/picked")                              # the branch goes, the recorded head stays
    assert _probe(root, {"created": CREATED, "branch": "task/picked", "review_head": shas[-1]}) == (True, "same")


def test_a_squash_merged_branch_is_merged(tmp_path):
    root = _repo(tmp_path)
    shas = _work(root, "task/squashed", ["one.txt", "two.txt"])
    _base_moves_on(root)
    row = {"created": CREATED, "branch": "task/squashed", "test_head": shas[-1]}
    assert _probe(root, row) == (False, "no")
    _git(root, "merge", "-q", "--squash", "task/squashed")
    _git(root, "commit", "-q", "-m", "squashed: task/squashed", env=_stamp("2026-10-04T10:00:00"))
    assert _probe(root, row) == (True, "same")
    _git(root, "branch", "-q", "-D", "-f", "task/squashed")
    assert _probe(root, {"created": CREATED, "test_head": shas[-1]}) == (True, "same")


def test_a_partly_picked_branch_is_not_merged(tmp_path):
    root = _repo(tmp_path)
    shas = _work(root, "task/half", ["one.txt", "two.txt"])
    _git(root, "cherry-pick", shas[0], env=_stamp("2026-10-04T10:00:00"))        # the second commit never reached the base
    assert _probe(root, {"created": CREATED, "branch": "task/half", "review_head": shas[-1]}) == (False, "no")


def test_a_branch_older_than_the_room_is_not_matched_by_patch(tmp_path):
    """A commit made before the room began is somebody else's work, even when the base carries the same patch."""
    root = _repo(tmp_path)
    shas = _work(root, "task/old", ["one.txt"], when="2026-09-20T10:00:00")
    _git(root, "cherry-pick", shas[0], env=_stamp("2026-10-04T10:00:00"))
    assert _probe(root, {"created": CREATED, "branch": "task/old", "review_head": shas[0]}) == (False, "no")


def test_the_routes_that_were_there_still_answer_first(tmp_path):
    root = _repo(tmp_path)
    tip, _m = _branch_and_merge(root, "task/by-hand", "2026-10-02T10:00:00")
    assert _probe(root, {"created": CREATED, "branch": "task/by-hand", "review_head": tip}) == (True, "branch")
    _git(root, "branch", "-q", "-D", "task/by-hand")
    assert _probe(root, {"created": CREATED, "branch": "task/by-hand", "review_head": tip}) == (True, "head")


# ---- one reading of "merged", and the cache per head
def test_is_merged_reads_the_merge_steps_flag_git_s_flag_and_a_fresh_answer():
    assert truth.is_merged({"merged": True}) and truth.is_merged({"merged": "true"}) and truth.is_merged({"merged_git": True})
    assert not truth.is_merged({}) and not truth.is_merged(None) and not truth.is_merged({"merged": False, "merged_git": ""})
    assert truth.is_merged({}, True) and not truth.is_merged({}, False) and not truth.is_merged({}, None)
    assert truth.is_merged({"merged": True}, False), "a fast-forward merge the rig made is not seen by git's probe: the flag stands"


def test_tags_read_the_flag_or_git_s_flag():
    assert truth.tags_merged({"merged": "True"}) and truth.tags_merged({"mergedgit": "true"})
    assert not truth.tags_merged({}) and not truth.tags_merged({"merged": "False", "mergedgit": ""}) and not truth.tags_merged(None)
    assert dict(records.TAG_FIELDS)["merged_git"] == "mergedgit" and dict(records.TAG_FIELDS)["merged_via"] == "mergedvia"


def test_git_s_flag_comes_back_from_the_tags(monkeypatch):
    monkeypatch.setattr(records._canvas, "oh_get", lambda path: {"tags": {"mergedgit": "True", "mergedvia": "git:head", "merged": "False"}})
    got = records.tags_recall("c1")
    assert got["merged_git"] is True and got["merged"] is False and got["merged_via"] == "git:head"


def test_the_answer_is_kept_per_head_a_yes_for_good_and_a_no_for_a_while(tmp_path):
    root = _repo(tmp_path)
    tip, _m = _branch_and_merge(root, "task/open", "2026-10-02T10:00:00", merge=False)
    row = {"created": CREATED, "branch": "task/open", "review_head": tip}
    calls = []

    def run(script):
        calls.append(1)
        return RUN(script)
    truth._SEEN.clear()
    ask = lambda r, now: truth.merged_cached(r, str(root), run, "BASE=master; ", now=now)
    assert ask(row, 1000.0) == (False, "no") and len(calls) == 1
    _git(root, "merge", "-q", "--no-ff", "-m", "merge", "task/open", env=_stamp("2026-10-05T10:00:00"))
    assert ask(row, 1000.0 + truth.NO_TTL_S - 1) == (False, "no") and len(calls) == 1, "a no is kept for a while"
    assert ask(row, 1000.0 + truth.NO_TTL_S + 1) == (True, "branch") and len(calls) == 2
    assert ask(row, 9e9) == (True, "branch") and len(calls) == 2, "a yes is kept"
    other = dict(row, test_head=tip[:-1] + ("0" if tip[-1] != "0" else "1"))
    ask(other, 9e9)
    assert len(calls) == 3, "another measured head is another key"
    truth._SEEN.clear()
    assert truth.merged_cached(row, str(root), lambda s: None, "BASE=master; ") == (None, "unknown") and not truth._SEEN, "unknown is never kept"


# ---- the writer
def _stub_goal(monkeypatch, row):
    writes = []

    def update_goal(cid, fn, light=False):
        fn(row)
        writes.append(light)
        return row
    monkeypatch.setattr(seen._records, "update_goal", update_goal)
    return writes


def test_note_git_merge_writes_git_s_answer_beside_the_flag_and_never_the_flag(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    tip, _m = _branch_and_merge(root, "task/by-hand", "2026-10-02T10:00:00")
    row = {"projects": [root.name], "task": "t", "created": CREATED, "branch": "task/by-hand", "review_head": tip}
    writes = _stub_goal(monkeypatch, row)
    truth._SEEN.clear()
    assert seen.note_git_merge("c1", row, str(tmp_path), now=5000.0) == "branch"
    assert row["merged_git"] is True and row["merged_via"] == "git:branch" and "merged" not in row
    assert writes == [False], "a yes goes through the full write: the panel reads the tags"
    assert truth.is_merged(row) and seen.note_git_merge("c1", row, str(tmp_path), now=5001.0) == "" and writes == [False]


def test_note_git_merge_remembers_a_no_on_the_record_and_asks_again_later(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    tip, _m = _branch_and_merge(root, "task/open", "2026-10-02T10:00:00", merge=False)
    row = {"projects": [root.name], "task": "t", "created": CREATED, "branch": "task/open", "review_head": tip}
    writes = _stub_goal(monkeypatch, row)
    asked = []
    real = seen._git.room_merged_check
    monkeypatch.setattr(seen._git, "room_merged_check", lambda *a, **k: asked.append(1) or real(*a, **k))
    truth._SEEN.clear()
    assert seen.note_git_merge("c1", row, str(tmp_path), now=1000.0) == "" and writes == [True] and len(asked) == 1
    assert row["merged_git_key"] == seen.check_key(row) and "merged_git" not in row
    seen.note_git_merge("c1", row, str(tmp_path), now=1000.0 + seen.CHECK_EVERY_S - 1)
    assert len(asked) == 1 and writes == [True], "inside the interval, with the same heads: no new look"
    row["review_head"] = tip[:-1] + ("0" if tip[-1] != "0" else "1")
    seen.note_git_merge("c1", row, str(tmp_path), now=1000.0 + 10)
    assert len(asked) == 2, "a new head is looked at at once"


def test_note_git_merge_does_not_look_at_a_room_with_nothing_to_find_or_no_start(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    writes = _stub_goal(monkeypatch, {})
    for row in ({"projects": [root.name], "created": CREATED},                                  # no branch, no head
                {"projects": [root.name], "branch": "task/x"},                                  # no `created`: nothing can be dated
                {"projects": [root.name], "branch": "task/x", "created": CREATED, "review_of": "abc"},
                {"projects": [root.name], "branch": "task/x", "created": CREATED, "merged": True}):
        assert seen.note_git_merge("c1", dict(row), str(tmp_path)) == ""
    assert writes == []


# ---- the readers
def test_a_git_merged_room_is_not_a_room_holding_its_place(tmp_path):
    conv = {"id": "abc", "execution_status": "running", "tags": {"task": "t", "project": "p"}}
    assert places.room_row(conv)["holds"] is True
    conv["tags"]["mergedgit"] = "True"
    assert places.room_row(conv)["holds"] is False


def test_ready_unmerged_skips_a_branch_git_shows_merged(monkeypatch):
    monkeypatch.setattr(parked, "waits_for_merge", lambda row: True)
    row = {"task": "t", "projects": ["p"], "branch": "task/t-1"}
    assert parked.ready_unmerged([row], "p", "t") is row
    assert parked.ready_unmerged([dict(row, merged_git=True)], "p", "t") is None
    twin = dict(row, branch="task/t-2")
    assert parked.ready_unmerged([dict(row, merged_git=True), twin], "p", "t") is twin


def test_admission_does_not_refuse_the_room_whose_own_work_git_shows_merged(monkeypatch):
    import rigcore.admission as admission
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: {"branch": "task/t", "merged_git": True})
    monkeypatch.setattr(admission._hooks, "task_done_why", lambda *a: "already done")
    assert admission.task_done_refusal(["p"], "t", replaces="abc") == ""
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: {"branch": "task/t"})
    assert admission.task_done_refusal(["p"], "t", replaces="abc") == "already done"


def test_model_outcomes_counts_a_hand_merged_room_as_merged(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    module.PROJECTS_ROOT = str(tmp_path)
    root = _repo(tmp_path)
    shas = _work(root, "task/picked", ["one.txt"])
    _base_moves_on(root)
    _git(root, "cherry-pick", shas[0], env=_stamp("2026-10-04T10:00:00"))
    _work(root, "task/open", ["open.txt"])
    base = {"projects": [root.name], "task": "t", "created": CREATED, "merged": False}
    rows = {"picked": dict(base, branch="task/picked", review_head=shas[0]),
            "open": dict(base, branch="task/open"),
            "flagged": dict(base, branch="task/other", merged=True)}
    truth._SEEN.clear()
    assert module.merged_from_git(rows) == 1
    assert module.outcome_bucket("picked", rows["picked"]) == "merged" and rows["picked"]["merged_via"] == "git:same"
    assert module.outcome_bucket("open", rows["open"]) != "merged"
    assert module.outcome_bucket("flagged", rows["flagged"]) == "merged"
    assert "merged" in rows["picked"] and rows["picked"]["merged"] is False, "the record's own flag is not rewritten"


def _source(*parts):
    with open(os.path.join(HERE, "..", *parts), encoding="utf-8") as fh:
        return fh.read()


def test_the_panel_rows_goal_watch_and_the_flag_readers_read_git_s_answer():
    rooms = _source("devtools-stacks", "rig-core", "rigcore", "panel", "dash_rooms.py")
    assert '_mergetruth.tags_merged(tags)' in rooms and '"merged_via"' in rooms
    assert "_mergetruth.tags_merged(seen)" in _source("devtools-stacks", "rig-core", "rigcore", "panel", "dash_tables.py")
    watch = _source("devtools-stacks", "studio-bridge", "goal-watch.py")
    assert "_mergeseen.note_git_merge(cid, row)" in watch
    assert watch.count("_mergetruth.is_merged(row)") >= 5
    assert "_truth.is_merged(row)" in _source("devtools-stacks", "host-scripts", "model-outcomes")
