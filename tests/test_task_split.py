"""rig-bridge-2026-09-29-a-task-too-big-for-one-room-is-split-before-work-starts, parts 2-4: the pre-dispatch split.

A task with no stages and a large scope (more than 3 source files named, a size marker, or an earlier room that ended
context-exhausted / big-file / max-iterations) is cut into stages by ONE completion on the `strong` lane. Each stage
touches at most 3 files and carries its own `check:` and short steps; the stage files are committed to the project's
working branch and the parent gets a `blocked_on` line. RULES validate the split; on any doubt the parent is marked
`wants a split by a person` and nothing is guessed.

Everything runs against real git repositories in tmp_path and a fake model: no network, no gateway.
"""
import copy
import importlib
import json
import os
import subprocess

import pytest
import yaml

import conftest


@pytest.fixture(autouse=True)
def _whole_first_off():
    """These tests hold the splitter's own path for a task large by the count of its named files (BIG names five). Since 2026-11-20 such a task gets
    one whole room first (`tasks.whole_first`, tests/test_split_rules_2026_11_20.py): the rule is off here."""
    conftest.pin_setting("tasks.whole_first", False)


def _fresh_rigcore():
    """This checkout's `rigcore`, imported anew: a host script's own sys.path.insert may have put an installed
    release (without `split`) into sys.modules. Never called by a test that also holds the bridge."""
    conftest.fresh_rigcore()                 # and its settings registry pointed at this test's own store


def _split():
    _fresh_rigcore()
    return importlib.import_module("rigcore.split")


def _plan():
    _fresh_rigcore()
    return importlib.import_module("rigcore.common.checkplan")


def _git(root, *args):
    got = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-c", "user.email=t@t", "-c", "user.name=t",
                          "-C", str(root)] + list(args), capture_output=True, text=True)
    assert got.returncode == 0, "git %s: %s" % (" ".join(args), got.stderr)
    return got.stdout


PROJECT = "components/pie-js"
BIG = """---
id: big-1
project: components/pie-js
source: analysis
severity: major
files: src/a.ts, src/b.ts, src/c.ts, src/d.ts, src/e.ts
acceptance: "all five work"
generated_by: test
proposed_on: 2026-10-03
---

# big task

Touches five files.
"""
SMALL = BIG.replace("big-1", "small-1").replace(", src/c.ts, src/d.ts, src/e.ts", "")


def _repo(tmp_path, tasks):
    """A project checkout on `main` with five sources, a tests directory and the given task files committed."""
    root = tmp_path / "projects" / "components" / "pie-js"
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    for name in "abcde":
        (root / "src").mkdir(exist_ok=True)
        (root / "src" / (name + ".ts")).write_text("export const %s = 1;\n" % name, encoding="utf-8")
    (root / "src" / "__tests__").mkdir()
    (root / "src" / "__tests__" / ".gitkeep").write_text("", encoding="utf-8")
    # a checkout that has the runner the stages' checks name (the one rule, `measure.unmeasurable`, asks for it)
    (root / "package.json").write_text('{"scripts": {"test": "vitest run", "typecheck": "tsc --noEmit"}, "devDependencies": {"vitest": "1"}}\n',
                                       encoding="utf-8")
    (root / "docs" / "TASKS").mkdir(parents=True)
    for task, text in tasks.items():
        (root / "docs" / "TASKS" / (task + ".md")).write_text(text, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "seed")
    return root


def _stage(slug, files, new, check, steps=None):
    steps = steps or ["Write " + os.path.basename(p) for p in new] or ["do it"]
    return {"slug": slug, "title": slug, "files": files, "new_files": new, "check": check,
            "acceptance": "after this stage %s works" % slug, "steps": list(steps)}


GOOD = {"stages": [
    _stage("ab-pair", ["src/a.ts", "src/b.ts"], ["src/__tests__/ab.test.ts"],
           "npx vitest run src/__tests__/ab.test.ts"),
    _stage("cd-pair", ["src/c.ts", "src/d.ts"], ["src/__tests__/cd.test.ts"],
           "npx vitest run src/__tests__/cd.test.ts"),
    _stage("e-alone", ["src/e.ts"], ["src/__tests__/e.test.ts"],
           "npx vitest run src/__tests__/e.test.ts && npm run typecheck"),
]}


def _model(plan):
    calls = []

    def complete(system, user):
        calls.append((system, user))
        return plan if isinstance(plan, str) else "```json\n%s\n```" % json.dumps(plan)
    complete.calls = calls
    return complete


def _run(tmp_path, root, complete, write=False, task="big-1", records=None):
    return _split().run_split(str(root), PROJECT, task, complete, str(tmp_path / "projects"), write=write,
                              records=records, date="2026-10-04")


# ------------------------------------------------------------------------------------------ how large

def test_more_than_three_source_files_is_large_and_three_is_not():
    s = _split()
    assert s.estimate(BIG)["large"] is True
    assert s.estimate(BIG)["reasons"][0].startswith("5 source files")
    three = BIG.replace(", src/d.ts, src/e.ts", "")
    assert s.estimate(three)["large"] is False and s.estimate(SMALL)["large"] is False


def test_backticked_paths_count_but_prose_and_docs_do_not():
    s = _split()
    body = "---\nid: x\n---\n# x\nSee `rigcore/a.py:12`, `rigcore/b.py`, `rigcore/c.py`, `docs/guide.md`, `Node.js`, " \
           "`web/d.ts` and `README.md`.\n"
    assert s.named_files(body, exists=lambda p: p != "Node.js") == [
        "rigcore/a.py", "rigcore/b.py", "rigcore/c.py", "web/d.ts"]
    assert s.estimate(body, exists=lambda p: True)["large"] is True      # four source files


