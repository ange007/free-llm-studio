"""rig-state-2026-10-22-a-rejected-task-is-not-a-done-one: ONE owner for "is this task open, proposed, done or rejected" and for `depends_on`.

Found by the decisions-without-one-owner audit (F7), measured on the live rig: 72 tasks sit in `docs/TASKS/rejected/` and read "already done on the base
branch" to `taskdone` (the file is gone from the queue, so it counted as finished); front-matter `status:` was never consulted; a task with both an open and a
done copy was DONE for one reader and OPEN for three others; and the dispatcher's `depends_on` pattern ignored an id of fewer than 7 characters (`pf-04`)
while the panel showed "waits for pf-04".
`taskfile.place_of / task_place` is the one answer for the working tree, `taskdone`'s probe says the same of the base branch, `taskfile.depends_ids` is the
one reading of `depends_on`; a task that depends on a REJECTED one is held and says so, in the dispatcher and in the panel.
The probe runs against a real repository, like `test_task_done_stops_rooms.py`.
"""
import importlib
import os
import subprocess

import pytest

import conftest  # noqa: F401
from test_owner_turn_not_another_room import TASK_ROW, _dispatcher, _task_file

import rigcore.common.taskdone as taskdone
import rigcore.common.taskfile as taskfile
import rigcore.git as rgit

FM = "---\nid: %s\n%s---\n\n# t\n"


def _fm(task, status=None):
    return FM % (task, ("status: %s\n" % status) if status else "")


# ------------------------------------------------------------------------------------------------- 1. the pure rule

def test_the_place_is_the_folder_and_only_a_closing_status_moves_a_file_out_of_it():
    p = taskfile.place_of
    assert p({}) == taskfile.GONE
    assert p({taskfile.OPEN: ""}) == taskfile.OPEN and p({taskfile.PROPOSED: ""}) == taskfile.PROPOSED
    assert p({taskfile.DONE: "done"}) == taskfile.DONE and p({taskfile.DONE: ""}) == taskfile.DONE
    assert p({taskfile.REJECTED: ""}) == taskfile.REJECTED, "the folder rejected/ is a rejection whatever the file says"
    assert p({taskfile.REJECTED: "proposed"}) == taskfile.REJECTED
    # a note in the front matter is not a place: 19 done/ files say open or proposed, 4 queued ones say proposed
    assert p({taskfile.DONE: "open"}) == taskfile.DONE and p({taskfile.DONE: "proposed"}) == taskfile.DONE
    assert p({taskfile.OPEN: "proposed"}) == taskfile.OPEN
    # a status that closes without doing counts wherever the file sits
    assert p({taskfile.DONE: "rejected"}) == taskfile.REJECTED
    assert p({taskfile.DONE: "superseded by x-1 (see the log)"}) == taskfile.REJECTED
    assert p({taskfile.OPEN: "rejected"}) == taskfile.REJECTED and p({taskfile.PROPOSED: "Superseded"}) == taskfile.REJECTED
    # re-opened: a live copy and a closed one is BOTH, and a re-opened task is open
    assert p({taskfile.OPEN: "", taskfile.DONE: ""}) == taskfile.BOTH
    assert p({taskfile.PROPOSED: "", taskfile.REJECTED: ""}) == taskfile.REJECTED and p({taskfile.PROPOSED: "", taskfile.DONE: ""}) == taskfile.DONE, "a stale proposal beside a closed copy"


@pytest.mark.parametrize("value,expected", [
    ("pf-04", ["pf-04"]), ("a, b ,c", ["a", "b", "c"]), ("a b  c", ["a", "b", "c"]), (["a", " b ", "a"], ["a", "b"]),
    ("[a, \"b\"]", ["a", "b"]), ("", []), (None, []), ("Pie-JS-24.s1", ["Pie-JS-24.s1"]), ("x,,y", ["x", "y"])])
def test_depends_on_has_one_reading(value, expected):
    assert taskfile.depends_ids(value) == expected


