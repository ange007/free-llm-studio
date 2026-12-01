"""Review fixes of the shared task taxonomy and the report-only rooms (branch fl-taxonomy), one test per finding.

Owner decisions: the scout makes a task read-only only for kind research, review or plan and always says so; a `debug` of the scout always writes (a
diagnosis only is the author's `writes: false`); an author's value always wins. Difficulty `heavy` moves the first attempt to the strong lane only when it
is measured (route large, more than ten files, heavy work) or the author's; a heavy only the scout model said is recorded and changes no lane.
"""
import importlib
import os
import subprocess

import conftest
import test_read_only_room as ro_t
import test_rejected_task_ladder as lad_t
import test_scout as ts

REPORT = "# R\n\n## Findings\n\nthe cache is read twice (src/a.py:10)\n\n## Sources\n\n- src/a.py:10\n"


def _plan(**fields):
    return dict(ts.SMALL_PLAN, **fields)


def _scouted(tmp_path, plan, extra=""):
    root = ts._repo(tmp_path, {"small-1": ts._task("small-1", "src/a.ts", extra)})
    res = ts._run(tmp_path, root, ts._model(plan), write=True)
    meta, text = ts._front(root, "small-1")
    return res, meta, text


# --------------------------------------------------------------------------------------------- 1: the scout's read-only rule (owner decision A)


def test_a_debug_of_the_scout_always_writes_whatever_its_writes_says(tmp_path):
    res, meta, _text = _scouted(tmp_path, _plan(kind="debug", writes=False, difficulty="normal"))
    assert (res["plan"]["kind"], res["plan"]["writes"]) == ("debug", True)
    assert (meta["kind"], meta["writes"]) == ("debug", "true")
    assert not any("read-only" in line for line in res["assumptions"])


def test_the_scout_makes_research_read_only_and_says_so_in_an_assumption(tmp_path):
    res, meta, _text = _scouted(tmp_path, _plan(kind="research", writes=True, difficulty="normal"))
    assert (res["plan"]["kind"], res["plan"]["writes"]) == ("research", False) and (meta["kind"], meta["writes"]) == ("research", "false")
    assert "kind research -> read-only room, report only; set `writes: true` to change code" in res["assumptions"]
    for kind in ("review", "plan"):
        got = ts._mods()[0].settle_kind({"kind": kind, "writes": None}, {})
        assert got[:2] == (kind, False) and any("read-only room, report only" in line and "`writes: true`" in line for line in got[2])


def test_an_authors_writes_false_stands_and_so_does_a_debug_diagnosis_only(tmp_path):
    res, meta, _text = _scouted(tmp_path, _plan(kind="change", writes=True, difficulty="normal"), "writes: false\n")
    assert (res["plan"]["kind"], res["plan"]["writes"]) == ("research", False)                # no `kind:` beside it: never `change` that does not write
    assert (meta["kind"], str(meta["writes"]).lower()) == ("research", "false")
    assert any("writes: false" in line and "read-only" in line for line in res["assumptions"])
    res, meta, _text = _scouted(tmp_path / "two", _plan(kind="research", writes=False), "kind: debug\nwrites: false\n")
    assert (res["plan"]["kind"], res["plan"]["writes"]) == ("debug", False) and (meta["kind"], str(meta["writes"]).lower()) == ("debug", "false")


def test_the_models_debug_and_the_authors_bare_writes_false_in_the_closed_rules():
    ts._fresh()
    t = importlib.import_module("rigcore.common.taxonomy")
    assert t.read_fields({"kind": "debug", "writes": False})[:2] == ("debug", True)
    assert t.read_fields({"kind": "research", "writes": True})[:2] == ("research", False)
    assert t.task_values({"kind": "debug", "writes": "false"})[:2] == ("debug", False)         # the author's word
    assert t.task_values({"writes": False}) == ("research", False, "")                           # 5: no contradictory `change` + `writes: false`
    assert t.task_values({"writes": "no", "kind": "decision"})[:2] == ("research", False)
    assert t.task_values({"writes": True})[:2] == ("change", True) and t.task_values({})[:2] == ("change", True)
    assert t.task_values({"kind": "change", "writes": False})[:2] == ("change", True)


