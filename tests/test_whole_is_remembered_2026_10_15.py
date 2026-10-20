"""The owner's "run it whole" is remembered: the panel writes `run_whole:`, and nothing splits or marks the task again.

Tier 1: real git repositories in tmp_path and a fake model, no network. Source: foundation-test-15 (2026-10-14): the owner
pressed "whole" at 18:55, the splitter re-wrote `blocked_on: wants a split by a person` later and the task was a split card again.
"""
import subprocess

import conftest  # noqa: F401
from rigcore.common import taskfile as common_tf
from rigcore.panel import states as st
from rigcore.panel import taskfile as tf
from test_task_split import BIG, GOOD, PROJECT, _model, _repo, _run, _split

MARK = "wants a split by a person: one stage is not a split"
MARKED = BIG.replace("generated_by: test\n", "generated_by: test\nblocked_on: \"%s\"\n" % MARK)


def _text(root, task="big-1"):
    return (root / "docs" / "TASKS" / (task + ".md")).read_text(encoding="utf-8")


def _whole(tmp_path, root):
    return tf.edit(str(root), "whole", "big-1", str(tmp_path / "projects"), "2026-10-14", at="2026-10-14T18:55Z")


def test_whole_writes_the_marker_and_drops_the_split_mark_in_one_commit(tmp_path):
    root = _repo(tmp_path, {"big-1": MARKED})
    sha, why = _whole(tmp_path, root)
    assert why == "" and sha
    text = _text(root)
    assert common_tf.parse(text)[0].get("run_whole") == "2026-10-14T18:55Z by owner" and "blocked_on" not in text
    log = subprocess.run(["git", "-C", str(root), "log", "--format=%s", "-1"], capture_output=True, text=True).stdout
    assert "to be run whole" in log
    assert common_tf.brief_sig(text) != common_tf.brief_sig(MARKED), "the decision counts as an owner edit"


def test_the_splitter_refuses_a_marked_task_and_writes_nothing(tmp_path):
    root = _repo(tmp_path, {"big-1": MARKED})
    assert _whole(tmp_path, root)[1] == ""
    before = _text(root)
    model = _model(GOOD)
    out = _run(tmp_path, root, model, write=True)
    assert out["status"] == "small" and model.calls == []
    forced = _split().run_split(str(root), PROJECT, "big-1", model, str(tmp_path / "projects"), write=True, force=True)
    assert forced["status"] == "small" and model.calls == [] and _text(root) == before
    assert _split().mark_parent(before, "wants a split by a person: x") is None, "no writer of blocked_on may mark it"


def test_the_split_card_is_gone_once_the_task_is_whole(tmp_path):
    root = _repo(tmp_path, {"big-1": MARKED})
    assert st.task_state({"id": "big-1", "boxes": 2, "todo": 2, "blocked_on": MARK}, None, (), False)["reason"]["code"] == "split"
    assert _whole(tmp_path, root)[1] == ""
    row = {"id": "big-1", "boxes": 2, "todo": 2, "blocked_on": common_tf.parse(_text(root))[0].get("blocked_on") or ""}
    assert st.task_state(row, None, (), False)["reason"]["code"] != "split"


def test_a_split_asked_for_again_lifts_the_marker(tmp_path):
    root = _repo(tmp_path, {"big-1": MARKED})
    assert _whole(tmp_path, root)[1] == ""
    sha, why = tf.edit(str(root), "unmark", "big-1", str(tmp_path / "projects"))
    assert why == "" and "run_whole" not in _text(root)