def test_a_size_marker_makes_a_small_looking_task_large():
    s = _split()
    marked = SMALL.replace("severity: major", "severity: major\nsize: L")
    assert s.estimate(marked)["large"] is True and "size marker" in s.estimate(marked)["reasons"][0]
    assert s.estimate(SMALL.replace("severity: major", "severity: major\nsplit: needed"))["large"] is True
    assert s.estimate(SMALL.replace("severity: major", "severity: major\nsize: S"))["large"] is False


@pytest.mark.parametrize("record,expected", [
    ({"task": "small-1", "cid8": "aaaaaaaa", "classes": ["context-exhausted"]}, "context-exhausted"),
    ({"task": "small-1", "cid8": "aaaaaaaa", "classes": ["big-file", "test-red"]}, "big-file"),
    ({"task": "small-1", "cid8": "aaaaaaaa", "classes": ["test-red"], "calls": 300}, "max-iterations"),
    ({"task": "small-1", "cid8": "aaaaaaaa", "classes": [], "ending": ["max-iterations"]}, "max-iterations"),
])
def test_a_previous_room_that_ended_badly_makes_the_task_large(record, expected):
    got = _split().estimate(SMALL, [record], "small-1")
    assert got["large"] is True and expected in got["reasons"][0]


@pytest.mark.parametrize("record", [
    {"task": "other", "classes": ["context-exhausted"]},                      # another task
    {"task": "small-1", "classes": ["context-exhausted"], "resolved": True},   # resolved
    {"task": "small-1", "classes": ["test-red"], "calls": 120},                # an ordinary failure
])
def test_other_records_do_not(record):
    assert _split().estimate(SMALL, [record], "small-1")["large"] is False


def test_a_task_with_stage_files_is_already_split(tmp_path):
    s = _split()
    d = tmp_path / "TASKS"
    (d / "done").mkdir(parents=True)
    assert s.has_stages(str(d), "big-1") is False
    (d / "big-1-s1-first.md").write_text("x")
    assert s.has_stages(str(d), "big-1") is True
    (d / "big-1-s1-first.md").unlink()
    (d / "done" / "big-1-s2-second.md").write_text("x")
    assert s.has_stages(str(d), "big-1") is True
    assert s.has_stages(str(d), "big-10") is False                              # a different task, same prefix


# ------------------------------------------------------------------------------------------ the rules

def _exists(name):
    known = {"src/a.ts", "src/b.ts", "src/c.ts", "src/d.ts", "src/e.ts"}
    dirs = {"src", "src/__tests__"}
    return (lambda p: p in known), (lambda p: p in dirs)


def _problems(plan, project=PROJECT):
    exists, isdir = _exists(0)
    return _split().validate_plan(plan, project, ["src/a.ts", "src/b.ts", "src/c.ts", "src/d.ts", "src/e.ts"],
                                  exists, isdir)


def test_a_good_plan_has_no_problems():
    assert _problems(GOOD) == []


def _mut(fn):
    plan = copy.deepcopy(GOOD)
    fn(plan)
    return plan


@pytest.mark.parametrize("name,plan,needle", [
    ("one stage", _mut(lambda p: p.update(stages=p["stages"][:1])), "not a split"),
    ("nine stages", _mut(lambda p: p.update(stages=p["stages"] * 3)), "stages (at most"),
    ("four files", _mut(lambda p: p["stages"][0]["files"].append("src/c.ts")), "touches 4 files"),
    ("missing file", _mut(lambda p: p["stages"][0]["files"].__setitem__(0, "src/nope.ts")), "does not exist"),
    ("new file already there", _mut(lambda p: p["stages"][2]["new_files"].__setitem__(0, "src/e.ts")), "already exists"),
    ("new file in no directory", _mut(lambda p: p["stages"][2]["new_files"].__setitem__(0, "nodir/x.test.ts")),
     "directory of new file"),
    ("path escapes", _mut(lambda p: p["stages"][0]["files"].__setitem__(0, "../x.ts")), "clean list"),
    ("pipe in the check", _mut(lambda p: p["stages"][0].update(check="npm test | tee x")), "not runnable"),
    ("no check", _mut(lambda p: p["stages"][0].update(check="")), "not runnable"),
    ("artisan in a package", _mut(lambda p: p["stages"][0].update(check="php artisan test AbTest.php")),
     "without artisan"),
    ("check tests another file", _mut(lambda p: p["stages"][0].update(
        check="npx vitest run src/__tests__/other.test.ts")), "not one of the stage's own files"),
    ("no steps", _mut(lambda p: p["stages"][1].update(steps=[])), "steps must be"),
    ("too many steps", _mut(lambda p: p["stages"][1].update(steps=["x"] * 9)), "steps must be"),
    ("no acceptance", _mut(lambda p: p["stages"][1].update(acceptance="")), "acceptance"),
    ("repeated slug", _mut(lambda p: p["stages"][1].update(slug="ab-pair")), "slug"),
])
def test_the_rules_refuse(name, plan, needle):
    problems = _problems(plan)
    assert problems, name
    assert any(needle in p for p in problems), (name, problems)


def test_a_new_file_may_sit_two_new_directories_below_a_real_one_but_no_deeper():
    """Measured on vicus-settings-59: the model put new tests in tests/Feature/Settings/ (new, under tests/Feature)."""
    ok = _mut(lambda p: p["stages"][0]["new_files"].__setitem__(0, "src/__tests__/deep/er/ab.test.ts"))
    assert _problems(ok) == [] or all("directory" not in p for p in _problems(ok))
    deep = _mut(lambda p: p["stages"][0]["new_files"].__setitem__(0, "src/__tests__/a/b/c/ab.test.ts"))
    assert any("directory of new file" in p for p in _problems(deep))


