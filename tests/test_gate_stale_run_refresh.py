"""A full run that is red only where the base has since repaired itself is the STALE BRANCH's, not the room's.

Room a1fa90f1 (kontrl-api-41), measured 2026-10-18: it changed two files, said `done`, and its full run was red - 27 failures, all
`MassAssignmentException` in eight tariff test files the room never touched. The base had repaired exactly those in 4372920 (tariff owner column)
after the room's branch was cut; the base's own run was 443 passed. The gate refused the `done`, sent a fix round about tests the room may not
edit, and a "more red tests: 28 against 27" reset threw a round away. `gate.refresh` already merged the base for a CHECK that died loading a file;
the full run had no such path.

Everything is stubbed at the module boundary (serverkit, the merge itself, git heads); the merge is tested on real git in
test_gate_stale_branch_refresh. The output below has the shape of the real Pest log (/sk-raw/1381.txt): a progress line, a `FAILED` line and a file
`FAIL` line per failure, 62 failing lines for 27 failures - more than `result.FAILURES_CAP`.
"""
import importlib
import time

import conftest  # noqa: F401
from test_gate_red_only_where_base_is_red import _Sk, _open_every_other_gate

OWN = ["app/Http/Controllers/DApi/V1/DeviceActionsController.php", "tests/Feature/DApi/AddTagTest.php"]
TARIFF = [("Admin\\TariffOrdersTest", 6), ("BillingWebhookTest", 3), ("Console\\EnforceTariffExpiryTest", 4), ("Panel\\TariffOrdersDataTest", 2),
          ("Panel\\TariffOrdersTest", 4), ("TariffExpiryNotificationsTest", 3), ("TariffExpiryTest", 2), ("TariffOrderObserverTest", 3)]


def pest(per_file, passed=422):
    """A Pest run: for each failing test a `⨯` progress line and a `FAILED` line (the name cut with an ellipsis, as Pest does), a `FAIL` line per file."""
    lines, total = [], 0
    for name, count in per_file:
        for i in range(count):
            lines.append("  ⨯ case %d of %s                                  0.05s" % (i, name))
            total += 1
    for name, _count in per_file:
        lines.append("   FAIL  Tests\\Feature\\%s" % name)
    for name, count in per_file:
        for i in range(count):
            lines += ["  FAILED  Tests\\Feature\\%s > c…  MassAssignmentException" % name, "  Add fillable property [company_id] to allow mass assignment."]
    lines += ["", "  Tests:    %d failed, 1 skipped, %d passed (1295 assertions)" % (total, passed), "  Duration: 49.70s"]
    return "\n".join(lines)


RED = {"exit_code": 2, "output": pest(TARIFF)}
GREEN = {"exit_code": 0, "output": "  Tests:    1 skipped, 443 passed (1400 assertions)\n  Duration: 50.01s"}
OTHER = {"exit_code": 2, "output": pest([("Panel\\TariffOrdersTest", 2)])}


class Rig:
    """kontrl-api-41's shape: a done room, a branch with two changed files, a base that moved on; the merge is a stub that says what the real one would."""

    def __init__(self, bridge, monkeypatch, cid, answers, state="merged", behind=5, changed=OWN, base="base-new", **extra):
        self.m, self.cid, self.state, self.asked = bridge.module, cid, state, []
        self.heads = {"room": "h1", "base": base}
        self.m.save_goal(cid, dict({"objective": "x", "projects": ["vicus"], "branch": "task/x-" + cid, "worktree": "/workspace/.worktrees/" + cid,
                                    "outcome": "done", "review_ok": True, "review_rounds": 1}, **extra))
        self.m.branch_head = lambda c, p: self.heads["base" if c is None else "room"]
        self.m.room_tree_retired = lambda c, r=None: ""
        self.m.package_roots = lambda project: []
        self.m.changed_file_paths = lambda project, branch: list(changed)
        self.sk = _Sk(*answers)
        self.m.sk_call = self.sk
        self.refresh = importlib.import_module("rigcore.gate.refresh")
        self.records = importlib.import_module("rigcore.records")
        monkeypatch.setattr(self.refresh, "behind", lambda *a: behind)
        monkeypatch.setattr(self.refresh, "refresh_branch", self.fake)

    def fake(self, cid, row, site=None, own=(), what="check", failing=0):
        self.asked.append((cid, what, failing))
        mark = {"state": self.state, "base_head": self.heads["base"], "head": self.heads["room"], "files": ["app/Models/X.php"] if self.state == "conflict" else [],
                "at": time.time()}
        if self.state != "current":
            self.records.update_goal(cid, lambda r: r.update(base_refresh=mark) or r)
        if self.state == "merged":
            self.heads["room"] = "h2"
        return mark

    @property
    def row(self):
        return self.m.recall_goal(self.cid)


