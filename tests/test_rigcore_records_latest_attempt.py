"""rig-panel-2026-09-29-the-tasks-page-names-an-older-attempt-as-the-latest: `rigcore.records.
latest_attempt(task)` is the one rule `sweep_stale_runs` (bridge.py), the panel's own
`_reidentify_to_latest_attempt`/`_latest_open_attempt_cid` (review-server) and, going forward,
automerge's own siblings all share for "which attempt of this task is current" - answered until now
by each caller separately, by file mtime/ctime, which any write to an *older*, superseded attempt
(a notice, a supersede mark) can push past a genuinely newer room's own timestamps.

Two live cases this reproduces directly:
- foundation-i18n-15: the panel named the older `15b65f2a` over `dff94626`, the room that had
  actually continued its branch.
- kontrl-tariff-34: `sweep_stale_runs` re-gated the older `16e641ba`, whose worktree had already
  lost the branch, instead of the escalation room `aa43442d` that actually held it.
"""
import json
import os

import conftest


def _write_goal(snap_dir, cid, **fields):
    os.makedirs(snap_dir, exist_ok=True)
    with open(os.path.join(snap_dir, cid + ".goal.json"), "w", encoding="utf-8") as fh:
        json.dump(fields, fh)


def test_latest_attempt_prefers_the_later_created_over_an_older_records_touched_mtime(tmp_path):
    """The exact foundation-i18n-15 shape: the older record (15b65f2a) is *touched* again after the
    newer one (dff94626) exists - its file's own mtime/ctime would say it is newer, but its `created`
    field, stamped once, still correctly says it is not."""
    import rigcore.records as records

    snap = tmp_path / "run-snapshots"
    _write_goal(str(snap), "15b65f2a", task="foundation-i18n-15", branch="task/foundation-i18n-15",
                created="2026-09-26T10:00:00Z")
    _write_goal(str(snap), "dff94626", task="foundation-i18n-15", branch="task/foundation-i18n-15",
                created="2026-09-28T00:16:25Z")
    # Touch the older record again - the same class of write a supervise notice or a supersede mark
    # makes, which the file's own mtime/ctime cannot tell apart from a genuinely newer room.
    os.utime(os.path.join(str(snap), "15b65f2a.goal.json"), None)

    assert records.latest_attempt("foundation-i18n-15", snap_dir=str(snap)) == "dff94626"


def test_latest_attempt_skips_an_older_attempt_whose_worktree_lost_the_branch(tmp_path):
    """The exact kontrl-tariff-34 shape: two open records for one task, the older (16e641ba) and the
    escalation room (aa43442d) that actually holds the branch now - `latest_attempt` must name the
    escalation room, never the one whose own worktree lost it."""
    import rigcore.records as records

    snap = tmp_path / "run-snapshots"
    _write_goal(str(snap), "16e641ba", task="kontrl-tariff-34", branch="task/kontrl-tariff-34",
                created="2026-09-28T09:00:00Z")
    _write_goal(str(snap), "aa43442d", task="kontrl-tariff-34", branch="task/kontrl-tariff-34",
                created="2026-09-29T01:00:00Z")

    assert records.latest_attempt("kontrl-tariff-34", snap_dir=str(snap)) == "aa43442d"


def test_latest_attempt_falls_back_to_file_ctime_when_created_is_missing(tmp_path):
    """A record saved before this field existed still orders correctly against another record that
    also predates it - no worse than the status quo before this function existed."""
    import rigcore.records as records
    import time

    snap = tmp_path / "run-snapshots"
    _write_goal(str(snap), "old-nocreated", task="legacy-task", branch="task/legacy-task")
    time.sleep(0.01)
    _write_goal(str(snap), "new-nocreated", task="legacy-task", branch="task/legacy-task")

    assert records.latest_attempt("legacy-task", snap_dir=str(snap)) == "new-nocreated"