def test_a_named_file_no_stage_touches_is_a_note_in_stage_one_not_a_refusal():
    """The task may name a file that is already fixed (vicus-settings-59 / Kernel.php): leaving it out is right."""
    s = _split()
    plan = _mut(lambda p: p["stages"].pop())
    assert _problems(plan) == []
    assert s.uncovered(plan, ["src/a.ts", "src/e.ts"]) == ["src/e.ts"]
    assert s.uncovered(GOOD, ["src/a.ts", "src/e.ts"]) == []
    text = s.render_stage("big-1", PROJECT, "major", 1, plan["stages"][0], "", [], "2026-10-04",
                          note="Note: the task also names src/e.ts")
    assert text.rstrip().endswith("Note: the task also names src/e.ts")


def test_parse_plan_tolerates_fences_and_prose_and_refuses_the_rest():
    s = _split()
    assert s.parse_plan("```json\n%s\n```" % json.dumps(GOOD))[0]["stages"][0]["slug"] == "ab-pair"
    assert s.parse_plan("Here you go: %s thanks" % json.dumps(GOOD))[0] is not None
    for bad in ("", "no json here", "{broken", json.dumps({"stages": "x"}), json.dumps([1])):
        plan, why = s.parse_plan(bad)
        assert plan is None and why


def test_a_stage_file_is_in_the_shape_of_the_hand_made_stages():
    s = _split()
    stage = GOOD["stages"][2]
    text = s.render_stage("big-1", PROJECT, "major", 3, stage, "big-1-s2-cd-pair", ["5 source files named"],
                          "2026-10-04")
    meta = yaml.safe_load(text.split("---")[1])
    assert meta["id"] == "big-1-s3-e-alone" and meta["parent"] == "big-1" and meta["depends_on"] == "big-1-s2-cd-pair"
    assert meta["generated_by"] == "split" and meta["severity"] == "major" and meta["project"] == PROJECT
    assert meta["files"] == "src/e.ts, src/__tests__/e.test.ts"
    assert meta["check"] == "npx vitest run src/__tests__/e.test.ts && npm run typecheck"
    assert _plan().field(text, "check") == meta["check"]
    assert "## Steps\n1. Write " in text
    first = s.render_stage("big-1", PROJECT, "major", 1, GOOD["stages"][0], "", [], "2026-10-04")
    assert "depends_on" not in first
    assert meta["steps"] == GOOD["stages"][2]["steps"]                     # a YAML list: worker_brief() prints it under STEPS:


WORKER_NAMES = ["WORKER_TOOL_PROFILES", "CANVAS_SKILLS_DIR", "CONTAINER_SKILLS_DIR", "BRIEF_SKILLS_MAX",
                "BRIEF_SKILLS_CHARS", "WORKER_BRIEF", "WORKER_STEPS_FIRST", "WORKER_STEPS_DEFAULT",
                "WORKER_STEPS_LAST", "worker_profiles", "task_front", "brief_skills",
                "_brief_list", "worker_brief", "own_checkout", "brief_language"]


def test_the_worker_brief_of_a_stage_is_the_stage_its_check_files_and_steps(tmp_path):
    """worker_brief() (the fixed-prefix work, f906fed) reads `files:`, `check:` and `steps:` from the task file: a stage
    this module writes is therefore the room's whole brief - DONE WHEN the check passes, concrete steps, named files."""
    import io
    import re
    text = _split().render_stage("big-1", PROJECT, "major", 1, GOOD["stages"][0], "", ["5 source files named"],
                                 "2026-10-04")
    task = "big-1-s1-ab-pair"
    shared = tmp_path / "projects" / "components" / "pie-js" / "docs" / "TASKS"
    shared.mkdir(parents=True)
    (shared / (task + ".md")).write_text(text, encoding="utf-8")
    os.environ["WORKER_TOOL_PROFILES"] = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "etc-openhands",
                                                      "worker-tool-profiles.json")
    os.environ["CANVAS_SKILLS_DIR"] = str(tmp_path / "skills")
    ns = conftest.load_symbols_from_script(
        conftest.REVIEW_SERVER_PATH, WORKER_NAMES,
        {"os": os, "io": io, "json": json, "re": re, "yaml": yaml, "_taskfile": __import__("rigcore.common.taskfile", fromlist=["x"]), "_fs": __import__("rigcore.common.filestore", fromlist=["x"]), "NEWLINE": "\n",
         "PROJECTS_ROOT": str(tmp_path / "projects"), "rig_conf_get": lambda key: "", "_prompts": __import__("rigcore.common.prompts", fromlist=["x"])})
    brief = ns["worker_brief"](task, PROJECT, "", "task/x", str(shared / (task + ".md")), "", "")
    # rig-prompts-2026-10-04: DONE WHEN is the check as the ServerKit call the gate runs, not a shell line
    assert 'DONE WHEN: these calls are green:\n  run_unit_spec(app="pie-js", spec="src/__tests__/ab.test.ts")' in brief
    assert "`src/a.ts`" in brief and "`src/b.ts`" in brief and "`src/__tests__/ab.test.ts`" in brief
    assert "  2. Write ab.test.ts" in brief
    assert len(brief.split()) <= 300


