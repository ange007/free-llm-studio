"""A red run that fails only where the dispatch base fails too is "no new failure".

Measured 2026-10-10: three rooms of a staged pie-js task (880cacb2, 5e70572b, c951260b) and a vicus stage room said
`done` and were refused "прогін червоний: Tests: 1 failed | 535 passed (536) · 1 test file failed to load". The one
failing test was the CHECK stage 0 merged on purpose (red until the whole task is done), so every later stage's full
run was red whatever it did. The gate now reads a red run against the base: `onbase.failures_on_base` measures the
base's failing tests once per (project, base head), `onbase.red_only_where_base_is_red` is the one decision, and the
gate records `test_green` True with `test_vs_base` naming the files. A new failure, a file that loads on the base but
not on the branch, an unreadable report or an unmeasured base keep the run red; stage 0 keeps its own rule.
Everything is stubbed at the module boundary: no sk-run, no canvas, no network.
"""
import importlib
import time

import conftest

SPEC = "packages/element/e2e/__tests__/stage-check.spec.ts"
OTHER = "packages/core/src/__tests__/history.test.ts"


def _vitest(fails, loads=(), passed=535, ms=5):
    """A vitest run's output: `fails` are (file, test) pairs, `loads` files that failed to load."""
    lines = [" RUN  v1.6.0 /app"]
    for path, test in fails:
        lines += [" ❯ %s  (3 tests | 1 failed) %dms" % (path, ms * 3), "   × %s %dms" % (test, ms)]
    lines.append("⎯⎯⎯⎯ Failed Suites %d ⎯⎯⎯⎯" % len(loads))
    for path in loads:
        lines += [" FAIL  %s [ %s ]" % (path, path), "Error: Failed to load url ./missing (resolved id: ./missing)"]
    lines.append("⎯⎯⎯⎯ Failed Tests %d ⎯⎯⎯⎯" % len(fails))
    for path, test in fails:
        lines += [" FAIL  %s > %s" % (path, test), "AssertionError: expected false to be true"]
    lines += [" Test Files  %d failed | 40 passed (41)" % (len(set(p for p, _ in fails) | set(loads))),
              "      Tests  %d failed | %d passed (%d)" % (len(fails), passed, passed + len(fails))]
    return "\n".join(lines)


STAGE_RED = [(SPEC, "the desktop e2e run has a check stage 0 makes")]
RED_BRANCH = {"exit_code": 1, "output": _vitest(STAGE_RED, ms=7)}
RED_BASE = {"exit_code": 1, "output": _vitest(STAGE_RED, ms=11)}            # same failure, other durations


def _fresh(name):
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module(name)