# --------------------------------------------------------------------------------------------- 3: heavy moves the first lane only from facts or the author


def _heavy(files, route, difficulty="", author=None, work=None, lane="", task="t-heavy"):
    s, _sp, _l = ts._mods()
    plan = {"files": list(files), "new_files": [], "kind": "change", "difficulty": difficulty}
    got, _said = s.plan_difficulty(plan, author or {}, route, False, task, work, lane)
    return got, plan["difficulty_source"]


def test_a_heavy_that_only_the_model_said_is_recorded_and_changes_no_lane(capsys):
    assert _heavy(["a.ts"], "small", "heavy", task="m-1") == ("heavy", "model")
    assert "difficulty heavy comes from the scout model alone - recorded, the first attempt's lane is NOT changed" in capsys.readouterr().out
    t = importlib.import_module("rigcore.common.taxonomy")
    assert t.front_fields("change", True, "heavy", "model")["difficulty_source"] == "model"
    assert "difficulty_source" not in t.front_fields("change", True, "heavy", "measured")
    ladder = importlib.import_module("rigcore.common.ladder")
    front = "---\nid: t-1\n%s---\n\n# T\n"
    assert ladder.first_rung(front % "difficulty: heavy\ndifficulty_source: model\n")[0] == ladder.DEFAULT_WORK_LANE


def test_a_heavy_from_measured_facts_or_the_author_moves_the_first_attempt_to_strong(capsys):
    assert _heavy(["a.ts"], "large", "normal", task="f-1")[0] == "normal"                      # the model's own word stands over the route
    assert _heavy(["a.ts"], "large", "", task="f-2") == ("heavy", "measured")                  # the route's measured size
    assert _heavy(["f%d.ts" % i for i in range(11)], "medium", "light", task="f-3") == ("heavy", "measured")     # more than ten files
    assert _heavy(["f%d.ts" % i for i in range(10)], "medium", "heavy", task="f-4") == ("heavy", "model")      # ten is not more than ten
    assert _heavy(["a.ts"], "small", "heavy", work={"heavy": True}, task="f-5") == ("heavy", "measured")        # heavy work
    assert _heavy(["a.ts"], "small", "light", author={"difficulty": "heavy"}, task="f-6") == ("heavy", "author")
    out = capsys.readouterr().out
    assert "difficulty heavy (measured) - the first attempt moves to the strong lane" in out and "difficulty heavy (author) - the first attempt moves to the strong lane" in out
    _heavy(["a.ts"], "medium", "", lane="fast", author={"difficulty": "heavy"}, task="f-7")
    assert "the route's lane fast stands as the first attempt's lane" in capsys.readouterr().out      # a routed lane wins: the log says it truthfully
    ladder = importlib.import_module("rigcore.common.ladder")
    front = "---\nid: t-1\n%s---\n\n# T\n"
    assert ladder.first_rung(front % "difficulty: heavy\n")[0] == ladder.STRONG_LANE                         # the author's (no source)
    assert ladder.first_rung(front % "difficulty: heavy\ndifficulty_source: measured\n")[0] == ladder.STRONG_LANE


def test_the_scout_stamps_a_model_only_heavy_in_the_task_file(tmp_path):
    res, meta, _text = _scouted(tmp_path, _plan(kind="change", writes=True, difficulty="heavy"))
    assert meta["difficulty"] == "heavy" and meta["difficulty_source"] == "model" and res["plan"]["difficulty_source"] == "model"
    s, _sp, _l = ts._mods()
    assert s.record(res)["taxonomy"]["difficulty_source"] == "model"
    res, meta, _text = _scouted(tmp_path / "author", _plan(kind="change", writes=True, difficulty="heavy"), "difficulty: heavy\n")
    assert meta["difficulty"] == "heavy" and "difficulty_source" not in meta                    # the author's heavy carries no model stamp


# --------------------------------------------------------------------------------------------- 4: no plan for a report-only task


