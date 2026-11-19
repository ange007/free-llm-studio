"""Phase 2 of the shared task taxonomy: a task with `writes: false` (research, review, plan, or a debug that only diagnoses) runs as a READ-ONLY room.

The room is told to change no code and to hand in one report at `docs/reports/<task>.md` with the sections of its kind; the gate passes it when the diff holds
only that report (its notes in the task file do not count) and the report has every section; any other changed path fails with the path named; the merge
gate needs no test run for it; its reviewer reads the report; a heavy task starts on the strong rung. Stubs for the canvas and the records, no network.
"""
import importlib

import conftest


def _mod(name):
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    got = importlib.import_module(name)
    importlib.import_module("rigcore.common.i18n")._state.STATE["lang"] = "en"          # the texts are asserted in English; the slot's rig speaks Ukrainian
    return got


GOOD = {
    "research": "# R\n\n## Findings\n\nThe cache is read twice (src/a.py:10).\n\n## Sources\n\n- src/a.py:10\n",
    "review": "# R\n\n## Findings\n\nmajor src/a.py:12 - the loop never ends - add a bound\n",
    "plan": "# P\n\n## Steps\n\n1. edit a\n\n## Risks\n\nnone known\n\n## Verification\n\n`npm test`\n",
    "debug": "# D\n\n## Root cause\n\nthe bound is off by one\n\n## Evidence\n\nran it, it printed 3\n\n## Proposed fix\n\nuse <= in src/a.py\n",
}


def test_the_report_has_one_path_and_every_kind_has_its_sections():
    t = _mod("rigcore.common.taxonomy")
    assert t.report_path("rig-x-12") == "docs/reports/rig-x-12.md" and t.report_path("a b/c") == "docs/reports/a-b-c.md"
    for kind, text in GOOD.items():
        assert t.report_missing(text, kind) == [], kind
    assert t.report_missing(GOOD["plan"].replace("## Risks\n\nnone known\n\n", ""), "plan") == ["Risks"]
    assert t.report_missing("# R\n\n## Findings\n\n## Sources\n\nx\n", "research") == ["Findings"]          # a heading with no text under it is not a section
    assert t.report_missing("", "debug") == ["Root cause", "Evidence", "Proposed fix"]
    assert t.report_missing("anything", "change") == []
    assert t.report_missing("# R\n\n### Findings (all)\n\ntext\n\n## sources\n\ntext\n", "research") == []     # any heading level, any case, a longer title


def test_only_the_report_and_the_rigs_own_notes_may_differ():
    t = _mod("rigcore.common.taxonomy")
    task = "rig-x-12"
    ok = ["docs/reports/rig-x-12.md", "docs/TASKS/rig-x-12.md", "docs/TASKS/done/rig-x-12.md", "docs/plans/PLAN-rig-x-12.md"]
    assert t.outside_report(ok, task, also=("docs/plans/PLAN-rig-x-12.md",)) == []
    assert t.outside_report(ok + ["src/a.py", "docs/TASKS/other.md", "docs/reports/other.md"], task, also=("docs/plans/PLAN-rig-x-12.md",)) == [
        "src/a.py", "docs/TASKS/other.md", "docs/reports/other.md"]


def test_the_read_only_gate_accepts_a_report_only_diff():
    ro = _mod("rigcore.gate.readonly")
    ok, why, code = ro.report_verdict("research", "rig-x-12", ["docs/reports/rig-x-12.md", "docs/TASKS/rig-x-12.md"], GOOD["research"])
    assert ok is True and code == "ok" and "docs/reports/rig-x-12.md" in why


def test_the_read_only_gate_rejects_code_and_names_the_path():
    ro = _mod("rigcore.gate.readonly")
    ok, why, code = ro.report_verdict("review", "rig-x-12", ["docs/reports/rig-x-12.md", "src/a.py", "src/b.py"], GOOD["review"])
    assert ok is False and code == "other"
    assert "src/a.py" in why and "src/b.py" in why and "must change no code" in why
    ok, why, code = ro.report_verdict("review", "rig-x-12", ["src/a.py"], "")              # code and no report
    assert ok is False and code == "other" and "src/a.py" in why


