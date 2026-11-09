"""Tier 2: a merged task's improvements become ONE proposed task in its project (rig-review-2026-10-22-non-blocking-findings-become-improvement-tasks).

`rigcore.panel.improvefile` reads the goal records, and for a task of which a room has MERGED and that holds unfiled `review_improvements` writes
`docs/TASKS/proposed/<task>-improvements.md` through the owner's commit path (`split.commit_files`, authored `rig-review`): real scratch git repositories under
the fixture's projects root, the real review-server, a stub canvas. Nothing is written before the merge, a second look writes nothing, a later merge updates the
same file, what an improvement task has already proposed, queued or had rejected is not proposed again, and the Proposals page lists it with its parent.
"""
import json

import pytest

import test_panel_controls_api as controls
from conftest import get_json

TASK = "demo-1-first"
IMPROVEMENT = TASK + "-improvements"
ITEMS = [{"kind": "refactor", "where": "app/a.py:5", "what": "the loop builds the list twice -> build it once"},
         {"kind": "tests", "where": "app/b.py:2", "what": "nothing tests the new file -> add one"}]


def _row(tmp_path, cid, **fields):
    row = dict({"task": TASK, "project": "demo", "projects": ["demo"], "created": "2026-10-22T10:00:00Z"}, **fields)
    (tmp_path / "run-snapshots" / (cid + ".goal.json")).write_text(json.dumps(row), encoding="utf-8")


def _read(tmp_path, cid):
    return json.loads((tmp_path / "run-snapshots" / (cid + ".goal.json")).read_text(encoding="utf-8"))


@pytest.fixture
def world(review_server_live, monkeypatch):
    import rigcore.common.config as config
    import rigcore.panel.improvefile as improvefile
    base_url, token, rs, tmp_path = review_server_live
    root = controls._world(rs, tmp_path)
    for path in ("app/a.py", "app/b.py"):                       # the files the review's items name exist, as they do on a merged branch (taskready files_missing)
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text("x = 1\n", encoding="utf-8")
    controls._git(root, "add", "app")
    controls._git(root, "commit", "-qm", "app files")
    monkeypatch.setattr(config, "SNAP_DIR", str(tmp_path / "run-snapshots"))     # the records writer and the sweep's reader are one folder, as on the host
    improvefile._TRIED.clear()
    return base_url, token, rs, tmp_path, root, improvefile


def _file(root):
    return root / "docs" / "TASKS" / "proposed" / (IMPROVEMENT + ".md")


def test_nothing_is_filed_before_the_task_merges(world):
    _base, _token, _rs, tmp_path, root, improvefile = world
    _row(tmp_path, "aaaa1111", review_improvements=ITEMS)
    before = controls._commits(root)
    assert improvefile.file_improvements_once() == {} and not _file(root).exists() and controls._commits(root) == before
    assert "improvements_filed" not in _read(tmp_path, "aaaa1111")


def test_a_merged_task_gets_one_improvement_task_once(world):
    base_url, _token, _rs, tmp_path, root, improvefile = world
    _row(tmp_path, "aaaa1111", merged=True, review_improvements=ITEMS)
    before = controls._commits(root)
    assert improvefile.file_improvements_once() == {("demo", TASK): "filed"}
    text = _file(root).read_text(encoding="utf-8")
    assert "# Improvements after %s" % TASK in text and "parent: %s" % TASK in text and "generated_by: review-improvements" in text
    assert "1. `app/a.py:5` (refactor) - the loop builds the list twice -> build it once" in text
    assert "2. `app/b.py:2` (tests) - nothing tests the new file -> add one" in text
    assert controls._commits(root) == before + 1
    assert controls._git(root, "log", "-1", "--format=%an|%s").strip() == "rig-review|task: %s proposed by the review of %s (not ready for the queue: no_check)" % (IMPROVEMENT, TASK)
    assert controls._git(root, "status", "--porcelain").strip() == "", "the owner's checkout is as the commit left it"
    assert _read(tmp_path, "aaaa1111")["improvements_filed"]["status"] == "filed"
    assert improvefile.file_improvements_once() == {} and controls._commits(root) == before + 1, "looked at again: nothing more is written"
    status, body = get_json(base_url, "/api/dash/proposed")
    rows = {row["id"]: row for entry in body["projects"] for row in entry["tasks"]}
    assert status == 200 and rows[IMPROVEMENT]["parent"] == TASK and rows[IMPROVEMENT]["severity"] == "minor" and rows[IMPROVEMENT]["missing"] == []
    assert rows[IMPROVEMENT]["title"] == "Improvements after " + TASK and rows[IMPROVEMENT]["source"] == "review"


def test_it_is_a_proposal_the_task_list_the_dispatcher_reads_never_has_it(world):
    base_url, token, _rs, tmp_path, root, improvefile = world
    _row(tmp_path, "aaaa1111", merged=True, review_improvements=ITEMS)
    improvefile.file_improvements_once()
    assert _file(root).parent.name == "proposed"
    status, body = get_json(base_url, "/api/dash/tasks", token)
    assert status == 200 and TASK in json.dumps(body) and IMPROVEMENT not in json.dumps(body), "the queue holds the first task and not the proposal"


