"""rig-skills-2026-10-03-the-workspace-skill-and-brief-are-essays (s2) and
rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window (s1, s2): the worker brief is structured
and short, and a worker room's tools are chosen from its project's stack.

The functions are sliced out of the real review-server with `ast` (conftest.load_symbols_from_script), so
importing the whole panel and its network side effects is not needed.
"""
import io
import json
import os
import re
import types

import yaml

import conftest

ROOT = conftest.REPO_ROOT
PROFILES = os.path.join(ROOT, "devtools-stacks", "etc-openhands", "worker-tool-profiles.json")
SERVERKIT = os.path.join(ROOT, "devtools-stacks", "serverkit-mcp", "server.py")
SKILLS = os.path.join(ROOT, "devtools-stacks", "openhands-canvas", "skills")
NAMES = ["WORKER_TOOL_PROFILES", "CANVAS_SKILLS_DIR", "CONTAINER_SKILLS_DIR", "BRIEF_SKILLS_MAX",
         "BRIEF_SKILLS_CHARS", "WORKER_BRIEF", "WORKER_STEPS_FIRST", "WORKER_STEPS_DEFAULT",
         "WORKER_STEPS_LAST", "worker_profiles", "task_front", "brief_skills",
         "_brief_list", "worker_brief", "own_checkout", "brief_language"]
ACCEPTANCE = ("`npm test` prints 412 passed and 0 failed, the three wrapper suites pass with their literal maps "
              "updated, and the overlay emits `pie-path` instead of `pie-crop` in all three examples")


def _load(tmp_path, lang=""):
    os.environ["WORKER_TOOL_PROFILES"] = PROFILES
    os.environ["CANVAS_SKILLS_DIR"] = str(tmp_path / "skills")
    ns = conftest.load_symbols_from_script(
        conftest.REVIEW_SERVER_PATH, NAMES,
        {"os": os, "io": io, "json": json, "re": re, "yaml": yaml, "_taskfile": __import__("rigcore.common.taskfile", fromlist=["x"]), "_fs": __import__("rigcore.common.filestore", fromlist=["x"]), "NEWLINE": "\n",
         "PROJECTS_ROOT": str(tmp_path / "projects"), "rig_conf_get": lambda key: lang,
         "_settings": types.SimpleNamespace(rig_conf_get=lambda key: lang),
         "_prompts": __import__("rigcore.common.prompts", fromlist=["x"])})
    return ns


def _task(tmp_path, project, task, front, body="# The path overlay deserves its own event\n\nBody.\n",
          in_branch=True, cid="8e3e47c9-aaaa"):
    leaf = project.rsplit("/", 1)[-1]
    shared = tmp_path / "projects" / project / "docs" / "TASKS"
    shared.mkdir(parents=True, exist_ok=True)
    text = "---\n" + yaml.safe_dump(front, allow_unicode=True) + "---\n" + body
    (shared / (task + ".md")).write_text(text, encoding="utf-8")
    mine = tmp_path / "projects" / ".worktrees" / cid / leaf / "docs" / "TASKS"
    if in_branch:
        mine.mkdir(parents=True, exist_ok=True)
        (mine / (task + ".md")).write_text(text, encoding="utf-8")
    return str(shared / (task + ".md")), "/workspace/.worktrees/%s/%s" % (cid, leaf)


def test_the_brief_has_the_six_parts_in_order_and_fits_300_words(tmp_path):
    ns = _load(tmp_path, lang="uk")
    path, workdir = _task(tmp_path, "components/pie-js", "pie-js-04-pie-path-event", {"acceptance": ACCEPTANCE})
    brief = ns["worker_brief"]("pie-js-04-pie-path-event", "components/pie-js", workdir, "task/pie-js-04",
                               path, "worker-lib", "") + ns["brief_language"]()
    heads = [line.split()[0] for line in brief.splitlines() if re.match(r"^[A-Z]{4,}", line)]
    assert heads == ["TASK", "TASK", "WORKDIR", "FILES", "DONE", "STEPS:", "RULES", "FINISH:", "LANGUAGE:"]
    # a library room (worker-lib) also carries the one consumers sentence
    assert len(brief.split()) <= 300 + len(ns["worker_brief"].__globals__["_prompts"].CONSUMERS_RULE_PENDING.split()), len(brief.split())
    assert "The path overlay deserves its own event" in brief
    assert "worktree/ref `8e3e47c9`" in brief and "app `pie-js`" in brief
    assert 'DONE WHEN: this is true: "%s".' % ACCEPTANCE in brief
    assert brief.count("30 steps") == 1 and "## Need more information" in brief
    assert "submit_task_outcome_v2" in brief and "Потрібно більше даних" in brief
    assert "not in your branch" not in brief