def test_the_read_only_gate_wants_the_report_and_its_sections():
    ro = _mod("rigcore.gate.readonly")
    ok, why, code = ro.report_verdict("plan", "rig-x-12", [], "")
    assert (ok, code) == (False, "red") and "docs/reports/rig-x-12.md is not in the branch" in why
    ok, why, code = ro.report_verdict("plan", "rig-x-12", ["docs/reports/rig-x-12.md"], "# P\n\n## Steps\n\n1. a\n")
    assert (ok, code) == (False, "red") and "Risks, Verification" in why
    ok, why, code = ro.report_verdict("plan", "rig-x-12", None, None)
    assert (ok, code) == (False, "unmeasured")


def test_a_room_that_writes_is_not_a_read_only_room():
    ro = _mod("rigcore.gate.readonly")
    ro._check.task_taxonomy = lambda cid, row=None: None                                    # the task file is not readable here: the kept facts answer
    ro._check.task_facts = lambda cid, row=None: {"task": "t-1", "kind": "change", "writes": True}
    assert ro.read_only_task_kind("c1", {"task": "t-1"}) == ""
    assert ro.readonly_gate("c1", {"task": "t-1", "branch": "task/p-t-1-c1", "projects": ["p"]}) == (None, "", "")
    ro._check.task_facts = lambda cid, row=None: {}                                         # no task file, no taxonomy
    assert ro.read_only_task_kind("c1", {"task": "t-1"}) == ""
    ro._check.task_facts = lambda cid, row=None: {"task": "t-1", "kind": "research", "writes": False}
    assert ro.read_only_task_kind("c1", {"task": "t-1"}) == "research"
    assert ro.read_only_task_kind("c1", {}) == ""                                           # a room with no task is asked nothing


def test_the_gate_reads_the_branch_once_and_decides(monkeypatch):
    ro = _mod("rigcore.gate.readonly")
    ro._check.task_taxonomy = lambda cid, row=None: None
    ro._check.task_facts = lambda cid, row=None: {"task": "rig-x-12", "kind": "research", "writes": False}
    asked = []
    ro.read_branch = lambda project, branch, report: (asked.append((project, branch, report)) or (["docs/reports/rig-x-12.md"], GOOD["research"]))
    row = {"task": "rig-x-12", "branch": "task/p-rig-x-12-c0ffee00", "projects": ["p"]}
    assert ro.readonly_gate("c1", row)[0] is True and asked == [("p", "task/p-rig-x-12-c0ffee00", "docs/reports/rig-x-12.md")]
    ro.read_branch = lambda project, branch, report: (["docs/reports/rig-x-12.md", "core/x.py"], GOOD["research"])
    assert ro.readonly_gate("c1", row)[0] is False


def test_the_merge_gate_needs_no_test_run_for_a_read_only_room_and_refuses_code():
    mp = _mod("rigcore.merge.policy")
    row = {"outcome": "done", "outcome_quote_problem": "the quote is no result", "review_ok": True, "review_ok_head": "", "task": "rig-x-12",
           "branch": "task/p-rig-x-12-c0ffee00", "projects": ["p"]}
    assert mp.room_outcome_blocks(row, "abc") and mp.room_outcome_blocks(row, "abc", read_only=True) == ""
    mp._records.recall_goal = lambda cid: dict(row)
    mp._git.row_head = lambda cid, r: "abc"
    mp._readonly.read_only_task_kind = lambda cid, r: "research"
    mp._heirok.approval_refusal = lambda cid, r: ""
    mp._strength.weak_refusal = lambda r: ""
    mp.core_pin_gate = lambda projects, branch: (True, "")
    mp.owner_merge_overlap = lambda projects, branch: (True, "")
    mp._readonly.read_branch = lambda project, branch, report: (["docs/reports/rig-x-12.md"], GOOD["research"])
    allowed, why = mp._gate_answer("c1")
    assert allowed is True and "docs/reports/rig-x-12.md" in why
    mp._readonly.read_branch = lambda project, branch, report: (["docs/reports/rig-x-12.md", "src/a.py"], GOOD["research"])
    allowed, why = mp._gate_answer("c1")
    assert allowed is False and "src/a.py" in why and why.code == "other"