def test_a_report_only_task_needs_no_plan_and_a_writing_one_still_may(tmp_path):
    ts._fresh()
    rp = importlib.import_module("rigcore.roomplan")
    s = importlib.import_module("rigcore.scout")
    root = tmp_path / "proj"
    root.mkdir()
    task = "---\nid: t-1\ncomplexity: high\n%s---\n\n# T\n"
    assert rp.wanted(str(root), task % "", s.DEFAULT_POLICY, 0)[0] is True
    yes, why = rp.wanted(str(root), task % "writes: false\n", s.DEFAULT_POLICY, 0)
    assert yes is False and "read-only" in why
    assert rp.wanted(str(root), task % "kind: research\n", s.DEFAULT_POLICY, 0)[0] is False


# --------------------------------------------------------------------------------------------- 2 and 8: the gate reads renames and every project


def _git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@x", "-c", "commit.gpgsign=false"] + list(args),
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _project(tmp_path, name):
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "src").mkdir()
    (repo / "docs" / "TASKS").mkdir(parents=True)
    (repo / "src" / "a.py").write_text("def a():\n    return 1\n" * 6, encoding="utf-8")
    (repo / "docs" / "TASKS" / "rig-x-12.md").write_text("---\nid: rig-x-12\n---\n# T\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "first")
    _git(repo, "checkout", "-b", "task/rig-x-12")
    return repo


def _bash_canvas(ro, tmp_path):
    ro._config.CANVAS_PROJECT_ROOT = str(tmp_path)

    def post(path, body):
        done = subprocess.run(["bash", "-c", body["command"]], capture_output=True, text=True, timeout=60)
        return {"stdout": done.stdout}
    ro._canvas.oh_post = post


def test_a_rename_into_the_report_or_the_task_notes_still_shows_the_deleted_path(tmp_path):
    ro = ro_t._mod("rigcore.gate.readonly")
    _bash_canvas(ro, tmp_path)
    repo = _project(tmp_path, "proj")
    (repo / "docs" / "reports").mkdir()
    _git(repo, "mv", "src/a.py", "docs/reports/rig-x-12.md")                                  # a code file renamed into the report path
    _git(repo, "commit", "-m", "rename into the report")
    paths, _text = ro.read_branch("proj", "task/rig-x-12", "docs/reports/rig-x-12.md")
    assert "src/a.py" in paths and "docs/reports/rig-x-12.md" in paths                         # `--no-renames`: the deletion is a path of its own
    ok, why, code = ro.report_verdict("research", "rig-x-12", paths, REPORT)
    assert ok is False and code == "other" and "src/a.py" in why

    repo2 = _project(tmp_path, "proj2")
    (repo2 / "docs" / "TASKS" / "done").mkdir()
    _git(repo2, "mv", "src/a.py", "docs/TASKS/done/rig-x-12.md")                              # a code file renamed into the task-notes whitelist
    _git(repo2, "commit", "-m", "rename into the notes")
    paths, _text = ro.read_branch("proj2", "task/rig-x-12", "docs/reports/rig-x-12.md")
    assert "src/a.py" in paths
    stray = ro._taxonomy.outside_report(paths, "rig-x-12", also=(ro._prompts.plan_path("rig-x-12"),))
    assert stray == ["src/a.py"]

    repo3 = _project(tmp_path, "proj3")
    plan = ro._prompts.plan_path("rig-x-12")                                                  # ... or into the plan file: where the plan
    (repo3 / os.path.dirname(plan)).mkdir(parents=True, exist_ok=True)                        # lives is prompts' answer, not this test's
    _git(repo3, "mv", "src/a.py", plan)
    _git(repo3, "commit", "-m", "rename into the plan")
    paths, _text = ro.read_branch("proj3", "task/rig-x-12", "docs/reports/rig-x-12.md")
    assert "src/a.py" in paths


def test_the_gate_reads_every_project_of_the_room(tmp_path):
    ro = ro_t._mod("rigcore.gate.readonly")
    ro._check.task_taxonomy = lambda cid, row=None: ("research", False)
    seen = {"p1": (["docs/reports/rig-x-12.md"], REPORT), "p2": (["docs/TASKS/rig-x-12.md"], ""), "p3": (["docs/TASKS/rig-x-12.md", "src/b.py"], "")}
    asked = []
    ro.read_branch = lambda project, branch, report: (asked.append(project) or seen[project])
    row = {"task": "rig-x-12", "branch": "task/p-rig-x-12-c0ffee00", "projects": ["p1", "p2"]}
    assert ro.readonly_gate("c1", row)[0] is True and asked == ["p1", "p2"]
    ok, why, code = ro.readonly_gate("c1", dict(row, projects=["p1", "p2", "p3"]))
    assert ok is False and code == "other" and "src/b.py" in why                                # code in the THIRD project is caught
    ro.read_branch = lambda project, branch, report: (None, None) if project == "p2" else seen[project]
    assert ro.readonly_gate("c1", row)[2] == "unmeasured"                                       # one unreadable project is an unreadable branch
    ro.read_branch = lambda project, branch, report: (["docs/TASKS/rig-x-12.md"], "")
    assert ro.readonly_gate("c1", row)[2] == "red"                                              # the report is in none of them


# --------------------------------------------------------------------------------------------- 9: the writes flag is read at gate time


def test_the_gate_reads_writes_from_the_task_file_again_and_keeps_the_kept_facts_as_the_fallback():
    ro = ro_t._mod("rigcore.gate.readonly")
    check = ro._check
    check._task_file_body = lambda cid, project, slug: "---\nid: t-1\nwrites: true\n---\n# T\n"
    kept = {"task": "t-1", "kind": "research", "writes": False}                                 # stale: the author changed the file after the first read
    check.task_facts = lambda cid, row=None: dict(kept)
    row = {"task": "t-1", "projects": ["p"]}
    assert ro.read_only_task_kind("c1", row) == ""
    check._task_file_body = lambda cid, project, slug: "---\nid: t-1\nwrites: false\n---\n# T\n"
    check.task_facts = lambda cid, row=None: {"task": "t-1", "kind": "change", "writes": True}
    assert ro.read_only_task_kind("c1", row) == "research"
    check._task_file_body = lambda cid, project, slug: None                                     # unreadable now: the kept facts answer
    check.task_facts = lambda cid, row=None: dict(kept)
    assert ro.read_only_task_kind("c1", row) == "research"
    check.task_facts = lambda cid, row=None: {"task": "t-1", "kind": "change", "writes": True}
    assert ro.read_only_task_kind("c1", row) == ""


# --------------------------------------------------------------------------------------------- 10: a report-only task is never re-scouted into a loop


def test_a_report_only_task_whose_ladder_ended_is_held_not_rescouted(tmp_path, capsys):
    lad_t.T._repo(tmp_path, {"small-1": lad_t.T._task("small-1", "src/a.ts", "kind: research\nwrites: false\n")})
    (tmp_path / "goals").mkdir()
    ad = lad_t.T._ad(tmp_path, env={"RIG_GOAL_DIR": str(tmp_path / "goals")})
    ad.run_read = lambda what: {} if what == "parks" else [lad_t._room("small-1", lad_t.SPLIT)]
    scout_model, split_model = lad_t.T._model(lad_t.T.SMALL_PLAN), lad_t.T._model(lad_t.T.STAGES)
    ad.scout_complete_for = lambda task: scout_model
    ad.split_complete_for = lambda task: split_model
    state = {}
    assert ad.pick_after_split(lad_t.T._cands("small-1"), state, True) is None
    assert scout_model.calls == [] and split_model.calls == [], "no scout and no split call: the task would come back as a room again"
    assert "small-1" not in (state.get("scout") or {})
    out = capsys.readouterr().out
    assert "small-1: held - parked for the owner: a report-only task (writes: false) is not cut into stages" in out


def test_a_writing_task_whose_ladder_ended_is_still_cut(tmp_path):
    lad_t.T._repo(tmp_path, {"small-1": lad_t.T.SMALL})
    (tmp_path / "goals").mkdir()
    ad = lad_t.T._ad(tmp_path, env={"RIG_GOAL_DIR": str(tmp_path / "goals")})
    ad.run_read = lambda what: {} if what == "parks" else [lad_t._room("small-1", lad_t.SPLIT)]
    scout_model, split_model = lad_t.T._model(lad_t.T.SMALL_PLAN), lad_t.T._model(lad_t.T.STAGES)
    ad.scout_complete_for = lambda task: scout_model
    ad.split_complete_for = lambda task: split_model
    assert ad.pick_after_split(lad_t.T._cands("small-1"), {}, True) is None
    assert split_model.calls, "a task that writes is split, as before"


# --------------------------------------------------------------------------------------------- 6: the brief and the done claim of a report-only room


def test_the_worker_brief_of_a_report_only_room_asks_for_a_report_not_a_code_change():
    p = ro_t._mod("rigcore.common.prompts")
    b = importlib.import_module("rigcore.panel.brief")
    assert "%(first_rule)s" in b.WORKER_BRIEF and "%(finish)s" in b.WORKER_BRIEF
    assert "First code change within 30 steps" not in b.WORKER_BRIEF
    for report in (False, True):
        first, finish = p.worker_first_rule(report), p.worker_finish("submit_task_outcome_v2", report)
        assert ("First code change within 30 steps" in first) is (not report) and ("First section of the report" in first) is report
        assert ("the last DONE WHEN result" in finish) is (not report) and ("first heading of your report" in finish) is report
        assert "call `submit_task_outcome_v2` once (done | partial | blocked | wrong-task)" in finish
    assert p.worker_first_rule() == p.WORKER_FIRST_RULE and p.worker_finish("x") == p.WORKER_FINISH % "x"       # a writing room's text is the old one


def test_a_correct_report_is_not_ended_as_partial_nor_called_not_closed():
    out = ro_t._mod("rigcore.outcome")
    row = {"outcome": "done", "outcome_quote_problem": "the quote is no result", "task_facts": {"task": "t-1", "writes": False}}
    assert out.done_claim_problem(row, "abc")                       # a writing room's quote that is no result is refused
    assert out.done_claim_problem(row, "abc", read_only=True) == ""
    assert out.report_only(row) and not out.report_only({"task_facts": {"writes": True}}) and not out.report_only({})
    assert out.attempt_ended_badly(row, None, "abc") == ""          # the record's own facts: a report-only `done` is a good attempt
    assert out.attempt_ended_badly(dict(row, task_facts={"writes": True}), None, "abc")


def test_the_claim_path_does_not_refuse_a_report_only_done(monkeypatch):
    claim = ro_t._mod("rigcore.review.claim")
    row = {"outcome": "done", "outcome_quote_problem": "the quote is no result", "task": "t-1", "branch": "task/p-t-1-c0ffee00", "projects": ["p"]}
    saved = []
    monkeypatch.setattr(claim._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(claim._records, "save_goal", lambda cid, r: saved.append(r))
    monkeypatch.setattr(claim._git, "row_head", lambda cid, r: "abc")
    monkeypatch.setattr(claim._settings, "get", lambda key: True)
    monkeypatch.setattr(claim._readonly, "read_only_task_kind", lambda cid, r: "research")
    assert claim.reject_done_over_bad_run("c1", "key") == "" and saved == []                    # not refused, the room does not end partial
    monkeypatch.setattr(claim._readonly, "read_only_task_kind", lambda cid, r: "")
    monkeypatch.setattr(claim._notify, "card_note", lambda *a, **k: None)
    assert claim.reject_done_over_bad_run("c1", "key") and saved and saved[0]["outcome"] == "partial"     # a writing room is as before
    monkeypatch.setattr(claim._records, "recall_goal", lambda cid: {"task_facts": {"writes": False}})
    assert claim.quote_problem_of("c1", "done", "## Findings") == ""                           # a heading no tool printed is no problem for a report


def test_the_merge_card_does_not_say_a_correct_report_did_not_close_the_plan(monkeypatch):
    d = ro_t._mod("rigcore.decide")
    row = {"outcome": "done", "outcome_quote_problem": "the quote is no result", "task": "t-1", "branch": "task/p-t-1-c0ffee00", "projects": ["p"]}
    seen = []
    monkeypatch.setattr(d._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(d._git, "row_head", lambda cid, r: "abc")
    monkeypatch.setattr(d._places, "superseded_why", lambda r: "")
    monkeypatch.setattr(d._git, "branch_summary", lambda *a, **k: "")
    monkeypatch.setattr(d._static, "diff_smells", lambda *a, **k: [])
    monkeypatch.setattr(d._records, "save_goal", lambda cid, r: None)
    real = d._policy.room_outcome_blocks
    monkeypatch.setattr(d._policy, "room_outcome_blocks", lambda r, head=None, read_only=False: seen.append(read_only) or real(r, head, read_only=read_only))
    monkeypatch.setattr(d._readonly, "read_only_task_kind", lambda cid, r: "research")
    try:
        d.ask_merge("c1", ["p"], "task/p-t-1-c0ffee00", "A report")
    except Exception:                                                  # noqa: BLE001 - only the question asked of the policy matters here
        pass
    assert seen and all(seen)                                          # every question to the policy said the room is report-only


# --------------------------------------------------------------------------------------------- 7: the project facts never break scouting


def test_has_ci_survives_a_directory_it_cannot_list(tmp_path, monkeypatch):
    ts._fresh()
    pf = importlib.import_module("rigcore.common.projectfacts")
    (tmp_path / ".github" / "workflows").mkdir(parents=True)

    def refuse(path):
        raise PermissionError(path)
    monkeypatch.setattr(pf.os, "listdir", refuse)
    assert pf.has_ci(str(tmp_path)) is False
    monkeypatch.undo()
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text("on: push\n", encoding="utf-8")
    assert pf.has_ci(str(tmp_path)) is True


def test_the_facts_are_read_inside_the_budget_of_the_step_and_a_short_reading_is_not_kept(tmp_path):
    ts._fresh()
    pf = importlib.import_module("rigcore.common.projectfacts")
    pf.harness_of = lambda root: []
    deadlines = []
    pf._git_call = lambda root, deadline, *args: (deadlines.append(deadline - pf.time.monotonic()) or (False, ""))
    pf.project_facts(str(tmp_path), "b1", budget_s=3)
    assert deadlines and all(0 < left <= 3 for left in deadlines)
    deadlines.clear()
    pf.project_facts(str(tmp_path), "b1", budget_s=3)                    # cut short, so not cached: read again
    assert deadlines
    deadlines.clear()
    pf.project_facts(str(tmp_path), "b2", budget_s=500)                  # never past FACTS_DEADLINE_S
    assert all(left <= pf.FACTS_DEADLINE_S for left in deadlines)
    deadlines.clear()
    pf.project_facts(str(tmp_path), "b2")
    assert deadlines == [], "a full reading is cached"


def test_a_facts_failure_never_breaks_the_scout_nor_the_assessment_context(tmp_path):
    root = ts._repo(tmp_path, {"small-1": ts.SMALL})
    s, _sp, _l = ts._mods()
    seen = {}

    def boom(*args, **kwargs):
        seen.update(kwargs)
        raise RuntimeError("facts broke")
    s._facts.project_facts = boom
    ctx = s.gather(str(root), ts.PROJECT, "small-1", ts.SMALL, facts_budget_s=7)
    assert ctx["facts"] == {} and ctx["files"] and seen["budget_s"] == 7
    res = s.run_scout(str(root), ts.PROJECT, "small-1", ts._model(ts.SMALL_PLAN), str(tmp_path / "projects"), date="2026-10-04", facts_budget_s=5)
    assert res["status"] == "scouted" and seen["budget_s"] == 5
    a = importlib.import_module("rigcore.assessment")
    context = a.context_numbers(ts.SMALL, str(root), s.base_commit(str(root)), budget_s=4)
    assert context.get("affected_files") == 1 and "project" not in context and seen["budget_s"] == 4      # the numbers survive the facts
    assert os.path.isdir(str(root))