def test_a_task_id_is_one_rule():
    assert taskfile.is_task_id("pf-04") and taskfile.is_task_id("a") and taskfile.is_task_id("Pie-JS-24.s1")
    assert not taskfile.is_task_id("") and not taskfile.is_task_id("../x") and not taskfile.is_task_id("a b") and not taskfile.is_task_id("-x")
    assert taskdone.is_task_slug("pf-04") and not taskdone.is_task_slug("a b")
    taskedit = importlib.import_module("rigcore.panel.taskedit")           # the edit form reads them through the same owner (compared by what they answer: a module may be loaded twice)
    assert taskedit.ID_RE.pattern == taskfile.TASK_ID_RE.pattern
    assert taskedit.depends_ids("pf-04, [b]") == taskfile.depends_ids("pf-04, [b]") == ["pf-04", "b"]


def test_the_working_tree_reader_reads_the_four_folders_and_the_status(tmp_path):
    root = tmp_path / "TASKS"
    for sub in ("", "proposed", "done", "rejected"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    (root / "t-open.md").write_text(_fm("t-open"), encoding="utf-8")
    (root / "proposed" / "t-prop.md").write_text(_fm("t-prop", "proposed"), encoding="utf-8")
    (root / "done" / "t-done.md").write_text(_fm("t-done", "done"), encoding="utf-8")
    (root / "done" / "t-wrongly-done.md").write_text(_fm("t-wrongly-done", "rejected"), encoding="utf-8")
    (root / "rejected" / "t-rej.md").write_text("no front matter at all\n", encoding="utf-8")
    (root / "t-again.md").write_text(_fm("t-again"), encoding="utf-8")
    (root / "done" / "t-again.md").write_text(_fm("t-again", "done"), encoding="utf-8")
    got = {t: taskfile.task_place(str(root), t) for t in ("t-open", "t-prop", "t-done", "t-wrongly-done", "t-rej", "t-again", "t-nothing", "../x")}
    assert got == {"t-open": "open", "t-prop": "proposed", "t-done": "done", "t-wrongly-done": "rejected", "t-rej": "rejected", "t-again": "both",
                   "t-nothing": "gone", "../x": "gone"}
    assert taskfile.task_in_done(str(root), "t-done") and not taskfile.task_in_done(str(root), "t-rej"), "rejected is not done"
    assert not taskfile.task_in_done(str(root), "t-again") and not taskfile.task_in_done(str(root), "t-wrongly-done")
    assert taskfile.rejected_deps(str(root), "t-open, t-rej t-wrongly-done, t-done, t-nothing") == ["t-rej", "t-wrongly-done"]


# ------------------------------------------------------------------------------------------------- 2. the base branch, through git

def _run(root, *args):
    subprocess.run(["git", "-C", str(root)] + list(args), check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))