def test_a_check_line_is_done_when_and_files_and_steps_come_from_the_task(tmp_path):
    ns = _load(tmp_path)
    front = {"acceptance": "x", "check": "npx vitest run src/__tests__/path.test.ts && npm run typecheck",
             "files": ["src/a.ts", "src/b.ts"], "steps": ["Add the event name.", "Emit it from paintPath()."]}
    path, workdir = _task(tmp_path, "components/pie-js", "pie-js-04", front)
    brief = ns["worker_brief"]("pie-js-04", "components/pie-js", workdir, "b", path, "worker-lib", "")
    # rig-prompts-2026-10-04 (R1): the check as the ServerKit calls the gate runs, with app and worktree
    assert ("DONE WHEN: these calls are green:\n"
            '  run_unit_spec(app="pie-js", spec="src/__tests__/path.test.ts", worktree="8e3e47c9")\n'
            '  run_npm_script(app="pie-js", script="typecheck", worktree="8e3e47c9")\n') in brief
    assert "You have no" not in brief                     # the lib profile carries both runners
    assert "FILES you may change: `src/a.ts`, `src/b.ts`. Need another file?" in brief
    assert "  2. Add the event name.\n  3. Emit it from paintPath().\n  4. Run `validate_code`" in brief
    assert ns["brief_language"]() == ""


def test_a_task_file_not_yet_in_the_branch_is_read_from_the_shared_checkout(tmp_path):
    ns = _load(tmp_path)
    path, workdir = _task(tmp_path, "vicus", "vicus-prod-47", {"acceptance": "y"}, in_branch=False)
    brief = ns["worker_brief"]("vicus-prod-47", "vicus", workdir, "b", path, "worker-app", "")
    assert "TASK FILE  /workspace/vicus/docs/TASKS/vicus-prod-47.md" in brief
    assert "keep your notes in `%s/docs/TASKS/vicus-prod-47.md`" % workdir in brief


def test_the_brief_is_byte_stable(tmp_path):
    ns = _load(tmp_path)
    path, workdir = _task(tmp_path, "vicus", "vicus-prod-47", {"acceptance": "y"})
    one = ns["worker_brief"]("vicus-prod-47", "vicus", workdir, "b", path, "worker-app", "")
    two = ns["worker_brief"]("vicus-prod-47", "vicus", workdir, "b", path, "worker-app", "")
    assert one == two
    assert not re.search(r"\d\d:\d\d|20\d\d-\d\d-\d\d", one)


def test_skills_are_inlined_up_to_the_cap_and_otherwise_named(tmp_path):
    ns = _load(tmp_path)
    for name, size in (("small", 900), ("big", 5000), ("third", 10)):
        folder = tmp_path / "skills" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text("---\nname: %s\n---\n%s\n" % (name, "w" * size), encoding="utf-8")
    path, workdir = _task(tmp_path, "vicus", "t", {"acceptance": "y", "skills": ["small", "big", "third"]})
    brief = ns["worker_brief"]("t", "vicus", workdir, "b", path, "worker-app", "")
    assert "SKILL small\n" + "w" * 900 in brief
    assert "SKILL big: read `/home/openhands/.openhands/skills/big/SKILL.md`" in brief
    assert "third" not in brief.split("FINISH:")[1]                  # at most two
    assert "name: small" not in brief                                 # front matter stripped


def test_the_site_profile_brings_its_own_skills(tmp_path):
    ns = _load(tmp_path)
    folder = tmp_path / "skills" / "ws-sites"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("Open dev sites over http.\n", encoding="utf-8")
    path, workdir = _task(tmp_path, "vicus", "t", {"acceptance": "y"})
    brief = ns["worker_brief"]("t", "vicus", workdir, "b", path, "worker-site", "")
    assert "SKILL ws-sites\nOpen dev sites over http." in brief


