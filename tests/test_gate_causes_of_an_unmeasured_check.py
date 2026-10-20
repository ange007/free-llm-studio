"""An unmeasured check has a CAUSE (design 6.1/6.2, 2026-10-15), set where the gate knows it - never read back from the human line.

`named_test_missing` is set ONLY where a step names a test or a filter and ran no test, and only for a check that is not a stage 0 (`runs`,
`measures`): the file is the defect, the room is told once per head to create the test, and the same on a second head is the owner's. Every other
`unmeasured` exit (a retired tree, a command that does not run, no worktree, serverkit down) is `rig_unmeasured`: a notice, never a fix round.
"""
import conftest  # noqa: F401
import test_stage_check_gate as G
from rigcore.common import cause, editsig, parked


TASK = "vicus-prod-47-s1-manual-checkout-carries-hours"
NONE_RAN = {"exit_code": 0, "output": "No tests executed"}


def run(bridge, cid, answers, task_text=G.VICUS_STAGE, **room):
    m = bridge.module
    state = G._room(bridge, cid, task_text, project="vicus", task="vicus-prod-47-s1-manual-checkout-carries-hours", **room)
    import rigcore.common.config as config
    editsig.observe(config.SNAP_DIR, "vicus", TASK, "baseline")                    # the task's version entry, which the missing-test heads live in
    m.sk_call = G._Sk(*answers)
    return m, state


def test_a_named_test_that_ran_nothing_is_the_named_test_missing_cause_and_its_heads_are_kept(bridge):
    m, state = run(bridge, "nt-1", [NONE_RAN, NONE_RAN])
    assert m.check_gate_run("nt-1")[0] is None
    row = m.recall_goal("nt-1")
    assert row["check_state"] == "unmeasured" and row["check_cause"] == cause.NAMED_TEST_MISSING
    import rigcore.common.config as config
    assert editsig.missing_heads_of(config.SNAP_DIR, "vicus", TASK) == ["h1"], "kept per TASK, in the version entry"
    assert cause.gate_of(row) == cause.NAMED_TEST_MISSING
    state["head"] = "h2"
    m.check_gate_run("nt-1")
    assert editsig.missing_heads_of(config.SNAP_DIR, "vicus", TASK) == ["h1", "h2"]


def test_a_stage_0_check_never_names_a_missing_test(bridge):
    stage0 = G.VICUS_STAGE.replace("acceptance:", "check_expect: runs\nacceptance:")
    m, _state = run(bridge, "nt-2", [NONE_RAN], task_text=stage0)
    m.check_gate_run("nt-2")
    row = m.recall_goal("nt-2")
    assert row["check_state"] == "red", "a stage 0 only has to RUN and report: a run that reports nothing is red, never a missing named test"
    assert row.get("check_cause") != cause.NAMED_TEST_MISSING and cause.gate_of(row) != cause.NAMED_TEST_MISSING


def test_a_retired_tree_a_missing_worktree_and_a_dead_runner_are_the_rigs_not_the_rooms(bridge):
    m, _state = run(bridge, "rg-1", [None])                       # serverkit gave no answer
    m.check_gate_run("rg-1")
    assert m.recall_goal("rg-1")["check_cause"] == cause.RIG_UNMEASURED
    m, _state = run(bridge, "rg-2", [], worktree=False)
    m.check_gate_run("rg-2")
    row = m.recall_goal("rg-2")
    assert row["check_state"] == "unmeasured" and row["check_cause"] == cause.RIG_UNMEASURED
    assert editsig.missing_heads_of(__import__("rigcore.common.config", fromlist=["x"]).SNAP_DIR, "vicus", TASK) == []


def test_a_check_that_is_measured_clears_the_cause_and_the_heads(bridge):
    m, state = run(bridge, "cl-1", [NONE_RAN, G.OK])
    m.check_gate_run("cl-1")
    state["head"] = "h2"
    assert m.check_gate_run("cl-1")[0] is True
    row = m.recall_goal("cl-1")
    import rigcore.common.config as config
    assert "check_cause" not in row and editsig.missing_heads_of(config.SNAP_DIR, "vicus", TASK) == []


def test_the_first_missing_test_is_one_note_per_head_and_a_second_head_is_a_park(bridge, tmp_path, monkeypatch):
    m, state = run(bridge, "ur-1", [NONE_RAN, NONE_RAN, NONE_RAN])
    import rigcore.common.config as config
    snaps = config.SNAP_DIR                                       # the goal-records folder the bridge fixture made: parks and stores live beside the records
    said = []
    m.check_gate_run("ur-1")
    row = m.recall_goal("ur-1")
    assert m.unmeasured_round("ur-1", row, "h1", said.append) == "note" and "create that test" in said[0].lower()
    assert m.unmeasured_round("ur-1", m.recall_goal("ur-1"), "h1", said.append) == "", "one note per head"
    assert m.recall_goal("ur-1")["check_fix_rounds"] == 1, "the side kind `check` is counted"
    state["head"] = "h2"
    m.check_gate_run("ur-1")
    assert m.unmeasured_round("ur-1", m.recall_goal("ur-1"), "h2", said.append) == "park" and len(said) == 1
    park = parked.read_parks(snaps)["vicus/vicus-prod-47-s1-manual-checkout-carries-hours"]
    assert park["kind"] == cause.PARK_CHECK_UNMEASURABLE and park["sig"] == "v0"
    assert editsig.version_tag({}) == "v0"


def test_a_rig_side_unmeasured_result_is_a_notice_never_a_fix_round_a_park_or_a_rung(bridge, tmp_path, monkeypatch):
    m, state = run(bridge, "ur-2", [None, None])
    import rigcore.common.config as config
    snaps = config.SNAP_DIR                                       # the goal-records folder the bridge fixture made: parks and stores live beside the records
    noticed, said = [], []
    import rigcore.gate.check as check
    monkeypatch.setattr(check._notify, "card_note", lambda cid, text, keyboard=None: noticed.append(text))
    m.check_gate_run("ur-2")
    row = m.recall_goal("ur-2")
    assert m.unmeasured_round("ur-2", row, "h1", said.append) == "notice" and said == [] and len(noticed) == 1
    assert m.unmeasured_round("ur-2", m.recall_goal("ur-2"), "h1", said.append) == "", "one notice per head"
    assert m.recall_goal("ur-2").get("check_fix_rounds", 0) == 0 and parked.read_parks(snaps) == {}


def test_a_consumer_check_unverified_is_never_a_fix_round():
    row = {"check_cmd": "pytest t", "check_green": True, "review_verdict": "ok", "merge_ok": False,
           "merge_why": "consumer check not measured: unverified"}
    assert cause.gate_of(row) == cause.MERGE_REFUSED_OTHER
    assert cause.decide_end(cause.COMMITTED, cause.gate_of(row), {}, 0.0)["action"] == cause.OWNER


def test_the_check_round_is_a_side_kind_with_a_cap_that_an_heir_carries():
    import rigcore.common.fixbudget as fb
    import rigcore.handover as handover
    assert fb.SIDE_FIELDS["check"] == "check_fix_rounds" and "check_fix_rounds" in handover.CARRY_KEYS
    row = {}
    fb.bump(row, "check")
    fb.bump(row, "check")
    assert fb.spent(row, "check") is True
