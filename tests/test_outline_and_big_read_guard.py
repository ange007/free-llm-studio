"""rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context, items (1) and the
whole-file part of the hook: `devtools-stacks/canvas-workspace/outline.py` (symbol map with line ranges) and
`big-read-guard.py` (a whole `view`/`cat` of a large file is answered with that outline, a ranged one passes).
Both real files are loaded, never copies.
"""
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import sys

import pytest

HOOK_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "devtools-stacks", "canvas-workspace")
_counter = itertools.count()


def _load(filename):
    name = "bigread_test_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, os.path.join(HOOK_DIR, filename))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def outline():
    return _load("outline.py")


@pytest.fixture
def guard(tmp_path, monkeypatch):
    module = _load("big-read-guard.py")
    monkeypatch.setattr(module, "STATE_DIR", str(tmp_path / "state"))
    return module


def _by_label(entries):
    return {label: (start, end, depth) for start, end, depth, label in entries}


# ------------------------------------------------------------------------------------------ outline
PY = """import os

class Foo:
    def a(self):
        return 1

    @property
    def b(self):
        return 2

async def run():
    pass
"""

TS = """import { x } from './x';

export interface Opts {
  name: string;
}

export class Editor {
  private n = 1;
  constructor(a: number) {
    this.n = a;
  }
  async load(id: string): Promise<void> {
    await fetch(id);
  }
}

export function helper(a: number) {
  return a;
}

export const sum = (a: number, b: number) => {
  return a + b;
};

export { Editor as E };
export { Other } from './other';
export default Editor;
"""

PHP = """<?php

namespace App\\Http;

use Foo\\Bar;

abstract class TariffController extends Base
{
    public function index(Request $r)
    {
        return 1; // } stray brace in a comment
    }

    abstract protected function make(): array;

    private static function helper(
        int $a
    ): int {
        return "}" . $a;
    }
}

function util() { return 1; }
"""

VUE = """<template>
  <div class="a">
    <span>{{ msg }}</span>
  </div>
</template>

<script>
import Foo from './Foo.vue';

export default {
  name: 'Thing',
  data() {
    return { msg: 'hi' };
  },
  computed: {
    upper() {
      return this.msg.toUpperCase();
    },
  },
  methods: {
    go(id) {
      this.$emit('go', id);
    },
  },
};
</script>

<style scoped>
.a { color: red; }
</style>
"""


def test_python_outline_has_classes_methods_and_functions(outline):
    lang, entries = outline.outline_of("x.py", PY)
    got = _by_label(entries)
    assert lang == "python"
    assert got["class Foo"] == (3, 9, 0)
    assert got["method a"] == (4, 5, 1)
    assert got["method b"] == (7, 9, 1)                      # the decorator line belongs to the range
    assert got["async def run"] == (11, 12, 0)


def test_python_syntax_error_gives_empty_outline_not_a_crash(outline):
    assert outline.outline_of("x.py", "def (:\n")[1] == []


def test_typescript_outline_has_exports_classes_and_methods(outline):
    lang, entries = outline.outline_of("editor.ts", TS)
    got = _by_label(entries)
    assert lang == "js"
    assert got["export interface Opts"] == (3, 5, 0)
    assert got["export class Editor"] == (7, 15, 0)
    assert got["method constructor"] == (9, 11, 1)
    assert got["method load"] == (12, 14, 1)
    assert got["export function helper"] == (17, 19, 0)
    assert got["export function sum"] == (21, 23, 0)          # arrow function bound to a const
    assert got["export { Editor as E }"] == (25, 25, 0)
    assert got["export { Other } from './other'"] == (26, 26, 0)


def test_tsx_and_mjs_are_recognised(outline):
    assert outline.language_of("a.tsx") == "js"
    assert outline.language_of("a.mjs") == "js"
    assert outline.language_of("a.vue") == "vue"
    assert outline.language_of("a.md") is None


def test_php_outline_has_namespace_class_methods_and_function(outline):
    lang, entries = outline.outline_of("C.php", PHP)
    got = _by_label(entries)
    assert lang == "php"
    assert got["namespace App\\Http"] == (3, 3, 0)
    assert got["class TariffController"] == (7, 21, 0)
    assert got["method index"] == (9, 12, 1)                 # a brace in a comment does not end it
    assert got["method make"] == (14, 14, 1)                 # abstract: ends at the semicolon
    assert got["method helper"] == (16, 20, 1)               # multi-line signature, brace in a string
    assert got["function util"] == (23, 23, 0)


def test_vue_outline_has_blocks_and_options_api_members(outline):
    lang, entries = outline.outline_of("Thing.vue", VUE)
    got = _by_label(entries)
    assert lang == "vue"
    assert got["<template>"][:2] == (1, 5)
    assert got["<script>"][:2] == (7, 26)
    assert got["<style scoped>"][:2] == (28, 30)
    assert got["export default {...}"][:2] == (10, 25)
    assert got["method data"][:2] == (12, 14)
    assert got["section computed"][:2] == (15, 19)
    assert got["method upper"][:2] == (16, 18)
    assert got["section methods"][:2] == (20, 24)
    assert got["method go"][:2] == (21, 23)


def test_render_and_cli(outline, tmp_path, capsys):
    path = tmp_path / "m.py"
    path.write_text(PY)
    assert outline.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "12 lines, python" in out
    assert "class Foo" in out and "3-" in out
    assert outline.main([str(path), "--depth", "0"]) == 0
    assert "method a" not in capsys.readouterr().out
    other = tmp_path / "n.md"
    other.write_text("# t\n")
    assert outline.main([str(other)]) == 0
    assert "no outline for this file type" in capsys.readouterr().out
    assert outline.main([str(tmp_path / "missing.py")]) == 1


