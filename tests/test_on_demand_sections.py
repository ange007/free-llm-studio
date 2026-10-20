"""2026-10-13: the project rules (AGENTS.md, CLAUDE.md, the workspace skill) are about a fifth of every room's prompt
tokens. A section whose heading ends in `<!-- on-demand: <file> | <trigger> -->` is sent as one stable pointer line
(`on_demand_sections.apply`), and `canvas_ui_tool._apply_on_demand_sections` wraps `Skill.load` so every always-on
rules file goes through it. The SDK is not importable here, so `Skill` is a stand-in; the patch is the real source.
"""
import logging
import os
import sys
import types

import conftest

TOOLS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace", "rig-tools")
TOOL = os.path.join(TOOLS, "canvas_ui_tool.py")
sys.path.insert(0, TOOLS)
import on_demand_sections as ods  # noqa: E402

DOC = """# proj

intro

## Env facts

- keep me

## Rate limits <!-- on-demand: docs/agents/rate-limits.md | read when changing a throttle -->

Body line one.

```
## not a heading
```

### sub heading stays inside

more body

## After the section

tail
"""


def _tree(tmp_path, *files):
    for rel in files:
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x", encoding="utf-8")
    return str(tmp_path)


def test_a_marked_section_becomes_its_heading_and_one_pointer_line(tmp_path):
    out = ods.apply(DOC, base_dir=_tree(tmp_path, "docs/agents/rate-limits.md"))
    assert "## Rate limits\n(more: docs/agents/rate-limits.md - read when changing a throttle)\n\n## After the section" in out
    assert "Body line one" not in out and "sub heading" not in out and "<!--" not in out
    assert "- keep me" in out and "tail" in out
    assert len(out) < len(DOC) - 60


def test_unmarked_text_is_returned_unchanged_and_the_result_is_stable():
    plain = "# a\n\n## b\nbody\n"
    assert ods.apply(plain) is plain
    assert ods.apply(DOC) == ods.apply(DOC)
    assert ods.apply(ods.apply(DOC)) == ods.apply(DOC)


def test_a_pointer_to_a_file_that_is_not_there_is_not_sent(tmp_path):
    out = ods.apply(DOC, base_dir=str(tmp_path))
    assert "Body line one" in out and "(more:" not in out and "<!--" not in out


def test_a_marker_without_a_trigger_or_with_a_path_out_of_the_project_leaves_the_section_inline():
    for spec in ("docs/a.md", "docs/a.md |", "| read when", "../a.md | read when x", "/etc/a.md | read when x"):
        doc = "## S <!-- on-demand: %s -->\nbody\n" % spec
        assert ods.apply(doc) == "## S\nbody\n", spec


def test_safety_rules_stay_inline_whatever_the_marking_says():
    for body in ("**Never** run migrate:fresh.", "Keep the API key out of the repo.", "Ніколи не скидайте базу."):
        doc = "## Rules <!-- on-demand: docs/a.md | read when x -->\n%s\n" % body
        out = ods.apply(doc)
        assert body in out and "(more:" not in out


def test_a_marked_heading_inside_a_code_fence_is_text():
    doc = "```\n## X <!-- on-demand: a.md | read when y -->\nbody\n```\n"
    assert ods.apply(doc) == doc


def _patch(monkeypatch, loaded):
    class Skill:
        @classmethod
        def load(cls, path, *args, **kwargs):
            return loaded

    for name in ("openhands", "openhands.sdk", "openhands.sdk.skills"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    mod = types.ModuleType("openhands.sdk.skills.skill")
    mod.Skill = Skill
    monkeypatch.setitem(sys.modules, "openhands.sdk.skills.skill", mod)
    ns = conftest.load_symbols_from_script(
        TOOL, ["_project_root", "_apply_on_demand_sections"],
        extra_globals={"_logger": logging.getLogger("rig-test"), "os": os, "sys": sys, "__file__": TOOL})
    return ns, Skill


class _Loaded:
    def __init__(self, content, trigger=None):
        self.content, self.trigger = content, trigger

    def model_copy(self, update):
        return _Loaded(update.get("content", self.content), self.trigger)


def test_skill_load_returns_the_always_on_skill_with_pointers(monkeypatch, tmp_path):
    root = _tree(tmp_path, ".git/HEAD", "docs/agents/rate-limits.md")
    ns, Skill = _patch(monkeypatch, _Loaded(DOC))
    assert ns["_apply_on_demand_sections"]().startswith("patched")
    assert ns["_apply_on_demand_sections"]() == "already applied"
    got = Skill.load(os.path.join(root, "AGENTS.md"))
    assert "(more: docs/agents/rate-limits.md" in got.content and "Body line one" not in got.content


def test_a_triggered_skill_and_a_load_error_are_left_alone(monkeypatch, tmp_path):
    ns, Skill = _patch(monkeypatch, _Loaded(DOC, trigger="kw"))
    ns["_apply_on_demand_sections"]()
    assert Skill.load(str(tmp_path / "x.md")).content == DOC
