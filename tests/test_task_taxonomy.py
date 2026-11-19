"""The shared task taxonomy (free-llm core docs/contract.md 1d) in the studio: `kind`, `writes`, `difficulty` and the project facts.

The scout answers them in the same call that plans the task (closed enums, one retry, then defaults and a said assumption); the splitter stamps
every stage; `rigcore.common.projectfacts` measures the `context.project` facts; the panel shows the three on the task page. An author's own
values are never overwritten. Real git repositories in tmp_path and a recorded-fixture model, as `test_scout.py`.
"""
import importlib
import os

import yaml

import conftest
import test_scout as ts


def _taxonomy():
    ts._fresh()
    return importlib.import_module("rigcore.common.taxonomy")


def _facts():
    ts._fresh()
    return importlib.import_module("rigcore.common.projectfacts")


def _with(plan, **fields):
    return dict(plan, **fields)


# ------------------------------------------------------------------------------------------------ the scout


def test_the_scout_prompt_asks_for_the_three_fields_in_the_same_call():
    s, _sp, _l = ts._mods()
    for word in ('"kind":"research|review|plan|debug|change"', '"writes":true', '"difficulty":"light|normal|heavy"'):
        assert word in s.SYSTEM


def test_validate_takes_closed_enums_and_a_refused_value_is_a_problem_but_a_missing_one_is_not():
    s, _sp, _l = ts._mods()
    ok = _with(ts.SMALL_PLAN, kind="debug", writes=True, difficulty="normal")
    norm, problems = s.validate(ok, ts.PROJECT, exists=lambda p: "__tests__" not in p, isdir=lambda p: True)
    assert problems == [] and (norm["kind"], norm["writes"], norm["difficulty"]) == ("debug", True, "normal")
    bad = _with(ts.SMALL_PLAN, kind="refactor", writes="maybe", difficulty="huge")
    norm, problems = s.validate(bad, ts.PROJECT, exists=lambda p: "__tests__" not in p, isdir=lambda p: True)
    assert len(problems) == 3 and all(p.startswith(s.TAXONOMY_PROBLEM) for p in problems)
    assert (norm["kind"], norm["writes"], norm["difficulty"]) == ("", None, "")
    norm, problems = s.validate(ts.SMALL_PLAN, ts.PROJECT, exists=lambda p: "__tests__" not in p, isdir=lambda p: True)
    assert problems == [] and norm["kind"] == "" and norm["writes"] is None


def test_a_read_only_kind_never_writes_and_a_change_always_does():
    t = _taxonomy()
    assert t.read_fields({"kind": "research", "writes": True})[:2] == ("research", False)
    assert t.read_fields({"kind": "plan"})[:2] == ("plan", False)
    assert t.read_fields({"kind": "change", "writes": False})[:2] == ("change", True)
    assert t.read_fields({"kind": "debug", "writes": False})[:2] == ("debug", True)      # the scout's debug always fixes; a diagnosis only is the author's `writes: false`
    assert t.task_values({"kind": "debug", "writes": False})[:2] == ("debug", False)
    assert t.task_values({"kind": "debug"})[:2] == ("debug", True)
    assert t.task_values({"kind": "decision"})[:2] == ("change", True)                      # a legacy `kind:` is no taxonomy kind


def test_difficulty_follows_the_route_unless_the_model_says_and_is_never_light_for_a_planner():
    t = _taxonomy()
    assert [t.settle_difficulty("change", "", 1, r) for r in ("small", "medium", "large")] == ["light", "normal", "heavy"]
    assert t.settle_difficulty("review", "light", 1, "small") == "normal"
    assert t.settle_difficulty("plan", "", 1, "small") == "normal"
    assert t.settle_difficulty("debug", "light", 2) == "normal"
    assert t.settle_difficulty("change", "light", 11, "small") == "heavy" and t.settle_difficulty("change", "light", 10, "small") == "light"


def test_a_scouted_task_gets_kind_writes_and_difficulty_in_its_front_matter(tmp_path, capsys):
    root = ts._repo(tmp_path, {"small-1": ts.SMALL})
    res = ts._run(tmp_path, root, ts._model(_with(ts.SMALL_PLAN, kind="change", writes=True, difficulty="normal")), write=True)
    assert res["status"] == "scouted" and res["route"] == "small"
    meta, _text = ts._front(root, "small-1")
    assert (meta["kind"], meta["writes"], meta["difficulty"]) == ("change", "true", "normal")
    assert res["plan"]["difficulty_route"] == "light"                                      # the route stands; both are recorded
    s, _sp, _l = ts._mods()
    rec = s.record(res)
    assert rec["taxonomy"] == {"kind": "change", "writes": True, "difficulty": "normal", "difficulty_route": "light", "difficulty_source": ""}
    assert capsys.readouterr().out.count("the model says difficulty normal, the route small says light") == 1


