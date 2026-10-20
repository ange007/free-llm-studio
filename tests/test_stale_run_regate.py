"""rig-bridge-2026-09-29 (operator addendum, item 3b): a branch whose head moved past its measured
`test_head` sat stale forever - `run_still_valid()` correctly detects it ("потрібен новий"), but
nothing re-ran the gate on its own. Measured live: 16e641ba (kontrl-tariff-34) stuck exactly this way
after its own escalation round (aa43442d) added commits past the last gate run.
"""
import conftest


def _row(**extra):
    row = {"branch": "task/x", "projects": ["demo"], "test_head": "oldhead"}
    row.update(extra)
    return row


def test_maybe_regate_stale_run_reruns_the_gate_when_stale(bridge):
    bridge.module.save_goal("stale-1", _row())
    bridge.module.run_still_valid = lambda cid, row: (False, "прогін зміряно до змін у коді (x.py)")
    bridge.module.branch_head = lambda cid, project: "newhead"
    bridge.module.conversation_status = lambda cid: "idle"
    gated = []
    bridge.module.gate_run = lambda cid: gated.append(cid) or (True, "green")
    steps = []
    bridge.module.autofix_gate_run = lambda cid: steps.append("autofix") or ("", False)
    bridge.module.validate_gate_run = lambda cid: steps.append("validate") or (True, "ok")
    bridge.module.lint_gate_run = lambda cid: steps.append("lint") or ("", [])
    ran = bridge.module.maybe_regate_stale_run("stale-1")
    assert ran is True
    assert gated == ["stale-1"]
    assert steps == ["autofix", "validate", "lint"]
    row = bridge.module.recall_goal("stale-1")
    assert row["regated_head"] == "newhead"


def test_maybe_regate_stale_run_skips_a_fresh_run(bridge):
    bridge.module.save_goal("fresh-1", _row())
    bridge.module.run_still_valid = lambda cid, row: (True, "")
    gated = []
    bridge.module.gate_run = lambda cid: gated.append(cid) or (True, "green")
    assert bridge.module.maybe_regate_stale_run("fresh-1") is False
    assert not gated


def test_maybe_regate_stale_run_never_races_a_running_room(bridge):
    bridge.module.save_goal("stale-running", _row())
    bridge.module.run_still_valid = lambda cid, row: (False, "потрібен новий")
    bridge.module.branch_head = lambda cid, project: "newhead"
    bridge.module.conversation_status = lambda cid: "running"
    gated = []
    bridge.module.gate_run = lambda cid: gated.append(cid) or (True, "green")
    assert bridge.module.maybe_regate_stale_run("stale-running") is False
    assert not gated


def test_maybe_regate_stale_run_never_repeats_for_the_same_head(bridge):
    bridge.module.save_goal("stale-repeat", _row(regated_head="newhead"))
    bridge.module.run_still_valid = lambda cid, row: (False, "потрібен новий")
    bridge.module.branch_head = lambda cid, project: "newhead"
    bridge.module.conversation_status = lambda cid: "idle"
    gated = []
    bridge.module.gate_run = lambda cid: gated.append(cid) or (True, "green")
    assert bridge.module.maybe_regate_stale_run("stale-repeat") is False
    assert not gated


def test_maybe_regate_stale_run_skips_merged_or_parked_or_reviewer_rows(bridge):
    bridge.module.run_still_valid = lambda cid, row: (False, "потрібен новий")
    for extra in ({"merged": True}, {"parked": "x"}, {"review_of": "parent"}):
        cid = "skip-" + list(extra)[0]
        bridge.module.save_goal(cid, _row(**extra))
        assert bridge.module.maybe_regate_stale_run(cid) is False


def test_sweep_stale_runs_dry_run_counts_without_acting(bridge):
    bridge.module.save_goal("sweep-stale", _row())
    bridge.module.save_goal("sweep-fresh", _row(test_head="currenthead"))
    bridge.module.run_still_valid = (
        lambda cid, row: (False, "потрібен новий") if cid == "sweep-stale" else (True, ""))
    gated = []
    bridge.module.gate_run = lambda cid: gated.append(cid) or (True, "green")
    count = bridge.module.sweep_stale_runs(dry_run=True)
    assert count == 1
    assert not gated


def test_sweep_stale_runs_regates_real_candidates(bridge):
    bridge.module.save_goal("sweep-stale-2", _row())
    bridge.module.save_goal("sweep-fresh-2", _row(test_head="currenthead"))
    bridge.module.run_still_valid = (
        lambda cid, row: (False, "потрібен новий") if cid == "sweep-stale-2" else (True, ""))
    bridge.module.branch_head = lambda cid, project: "newhead"
    bridge.module.conversation_status = lambda cid: "idle"
    bridge.module.autofix_gate_run = lambda cid: ("", False)
    bridge.module.validate_gate_run = lambda cid: (True, "ok")
    bridge.module.lint_gate_run = lambda cid: ("", [])
    gated = []
    bridge.module.gate_run = lambda cid: gated.append(cid) or (True, "green")
    count = bridge.module.sweep_stale_runs()
    assert count == 1
    assert gated == ["sweep-stale-2"]


