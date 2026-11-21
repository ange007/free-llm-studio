"""A task whose open copy stands beside its `done/` copy is handled once, not on every tick.

Task: docs/TASKS/rig-panel-2026-11-19-a-task-already-in-done-is-reported-once-not-every-tick.md

Measured: `close_task_on_verdict()` wrote "task NOT closed <cid> -> <task> is already in done/ - left where it is" for every finished merged room on
every pass (about 7,500 lines a day) and kept no memory of it. Now:
- an open copy that adds nothing to the done/ copy (every non-empty line of it is in the done/ copy) is removed by a commit built like
  `move_task_file_committed` (agent identity, only that one removal in it), and the action says "open copy removed";
- an open copy that differs is left, and the line is written once - the mark is in the room's goal record, so it survives a restart, and a change
  of either file makes the pair worth a new line.
"""
import subprocess

import pytest


def _git(root, *args):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


OPEN_TEXT = "---\nid: demo-a\nproject: demo-proj\n---\n\n# demo-a\n\nDo the thing.\n"
DONE_TEXT = OPEN_TEXT + "\n## Outcome (rig, 2026-11-19)\n\nmerged.\n"


def _project(tmp_path, open_text=OPEN_TEXT, done_text=DONE_TEXT):
    root = tmp_path / "projects" / "demo-proj"
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    (root / "docs" / "TASKS" / "done").mkdir(parents=True)
    (root / "docs" / "TASKS" / "demo-a.md").write_text(open_text, encoding="utf-8")
    (root / "docs" / "TASKS" / "done" / "demo-a.md").write_text(done_text, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    return root


def _tags(root):
    return {"source": "panel-dispatch", "project": "demo-proj", "task": "demo-a", "merged": "True",
            "mergedcommit": _git(root, "rev-parse", "HEAD").strip(), "outcome": "done"}


@pytest.fixture
def notes(review_server, tmp_path, monkeypatch):
    import rigcore.common.config as config
    monkeypatch.setattr(config, "SNAP_DIR", str(tmp_path / "goals"))
    (tmp_path / "goals").mkdir()
    import rigcore.records as records
    for cid in ("0b043ca4", "aaaaaaaa", "bbbbbbbb"):                 # the rooms have goal records, as a real room does
        records.update_goal(cid, lambda row: row.update(objective="x") or row, light=True)
    said = []
    monkeypatch.setattr(review_server, "note_action", lambda what, target, result, caller=None: said.append((what, target, result)))
    return said


def _in_done(notes):
    return [line for line in notes if "already in done/" in line[2]]


def test_an_open_copy_that_adds_nothing_is_removed_by_a_commit_and_said_once(review_server, tmp_path, notes):
    root = _project(tmp_path)
    (root / "scratch-owner-file.txt").write_text("the owner's own, uncommitted\n", encoding="utf-8")
    before = _git(root, "rev-parse", "HEAD").strip()

    assert review_server.close_task_on_verdict("0b043ca4", _tags(root)) == ""
    assert review_server.close_task_on_verdict("0b043ca4", _tags(root)) == ""

    assert not (root / "docs" / "TASKS" / "demo-a.md").exists()
    assert (root / "docs" / "TASKS" / "done" / "demo-a.md").read_text(encoding="utf-8") == DONE_TEXT
    assert _git(root, "rev-list", "--count", before + "..HEAD").strip() == "1", "one commit, not a bare delete"
    assert _git(root, "diff", "--name-status", before, "HEAD").split() == ["D", "docs/TASKS/demo-a.md"], "nothing else in it"
    assert _git(root, "log", "-1", "--format=%an <%ae>").strip() == "agent <agent@local>"
    assert (root / "scratch-owner-file.txt").exists(), "an unrelated dirty file is neither swept up nor lost"
    assert _git(root, "status", "--porcelain").strip() == "?? scratch-owner-file.txt"
    lines = _in_done(notes)
    assert len(lines) == 1 and "open copy removed" in lines[0][2], lines


def test_a_strict_subset_is_removed_too(review_server, tmp_path, notes):
    root = _project(tmp_path, open_text="---\nid: demo-a\n---\n\n# demo-a\n", done_text=DONE_TEXT)
    review_server.close_task_on_verdict("0b043ca4", _tags(root))
    assert not (root / "docs" / "TASKS" / "demo-a.md").exists()
    assert "open copy removed" in _in_done(notes)[0][2]


def test_a_differing_open_copy_is_left_and_said_once_across_a_restart(review_server, tmp_path, notes):
    root = _project(tmp_path, open_text=OPEN_TEXT + "\nA new acceptance line the done copy never had.\n")
    before = _git(root, "rev-parse", "HEAD").strip()

    review_server.close_task_on_verdict("0b043ca4", _tags(root))
    import rigcore.records as records
    records._GOAL_SEEN.clear()                          # a panel restart: only the record file is left
    review_server.close_task_on_verdict("0b043ca4", _tags(root))
    review_server.close_task_on_verdict("0b043ca4", _tags(root))

    assert (root / "docs" / "TASKS" / "demo-a.md").exists() and (root / "docs" / "TASKS" / "done" / "demo-a.md").exists()
    assert _git(root, "rev-parse", "HEAD").strip() == before
    lines = _in_done(notes)
    assert len(lines) == 1 and "differs" in lines[0][2] and "open copy removed" not in lines[0][2], lines

    # a change of either file is a new state: said once more
    (root / "docs" / "TASKS" / "demo-a.md").write_text(OPEN_TEXT + "\nAnother line.\n", encoding="utf-8")
    review_server.close_task_on_verdict("0b043ca4", _tags(root))
    review_server.close_task_on_verdict("0b043ca4", _tags(root))
    assert len(_in_done(notes)) == 2


def test_two_rooms_on_the_same_task_each_say_it_once(review_server, tmp_path, notes):
    root = _project(tmp_path, open_text=OPEN_TEXT + "\nExtra.\n")
    for _ in range(2):
        review_server.close_task_on_verdict("aaaaaaaa", _tags(root))
        review_server.close_task_on_verdict("bbbbbbbb", _tags(root))
    assert sorted(line[1] for line in _in_done(notes)) == ["aaaaaaaa", "bbbbbbbb"]


def test_a_transient_refusal_is_retried_and_the_copy_is_removed_on_the_next_pass(review_server, tmp_path, notes, monkeypatch):
    import rigcore.panel.taskclose as taskclose
    root = _project(tmp_path)
    real = taskclose._split.commit_object
    calls = []

    def flaky(*args, **kwargs):
        calls.append(1)
        return ("", "the tree moved") if len(calls) == 1 else real(*args, **kwargs)

    monkeypatch.setattr(taskclose._split, "commit_object", flaky)
    review_server.close_task_on_verdict("0b043ca4", _tags(root))
    assert (root / "docs" / "TASKS" / "demo-a.md").exists() and _in_done(notes) == [], "a transient refusal says nothing and is not marked"
    review_server.close_task_on_verdict("0b043ca4", _tags(root))
    assert not (root / "docs" / "TASKS" / "demo-a.md").exists()
    lines = _in_done(notes)
    assert len(lines) == 1 and "open copy removed" in lines[0][2], lines


def test_a_refusal_that_never_passes_is_said_once_after_the_budget(review_server, tmp_path, notes, monkeypatch):
    import rigcore.common.budgets as budgets
    import rigcore.panel.taskclose as taskclose
    root = _project(tmp_path)
    monkeypatch.setattr(taskclose._split, "commit_object", lambda *a, **k: ("", "no"))
    for _ in range(budgets.DONE_COPY_REMOVE_TRIES + 3):
        review_server.close_task_on_verdict("0b043ca4", _tags(root))
    lines = _in_done(notes)
    assert len(lines) == 1 and "left where it is" in lines[0][2], lines


def test_no_goal_record_is_made_for_an_unknown_room(review_server, tmp_path, notes):
    root = _project(tmp_path, open_text=OPEN_TEXT + "\nExtra.\n")
    review_server.close_task_on_verdict("cccccccc", _tags(root))
    assert not (tmp_path / "goals" / "cccccccc.goal.json").exists()
