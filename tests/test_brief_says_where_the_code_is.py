"""docs/research/2026-10-23-room-productivity.md: a worker brief carries a WHERE block - the lines where the names its plan, steps
and task file talk about are defined in the room's own tree, from `code-index locate` (`rigcore.common.codewhere`).

Measured on 43 task rooms of 5 days: 1031 of 2113 searches looked for a name the brief had already named; `code-index` was called 0
times. The block is the answer to those searches, written where the condenser never drops it (the first message)."""
import io
import json
import os
import re
import shutil
import types

import yaml

import conftest
import rigcore.common.codewhere as codewhere

TOOL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "code-index")


def test_names_are_the_code_words_in_backticks_without_paths_tools_or_repeats():
    texts = ["Move the loop of `renderObject` into `renderToolFields(tool, panel)`; keep `this.objectTool`.",
             "Read `packages/element/src/tool-panel.ts` and `PROJECT-MAP.md`, run `validate_code`, call `ToolPanel.render`.",
             "`renderObject` again, `npx vitest run x.test.ts`, `id`, `package.json`, `a b c`"]
    assert codewhere.names_in(texts) == ["renderObject", "renderToolFields", "objectTool", "render", "ToolPanel"]
    assert len(codewhere.names_in(["`name%02d`" % n for n in range(40)])) == codewhere.MAX_NAMES


def test_only_useful_definitions_reach_the_block():
    answer = {"files": {"src/panel.ts": 1300, "src/small.ts": 40},
              "found": [{"name": "renderObject", "path": "src/panel.ts", "line": 394, "end": 422, "kind": "method"},
                        {"name": "sharedProps", "path": "src/shared.ts", "line": 61, "end": 70, "kind": "function"},
                        {"name": "probe", "path": "e2e/helpers.ts", "line": 816, "end": None, "kind": "function"},
                        {"name": "twice", "path": "src/a.ts", "line": 1, "end": 2, "kind": "function"},
                        {"name": "twice", "path": "src/b.ts", "line": 5, "end": 9, "kind": "function"},
                        {"name": "width", "path": "src/panel.ts", "line": 590, "end": 590, "kind": "property"},
                        {"name": "commit", "path": "src/small.ts", "line": 12, "end": 30, "kind": "method"}],
              "ambiguous": {"clear": 16}, "missing": ["objectTool"]}
    text = codewhere.render_block(answer, ["src/panel.ts", "src/small.ts"], room_binary="/workspace/.tools/code-index")
    lines = text.splitlines()
    assert lines[0].startswith("WHERE (") and "`/workspace/.tools/code-index show <name>`" in lines[0]
    assert lines[1:] == ["  src/panel.ts (1300 lines): renderObject 394-422",       # a field called `width` is prose, not code
                         "  src/small.ts (40 lines): commit 12-30",
                         "  src/shared.ts: sharedProps 61-70"]                       # a test fixture and a name with two homes: out
    assert codewhere.render_block({"files": {}, "found": []}) == "" and codewhere.render_block(None) == ""
    assert len(codewhere.render_block(dict(answer, found=[dict(answer["found"][0], line=n, end=n + 1) for n in range(500)]),
                                ["src/panel.ts"])) <= codewhere.MAX_CHARS


def test_a_tool_that_fails_or_is_missing_gives_no_block(tmp_path):
    def broken(cmd, **kwargs):
        return types.SimpleNamespace(returncode=0, stdout="index: not json\n")
    tool = tmp_path / "code-index"
    tool.write_text("#", encoding="utf-8")
    assert codewhere.block(str(tmp_path), ["a.ts"], ["`renderObject`"], str(tool), run=broken) == ""
    assert codewhere.block(str(tmp_path), ["a.ts"], ["`renderObject`"], str(tmp_path / "absent")) == ""

    def slow(cmd, **kwargs):
        raise codewhere.subprocess.TimeoutExpired(cmd, 20)
    assert codewhere.block(str(tmp_path), [], ["`renderObject`"], str(tool), run=slow) == ""


