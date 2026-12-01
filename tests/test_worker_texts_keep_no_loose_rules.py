"""rig-prompts-2026-10-04-the-worker-texts-keep-five-loose-rules.

The worker prefix held five rules a weak model had to choose between: the skill told the room to size and split
the task itself (rule 28; `split.py` does it, and a stage file a room writes is dispatched as a new task), rule 46
said "If you have `submit_task_outcome_v1`", three language rules sat in one prefix (skill, suffix, brief), and
the brief's FILES line read "note anything else in the task file; do not edit it".
"""
import io
import json
import os
import re
import types

import yaml

import conftest

ROOT = conftest.REPO_ROOT
TEMPLATE = os.path.join(ROOT, "devtools-stacks", "oh-skills", "01-workspace.md.tmpl")
SUFFIX = os.path.join(ROOT, "devtools-stacks", "etc-openhands", "worker-suffix.md")
PROFILES = os.path.join(ROOT, "devtools-stacks", "etc-openhands", "worker-tool-profiles.json")
NAMES = ["WORKER_TOOL_PROFILES", "CANVAS_SKILLS_DIR", "CONTAINER_SKILLS_DIR", "BRIEF_SKILLS_MAX",
         "BRIEF_SKILLS_CHARS", "WORKER_BRIEF", "WORKER_STEPS_FIRST", "WORKER_STEPS_DEFAULT",
         "WORKER_STEPS_LAST", "worker_profiles", "task_front", "brief_skills",
         "_brief_list", "worker_brief", "own_checkout", "brief_language"]


def _read(path):
    return io.open(path, encoding="utf-8").read()


def _rules():
    return dict(re.findall(r"^(\d+)\. (.+)$", _read(TEMPLATE), re.M))


def _brief(tmp_path):
    os.environ["WORKER_TOOL_PROFILES"] = PROFILES
    os.environ["CANVAS_SKILLS_DIR"] = str(tmp_path / "skills")
    ns = conftest.load_symbols_from_script(
        conftest.REVIEW_SERVER_PATH, NAMES,
        {"os": os, "io": io, "json": json, "re": re, "yaml": yaml, "_taskfile": __import__("rigcore.common.taskfile", fromlist=["x"]), "_fs": __import__("rigcore.common.filestore", fromlist=["x"]), "NEWLINE": "\n",
         "PROJECTS_ROOT": str(tmp_path / "projects"), "rig_conf_get": lambda key: "uk",
         "_settings": types.SimpleNamespace(rig_conf_get=lambda key: "uk"),
         "_prompts": __import__("rigcore.common.prompts", fromlist=["x"])})
    tasks = tmp_path / "projects" / "vicus" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    (tasks / "t.md").write_text("---\nacceptance: y\nfiles: a.php\n---\n# T\n", encoding="utf-8")
    return ns["worker_brief"]("t", "vicus", "", "b", str(tasks / "t.md"), "worker-app", "") + ns["brief_language"]()


def test_the_skill_does_not_split_tasks_and_calls_the_outcome_tool_without_an_if():
    text = _read(TEMPLATE)
    assert "stage" not in text.lower()
    outcome = [r for r in _rules().values() if "submit_task_outcome" in r]
    assert len(outcome) == 1 and outcome[0].startswith("Call `submit_task_outcome_v2` once, as your last action")
    assert not re.search(r"\bIf you have\b", text)


def test_only_the_brief_carries_a_language_rule(tmp_path):
    text, suffix = _read(TEMPLATE), _read(SUFFIX)
    assert "language" not in text.lower()
    assert "language" not in suffix.lower() and "DEFAULT_LANG_CLAUSE" not in suffix
    assert suffix.strip() == ("## Operator rules\n\n`01-workspace` comes from the operator of this machine, not from "
                              "a repository. It binds like this message.")
    brief = _brief(tmp_path)
    assert brief.count("LANGUAGE:") == 1 and "language of the request" not in brief


def test_the_files_line_says_where_a_needed_file_goes_and_nothing_asks_for_a_new_task_file(tmp_path):
    brief = _brief(tmp_path)
    assert ("FILES you may change: `a.php`. Need another file? Write its path and why under `## Out of scope` in "
            "the task file. Leave that file alone.") in brief
    assert "new task file" not in brief and "becomes a new task" not in brief


def test_the_plan_and_git_rules_name_the_plan_path_and_the_undo():
    rules = _rules()
    # the skill names where the code says the plan goes (`prompts.PLAN_DIR`): the room is told one place, never a root file
    from rigcore.common.prompts import PLAN_DIR
    assert any(r.startswith("Keep your plan in `%s/PLAN-<task>.md`. Never create files at the project root." % PLAN_DIR)
               for r in rules.values())
    assert any("`git show HEAD:<path> > <path>`" in r and "`rm <path>`" in r for r in rules.values())