def test_a_read_only_room_is_told_no_code_one_report_and_its_sections():
    p = _mod("rigcore.common.prompts")
    block = p.task_block({"task": "rig-x-12", "title": "How is the cache used", "kind": "research", "writes": False, "files": ["src/a.py"],
                          "check": "npm test", "acceptance": "the uses are listed"})
    assert "READ-ONLY TASK (kind: research)" in block and "docs/reports/rig-x-12.md" in block and "Findings, Sources" in block
    assert "FILES you may write: docs/reports/rig-x-12.md" in block and "DONE WHEN: these calls" not in block and "npm test" not in block
    changing = p.task_block({"task": "rig-x-12", "title": "T", "kind": "change", "writes": True, "files": ["src/a.py"], "check": "npm test"})
    assert "READ-ONLY" not in changing and "FILES: src/a.py" in changing
    assert p.read_only_kind({"kind": "plan"}) == "plan" and p.read_only_kind({"kind": "debug"}) == "" and p.read_only_kind({"kind": "debug", "writes": "false"}) == "debug"
    steps = p.worker_steps("", read_only=True)
    assert steps[1] == p.READ_ONLY_STEPS_DEFAULT[0] and steps[-1] == p.READ_ONLY_STEPS_LAST and "validate_code" not in " ".join(steps)
    assert p.worker_steps("") [-1] == p.WORKER_STEPS_LAST


def test_every_kind_has_a_rule_for_the_room_and_one_for_its_reviewer():
    t = _mod("rigcore.common.taxonomy")
    for kind in ("research", "review", "plan", "debug"):
        assert "docs/reports/x-1.md" in t.read_only_rule(kind, "x-1") and t.SECTION_HINTS[kind]
        assert "REPORT" in t.review_rule(kind, "x-1") and "docs/reports/x-1.md" in t.review_rule(kind, "x-1")


def test_the_reviewer_of_a_read_only_task_reads_the_report():
    b = _mod("rigcore.review.brief")
    text = "---\nid: rig-x-12\nkind: review\nwrites: false\n---\n\n# T\n"
    note = b.read_only_note(text)
    assert "READ-ONLY review task" in note and "docs/reports/rig-x-12.md" in note and "Do not ask for tests" in note
    assert b.read_only_note("---\nid: t\nkind: change\n---\n\n# T\n") == "" and b.read_only_note("") == ""


def test_a_heavy_task_starts_on_the_strong_rung_and_says_so():
    ladder = _mod("rigcore.common.ladder")
    front = "---\nid: t-1\n%s---\n\n# T\n"
    assert ladder.first_rung(front % "difficulty: heavy\n") == (ladder.STRONG_LANE, "the task is heavy (difficulty: heavy): first attempt on the %s lane" % ladder.STRONG_LANE)
    assert ladder.first_rung(front % "difficulty: normal\n")[0] == ladder.DEFAULT_WORK_LANE
    assert ladder.first_rung(front % "difficulty: light\n")[0] == ladder.DEFAULT_WORK_LANE
    assert ladder.first_rung(front % "")[0] == ladder.DEFAULT_WORK_LANE
    assert ladder.first_rung(front % "difficulty: heavy\nlane: fast\n")[0] == "fast"           # the lane a file routes to is explicit and wins


def test_the_gate_texts_are_in_both_catalogues():
    i = _mod("rigcore.common.i18n")
    for key in ("ok", "stray", "no_report", "sections", "unread"):
        for lang in ("en", "uk"):
            assert i.catalogue(lang).get("gate.readonly." + key), (lang, key)