def test_the_plan_is_a_record_a_later_scout_can_write_too(tmp_path):
    s = _split()
    root = _repo(tmp_path, {"big-1": BIG, "small-1": SMALL})
    res = _run(tmp_path, root, _model(GOOD), write=False)
    rec = s.plan_record(res)
    assert rec["v"] == 1 and rec["role"] == "split" and rec["status"] == "split" and rec["lane"] == "lead"
    assert [st["id"] for st in rec["stages"]] == res["stages"]
    assert rec["stages"][2]["check"].startswith("npx vitest run src/__tests__/e.test.ts")
    assert rec["stages"][0]["steps"] == GOOD["stages"][0]["steps"] and rec["attempts"] == 1
    path = s.save_plan_record(str(tmp_path / "plans"), rec)
    assert json.load(open(path, encoding="utf-8"))["task"] == "big-1"
    assert s.save_plan_record("/proc/does/not/exist", rec) == ""            # a record is never a reason to stop


def test_a_scout_reuses_the_planner_for_a_small_task_with_one_stage_and_its_own_context(tmp_path):
    """The scout (rig-bridge-2026-10-04) is the same module: `force` plans a task the size rules call small,
    `min_stages=1` lets it answer with one stage, `extra` is context its script gathered, `role` labels the record."""
    s = _split()
    root = _repo(tmp_path, {"small-1": SMALL})
    one = {"stages": [_stage("ab-only", ["src/a.ts", "src/b.ts"], ["src/__tests__/ab.test.ts"],
                             "npx vitest run src/__tests__/ab.test.ts")]}
    model = _model(one)
    res = s.run_split(str(root), PROJECT, "small-1", model, str(tmp_path / "projects"), write=False, force=True,
                      min_stages=1, extra="rg hit: src/a.ts:1 export const a", role="scout", date="2026-10-04")
    assert res["status"] == "split" and len(res["stages"]) == 1 and res["role"] == "scout"
    assert "MORE CONTEXT" in model.calls[0][1] and "rg hit: src/a.ts:1" in model.calls[0][1]
    assert s.plan_record(res)["role"] == "scout"
    # without force the same task is "small" and never reaches the model; with the default minimum, one stage means the task runs whole
    # (2026-10-31: it was a person's card)
    assert _run(tmp_path, root, _model(one), task="small-1")["status"] == "small"
    res2 = s.run_split(str(root), PROJECT, "small-1", _model(one), str(tmp_path / "projects"), force=True,
                       date="2026-10-04")
    assert res2["status"] == "whole" and "one stage" in res2["why"]


def test_the_planner_is_one_script_gathered_input_not_an_agent(tmp_path):
    """The context is gathered before the model is asked; the model gets exactly one message and no tools."""
    s = _split()
    root = _repo(tmp_path, {"big-1": BIG})
    (root / "PROJECT-MAP.md").write_text("map of the project\n", encoding="utf-8")
    ctx = s.gather_context(str(root), BIG, ["src/a.ts"], ["why"], extra="hits")
    assert set(ctx) == {"text", "reasons", "extra", "project_map", "outlines", "listing"} and "map of" in ctx["project_map"]
    assert ctx["outlines"]["src/a.ts"][0] == 1
    system, user = s.build_messages("big-1", PROJECT, ctx)
    assert "map of the project" in user and "MORE CONTEXT:\nhits" in user and "src/a.ts (1 lines)" in user


def test_the_parent_gets_one_blocked_on_line_and_a_persons_own_block_is_kept():
    s = _split()
    marked = s.mark_parent(BIG, s.blocked_line("split", ["big-1-s1-a", "big-1-s2-b"], "", "2026-10-04"))
    meta = yaml.safe_load(marked.split("---")[1])
    assert meta["blocked_on"] == "split into big-1-s1-a, big-1-s2-b (rig-autodispatch 2026-10-04)"
    assert marked.count("blocked_on:") == 1 and marked.endswith(BIG.split("---", 2)[2])
    assert s.mark_parent(marked, "again") is None
    assert s.mark_parent("no front matter", "x") is None


# ------------------------------------------------------------------------------------------ the whole thing