def test_a_disagreement_between_the_model_and_the_route_is_logged_once(tmp_path, capsys):
    root = ts._repo(tmp_path, {"small-1": ts.SMALL})
    answer = _with(ts.SMALL_PLAN, kind="change", writes=True, difficulty="heavy")
    s, _sp, _l = ts._mods()                                      # one module: the memory of what was told lives in it
    for _again in (1, 2):
        s.run_scout(str(root), ts.PROJECT, "small-1", ts._model(answer), str(tmp_path / "projects"), date="2026-10-04")
    assert capsys.readouterr().out.count("the model says difficulty heavy") == 1


def test_a_refused_answer_is_asked_again_once_then_defaulted_and_said(tmp_path):
    root = ts._repo(tmp_path, {"small-1": ts.SMALL})
    model = ts._model(_with(ts.SMALL_PLAN, kind="refactor", difficulty="huge"))
    res = ts._run(tmp_path, root, model, write=True)
    assert len(model.calls) == 2 and "REFUSED BY THE RULES" in model.calls[1][1] and "kind must be one of" in model.calls[1][1]
    assert res["status"] == "scouted" and res["route"] == "small"
    plan = res["plan"]
    assert (plan["kind"], plan["writes"], plan["difficulty"]) == ("change", True, "light")      # small -> light
    said = " ".join(res["assumptions"])
    assert "kind, writes -> the answer for them was refused" in said and "difficulty -> the answer was refused" in said and "from the small route" in said
    meta, _text = ts._front(root, "small-1")
    assert (meta["kind"], meta["writes"], meta["difficulty"]) == ("change", "true", "light")


def test_a_second_try_that_is_clean_is_used(tmp_path):
    root = ts._repo(tmp_path, {"small-1": ts.SMALL})
    model = ts._model(_with(ts.SMALL_PLAN, kind="refactor"), _with(ts.SMALL_PLAN, kind="review", writes=False, difficulty="light"))
    res = ts._run(tmp_path, root, model)
    assert len(model.calls) == 2
    assert (res["plan"]["kind"], res["plan"]["writes"], res["plan"]["difficulty"]) == ("review", False, "normal")   # a reviewer is never light
    assert not any("refused" in a for a in res["assumptions"])


def test_an_answer_with_no_taxonomy_is_defaulted_quietly(tmp_path):
    root = ts._repo(tmp_path, {"small-1": ts.SMALL})
    model = ts._model(ts.SMALL_PLAN)
    res = ts._run(tmp_path, root, model)
    assert len(model.calls) == 1
    assert (res["plan"]["kind"], res["plan"]["writes"], res["plan"]["difficulty"]) == ("change", True, "light")
    assert res["assumptions"] == []


def test_an_authors_own_values_are_never_overwritten(tmp_path):
    root = ts._repo(tmp_path, {"small-1": ts._task("small-1", "src/a.ts", "kind: debug\nwrites: true\ndifficulty: heavy\n")})
    res = ts._run(tmp_path, root, ts._model(_with(ts.SMALL_PLAN, kind="research", writes=False, difficulty="light")), write=True)
    meta, _text = ts._front(root, "small-1")
    assert (meta["kind"], meta["writes"], meta["difficulty"]) == ("debug", True, "heavy")
    assert res["plan"]["kind"] == "debug" and res["plan"]["writes"] is True and res["plan"]["difficulty"] == "heavy"


def test_a_read_only_task_needs_no_check_and_is_never_split(tmp_path):
    root = ts._repo(tmp_path, {"small-1": ts.SMALL})
    plan = _with(ts._plan(["src/a.ts"], [], check="", lines=3000, size="l"), kind="research", writes=False, difficulty="normal")
    res = ts._run(tmp_path, root, ts._model(plan), write=True)
    assert res["route"] == "medium" and "read-only research task" in res["route_why"]
    assert "stage0" not in res
    meta, _text = ts._front(root, "small-1")
    assert meta["kind"] == "research" and meta["writes"] == "false" and "check" not in meta


# ------------------------------------------------------------------------------------------------ the splitter


def _stage(**extra):
    return dict({"slug": "ab", "title": "ab", "files": ["src/a.ts"], "new_files": [], "check": "npm run typecheck", "acceptance": "ab works",
                 "steps": ["do it"]}, **extra)


def test_every_stage_of_a_change_task_is_a_change_that_writes():
    _s, sp, _l = ts._mods()
    text = sp.render_stage("big-1", ts.PROJECT, "major", 1, _stage(complexity="high"), "", ["large"], "2026-11-19", parent={"id": "big-1"})
    meta = yaml.safe_load(text.split("---")[1])
    assert (meta["kind"], meta["writes"], meta["difficulty"]) == ("change", "true", "heavy")
    text = sp.render_stage("big-1", ts.PROJECT, "major", 2, _stage(complexity="low"), "", ["large"], "2026-11-19", parent={"kind": "change"})
    meta = yaml.safe_load(text.split("---")[1])
    assert (meta["kind"], meta["writes"], meta["difficulty"]) == ("change", "true", "light")