NAMES = ["WORKER_TOOL_PROFILES", "CANVAS_SKILLS_DIR", "CONTAINER_SKILLS_DIR", "BRIEF_SKILLS_MAX", "BRIEF_SKILLS_CHARS", "WORKER_BRIEF",
         "WORKER_STEPS_FIRST", "WORKER_STEPS_DEFAULT", "WORKER_STEPS_LAST", "worker_profiles", "task_front", "brief_skills", "_brief_list",
         "worker_brief", "own_checkout", "brief_language"]
PANEL_TS = """export class ToolPanel {
  render(): void {
    this.renderObject();
  }

  private renderObject(): void {
    return;
  }
}
"""


def test_the_worker_brief_carries_the_block_after_files(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKER_TOOL_PROFILES", os.path.join(conftest.REPO_ROOT, "devtools-stacks", "etc-openhands", "worker-tool-profiles.json"))
    monkeypatch.setenv("CANVAS_SKILLS_DIR", str(tmp_path / "skills"))
    monkeypatch.setenv("CODE_INDEX_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("CODE_INDEX_CTAGS", str(tmp_path / "no-ctags"))
    projects = tmp_path / "projects"
    ns = conftest.load_symbols_from_script(
        conftest.REVIEW_SERVER_PATH, NAMES,
        {"os": os, "io": io, "json": json, "re": re, "yaml": yaml, "NEWLINE": "\n", "PROJECTS_ROOT": str(projects),
         "_taskfile": __import__("rigcore.common.taskfile", fromlist=["x"]), "_fs": __import__("rigcore.common.filestore", fromlist=["x"]),
         "rig_conf_get": lambda key: "", "_settings": types.SimpleNamespace(rig_conf_get=lambda key: ""),
         "_prompts": __import__("rigcore.common.prompts", fromlist=["x"])})
    cid, task = "8e3e47c9-aaaa", "pie-js-30-s4"
    tree = projects / ".worktrees" / cid / "pie-js"
    (tree / "src").mkdir(parents=True)
    (tree / "package.json").write_text("{}", encoding="utf-8")
    (tree / "src" / "tool-panel.ts").write_text(PANEL_TS, encoding="utf-8")
    front = {"acceptance": "the panel shows the tool's fields", "files": ["src/tool-panel.ts"],
             "steps": ["Move the field loop of `renderObject` into one private method."]}
    text = "---\n" + yaml.safe_dump(front) + "---\n# pie-js-30 stage 4\n\nThe several-object panel, see `ToolPanel`.\n"
    for base in (projects / "components" / "pie-js", tree):
        (base / "docs" / "TASKS").mkdir(parents=True, exist_ok=True)
        (base / "docs" / "TASKS" / (task + ".md")).write_text(text, encoding="utf-8")
    workdir = "/workspace/.worktrees/%s/pie-js" % cid
    path = str(projects / "components" / "pie-js" / "docs" / "TASKS" / (task + ".md"))

    assert "WHERE (" not in ns["worker_brief"](task, "components/pie-js", workdir, "b", path, "worker-lib", "")   # no tool: no block

    (projects / ".tools").mkdir()
    shutil.copy(TOOL, str(projects / ".tools" / "code-index"))
    brief = ns["worker_brief"](task, "components/pie-js", workdir, "b", path, "worker-lib", "")
    files_at = brief.index("FILES you may change")
    where = brief[brief.index("WHERE ("):]
    assert files_at < brief.index("WHERE (") < brief.index("DONE WHEN")
    assert "`/workspace/.tools/code-index show <name>`" in where
    assert "\n  src/tool-panel.ts (9 lines): ToolPanel 1-9, renderObject 6-8\n" in where
    assert brief == ns["worker_brief"](task, "components/pie-js", workdir, "b", path, "worker-lib", "")   # byte-stable