def test_a_pest_run_past_the_cap_is_still_readable_and_names_its_files():
    result = importlib.import_module("rigcore.actions.result")
    said = RED["output"]
    assert result.failing_ids(said) is None, "62 failing lines: the capped reader gives up"
    ids = result.all_failing_ids(said)
    assert ids and sum(ids.values()) >= 27
    assert result.failing_files(said) == ["Tests\\Feature\\" + name for name, _n in TARIFF]
    assert result.all_failing_ids("Tests:    38 failed, 264 passed (539 assertions)") is None, "no failing line: never a smaller set"
    cut = "\n".join(said.splitlines()[:10] + said.splitlines()[-3:])
    assert result.all_failing_ids(cut) is None, "fewer failing lines than the runner's own count: the output was cut"


def test_the_base_having_none_of_the_failures_is_what_makes_a_run_stale(bridge, monkeypatch):
    refresh = importlib.import_module("rigcore.gate.refresh")
    result = importlib.import_module("rigcore.actions.result")
    onbase = importlib.import_module("rigcore.onbase")
    monkeypatch.setattr(refresh._git, "branch_head", lambda c, p: "base-new")
    monkeypatch.setattr(refresh, "behind", lambda *a: 5)
    said = RED["output"]
    green = {"state": onbase.GREEN, "ids": {}}
    got = refresh.stale_run("vicus", "task/x", said, green, True)
    assert got and got["failing"] == 27 and got["base_head"] == "base-new" and got["files"][0] == "Tests\\Feature\\Admin\\TariffOrdersTest"
    other = {"state": onbase.RED, "ids": {"some other failing test": 1}}
    assert refresh.stale_run("vicus", "task/x", said, other, True), "the base is red elsewhere, but not on these"
    shares = {"state": onbase.RED, "ids": dict(list(result.failing_ids(OTHER["output"]).items())[:1])}
    assert refresh.stale_run("vicus", "task/x", said, shares, True) is None, "the base still fails one of the same tests: not repaired"
    assert refresh.stale_run("vicus", "task/x", said, {"state": onbase.UNMEASURED}, True) is None
    assert refresh.stale_run("vicus", "task/x", said, None, True) is None
    assert refresh.stale_run("vicus", "task/x", said, green, False) is None, "a failure in a file the branch changed is the room's"
    monkeypatch.setattr(refresh, "behind", lambda *a: 0)
    assert refresh.stale_run("vicus", "task/x", said, green, True) is None, "a branch that already holds the base has nothing to merge"
    monkeypatch.setattr(refresh, "behind", lambda *a: None)
    assert refresh.stale_run("vicus", "task/x", said, green, True) is None, "git not answering is no reason to merge"


def test_a_stale_red_run_gets_the_base_merged_and_is_measured_again_green(bridge, monkeypatch):
    rig = Rig(bridge, monkeypatch, "sr-g", [RED, GREEN, GREEN])
    green, _line = rig.m.gate_run("sr-g")
    assert green is True, "the room's run, the base's own run, then the whole run once more on the merged head"
    assert [c[0] for c in rig.sk.calls] == ["run_tests"] * 3 and rig.sk.calls[0][1].get("worktree") == "sr-g"
    assert "worktree" not in rig.sk.calls[1][1] and rig.sk.calls[2][1].get("worktree") == "sr-g", "the third run is the room's tree again"
    assert len(rig.asked) == 1 and rig.asked[0][:2] == ("sr-g", "run") and rig.asked[0][2] == 27
    row = rig.row
    assert row["test_green"] is True and row["test_head"] == "h2" and "test_stale_base" not in row and "test_base_broken" not in row
    assert importlib.import_module("rigcore.outcome").done_claim_problem(row) == "", "the room's done stands"


def test_a_run_still_red_after_the_merge_is_the_rooms_and_the_base_is_merged_once(bridge, monkeypatch):
    rig = Rig(bridge, monkeypatch, "sr-r", [RED, GREEN, RED])
    green, _line = rig.m.gate_run("sr-r")
    assert green is False and len(rig.sk.calls) == 3 and len(rig.asked) == 1, "no merge loop"
    row = rig.row
    assert row["test_green"] is False and row["test_head"] == "h2" and "test_stale_base" not in row
    assert importlib.import_module("rigcore.outcome").done_claim_problem(row).startswith("прогін червоний")


def test_while_the_base_cannot_be_merged_the_failures_are_not_counted_against_the_room(bridge, monkeypatch):
    rig = Rig(bridge, monkeypatch, "sr-b", [RED, GREEN], state="busy", review_head="h1")
    green, line = rig.m.gate_run("sr-b")
    assert green is None and "base-new" in line, "not measured: the line says the base repaired them"
    row = rig.row
    assert "test_green" not in row and "test_fail_excerpt" not in row, "no red verdict on the record"
    assert row["test_head"] == "h1" and row["run_told"] == "h1", "the bridge says nothing to the room"
    stale = row["test_stale_base"]
    assert stale["state"] == "busy" and stale["failing"] == 27 and stale["base_head"] == "base-new" and "27 failed" in stale["line"]
    assert row["test_base_broken"] and row["test_base_broken_head"] == "h1", "the fix-round refund and the ladder read this"
    gate = importlib.import_module("rigcore.gate.rounds")
    outcome = importlib.import_module("rigcore.outcome")
    cause = importlib.import_module("rigcore.common.cause")
    assert gate.failed_count(row["test_line"], row.get("test_green")) is None, "a round is never called worse by tests it was not measured on"
    assert outcome.done_claim_problem(row) == "" and outcome.run_problem(row) == "", "the done is not refused over them"
    assert cause.red_gate_reason(row) == [], "no red-gate fix round about tests the room may not edit"
    _open_every_other_gate(rig.m)
    assert rig.m.merge_allowed("sr-b")[0] is False, "the merge stays closed until the run is measured on a head that holds the base"
    # a second pass costs no run: the verdict is cached per (branch head, base head)
    assert rig.m.gate_run("sr-b")[0] is None and len(rig.sk.calls) == 2 and len(rig.asked) == 1