def test_stage_0_makes_the_check_and_is_a_change_that_writes():
    t = _taxonomy()
    got = t.stage_fields({"kind": "debug", "writes": False}, _stage(check_expect="runs"))
    assert (got["kind"], got["writes"]) == ("change", True)


def test_a_split_run_stamps_the_parent_free_stages(tmp_path):
    root = ts._repo(tmp_path, {"big-1": ts.BIG})
    _s, sp, _l = ts._mods()
    res = sp.run_split(str(root), ts.PROJECT, "big-1", ts._model(ts.STAGES), str(tmp_path / "projects"), write=False, force=True, date="2026-10-04")
    texts = [v for k, v in (res.get("files") or {}).items() if "/big-1-s" in k]
    assert texts, res.get("why")
    for text in texts:
        meta = yaml.safe_load(text.split("---")[1])
        assert meta["kind"] == "change" and meta["writes"] == "true" and meta["difficulty"] in ("light", "normal", "heavy")


# ------------------------------------------------------------------------------------------------ the facts


def _canned(pf, calls, listing="a.py\nb.py\nsrc/c.ts\nREADME.md\n", count="12\n", size="count: 3\nsize: 40\nin-pack: 9\npacks: 1\nsize-pack: 100\n"):
    def fake(root, deadline, *args):
        calls.append(args)
        return True, {"ls-files": listing, "rev-list": count, "count-objects": size}[args[0]]
    pf._git_call = fake


def test_the_facts_are_counts_and_ids_read_from_the_checkout(tmp_path):
    pf = _facts()
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text("on: push\n", encoding="utf-8")
    pf.harness_of = lambda root: ["php", "phpunit"]
    _canned(pf, [])
    got = pf.project_facts(str(tmp_path), "c0ffee", files_affected=2)
    assert got == {"files_total": 4, "languages": ["python", "typescript"], "commits_recent": 12, "repo_size_kb": 140,
                   "test_harness": ["php", "phpunit"], "has_ci": True, "files_affected": 2}
    assert pf.facts_block(got).startswith("PROJECT FACTS") and "languages python, typescript" in pf.facts_block(got)


def test_a_fact_that_cannot_be_read_is_omitted_and_no_harness_is_an_empty_list(tmp_path):
    pf = _facts()
    pf.harness_of = lambda root: []
    pf._git_call = lambda root, deadline, *args: (False, "")
    got = pf.project_facts(str(tmp_path))
    assert got == {"test_harness": [], "has_ci": False}
    assert "test_harness none detected" in pf.facts_block(got)


def test_the_facts_are_cached_per_base_commit_and_the_cap_cuts_the_calls(tmp_path):
    pf = _facts()
    pf.harness_of = lambda root: []
    calls = []
    _canned(pf, calls)
    pf.project_facts(str(tmp_path), "base1")
    first = len(calls)
    pf.project_facts(str(tmp_path), "base1")
    assert len(calls) == first == 3
    pf.project_facts(str(tmp_path), "base2")
    assert len(calls) == 6
    pf.project_facts(str(tmp_path))                              # no base, no cache
    pf.project_facts(str(tmp_path))
    assert len(calls) == 12
    assert pf.FACTS_DEADLINE_S == 20


def test_the_cap_is_a_deadline_on_every_git_call(tmp_path):
    pf = _facts()
    assert pf._git_call(str(tmp_path), 0.0, "ls-files") == (False, "")      # a deadline already past runs nothing


def test_the_scout_prompt_carries_the_facts_block_and_the_assessment_request_the_project_context(tmp_path):
    root = ts._repo(tmp_path, {"small-1": ts.SMALL})
    s, _sp, _l = ts._mods()
    ctx = s.gather(str(root), ts.PROJECT, "small-1", ts.SMALL)
    assert ctx["facts"]["files_total"] >= 7 and ctx["facts"]["files_affected"] == 1 and "typescript" in ctx["facts"]["languages"]
    assert "PROJECT FACTS" in s.scout_user("small-1", ts.PROJECT, ctx)
    a = importlib.import_module("rigcore.assessment")
    context = a.context_numbers(ts.SMALL, str(root), s.base_commit(str(root)))
    assert context["project"]["files_total"] == ctx["facts"]["files_total"]
    assert "project" not in a.context_numbers(ts.SMALL)


# ------------------------------------------------------------------------------------------------ the panel


def test_the_panel_has_the_taxonomy_strings_in_both_catalogues():
    path = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "pages", "task.html")
    html = open(path, encoding="utf-8").read()
    t = _taxonomy()
    for key in ["k_kind_" + k for k in t.KINDS] + ["k_writes_yes", "k_writes_no", "k_taxLine"] + ["k_diff_" + d for d in t.DIFFICULTIES]:
        assert html.count(key + ":") == 2, key                  # one in `uk`, one in `en`


def test_the_task_page_reads_the_taxonomy_from_the_file():
    ts._fresh()
    td = importlib.import_module("rigcore.panel.taskdetail")
    src = open(td.__file__, encoding="utf-8").read()
    assert 'out["taxonomy"]' in src