def test_latest_attempt_prefers_a_real_created_field_over_ctime_fallback(tmp_path):
    """A record with a real `created` always outranks one relying on the ctime fallback, however the
    files' own timestamps happen to fall - reliable data beats a guess."""
    import rigcore.records as records
    import time

    snap = tmp_path / "run-snapshots"
    _write_goal(str(snap), "has-created", task="mixed-task", branch="task/mixed-task",
                created="2020-01-01T00:00:00Z")
    time.sleep(0.01)
    _write_goal(str(snap), "no-created-but-newer-file", task="mixed-task", branch="task/mixed-task")

    assert records.latest_attempt("mixed-task", snap_dir=str(snap)) == "has-created"


def test_latest_attempt_excludes_merged_parked_review_and_superseded_rows(tmp_path):
    import rigcore.records as records

    snap = tmp_path / "run-snapshots"
    _write_goal(str(snap), "merged-1", task="excl-task", branch="task/excl-task", merged=True,
                created="2026-09-29T05:00:00Z")
    _write_goal(str(snap), "parked-1", task="excl-task", branch="task/excl-task", parked="x",
                created="2026-09-29T05:01:00Z")
    _write_goal(str(snap), "review-1", task="excl-task", branch="task/excl-task", review_of="x",
                created="2026-09-29T05:02:00Z")
    _write_goal(str(snap), "superseded-1", task="excl-task", branch="task/excl-task",
                superseded_by="x", created="2026-09-29T05:03:00Z")
    _write_goal(str(snap), "open-1", task="excl-task", branch="task/excl-task",
                created="2026-09-29T04:00:00Z")

    assert records.latest_attempt("excl-task", snap_dir=str(snap)) == "open-1"


def test_latest_attempt_empty_for_an_unknown_task(tmp_path):
    import rigcore.records as records

    snap = tmp_path / "run-snapshots"
    os.makedirs(str(snap), exist_ok=True)
    assert records.latest_attempt("no-such-task", snap_dir=str(snap)) == ""
    assert records.latest_attempt("", snap_dir=str(snap)) == ""


def test_save_goal_stamps_created_once_and_never_moves_it(tmp_path):
    """`save_goal()` sets `created` only the first time, and keeps it through every later save -
    the mechanism `latest_attempt()` above depends on."""
    module, _router = conftest.load_bridge(tmp_path)

    module.save_goal("stampcid", {"branch": "task/x", "task": "t", "objective": "o"})
    first = module.recall_goal("stampcid")
    assert first.get("created"), "save_goal did not stamp created on a fresh record"

    module.save_goal("stampcid", {"branch": "task/x", "task": "t", "objective": "o",
                                   "created": first["created"], "test_green": True})
    second = module.recall_goal("stampcid")
    assert second["created"] == first["created"], "created moved on a later save"


def test_one_walk_answers_every_task_as_latest_attempt_does_one_by_one(tmp_path):
    """The panel's task list asks for every task at once; `open_attempt_of_each_task` is `latest_attempt`'s rule in one directory walk."""
    import rigcore.records as records

    snap = str(tmp_path / "run-snapshots")
    _write_goal(snap, "old-a", task="a", created="2026-09-26T10:00:00Z")
    _write_goal(snap, "new-a", task="a", created="2026-09-28T10:00:00Z")
    _write_goal(snap, "only-b", task="b", created="2026-09-27T10:00:00Z")
    _write_goal(snap, "merged-c", task="c", created="2026-09-27T10:00:00Z", merged=True)
    _write_goal(snap, "review-b", task="b", created="2026-09-29T10:00:00Z", review_of="only-b")
    got = records.open_attempt_of_each_task(snap_dir=snap)
    assert got == {"a": "new-a", "b": "only-b"}
    for task in ("a", "b", "c", "none"):
        assert got.get(task, "") == records.latest_attempt(task, snap_dir=snap)
    assert records.open_attempt_of_each_task(snap_dir=snap, wanted=("a",)) == {"a": "new-a"}