def test_a_waiting_merge_is_asked_again_when_due_and_the_new_head_is_measured(bridge, monkeypatch):
    rig = Rig(bridge, monkeypatch, "sr-w", [RED, GREEN, GREEN], state="busy")
    assert rig.m.gate_run("sr-w")[0] is None and len(rig.asked) == 1
    assert rig.m.gate_run("sr-w")[0] is None and len(rig.asked) == 1, "just asked: not again"
    rig.records.update_goal("sr-w", lambda r: r["base_refresh"].update(at=1) or r)
    rig.state = "merged"
    green, _line = rig.m.gate_run("sr-w")
    assert green is True and len(rig.asked) == 2 and rig.asked[1][1] == "run" and rig.asked[1][2] == 27
    assert rig.row["test_head"] == "h2" and "test_stale_base" not in rig.row and "test_base_broken" not in rig.row


def test_a_conflict_is_named_to_the_room_and_the_failures_stay_uncounted(bridge, monkeypatch):
    rig = Rig(bridge, monkeypatch, "sr-c", [RED, GREEN], state="conflict")
    assert rig.m.gate_run("sr-c")[0] is None
    row = rig.row
    assert "test_green" not in row and row["test_stale_base"]["state"] == "conflict"
    reasons = importlib.import_module("rigcore.common.cause").red_gate_reason(row)
    assert [r[0] for r in reasons] == ["base"] and "app/Models/X.php" in reasons[0][1] and reasons[0][2] == "app/Models/X.php"
    note = importlib.import_module("rigcore.review.redgate").red_gate_note(reasons)
    assert "app/Models/X.php" in note and "reconcile" in note
    moved = dict(row, test_stale_base=dict(row["test_stale_base"], head="elsewhere"))
    assert importlib.import_module("rigcore.common.cause").red_gate_reason(moved) == [], "a head that moved on is not the one that conflicted"


def test_a_red_that_is_the_rooms_own_is_never_excused(bridge, monkeypatch):
    # a failure in a file the branch changed
    rig = Rig(bridge, monkeypatch, "sr-o1", [RED], changed=OWN + ["tests/Feature/TariffExpiryTest.php"])
    assert rig.m.gate_run("sr-o1")[0] is False and rig.asked == []
    assert rig.row["test_green"] is False
    # the base fails the same tests: that is `test_vs_base`'s story, and no merge would change it
    rig = Rig(bridge, monkeypatch, "sr-o2", [OTHER, OTHER], base="base-o2")
    green, _line = rig.m.gate_run("sr-o2")
    assert rig.asked == [] and green is True and rig.row["test_vs_base"], "red only where the base is red too"
    # the base is unmeasured
    rig = Rig(bridge, monkeypatch, "sr-o3", [RED, {"exit_code": None, "output": "hm"}], base="base-o3")
    assert rig.m.gate_run("sr-o3")[0] is False and rig.asked == []
    # the branch already holds the base
    rig = Rig(bridge, monkeypatch, "sr-o4", [RED, GREEN], behind=0, base="base-o4")
    assert rig.m.gate_run("sr-o4")[0] is False and rig.asked == []
    # the merge could not be tried (failed) or was not needed (current): the red is the room's
    for state in ("failed", "current"):
        rig = Rig(bridge, monkeypatch, "sr-o5" + state, [RED, GREEN], state=state, base="base-" + state)
        assert rig.m.gate_run("sr-o5" + state)[0] is False and len(rig.asked) == 1
        assert rig.row["test_green"] is False and "test_stale_base" not in rig.row


def test_stage_zero_and_a_green_run_never_ask_for_a_merge(bridge, monkeypatch):
    rig = Rig(bridge, monkeypatch, "sr-s0", [RED], check_expect="runs", check_green=True)
    assert rig.m.gate_run("sr-s0")[0] is False and rig.asked == []
    rig = Rig(bridge, monkeypatch, "sr-gr", [GREEN], test_stale_base={"head": "h0", "base_head": "old"}, test_base_broken="old")
    assert rig.m.gate_run("sr-gr")[0] is True and rig.asked == []
    assert "test_stale_base" not in rig.row and "test_base_broken" not in rig.row, "a measured run drops the old verdict"
