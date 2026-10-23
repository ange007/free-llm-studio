"""docs/research/2026-10-23-room-productivity.md: `code-index locate` answers where several names are defined, with the line each
definition ends on, in one JSON object - what the worker brief's WHERE block is built from (`rigcore.common.codewhere`)."""
import json
import os
import subprocess
import sys

import conftest

TOOL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "code-index")

PANEL_TS = """import { thing } from './thing';

export class ToolPanel {
  private objectTool: string | null = null;

  render(panel: HTMLElement): void {
    if (panel) {
      this.renderObject(panel);
    }
  }

  private renderObject(panel: HTMLElement): void {
    const label = '{ not a brace }';
    panel.append(label);
  }
}

export function sharedProps(objects: string[]): string[] {
  return objects.filter((o) => {
    return o.length > 0;
  });
}

export const RECT_KEYS = ['x', 'y'];
"""

OTHER_TS = """export function sharedProps(): void {}
export function render(): void {}
"""

LIB_PHP = """<?php
namespace App\\Libraries;

class WorkTagFormat
{
    public static function normalize(string $raw): ?string
    {
        if ($raw === '') {
            return null;
        }
        return trim($raw);
    }
}
"""

TOOL_PY = """def helper(x):
    if x:
        return 1

    return 2


def other():
    pass
"""


def _tree(tmp_path):
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "lib").mkdir()
    (root / "package.json").write_text("{}", encoding="utf-8")
    (root / "src" / "tool-panel.ts").write_text(PANEL_TS, encoding="utf-8")
    (root / "lib" / "other.ts").write_text(OTHER_TS, encoding="utf-8")
    (root / "src" / "WorkTagFormat.php").write_text(LIB_PHP, encoding="utf-8")
    (root / "src" / "tool.py").write_text(TOOL_PY, encoding="utf-8")
    return root


def _locate(tmp_path, root, *args):
    env = dict(os.environ, CODE_INDEX_CACHE=str(tmp_path / "cache"), CODE_INDEX_CTAGS=str(tmp_path / "no-ctags"))
    done = subprocess.run([sys.executable, TOOL, "--path", str(root), "locate", "--json"] + list(args),
                          capture_output=True, text=True, timeout=60, env=env)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def _by_name(answer):
    out = {}
    for item in answer["found"]:
        out.setdefault(item["name"], []).append(item)
    return out


def test_a_name_comes_with_the_line_its_definition_ends_on(tmp_path):
    root = _tree(tmp_path)
    answer = _locate(tmp_path, root, "--in", "src/tool-panel.ts", "--", "renderObject", "normalize", "helper", "RECT_KEYS")
    found = _by_name(answer)
    assert (found["renderObject"][0]["path"], found["renderObject"][0]["line"], found["renderObject"][0]["end"]) == \
        ("src/tool-panel.ts", 12, 15)                    # a brace inside a string does not end it early
    assert found["renderObject"][0]["scope"] == "ToolPanel"
    assert (found["normalize"][0]["line"], found["normalize"][0]["end"]) == (6, 12)   # PSR-12: the brace on the next line
    assert (found["helper"][0]["line"], found["helper"][0]["end"]) == (1, 5)          # python: by indentation
    assert (found["RECT_KEYS"][0]["line"], found["RECT_KEYS"][0]["end"]) == (24, 24)  # a one-line const
    assert answer["files"] == {"src/tool-panel.ts": 24}
    assert answer["missing"] == [] and answer["ambiguous"] == {}


def test_a_name_defined_in_the_given_files_is_answered_from_them_only(tmp_path):
    root = _tree(tmp_path)
    answer = _locate(tmp_path, root, "--in", "src/tool-panel.ts", "--", "sharedProps", "render")
    found = _by_name(answer)
    assert [i["path"] for i in found["sharedProps"]] == ["src/tool-panel.ts"]
    assert [i["path"] for i in found["render"]] == ["src/tool-panel.ts"]
    assert found["sharedProps"][0]["end"] == 22


def test_too_many_homes_is_ambiguous_and_an_unknown_name_is_missing(tmp_path):
    root = _tree(tmp_path)
    answer = _locate(tmp_path, root, "--max-defs", "1", "--", "sharedProps", "noSuchThing")
    assert answer["ambiguous"] == {"sharedProps": 2}
    assert answer["missing"] == ["noSuchThing"]
    assert answer["found"] == []


def test_the_plain_answer_is_one_line_per_definition(tmp_path):
    root = _tree(tmp_path)
    env = dict(os.environ, CODE_INDEX_CACHE=str(tmp_path / "cache"), CODE_INDEX_CTAGS=str(tmp_path / "no-ctags"))
    done = subprocess.run([sys.executable, TOOL, "--path", str(root), "locate", "renderObject", "nothing"],
                          capture_output=True, text=True, timeout=60, env=env)
    assert done.returncode == 0
    assert "src/tool-panel.ts:12-15  [method] renderObject  in ToolPanel" in done.stdout
    assert "not in the index: nothing" in done.stdout


def _run(tmp_path, root, *args):
    env = dict(os.environ, CODE_INDEX_CACHE=str(tmp_path / "cache"), CODE_INDEX_CTAGS=str(tmp_path / "no-ctags"))
    return subprocess.run([sys.executable, TOOL, "--path", str(root)] + list(args), capture_output=True, text=True, timeout=60, env=env)


def test_show_prints_exactly_the_definition_with_its_line_numbers(tmp_path):
    root = _tree(tmp_path)
    done = _run(tmp_path, root, "show", "renderObject")
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert lines[0] == "src/tool-panel.ts:12-15  [method] renderObject  in ToolPanel"
    assert lines[1] == "    12\t  private renderObject(panel: HTMLElement): void {"
    assert lines[4] == "    15\t  }" and lines[5] == ""


def test_show_asks_for_the_file_when_a_name_has_several_homes_and_cuts_a_long_one(tmp_path):
    root = _tree(tmp_path)
    many = _run(tmp_path, root, "show", "sharedProps", "--max-defs", "1")
    assert many.returncode == 1 and "2 definitions - name the file" in many.stdout
    one = _run(tmp_path, root, "show", "sharedProps", "--file", "lib/other.ts")
    assert one.returncode == 0 and one.stdout.startswith("lib/other.ts:1  [function] sharedProps")
    cut = _run(tmp_path, root, "show", "sharedProps", "--file", "src/tool-panel.ts", "--limit", "2")
    assert "    19\t" in cut.stdout and "    20\t" not in cut.stdout
    assert "... 3 more line(s): `view_range` [20, 22]" in cut.stdout