def test_a_later_merge_updates_the_same_file_and_never_repeats_an_item(world):
    _base, _token, _rs, tmp_path, root, improvefile = world
    _row(tmp_path, "aaaa1111", merged=True, review_improvements=ITEMS)
    improvefile.file_improvements_once()
    again = [dict(ITEMS[0], where="app/a.py:9", what="the loop builds the list twice -> build it once, in a single pass"),
             {"kind": "style", "where": "app/c.py:1", "what": "the helper name is unclear -> rename it"}]
    _row(tmp_path, "bbbb2222", merged=True, created="2026-10-23T10:00:00Z", review_improvements=again)
    before = controls._commits(root)
    assert improvefile.file_improvements_once() == {("demo", TASK): "updated"}
    text = _file(root).read_text(encoding="utf-8")
    assert text.count("(refactor)") == 1 and "in a single pass" in text and "`app/c.py:1` (style)" in text and "(tests)" in text
    assert controls._commits(root) == before + 1 and [p.name for p in (root / "docs" / "TASKS" / "proposed").iterdir() if "improvements" in p.name] == [IMPROVEMENT + ".md"]


def test_what_a_rejected_or_proposed_improvement_task_already_says_is_not_proposed_again(world):
    _base, _token, _rs, tmp_path, root, improvefile = world
    import rigcore.review.improvements as improve
    rejected = improve.render_improvement_task("demo", "demo-0-earlier", ITEMS[:1], "2026-10-01")
    (root / "docs" / "TASKS" / "rejected").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "TASKS" / "rejected" / "demo-0-earlier-improvements.md").write_text(rejected, encoding="utf-8")
    seen = dict(ITEMS[0], where="app/a.py:11", what="the loop builds the list twice and copies it -> build it once")        # the same place, re-worded, one line off
    _row(tmp_path, "aaaa1111", merged=True, review_improvements=[seen])
    before = controls._commits(root)
    assert improvefile.file_improvements_once() == {("demo", TASK): "nothing_new"}
    assert not _file(root).exists() and controls._commits(root) == before
    assert _read(tmp_path, "aaaa1111")["improvements_filed"]["status"] == "nothing_new", "decided once: not looked at again"
    _row(tmp_path, "cccc3333", task="demo-2-second", merged=True, review_improvements=ITEMS)
    assert improvefile.file_improvements_once() == {("demo", "demo-2-second"): "filed"}
    assert "app/a.py" not in (root / "docs" / "TASKS" / "proposed" / "demo-2-second-improvements.md").read_text(encoding="utf-8").split("## Improvements")[1], \
        "the one the owner already rejected is not in the new task"


def test_when_the_owner_has_queued_or_rejected_the_improvement_task_nothing_is_added(world):
    base_url, token, _rs, tmp_path, root, improvefile = world
    _row(tmp_path, "aaaa1111", merged=True, review_improvements=ITEMS)
    improvefile.file_improvements_once()
    status, moved = controls._post(base_url, "/api/dash/task-edit", {"project": "demo", "task": IMPROVEMENT, "to": "rejected", "note": "not worth a room"}, token)
    assert status == 200 and moved["state"] == "rejected", moved
    _row(tmp_path, "bbbb2222", merged=True, created="2026-10-23T10:00:00Z",
         review_improvements=[{"kind": "style", "where": "app/c.py:1", "what": "the helper name is unclear -> rename it"}])
    before = controls._commits(root)
    assert improvefile.file_improvements_once() == {("demo", TASK): "exists"} and controls._commits(root) == before
    assert not _file(root).exists(), "the owner's decision stands"


def test_a_refused_commit_is_tried_again_later_and_marks_nothing(world, monkeypatch):
    _base, _token, _rs, tmp_path, root, improvefile = world
    _row(tmp_path, "aaaa1111", merged=True, review_improvements=ITEMS)
    controls._git(root, "checkout", "-q", "-b", "task/other")                           # not on the project's working branch: `commit_files` refuses
    assert improvefile.file_improvements_once(now=1000.0) == {("demo", TASK): "refused"}
    assert "improvements_filed" not in _read(tmp_path, "aaaa1111") and not _file(root).exists()
    assert improvefile.file_improvements_once(now=1100.0) == {}, "not again within RETRY_S"
    controls._git(root, "checkout", "-q", "main")
    assert improvefile.file_improvements_once(now=1000.0 + improvefile.RETRY_S + 1) == {("demo", TASK): "filed"}


def test_a_project_that_has_a_toolchain_gets_an_improvement_task_that_names_its_own_check(world):
    _base, _token, _rs, tmp_path, root, improvefile = world
    (root / "package.json").write_text('{"name": "demo", "devDependencies": {"vitest": "1"}}', encoding="utf-8")   # a vitest project: its check is a test, never the whole suite
    controls._git(root, "add", "-A")
    controls._git(root, "commit", "-q", "-m", "a package")
    _row(tmp_path, "aaaa1111", merged=True, review_improvements=ITEMS)
    assert improvefile.file_improvements_once() == {("demo", TASK): "filed"}
    text = _file(root).read_text(encoding="utf-8")
    assert "proj-test" not in text and "check: npx vitest run " in text and "new_files:" in text, "a new test file the runner runs, listed in new_files"
    assert controls._git(root, "log", "-1", "--format=%s").strip() == "task: %s proposed by the review of %s" % (IMPROVEMENT, TASK), "nothing is open: it can be queued"