def test_a_dry_run_writes_nothing_and_shows_the_stages(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    head = _git(root, "rev-parse", "HEAD")
    model = _model(GOOD)
    res = _run(tmp_path, root, model, write=False)
    assert res["status"] == "split" and len(res["stages"]) == 3
    assert len(model.calls) == 1, "ONE completion"
    assert sorted(res["files"]) == sorted(["docs/TASKS/%s.md" % i for i in res["stages"]] + ["docs/TASKS/big-1.md"])
    assert _git(root, "rev-parse", "HEAD") == head and _git(root, "status", "--porcelain") == ""
    assert not (root / "docs" / "TASKS" / (res["stages"][0] + ".md")).exists()
    # what the model saw: the task, why it is large, and the outline of the files it names
    assert "src/a.ts" in model.calls[0][1] and "WHY IT IS SPLIT" in model.calls[0][1]


def test_a_plan_that_leaves_a_named_file_out_still_splits_and_says_so(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    res = _run(tmp_path, root, _model(_mut(lambda p: p["stages"].pop())), write=False)
    assert res["status"] == "split" and len(res["stages"]) == 2
    assert res["warnings"] == ["src/e.ts is named by the task but in no stage"]
    first = res["files"]["docs/TASKS/%s.md" % res["stages"][0]]
    assert "which no stage touches" in first and "src/e.ts" in first
    assert "which no stage touches" not in res["files"]["docs/TASKS/%s.md" % res["stages"][1]]
    assert "src/e.ts" in rig_notice(res)


def rig_notice(res):
    return _split().notice(res)


def test_a_split_is_committed_to_the_working_branch_with_stage_files_and_a_blocked_parent(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    res = _run(tmp_path, root, _model(GOOD), write=True)
    assert res["status"] == "split" and res["commit"]
    tasks = root / "docs" / "TASKS"
    s1, s2, s3 = [tasks / (i + ".md") for i in res["stages"]]
    assert s1.is_file() and s2.is_file() and s3.is_file()
    assert "depends_on: %s" % res["stages"][0] in s2.read_text(encoding="utf-8")
    assert "blocked_on" in (tasks / "big-1.md").read_text(encoding="utf-8")
    assert _git(root, "status", "--porcelain") == "" and _git(root, "symbolic-ref", "--short", "HEAD").strip() == "main"
    assert "split: big-1 into 3 stages" in _git(root, "log", "-1", "--format=%s")
    assert set(_git(root, "show", "--name-only", "--format=", "HEAD").split()) == {
        "docs/TASKS/big-1.md", "docs/TASKS/%s.md" % res["stages"][0], "docs/TASKS/%s.md" % res["stages"][1],
        "docs/TASKS/%s.md" % res["stages"][2]}
    # the scratch worktree is gone, and a second look says "already split" without asking the model again
    assert _git(root, "worktree", "list").count("\n") == 1
    again = _model(GOOD)
    assert _run(tmp_path, root, again, write=True)["status"] == "has-stages" and again.calls == []
    for rel in (s1, s2, s3):                       # every stage is itself under the limits
        meta = yaml.safe_load(rel.read_text(encoding="utf-8").split("---")[1])
        assert len(meta["files"].split(", ")) <= 3 and meta["check"]


def test_a_small_task_is_never_sent_to_the_model(tmp_path):
    root = _repo(tmp_path, {"small-1": SMALL})
    model = _model(GOOD)
    assert _run(tmp_path, root, model, write=True, task="small-1")["status"] == "small"
    assert model.calls == []


@pytest.mark.parametrize("name,answer", [
    ("not json", "I think you should do it in three parts."),
    ("a nonexistent file", _mut(lambda p: p["stages"][0]["files"].__setitem__(0, "src/ghost.ts"))),
    ("an unrunnable check", _mut(lambda p: p["stages"][1].update(check="make test"))),
    ("four files in a stage", _mut(lambda p: p["stages"][0]["files"].extend(["src/c.ts", "src/d.ts"]))),
])
def test_any_doubt_marks_the_task_for_a_person_and_writes_no_stage(tmp_path, name, answer):
    root = _repo(tmp_path, {"big-1": BIG})
    res = _run(tmp_path, root, _model(answer), write=True)
    assert res["status"] == "person" and res["why"], name
    parent = (root / "docs" / "TASKS" / "big-1.md").read_text(encoding="utf-8")
    assert "blocked_on: " in parent and "wants a split by a person" in parent
    assert sorted(os.listdir(str(root / "docs" / "TASKS"))) == ["big-1.md"], "no stage file on a doubtful split"
    assert _git(root, "status", "--porcelain") == ""


def test_a_refused_plan_is_redone_once_with_the_refusal_handed_back(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    bad = _mut(lambda p: p["stages"][0]["files"].extend(["src/c.ts", "src/d.ts"]))
    answers = [bad, GOOD]
    asked = []

    def complete(system, user):
        asked.append(user)
        return "```json\n%s\n```" % json.dumps(answers.pop(0))
    res = _run(tmp_path, root, complete, write=False)
    assert res["status"] == "split" and res["attempts"] == 2 and len(asked) == 2
    assert "REFUSED BY THE RULES" in asked[1] and "touches 5 files" in asked[1]
    assert "REFUSED" not in asked[0]


def test_three_refused_plans_in_a_row_are_doubt_and_go_to_a_person(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    bad = _mut(lambda p: p["stages"][0]["files"].extend(["src/c.ts", "src/d.ts"]))
    model = _model(bad)
    res = _run(tmp_path, root, model, write=True)
    assert res["status"] == "person" and res["attempts"] == 3 and len(model.calls) == 3
    assert "touches 5 files" in res["why"]


def test_a_model_that_cannot_be_asked_leaves_the_task_alone(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})

    def down(system, user):
        raise RuntimeError("gateway 503")
    res = _run(tmp_path, root, down, write=True)
    assert res["status"] == "unavailable" and "503" in res["why"]
    assert (root / "docs" / "TASKS" / "big-1.md").read_text(encoding="utf-8") == BIG


def test_a_parent_with_uncommitted_edits_is_not_overwritten(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    (root / "docs" / "TASKS" / "big-1.md").write_text(BIG + "\nmy own note\n", encoding="utf-8")
    res = _run(tmp_path, root, _model(GOOD), write=True)
    assert res["status"] == "failed" and "uncommitted" in res["why"]
    assert (root / "docs" / "TASKS" / "big-1.md").read_text(encoding="utf-8").endswith("my own note\n")
    assert sorted(os.listdir(str(root / "docs" / "TASKS"))) == ["big-1.md"]


def test_a_checkout_on_a_room_branch_is_not_written(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    _git(root, "checkout", "-q", "-b", "task/some-room")
    res = _run(tmp_path, root, _model(GOOD), write=True)
    assert res["status"] == "failed" and "working branch" in res["why"]


def test_a_person_marked_parent_is_refused_by_the_scheduler(tmp_path, autodispatch):
    root = _repo(tmp_path, {"big-1": BIG})
    _run(tmp_path, root, _model("no json"), write=True)
    fields, _text = autodispatch.front_matter(str(root / "docs" / "TASKS" / "big-1.md"))
    assert "wants a split by a person" in fields["blocked_on"]


# ------------------------------------------------------------------------------------------ the call site

def _ad(tmp_path, env=None):
    projects = tmp_path / "projects"
    panel = tmp_path / "panel-state"
    panel.mkdir(exist_ok=True)
    # these tests are about the splitter alone; the scout that runs before it has its own file (test_scout.py)
    full = {"PROJECTS_ROOT": str(projects), "PANEL_STATE": str(panel), "AUTODISPATCH_SCOUT": "off"}
    full.update(env or {})
    ad = conftest.load_autodispatch(tmp_path, env=full)
    # a host script's own sys.path.insert may have loaded an installed rigcore without `split`: use this checkout's
    ad.rig_split = _split()
    ad.SPLIT_KEY_FILE = str(tmp_path / "no-key")
    return ad


def _candidates(*tasks):
    return [((i,), PROJECT, {"id": t, "severity": "major"}) for i, t in enumerate(tasks)]


def test_the_scheduler_splits_a_large_task_and_dispatches_the_next_small_one(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG, "small-1": SMALL})
    ad = _ad(tmp_path)
    model = _model(GOOD)
    ad.split_complete_for = lambda task: model
    told = []
    ad.tell = lambda text, **kw: told.append((text, kw)) or True
    state = {}
    picked = ad.pick_after_split(_candidates("big-1", "small-1"), state, True)
    assert picked[2]["id"] == "small-1", "the large task is not dispatched as it is"
    assert len(model.calls) == 1
    assert state["split"]["big-1"]["status"] == "split" and len(state["split"]["big-1"]["stages"]) == 3
    assert any(n.startswith("big-1-s") for n in os.listdir(str(root / "docs" / "TASKS")))
    assert len(told) == 1 and "split" in told[0][0] and "big-1-s1" in told[0][0]
    record = json.load(open(state["split"]["big-1"]["record"], encoding="utf-8"))
    assert record["role"] == "split" and len(record["stages"]) == 3 and record["status"] == "split"
    assert state["split"]["big-1"]["record"].endswith("plans/big-1.plan.json")


def test_a_doubtful_split_tells_a_person_urgently(tmp_path, monkeypatch):
    _repo(tmp_path, {"big-1": BIG})
    ad = _ad(tmp_path)
    # `lifecycle.who_fixes` off; on, an unreadable plan is the planner's and retried (test_who_fixes_a_hold_2026_11_04)
    monkeypatch.setattr(ad.pick_after_split.__globals__["_parked"], "fixes_on", lambda: False)
    ad.split_complete_for = lambda task: _model("nonsense")
    told = []
    ad.tell = lambda text, **kw: told.append((text, kw)) or True
    state = {}
    assert ad.pick_after_split(_candidates("big-1"), state, True) is None
    assert state["split"]["big-1"]["status"] == "person"
    assert "wants a split by a person" in told[0][0] and told[0][1]["urgent"] is True


def test_a_dry_run_asks_no_model_and_says_what_it_would_do(tmp_path, capsys):
    _repo(tmp_path, {"big-1": BIG, "small-1": SMALL})
    ad = _ad(tmp_path)

    def boom(task):
        raise AssertionError("a dry run must not call the model")
    ad.split_complete_for = boom
    state = {}
    assert ad.pick_after_split(_candidates("big-1", "small-1"), state, False)[2]["id"] == "small-1"
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "big-1" in out and "split" in out
    assert state.get("split", {}) == {}


def test_only_one_model_call_per_tick_and_a_failed_split_waits_before_retrying(tmp_path):
    _repo(tmp_path, {"big-1": BIG, "big-2": BIG.replace("big-1", "big-2")})
    ad = _ad(tmp_path)
    model = _model(RuntimeError)

    def down(system, user):
        model.calls.append(1)
        raise RuntimeError("503")
    ad.split_complete_for = lambda task: down
    ad.tell = lambda text, **kw: True
    state = {}
    assert ad.pick_after_split(_candidates("big-1", "big-2"), state, True) is None
    assert len(model.calls) == 1, "one completion per tick"
    assert state["split"]["big-1"]["status"] == "unavailable" and "big-2" not in state["split"]
    assert ad.pick_after_split(_candidates("big-1"), state, True) is None
    assert len(model.calls) == 1, "inside the retry window the model is not asked again"


def test_split_off_or_missing_changes_nothing(tmp_path):
    _repo(tmp_path, {"big-1": BIG})
    cands = _candidates("big-1")
    ad = _ad(tmp_path, env={"AUTODISPATCH_SPLIT": "off"})
    assert ad.pick_after_split(cands, {}, True) is cands[0]
    ad = _ad(tmp_path)
    ad.rig_split = None
    assert ad.pick_after_split(cands, {}, True) is cands[0]


def test_a_task_that_already_has_stages_or_no_file_is_dispatched_as_it_is(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG, "big-1-s1-first": SMALL.replace("small-1", "big-1-s1-first")})
    ad = _ad(tmp_path)
    ad.split_complete_for = lambda task: (_ for _ in ()).throw(AssertionError("no model call expected"))
    cands = _candidates("big-1", "ghost")
    assert ad.pick_after_split(cands, {}, True) is cands[0]
    assert ad.pick_after_split(cands[1:], {}, True) is cands[1]
    assert root.is_dir()


def test_the_split_dry_cli_prints_the_stage_files_and_writes_nothing(tmp_path, capsys):
    root = _repo(tmp_path, {"big-1": BIG})
    ad = _ad(tmp_path)
    ad.split_complete_for = lambda task: _model(GOOD)
    assert ad.split_dry_run(PROJECT, "big-1") == 0
    out = capsys.readouterr().out
    assert "status: split" in out and "=== docs/TASKS/big-1-s1-ab-pair.md" in out and "check: npx vitest run" in out
    assert sorted(os.listdir(str(root / "docs" / "TASKS"))) == ["big-1.md"]


def test_a_stale_index_lock_is_cleared_and_a_fresh_one_is_kept(tmp_path):
    """kontrl's split failed every 6 h for a week on an empty `.git/index.lock` a killed git left (2026-10-04)."""
    split = _split()
    (tmp_path / ".git").mkdir()
    lock = tmp_path / ".git" / "index.lock"
    lock.write_text("")
    split._clear_stale_index_lock(str(tmp_path))
    assert lock.exists(), "a lock younger than the bound may belong to a running git"
    old = os.path.getmtime(str(lock)) - split.STALE_INDEX_LOCK_S - 5
    os.utime(str(lock), (old, old))
    split._clear_stale_index_lock(str(tmp_path))
    assert not lock.exists()


def test_a_check_the_rig_cannot_run_is_the_rigs_gap_not_a_split_for_a_person(tmp_path):
    """sk-run refuses the tests verb (php artisan) for a component: every stage's check is refused for the same reason, so the split
    says so (status `rig_gap`, naming verb and kind) and writes nothing - never `wants a split by a person`."""
    root = _repo(tmp_path, {"big-1": BIG})

    def e2e(plan):
        for st in plan["stages"]:
            st["check"] = "php artisan test tests/Feature/ATest.php"
    res = _run(tmp_path, root, _model(_mut(e2e)), write=True)
    assert res["status"] == "rig_gap" and res["gap"]["verb"] == "tests" and res["gap"]["kind"] == "component"
    assert res["why"] == "the rig cannot run tests for component %s yet" % PROJECT
    assert "blocked_on" not in (root / "docs" / "TASKS" / "big-1.md").read_text(encoding="utf-8")
    assert "rig gap" in _split().notice(res) and "wants a split by a person" not in _split().notice(res)
    assert _git(root, "status", "--porcelain") == ""


def test_a_rig_gap_is_open_only_while_the_verb_is_refused():
    from rigcore.common import measure
    gap = measure.gap_of("php artisan test tests/Feature/ATest.php", PROJECT)
    assert gap and measure.is_rig_gap("verb_refused") and not measure.is_rig_gap("no_runner")
    assert measure.gap_open(gap) and not measure.gap_open(dict(gap, verb="unit"))


# ------------------------------------------------------------------------------------------ unreadable answers (2026-10-12)
# kontrl-e2e-61 and kontrl-ts-16e were parked "wants a split by a person: the answer ..." after ONE unreadable answer: the
# spend log showed the model stopping at the 5000-token limit in the middle of the JSON.

PLAN_JSON = json.dumps(GOOD)
BAD_ANSWERS = {
    "fenced": "```json\n%s\n```" % PLAN_JSON,
    "fenced without a language": "```\n%s\n```" % PLAN_JSON,
    "prose before and after": "Sure, here is the plan:\n%s\nLet me know if {anything} needs changing." % PLAN_JSON,
    "braces in the prose before": "I will use the {stages} shape.\n%s" % PLAN_JSON,
    "two fences, the plan in the second": "First {an: idea}\n```json\n%s\n```" % PLAN_JSON,
    "a wrapper object first": json.dumps({"answer": "ok", "plan": GOOD}) + "\n" + PLAN_JSON,
}


@pytest.mark.parametrize("name", sorted(BAD_ANSWERS))
def test_parse_plan_finds_the_plan_in_a_recorded_answer(name):
    plan, why = _split().parse_plan(BAD_ANSWERS[name])
    assert plan is not None and plan["stages"][0]["slug"] == "ab-pair", (name, why)


def test_parse_plan_words_a_cut_off_answer_as_such():
    s = _split()
    cut = PLAN_JSON[:len(PLAN_JSON) // 2]
    plan, why = s.parse_plan(cut)
    assert plan is None and "cut off" in why
    plan, why = s.parse_plan("```json\n" + PLAN_JSON, finish="length")          # complete text: the plan is there, use it
    assert plan is not None
    plan, why = s.parse_plan('{"stages": [{"slug": "a"} {"slug": "b"}]}')       # a real syntax error in the middle
    assert plan is None and "not valid JSON" in why
    assert s.parse_plan("no braces at all")[1] == "the answer holds no JSON object"


def _answers(*items):
    asked = []
    queue = list(items)

    def complete(system, user):
        asked.append(user)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
    complete.asked = asked
    return complete


def test_a_fenced_answer_splits_on_the_first_ask(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    model = _answers("```json\n%s\n```\nHope that helps {}." % PLAN_JSON)
    res = _run(tmp_path, root, model, write=False)
    assert res["status"] == "split" and len(model.asked) == 1


def test_a_cut_off_answer_is_asked_again_short_with_the_schema(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    model = _answers(PLAN_JSON[:300], PLAN_JSON)
    res = _run(tmp_path, root, model, write=False)
    assert res["status"] == "split" and res["attempts"] == 2 and len(model.asked) == 2
    assert "COULD NOT BE READ" in model.asked[1] and "cut off" in model.asked[1]
    assert "JSON only" in model.asked[1] and '"stages"' in model.asked[1] and "Keep it short" in model.asked[1]
    assert "COULD NOT BE READ" not in model.asked[0]


def test_after_two_unreadable_answers_the_other_lane_is_asked(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    first, other = _answers("prose only", "{broken"), _answers(PLAN_JSON)
    res = _split().run_split(str(root), PROJECT, "big-1", first, str(tmp_path / "projects"), write=False,
                             date="2026-10-04", complete_alt=other)
    assert res["status"] == "split" and res["attempts"] == 3
    assert len(first.asked) == 2 and len(other.asked) == 1


def test_a_task_is_parked_only_after_the_attempts_and_the_mark_names_them(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    first, other = _answers("prose only", PLAN_JSON[:200]), _answers(RuntimeError("gateway 503"))
    res = _split().run_split(str(root), PROJECT, "big-1", first, str(tmp_path / "projects"), write=True,
                             date="2026-10-04", complete_alt=other)
    assert res["status"] == "person"
    assert "no usable plan after 3 attempts" in res["why"]
    assert "1: the answer holds no JSON object" in res["why"] and "2: the answer was cut off" in res["why"]
    assert "3: the other lane did not answer" in res["why"]
    parent = (root / "docs" / "TASKS" / "big-1.md").read_text(encoding="utf-8")
    assert "wants a split by a person: no usable plan after 3 attempts" in parent
    assert not _split().is_parse_park("wants a split by a person: no usable plan after 3 attempts (...)")


def test_a_rule_refusal_gets_two_redos_and_never_the_other_lane(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    bad = json.dumps(_mut(lambda p: p["stages"][0]["files"].extend(["src/c.ts", "src/d.ts"])))
    first, other = _answers(bad, bad, bad), _answers(PLAN_JSON)
    res = _split().run_split(str(root), PROJECT, "big-1", first, str(tmp_path / "projects"), write=False,
                             date="2026-10-04", complete_alt=other)
    assert res["status"] == "person" and res["attempts"] == 3 and len(first.asked) == 3 and other.asked == []


OLD_MARK = BIG.replace("generated_by: test\n", "generated_by: test\nblocked_on: \"wants a split by a person: the answer "
                       "is not valid JSON (Expecting ',' delimiter: line 1 column 821 (char 820)) (rig-autodispatch 2026-10-11)\"\n")


def test_an_old_parse_failure_mark_is_lifted_and_another_reason_is_not(tmp_path):
    s = _split()
    assert s.is_parse_park("wants a split by a person: the answer holds no JSON object (rig-autodispatch 2026-10-11)")
    assert not s.is_parse_park("wants a split by a person: stage 1 touches 5 files")
    assert not s.is_parse_park("needs a person: x")
    root = _repo(tmp_path, {"big-1": OLD_MARK, "big-2": BIG.replace("big-1", "big-2").replace(
        "generated_by: test\n", "generated_by: test\nblocked_on: waiting for the owner\n")})
    sha, why = s.unpark(str(root), "big-1", str(tmp_path / "projects"))
    assert sha and not why
    assert "blocked_on" not in (root / "docs" / "TASKS" / "big-1.md").read_text(encoding="utf-8")
    assert _git(root, "status", "--porcelain") == ""
    sha, why = s.unpark(str(root), "big-2", str(tmp_path / "projects"))
    assert not sha and "unreadable" in why
    assert "waiting for the owner" in (root / "docs" / "TASKS" / "big-2.md").read_text(encoding="utf-8")


def test_the_scheduler_has_the_other_lane_and_reads_an_old_mark(tmp_path):
    root = _repo(tmp_path, {"big-1": OLD_MARK})
    ad = _ad(tmp_path)
    fields, _t = ad.front_matter(str(root / "docs" / "TASKS" / "big-1.md"))
    assert ad.rig_split.is_parse_park(fields["blocked_on"])
    assert callable(ad.split_alt_complete_for("big-1"))


def _spec_plan(files, new, steps):
    plan = copy.deepcopy(GOOD)
    plan["stages"][0].update(files=files, new_files=new, steps=steps)
    return plan


def test_a_check_spec_that_exists_on_the_base_is_refused_unless_the_stage_fixes_it_red():
    # 2026-10-26: a stage measured by a test that exists passes on the base before any work (`taskready.check_on_base`, the dispatcher's
    # `check_green_on_base`); only a stage that fixes that test, red on the base now, says so with `check_expect: red`
    plan = _spec_plan(["src/a.ts", "src/b.ts"], [], ["do it"])
    plan["stages"][0]["check"] = "npx vitest run src/a.ts"
    assert [p for p in _problems(plan) if "its check runs" in p] == [
        "stage 1: its check runs src/a.ts, which already exists on the base - it passes before the stage and proves nothing; "
        "put a NEW spec file in new_files and make the check run that"]
    plan["stages"][0]["check_expect"] = "red"
    assert not [p for p in _problems(plan) if "its check runs" in p or "check_expect" in p]
    plan["stages"][0]["check_expect"] = "runs"
    assert [p for p in _problems(plan) if "check_expect may only be" in p]


def test_a_check_spec_missing_from_the_base_and_listed_in_files_is_refused():
    plan = _spec_plan(["src/a.ts", "src/__tests__/ab.test.ts"], [], ["do it"])
    problems = _problems(plan)
    assert any("src/__tests__/ab.test.ts, which does not exist; list it in new_files and add a step that writes it" in p
               for p in problems), problems


def test_a_new_spec_with_a_step_that_names_it_passes():
    plan = _spec_plan(["src/a.ts", "src/b.ts"], ["src/__tests__/ab.test.ts"], ["Write ab.test.ts"])
    assert _problems(plan) == []


def test_a_new_spec_no_step_names_is_refused():
    plan = _spec_plan(["src/a.ts", "src/b.ts"], ["src/__tests__/ab.test.ts"], ["edit a.ts"])
    assert any("its check runs src/__tests__/ab.test.ts" in p and "no step writes" in p for p in _problems(plan))