def test_render_caps_a_huge_outline(outline):
    entries = [(i * 3 + 1, i * 3 + 3, 0, "def f%d" % i) for i in range(400)]
    text = outline.render("big.py", "python", entries, 1200, max_entries=100)
    assert text.count("\n") <= 102
    assert "hidden" in text


# ------------------------------------------------------------------------------------------- hook
def _big_py(tmp_path, functions=60, name="big.py"):
    path = tmp_path / name
    path.write_text("".join("def f%d():\n%s\n" % (i, "    pass\n" * 7) for i in range(functions)))
    return str(path)


def _run(guard, event):
    saved_in, saved_out = sys.stdin, sys.stdout
    sys.stdin = io.StringIO(json.dumps(event))
    captured = io.StringIO()
    sys.stdout = captured
    try:
        code = guard.main()
    finally:
        sys.stdin, sys.stdout = saved_in, saved_out
    out = captured.getvalue().strip()
    return code, (json.loads(out) if out else None)


def _view(path, **extra):
    args = {"command": "view", "path": path}
    args.update(extra)
    return {"tool_name": "file_editor", "tool_input": args, "session_id": "s1"}


def _term(command, working_dir="/"):
    return {"tool_name": "terminal", "tool_input": {"command": command}, "session_id": "s1",
            "working_dir": working_dir}


def test_big_file_view_is_answered_with_the_outline_and_a_hint(guard, tmp_path):
    path = _big_py(tmp_path)
    code, out = _run(guard, _view(path))
    assert code == 2 and out["decision"] == "deny"
    reason = out["reason"]
    assert "540 lines" in reason and "over 400" in reason
    assert "def f0" in reason and "def f59" in reason        # the map is in the answer
    assert "view_range" in reason                            # and so is the way forward
    assert len(reason) < 8000                                # the answer stays cheap


def test_ranged_view_passes(guard, tmp_path):
    path = _big_py(tmp_path)
    assert _run(guard, _view(path, view_range=[1, 40])) == (0, None)


def test_small_file_passes(guard, tmp_path):
    path = _big_py(tmp_path, functions=10)                   # 90 lines
    assert _run(guard, _view(path)) == (0, None)


def test_file_exactly_at_the_threshold_passes(guard, tmp_path):
    path = tmp_path / "edge.py"
    path.write_text("x = 1\n" * 400)
    assert _run(guard, _view(str(path))) == (0, None)
    path.write_text("x = 1\n" * 401)
    assert _run(guard, _view(str(path)))[0] == 2


def test_other_editor_commands_and_missing_files_pass(guard, tmp_path):
    path = _big_py(tmp_path)
    assert _run(guard, _view(path, command="str_replace"))[0] == 0
    assert _run(guard, _view(str(tmp_path / "nope.py")))[0] == 0
    assert _run(guard, _view(str(tmp_path)))[0] == 0


def test_cat_of_a_big_file_is_answered_too(guard, tmp_path):
    path = _big_py(tmp_path)
    code, out = _run(guard, _term("cat %s" % path))
    assert code == 2 and "def f0" in out["reason"]
    assert _run(guard, _term("cat -n big.py", working_dir=str(tmp_path)))[0] == 2


@pytest.mark.parametrize("command", [
    "cat {p} | head -20",
    "cat {p} > /tmp/copy",
    "cat > {p} <<'EOF'\nx\nEOF",
    "head -50 {p}",
    "sed -n '1,40p' {p}",
    "grep -n def {p}",
    "cat {p} && echo done",
])
def test_bounded_or_writing_shell_commands_pass(guard, tmp_path, command):
    path = _big_py(tmp_path)
    assert _run(guard, _term(command.format(p=path)))[0] == 0


def test_a_big_file_without_an_outline_uses_the_higher_threshold(guard, tmp_path):
    doc = tmp_path / "notes.md"
    doc.write_text("line\n" * 900)
    assert _run(guard, _view(str(doc))) == (0, None)
    doc.write_text("line\n" * 1300)
    code, out = _run(guard, _view(str(doc)))
    assert code == 2 and "rg -n" in out["reason"] and "sed -n" in out["reason"] and "view_range" in out["reason"]


def test_the_guard_gives_up_after_ten_refusals(guard, tmp_path):
    path = _big_py(tmp_path)
    codes = [_run(guard, _view(path))[0] for _ in range(12)]
    assert codes == [2] * 10 + [0, 0]


def test_a_missing_outline_module_still_refuses_with_the_plain_hint(guard, tmp_path, monkeypatch):
    monkeypatch.setattr(guard, "outline_module", lambda: None)
    code, out = _run(guard, _view(_big_py(tmp_path, functions=140)))
    assert code == 2 and "rg -n" in out["reason"] and "sed -n" in out["reason"] and "view_range" in out["reason"]


def test_generated_files_are_refused_by_the_earlier_guard_not_outlined():
    """deny-generated-reads runs first in hooks-dispatch's ORDER, so a 28k-line _ide_helper never gets an outline."""
    text = open(os.path.join(HOOK_DIR, "hooks-dispatch.py"), encoding="utf-8").read()
    assert text.index('"deny-generated-reads"') < text.index('"big-read-guard"')


def test_outline_tool_is_provisioned_next_to_the_hooks():
    provision = os.path.join(os.path.dirname(HOOK_DIR), "host-scripts", "oh-provision")
    assert "big-read-guard.py|outline.py|" in open(provision, encoding="utf-8").read()