class _Sk:
    """A scripted serverkit: answers handed out in order; every call recorded; one call too many fails the test."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, tool, args, timeout=1000):
        self.calls.append((tool, dict(args)))
        if not self.answers:
            raise AssertionError("unexpected serverkit call %s %s" % (tool, args))
        return self.answers.pop(0)


# ------------------------------------------------------------------------------------------ the report reader

def test_failing_ids_read_vitest_and_drop_durations():
    result = _fresh("rigcore.actions.result")
    a, b = result.failing_ids(RED_BRANCH["output"]), result.failing_ids(RED_BASE["output"])
    assert a == b and "%s > %s" % STAGE_RED[0] in a


def test_failing_ids_read_a_pest_run():
    result = _fresh("rigcore.actions.result")
    said = ("   FAIL  Tests\\Feature\\StageCheckTest\n  ⨯ it carries the hours 0.05s\n"
            "  FAILED  Tests\\Feature\\StageCheckTest > it carries the hours\n"
            "  Tests:    1 failed, 306 passed (728 assertions)")
    ids = result.failing_ids(said)
    assert "Tests\\Feature\\StageCheckTest > it carries the hours" in ids and "it carries the hours" in ids


def test_an_unreadable_report_is_none_never_a_smaller_set():
    result = _fresh("rigcore.actions.result")
    assert result.failing_ids("Tests:    38 failed, 264 passed (539 assertions)") is None   # no failing line
    assert result.failing_ids("npm ERR! something broke") is None                        # no report at all
    many = "\n".join(" FAIL  t%d.spec.ts > x" % i for i in range(60)) + "\n Tests  60 failed | 1 passed (61)"
    assert result.failing_ids(many) is None                                              # past the cap: more may hide


# ------------------------------------------------------------------------------------------ the one decision

def _base(ids, state="red"):
    return {"state": state, "ids": ids, "line": "", "at": time.time(), "head": "b1"}


def test_branch_red_within_base_red_is_no_new_failure():
    onbase, result = _fresh("rigcore.onbase"), importlib.import_module("rigcore.actions.result")
    base = _base(result.failing_ids(_vitest(STAGE_RED + [(OTHER, "an old one")])))
    assert onbase.red_only_where_base_is_red(RED_BRANCH["output"], base)


def test_a_failure_the_base_does_not_have_stays_red():
    onbase, result = _fresh("rigcore.onbase"), importlib.import_module("rigcore.actions.result")
    base = _base(result.failing_ids(RED_BASE["output"]))
    branch = _vitest(STAGE_RED + [(OTHER, "a new one")])
    assert onbase.red_only_where_base_is_red(branch, base) is None
    # the same test name failing twice where the base fails it once is a second failure, not the old one
    twice = _vitest(STAGE_RED + STAGE_RED)
    assert onbase.red_only_where_base_is_red(twice, base) is None


def test_an_unmeasured_green_or_unreadable_base_keeps_the_run_red():
    onbase = _fresh("rigcore.onbase")
    said = RED_BRANCH["output"]
    assert onbase.red_only_where_base_is_red(said, None) is None
    assert onbase.red_only_where_base_is_red(said, _base(None, state="unmeasured")) is None
    assert onbase.red_only_where_base_is_red(said, _base({}, state="green")) is None
    assert onbase.red_only_where_base_is_red(said, _base(None)) is None
    assert onbase.red_only_where_base_is_red("Tests  1 failed | 2 passed (3)", _base({"x": 1})) is None


def test_a_load_failure_counts_only_when_the_base_has_it_too():
    onbase, result = _fresh("rigcore.onbase"), importlib.import_module("rigcore.actions.result")
    both = _vitest(STAGE_RED, loads=[OTHER])
    base_loads = _base(result.failing_ids(both))
    assert onbase.red_only_where_base_is_red(both, base_loads)                  # fails to load on base too: old
    base_ok = _base(result.failing_ids(RED_BASE["output"]))                     # loads on base, not on the branch
    assert onbase.red_only_where_base_is_red(both, base_ok) is None


# ------------------------------------------------------------------------------------------ the base measurement

def test_the_base_is_measured_once_per_project_and_head(tmp_path, monkeypatch):
    onbase = _fresh("rigcore.onbase")
    store = str(tmp_path / "base-failures.json")
    sk = _Sk(RED_BASE, RED_BASE)
    monkeypatch.setattr(onbase._serverkit, "sk_call", sk)
    first = onbase.failures_on_base("components/pie-js", "b1", store)
    assert first["state"] == "red" and "%s > %s" % STAGE_RED[0] in first["ids"]
    # the gate's own suite in the canonical checkout: no worktree, the package's leaf name
    assert sk.calls == [("run_npm_script", {"script": "test", "app": "pie-js", "timeout": onbase.STEP_TIMEOUT_S})]
    assert onbase.failures_on_base("components/pie-js", "b1", store) == first
    assert len(sk.calls) == 1, "the same base head costs no second run"
    onbase.failures_on_base("components/pie-js", "b2", store)
    assert len(sk.calls) == 2, "a moved base is measured again"


def test_the_base_run_respects_the_budget_and_retries_an_unmeasured_one(tmp_path, monkeypatch):
    onbase = _fresh("rigcore.onbase")
    store = str(tmp_path / "base-failures.json")
    sk = _Sk({"exit_code": None, "output": "hm"}, RED_BASE)
    monkeypatch.setattr(onbase._serverkit, "sk_call", sk)
    onbase.limit_suite_runs(0)
    try:
        assert onbase.failures_on_base("vicus", "b1", store) is None and sk.calls == []
    finally:
        onbase.limit_suite_runs(None)
    assert onbase.failures_on_base("vicus", "b1", store)["state"] == "unmeasured"
    assert sk.calls[0][0] == "run_tests"
    assert onbase.failures_on_base("vicus", "b1", store)["state"] == "unmeasured" and len(sk.calls) == 1
    def age(data):                                                              # the answer is older than RETRY_S
        for seen in data.values():
            seen["at"] = 0
    importlib.import_module("rigcore.common.filestore").update_json(store, age)
    assert onbase.failures_on_base("vicus", "b1", store)["state"] == "red" and len(sk.calls) == 2


# ------------------------------------------------------------------------------------------ the gate, end to end

def _room(bridge, cid, **extra):
    m = bridge.module
    row = {"objective": "x", "projects": ["components/pie-js"], "branch": "task/x-" + cid,
           "worktree": "/workspace/.worktrees/" + cid, "outcome": "done"}
    row.update(extra)
    m.save_goal(cid, row)
    m.branch_head = lambda c, p: "base1" if c is None else "h1"
    m.room_tree_retired = lambda c, r=None: ""
    m.package_roots = lambda project: []
    m.changed_file_paths = lambda project, branch: []


def _open_every_other_gate(m):
    m.review_approval_stale = lambda cid, row: ""
    m.validate_gate = lambda cid, row: (True, "")
    m.branch_without_source_change = lambda *a, **k: (False, "")
    m.run_still_valid = lambda cid, row: (True, "")
    m.hygiene_gate = lambda cid, row: (True, "")
    m.owner_merge_overlap = lambda projects, branch: (True, "")


def test_a_later_stage_red_only_on_the_stage_0_check_is_done_and_mergeable(bridge):
    m = bridge.module
    _room(bridge, "vsb-ok", review_ok=True, review_rounds=1)
    sk = _Sk(RED_BRANCH, RED_BASE)
    m.sk_call = sk
    green, said = m.gate_run("vsb-ok")
    assert green is True and m.VS_BASE_LEAD in said
    assert sk.calls[0][1].get("worktree") == "vsb-ok" and "worktree" not in sk.calls[1][1]
    row = m.recall_goal("vsb-ok")
    assert row["test_green"] is True and row["test_vs_base"] == "%s: %s" % (m.VS_BASE_LEAD, SPEC)
    assert "Tests: 1 failed" in row["test_line"]                                  # the run is still told as it was
    outcome = importlib.import_module("rigcore.outcome")
    assert outcome.done_claim_problem(row) == ""
    _open_every_other_gate(m)
    allowed, why = m.merge_allowed("vsb-ok")
    assert allowed is True and m.VS_BASE_LEAD in why
    taskpage = importlib.import_module("rigcore.panel.taskpage")
    item = taskpage._run_item(row)
    assert item["status"] == "ok" and item["code"] == "base" and SPEC in item["vars"]["vs_base"]
    brief = importlib.import_module("rigcore.review.brief")
    assert "only where the base fails too" in brief.check_result(row)


def test_a_new_failure_keeps_the_run_red_and_the_done_refused(bridge):
    m = bridge.module
    _room(bridge, "vsb-new")
    m.sk_call = _Sk({"exit_code": 1, "output": _vitest(STAGE_RED + [(OTHER, "a new one")])}, RED_BASE)
    assert m.gate_run("vsb-new")[0] is False
    row = m.recall_goal("vsb-new")
    assert row["test_green"] is False and "test_vs_base" not in row
    assert importlib.import_module("rigcore.outcome").done_claim_problem(row).startswith("прогін червоний")


def test_an_unmeasured_base_leaves_the_verdict_as_before(bridge):
    m = bridge.module
    _room(bridge, "vsb-unm")
    m.sk_call = _Sk(RED_BRANCH, {"exit_code": None, "output": "hm"})
    assert m.gate_run("vsb-unm")[0] is False
    assert "test_vs_base" not in m.recall_goal("vsb-unm")


def test_an_unreadable_branch_report_spends_no_base_run(bridge):
    m = bridge.module
    _room(bridge, "vsb-unr", projects=["vicus"])
    sk = _Sk({"exit_code": 1, "output": "Tests:    38 failed, 264 passed (539 assertions)"})
    m.sk_call = sk
    assert m.gate_run("vsb-unr")[0] is False and len(sk.calls) == 1


def test_stage_0_keeps_its_own_rule_and_asks_no_base(bridge):
    m = bridge.module
    _room(bridge, "vsb-s0", check_expect="runs", check_green=True)
    sk = _Sk(RED_BRANCH)                                       # a base run would be one call too many
    m.sk_call = sk
    assert m.gate_run("vsb-s0")[0] is False and len(sk.calls) == 1
    row = m.recall_goal("vsb-s0")
    assert row["test_green"] is False and "test_vs_base" not in row
    assert importlib.import_module("rigcore.outcome").done_claim_problem(row) == ""      # stage 0's own rule


def test_a_green_run_drops_an_old_base_note(bridge):
    m = bridge.module
    _room(bridge, "vsb-green", test_vs_base="old note")
    m.sk_call = _Sk({"exit_code": 0, "output": " Tests  3 passed (3)"})
    assert m.gate_run("vsb-green")[0] is True
    assert "test_vs_base" not in m.recall_goal("vsb-green")