def _write(root, rel, text="x\n"):
    path = os.path.join(str(root), rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    _run(root, "init", "-q", "-b", "future")
    _write(root, ".freellm/branch", "future\n")
    _write(root, "docs/TASKS/t-open.md", _fm("t-open"))
    _write(root, "docs/TASKS/done/t-done.md", _fm("t-done", "done"))
    _write(root, "docs/TASKS/done/t-note.md", _fm("t-note", "open"))                    # a done/ file whose status is only a note
    _write(root, "docs/TASKS/done/t-wrong.md", _fm("t-wrong", "rejected"))              # moved to done/ but says it was rejected
    _write(root, "docs/TASKS/t-rejected.md", _fm("t-rejected"))
    _write(root, "docs/TASKS/t-moved.md", _fm("t-moved"))
    _write(root, "docs/TASKS/t-again.md", _fm("t-again"))
    _write(root, "docs/TASKS/done/t-again.md", _fm("t-again", "done"))                 # both copies
    _write(root, "docs/TASKS/t-super.md", _fm("t-super", "superseded by t-open"))      # a queued file that says it is superseded
    _write(root, "docs/TASKS/proposed/t-prop.md", _fm("t-prop", "proposed"))
    _write(root, "docs/TASKS/proposed/t-stale.md", _fm("t-stale", "proposed"))             # a proposal left behind beside its done copy
    _write(root, "docs/TASKS/done/t-stale.md", _fm("t-stale", "done"))
    _run(root, "add", "-A")
    _run(root, "commit", "-q", "-m", "base")
    os.makedirs(str(root / "docs" / "TASKS" / "rejected"))
    _run(root, "mv", "docs/TASKS/t-rejected.md", "docs/TASKS/rejected/t-rejected.md")
    _run(root, "rm", "-q", "docs/TASKS/t-moved.md")
    _run(root, "commit", "-q", "-m", "one rejected, one moved away")
    return root


def _check(root, task, branch=""):
    return rgit.task_done_check("p", task, branch, root=str(root))


def test_a_rejected_task_is_rejected_not_done(repo):
    assert _check(repo, "t-rejected")[0] == taskdone.REJECTED, "it moved to rejected/: it reads REJECTED, not 'gone', that is 'done'"
    assert "rejected" in _check(repo, "t-rejected")[1]
    assert _check(repo, "t-wrong")[0] == taskdone.REJECTED, "a done/ file whose status says rejected"
    assert _check(repo, "t-super")[0] == taskdone.REJECTED, "a queued file whose status says superseded"
    assert _check(repo, "t-done")[0] == taskdone.DONE and _check(repo, "t-note")[0] == taskdone.DONE, "a status note does not move a done/ file"
    assert _check(repo, "t-moved")[0] == taskdone.DONE, "gone from the queue with no rejected/ copy: finished, as before"
    assert taskdone.REJECTED != taskdone.DONE and set(taskdone.CLOSED) == {taskdone.DONE, taskdone.REJECTED}


def test_a_task_with_both_copies_is_open_and_the_rest_is_as_before(repo):
    assert _check(repo, "t-again")[0] == taskdone.OPEN, "re-opened: a copy in done/ does not close it"
    assert _check(repo, "t-open")[0] == taskdone.OPEN and _check(repo, "t-prop")[0] == taskdone.OPEN
    assert _check(repo, "t-stale")[0] == taskdone.DONE, "a stale proposal beside a done copy changes nothing (5 such pairs live)"
    assert _check(repo, "never-existed")[0] == taskdone.OPEN and _check(repo, "has a space")[0] == taskdone.UNKNOWN


def test_the_room_whose_branch_is_in_the_base_is_not_obsolete_even_over_a_rejection(repo):
    _run(repo, "branch", "task/t-rejected-aaaaaaaa", "future")
    assert _check(repo, "t-rejected", "task/t-rejected-aaaaaaaa")[0] == taskdone.OWN


def test_every_start_gate_refuses_a_rejected_task_in_words_that_say_so(repo):
    sentence = rgit.task_done_sentence(["proj"], "t-rejected", root=str(repo.parent))
    assert "was rejected" in sentence and "no room is started or continued" in sentence and "already done" not in sentence
    done = rgit.task_done_sentence(["proj"], "t-done", root=str(repo.parent))
    assert "already done" in done
    assert rgit.task_done_sentence(["proj"], "t-open", root=str(repo.parent)) == ""
    assert rgit.task_done_sentence(["proj"], "t-again", root=str(repo.parent)) == "", "a re-opened task may get its room"
    import rigcore.merge.passfacts as passfacts
    items = [("t-rejected", ""), ("t-done", ""), ("t-open", ""), ("t-again", "")]
    out = subprocess.run(["bash", "-c", passfacts.branches_probe(str(repo), items)], capture_output=True, text=True).stdout
    _heads, dead = passfacts.parse_probe(out, items)
    assert sorted(dead) == [0, 1], "the sweep closes the rooms of a rejected and of a done task, not of an open or a re-opened one"
    assert "rejected" in dead[0] and "done" in dead[1]


# ------------------------------------------------------------------------------------------------- 3. depends_on: the dispatcher and the panel read it alike

def _dep_file(tmp_path, folder, task, status=None):
    path = tmp_path / "projects" / "components" / "poster-gen" / "docs" / "TASKS" / folder
    path.mkdir(parents=True, exist_ok=True)
    (path / (task + ".md")).write_text(_fm(task, status), encoding="utf-8")


def test_the_dispatcher_waits_for_a_short_id_the_panel_shows_and_never_releases_a_rejected_dependency(autodispatch, tmp_path):
    ad = _dispatcher(autodispatch, tmp_path)
    _task_file(tmp_path, "components/poster-gen", "pf-04")                                   # an id of 5 characters: the old pattern wanted 7+
    _task_file(tmp_path, "components/poster-gen", "poster-gen-01", "depends_on: pf-04\n")
    ok, why, _cat = ad.judge_task("components/poster-gen", dict(TASK_ROW), {}, {}, {})
    assert ok is False and "waits for pf-04" in why and ad.hold_code(why) == "depends"
    # the dependency was rejected: the dependent is held for good and says so (it used to be dispatched as if the dependency were done)
    (tmp_path / "projects" / "components" / "poster-gen" / "docs" / "TASKS" / "pf-04.md").unlink()
    _dep_file(tmp_path, "rejected", "pf-04")
    ok, why, _cat = ad.judge_task("components/poster-gen", dict(TASK_ROW), {}, {}, {})
    assert ok is False and "pf-04" in why and "was rejected" in why and ad.hold_code(why) == "dep_rejected"
    import rigcore.panel.holds as holds
    assert holds.line("dep_rejected", why) and "pf-04" in holds.line("dep_rejected", why) and "dep_rejected" in holds.UNBLOCK
    # a dependency that was finished releases it, and so does a re-opened one that is... open (it waits)
    (tmp_path / "projects" / "components" / "poster-gen" / "docs" / "TASKS" / "rejected" / "pf-04.md").unlink()
    _dep_file(tmp_path, "done", "pf-04", "done")
    ok, why, _cat = ad.judge_task("components/poster-gen", dict(TASK_ROW), {}, {}, {})
    assert ok is True, why
    # a mixed-case id the old pattern could not see
    _task_file(tmp_path, "components/poster-gen", "Pie-JS-24")
    _task_file(tmp_path, "components/poster-gen", "poster-gen-01", "depends_on: Pie-JS-24\n")
    ok, why, _cat = ad.judge_task("components/poster-gen", dict(TASK_ROW), {}, {}, {})
    assert ok is False and "waits for Pie-JS-24" in why


def test_the_panel_says_it_the_same_way(tmp_path):
    states = importlib.import_module("rigcore.panel.states")
    task = {"id": "poster-gen-01", "depends_on": "pf-04, pf-05", "boxes": 4, "todo": 2}
    assert states.task_state(task, {}, ["pf-04"])["reason"] == {"code": "depends_on", "vars": {"on": "pf-04"}}
    got = states.task_state(dict(task, rejected_deps=["pf-05"]), {}, ["pf-04"])
    assert (got["state"], got["next_actor"], got["reason"]) == ("needs", "owner", {"code": "dep_rejected", "vars": {"on": "pf-05"}})
    inbox = importlib.import_module("rigcore.panel.inbox")
    assert inbox.KIND_OF["dep_rejected"] == ("decision", "decide")
    assert states.task_state(dict(task, depends_on="a, b"), {}, ["b"])["reason"]["vars"] == {"on": "b"}, "commas and spaces read as the dispatcher reads them"


def test_the_panels_rows_carry_the_rejected_dependencies(tmp_path):
    inputs = importlib.import_module("rigcore.state.inputs")
    tasks = tmp_path / "docs" / "TASKS"
    (tasks / "rejected").mkdir(parents=True)
    (tasks / "rejected" / "pf-09.md").write_text(_fm("pf-09"), encoding="utf-8")
    (tasks / "t-1.md").write_text("---\nid: t-1\nseverity: minor\ndepends_on: pf-09, pf-10\nacceptance: ok\n---\n\n# t\n", encoding="utf-8")
    row = inputs._task_row("p", "t-1.md", str(tasks / "t-1.md"), {"t-1"}, {})
    assert row["depends_on"] == "pf-09, pf-10" and row["rejected_deps"] == ["pf-09"]


def test_the_cards_have_words_for_a_dependent_of_a_rejected_task():
    here = os.path.dirname(os.path.abspath(__file__))
    text = open(os.path.join(here, "..", "devtools-stacks", "review-panel", "cards.js"), encoding="utf-8").read()
    assert text.count("r_dep_rejected:") == 2, "one line in each language"