def test_the_tool_profile_follows_the_stack_and_the_task_can_override_it(tmp_path):
    from rigcore.dispatch import profile_for                       # the one choice, for the panel's rooms and the bridge's
    table = json.load(io.open(PROFILES, encoding="utf-8"))
    pick = lambda project, shape, served, meta, tab: profile_for("task", project, meta, shape=shape, served=served, table=tab)[0]
    assert pick("libs/@foundation", ("js",), (), {}, table) == "worker-lib"
    assert pick("components/pie-js", ("js", "deploy"), ("pie-js-demo",), {}, table) == "worker-lib"
    assert pick("kontrl", ("php", "js", "e2e"), ("kontrl",), {}, table) == "worker-app"
    assert pick("kontrl", ("php", "js", "e2e"), ("kontrl",), {"tools": "site"}, table) == "worker-site"
    assert pick("kontrl", ("php",), ("kontrl",), {"tools": "default"}, table) == "default"   # asked for the old full profile
    assert pick("free-llm", (), (), {}, table) == "default"
    assert pick("piaro-online", ("php", "js"), (), {}, table) == "default"   # not served: the old choice
    assert pick("kontrl", ("php",), ("kontrl",), {}, {}) == "default"         # not installed: the old choice
    assert pick("libs/x", ("js",), (), {}, {}) == "frontend"                  # a library with no worker table: the old choice
    assert profile_for("reviewer", table=table)[0] == "reviewer" and profile_for("resolver", table=table)[0] == "resolver"


def test_the_profiles_name_only_tools_that_exist():
    import ast
    table = json.load(io.open(PROFILES, encoding="utf-8"))
    tree = ast.parse(io.open(SERVERKIT, encoding="utf-8").read())
    real = {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")}
    tool_sets = {"terminal", "file_editor", "task_tool_set", "browser_tool_set", "task_tracker"}
    seen_profiles, seen_servers = set(), set()
    for key, row in table["profiles"].items():
        assert set(row["serverkit"]) <= real, set(row["serverkit"]) - real
        assert set(row["tools"]) <= tool_sets
        assert "task_tracker" not in row["tools"]          # the plan file is the tracker the rig reads
        assert row["canvas_profile"].startswith("worker-") and row["mcp_server"].startswith("serverkit-")
        seen_profiles.add(row["canvas_profile"])
        seen_servers.add(row["mcp_server"])
    assert len(seen_profiles) == len(seen_servers) == len(table["profiles"])
    assert {"validate_code", "install_deps", "run_npm_script"} <= set(table["profiles"]["lib"]["serverkit"])


def test_no_keyword_triggered_skill_is_kept_for_workers():
    table = json.load(io.open(PROFILES, encoding="utf-8"))
    assert "01-workspace" in table["keep_skills"]
    for name in table["keep_skills"]:
        path = os.path.join(SKILLS, name, "SKILL.md")
        if os.path.isfile(path):
            assert "triggers:" not in io.open(path, encoding="utf-8").read(), name


def test_serverkit_lists_only_the_tools_the_url_asks_for():
    wanted = conftest.load_symbols_from_script(SERVERKIT, ["_tools_wanted"])["_tools_wanted"]
    assert wanted("") is None and wanted("other=1") is None
    assert wanted("tools=run_tests,lint_code") == {"run_tests", "lint_code"}
    assert wanted("tools=run_tests%2Clint_code&tools=app_logs") == {"run_tests", "lint_code", "app_logs"}


def test_the_brief_shows_the_scouts_assumptions_and_says_red_is_expected_in_stage_0(tmp_path):
    ns = _load(tmp_path)
    front = {"acceptance": "x", "check": "npx vitest run src/__tests__/a.spec.js", "check_expect": "runs",
             "assumptions": ["Which tariff? -> the free one", "Old price list? -> no, the new one"]}
    path, workdir = _task(tmp_path, "components/pie-js", "pie-js-04", front)
    brief = ns["worker_brief"]("pie-js-04", "components/pie-js", workdir, "b", path, "worker-lib", "")
    assert ("ASSUMPTIONS (decided for you; work to them, do not ask; the task file wins if it says otherwise): "
            "Which tariff? -> the free one; Old price list? -> no, the new one") in brief
    assert "This check is red BY DESIGN" in brief and "green" not in brief.split("STEPS:")[0].split("DONE WHEN")[1]
    plain = ns["worker_brief"]("pie-js-04", "components/pie-js", workdir, "b",
                               _task(tmp_path, "components/pie-js", "pie-js-05", {"acceptance": "x"})[0],
                               "worker-lib", "")
    assert "ASSUMPTIONS" not in plain and "BY DESIGN" not in plain