def test_sweep_stale_runs_skips_an_older_attempt_whose_worktree_lost_the_branch(bridge):
    """rig-panel-2026-09-29-the-tasks-page-names-an-older-attempt-as-the-latest: the exact
    kontrl-tariff-34 shape - the older record (16e641ba-like) is stale by `run_still_valid()`, but
    its task's own `latest_attempt()` is a *different*, newer record (aa43442d-like, the escalation
    room that actually holds the branch now). The older one must never be re-gated; only the newer
    one, and only if it is itself measured stale.
    """
    bridge.module.save_goal("old-16e641ba", _row(task="kontrl-tariff-34"))
    bridge.module.save_goal("new-aa43442d", _row(task="kontrl-tariff-34", test_head="currenthead"))
    bridge.module.latest_attempt = lambda task: (
        "new-aa43442d" if task == "kontrl-tariff-34" else "")
    bridge.module.run_still_valid = (
        lambda cid, row: (False, "потрібен новий") if cid == "old-16e641ba" else (True, ""))
    # Every dependency `maybe_regate_stale_run` would need if it WERE called on the older attempt -
    # stubbed and ready to succeed, so a pre-fix run that does not skip it would actually regate it
    # (proving the bug), rather than merely failing on an unrelated unstubbed network call (which
    # would give count == 0 for the wrong reason and pass either way).
    bridge.module.branch_head = lambda cid, project: "newhead"
    bridge.module.conversation_status = lambda cid: "idle"
    bridge.module.autofix_gate_run = lambda cid: ("", False)
    bridge.module.validate_gate_run = lambda cid: (True, "ok")
    bridge.module.lint_gate_run = lambda cid: ("", [])
    gated = []
    bridge.module.gate_run = lambda cid: gated.append(cid) or (True, "green")

    count = bridge.module.sweep_stale_runs()

    assert count == 0, "the older, superseded attempt must never be re-gated"
    assert not gated


def test_sweep_stale_runs_still_regates_the_latest_attempt_of_a_multi_attempt_task(bridge):
    """The companion case: when the task's own `latest_attempt()` IS the stale one, it is regated as
    normal - this fix narrows the sweep to the right cid, it does not silence it."""
    bridge.module.save_goal("old-2-16e641ba", _row(task="kontrl-tariff-99"))
    bridge.module.save_goal("new-2-aa43442d", _row(task="kontrl-tariff-99", test_head="currenthead"))
    bridge.module.latest_attempt = lambda task: (
        "new-2-aa43442d" if task == "kontrl-tariff-99" else "")
    bridge.module.run_still_valid = (
        lambda cid, row: (False, "потрібен новий") if cid == "new-2-aa43442d" else (True, ""))
    bridge.module.branch_head = lambda cid, project: "newhead"
    bridge.module.conversation_status = lambda cid: "idle"
    bridge.module.autofix_gate_run = lambda cid: ("", False)
    bridge.module.validate_gate_run = lambda cid: (True, "ok")
    bridge.module.lint_gate_run = lambda cid: ("", [])
    gated = []
    bridge.module.gate_run = lambda cid: gated.append(cid) or (True, "green")

    count = bridge.module.sweep_stale_runs()

    assert count == 1
    assert gated == ["new-2-aa43442d"]


def test_sweep_stale_runs_derives_task_from_branch_when_the_record_has_none(bridge):
    """Measured live: 16e641ba's own record has no `task` field at all - only `branch` and
    `projects` - so `row.get('task')` alone would never match anything and the skip above would
    never engage for the real kontrl-tariff-34 case. `branch_task_id()` (the same fallback
    review-server's own `existing_task_branch()` already uses) recovers the task id from the branch
    name, the same shape `task/<project-slug>-<task-id>-<cid8>` `rig_branch_name()` always mints.
    """
    bridge.module.save_goal("old-3-notask", _row(
        branch="task/demo-kontrl-tariff-34-benefits-no-old3notask", task=None))
    bridge.module.save_goal("new-3-escalated", _row(
        branch="task/demo-kontrl-tariff-34-benefits-no-old3notask",
        task="kontrl-tariff-34-benefits-not-editable", test_head="currenthead"))
    bridge.module.branch_task_id = lambda project, branch: (
        "kontrl-tariff-34-benefits-not-editable"
        if branch == "task/demo-kontrl-tariff-34-benefits-no-old3notask" else "")
    bridge.module.latest_attempt = lambda task: (
        "new-3-escalated" if task == "kontrl-tariff-34-benefits-not-editable" else "")
    bridge.module.run_still_valid = (
        lambda cid, row: (False, "потрібен новий") if cid == "old-3-notask" else (True, ""))
    bridge.module.branch_head = lambda cid, project: "newhead"
    bridge.module.conversation_status = lambda cid: "idle"
    bridge.module.autofix_gate_run = lambda cid: ("", False)
    bridge.module.validate_gate_run = lambda cid: (True, "ok")
    bridge.module.lint_gate_run = lambda cid: ("", [])
    gated = []
    bridge.module.gate_run = lambda cid: gated.append(cid) or (True, "green")

    count = bridge.module.sweep_stale_runs()

    assert count == 0, "a task-less record's own branch must still resolve to its real task"
    assert not gated
