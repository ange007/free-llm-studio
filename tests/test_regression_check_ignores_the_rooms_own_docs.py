"""rig-review-2026-10-04-the-regression-check-punishes-the-rooms-own-task-file.

c262813d: round 1 was reset to d14ad0c, and the room lost its work, for editing `docs/TASKS/vicus-prod-47-no-checkout.md`
- the file the rig itself tells a room to write its evidence and its out-of-scope list into. `worse_reasons` now ignores
the room's own task file and plan file (`docs/TASKS/[<dir>/]<task>*.md`, `docs/plans/PLAN-<task>*.md`), and a reset spends
the regression counter, not a review fix round.
"""
import conftest
import pytest

TASK = "vicus-prod-47-no-checkout"
BEST = {"round": 0, "head": "d14ad0c", "failed": None, "files": ["app/Http/Controllers/TariffController.php"]}
CURRENT = {"round": 1, "head": "e2e2e2e", "failed": None}


def _reasons(R, changed):
    row = {"task": TASK, "objective": "make the tariff page work"}
    return R.worse_reasons(BEST, CURRENT, {"changed": changed, "deleted_tests": [], "emptied_tests": []}, row, lang="en")


@pytest.fixture
def R(bridge):
    import rigcore.gate.rounds as rounds
    return rounds


def test_the_rooms_own_task_file_is_not_outside_the_task(R):
    """The exact c262813d round-1 file list."""
    assert _reasons(R, ["docs/TASKS/%s.md" % TASK]) == []


def test_the_plan_file_and_a_task_file_already_moved_to_done_or_proposed_are_not_outside_either(R):
    assert _reasons(R, ["docs/plans/PLAN-%s.md" % TASK]) == []
    assert _reasons(R, ["docs/TASKS/done/%s.md" % TASK, "docs/TASKS/proposed/%s.md" % TASK]) == []


def test_real_source_files_are_still_outside_but_no_task_file_is(R):
    """2026-11-03 (`rounds.scope_own_over_base`): every file under docs/TASKS/ is hygiene's and the task files', never a round's scope."""
    got = _reasons(R, ["docs/TASKS/%s.md" % TASK, "docs/TASKS/pie-js-04-other.md", "routes/web.php"])
    assert len(got) == 1 and "files outside the task (1)" in got[0]
    assert "routes/web.php" in got[0] and "pie-js-04-other.md" not in got[0] and "vicus-prod-47-no-checkout" not in got[0]


def test_own_doc_matches_by_the_task_id_and_nothing_wider(R):
    row = {"task": TASK}
    assert R.own_doc("docs/TASKS/%s.md" % TASK, row) and R.own_doc("docs/plans/PLAN-%s.md" % TASK, row)
    assert not R.own_doc("docs/TASKS/other.md", row) and not R.own_doc("src/%s.md" % TASK, row)
    assert not R.own_doc("docs/TASKS/%s.md" % TASK, {}), "a record with no task id exempts nothing"
    assert not R.own_doc("docs/TASKS/%s.php" % TASK, row)


@pytest.fixture
def check(bridge, monkeypatch):
    import rigcore.gate.rounds as R
    store = {"row": {"branch": "task/x", "projects": ["vicus"], "objective": "make the tariff page work",
                     "task": TASK},
             "sent": [], "resets": [], "head": "d14ad0c", "facts": ({}, {})}
    import json
    monkeypatch.setattr(R._records, "recall_goal", lambda cid: json.loads(json.dumps(store["row"])))
    monkeypatch.setattr(R._records, "save_goal", lambda cid, row: store.__setitem__("row", row))
    monkeypatch.setattr(R._records, "row_projects", lambda row: row.get("projects") or [])
    monkeypatch.setattr(R._records, "card_update", lambda cid, ch: ch({}))
    monkeypatch.setattr(R._git, "branch_head", lambda cid, p: store["head"])
    monkeypatch.setattr(R._room, "deliver_review", lambda cid, b, t: store["sent"].append(t) or True)
    monkeypatch.setattr(R._notify, "card_note", lambda cid, t, keyboard=None: None)
    monkeypatch.setattr(R, "_reset_to", lambda cid, row, br, sha, head: store["resets"].append((sha, head)) or True)
    monkeypatch.setattr(R, "_set_checkpoint", lambda cid, p, sha: None)
    monkeypatch.setattr(R, "scan_branch", lambda cid, p, br, since=None: store["facts"])

    def step(head, changed):
        store["head"] = head
        store["row"]["test_head"] = ""                          # unmeasured: only the file scope is judged
        store["facts"] = ({"changed": ["app/A.php"] + list(changed), "deleted_tests": []},     # the branch's own changes over the base include the round's
                          {"changed": changed, "deleted_tests": [], "emptied_tests": []})
        return R.round_regression_check("cid")
    return R, store, step


def test_a_round_that_only_edits_the_rooms_task_file_is_not_reset_and_keeps_its_work(check):
    R, store, step = check
    assert step("d14ad0c", []) is False                        # round 0: the checkpoint
    assert step("e2e2e2e", ["docs/TASKS/%s.md" % TASK]) is False
    assert store["resets"] == [] and store["sent"] == []
    assert [s["worse"] for s in store["row"]["round_snapshots"]] == [False, False]


def test_a_reset_for_a_real_outside_file_spends_the_regression_counter_not_a_review_round(check):
    R, store, step = check
    step("d14ad0c", [])
    assert step("e2e2e2e", ["docs/TASKS/%s.md" % TASK, "routes/web.php"]) is True
    assert store["resets"] == [("d14ad0c", "e2e2e2e")] and len(store["sent"]) == 1
    row = store["row"]
    assert row["regression_rounds"] == 1 and row.get("auto_fix_rounds", 0) == 0
    assert row["round_regressions"][-1]["reasons"][0].startswith("файли поза межами задачі (1)")
