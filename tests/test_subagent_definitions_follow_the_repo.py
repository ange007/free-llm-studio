"""2026-10-13: the canvas's sub-agent definitions (/root/.openhands-canvas/agents) had no installer: they were the repo's files
copied once by hand, then drifted (the legacy copy and the repo moved on, ac77da0a could not be installed over them).
oh-hooks-apply now renders each definition the canvas already has as the repo's text plus the generated hooks line."""
import importlib.machinery
import importlib.util
import os

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "oh-hooks-apply")
DEF = "---\nname: x\ndescription: >-\n    new text\ntools:\n  - terminal\n---\nbody\n"
HOOKS = {"pre_tool_use": [{"matcher": "*", "hooks": []}]}


def _load(src, agents):
    os.environ["SUBAGENTS_SRC"] = str(src)
    os.environ["SUBAGENTS_DIR"] = str(agents)
    name = "oh_hooks_apply_t"
    spec = importlib.util.spec_from_loader(name, importlib.machinery.SourceFileLoader(name, SCRIPT))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_definition_is_the_repo_text_plus_the_generated_line(tmp_path):
    src, agents = tmp_path / "src", tmp_path / "agents"
    src.mkdir()
    agents.mkdir()
    (src / "x.md").write_text(DEF)
    (src / "unused.md").write_text(DEF)                       # not enabled in the canvas: must stay absent
    (agents / "x.md").write_text(DEF.replace("new text", "old, hand-edited text"))
    mod = _load(src, agents)

    assert mod.refresh_from_source(str(agents / "x.md")) == "written"
    assert mod.ensure_subagent_hooks(str(agents / "x.md"), HOOKS) == "written"
    out = (agents / "x.md").read_text()
    assert "new text" in out and "hand-edited" not in out and out.count("hooks: {") == 1
    assert mod.without_generated(out) == DEF

    assert mod.refresh_from_source(str(agents / "x.md")) == "ok"        # second run changes nothing
    assert mod.ensure_subagent_hooks(str(agents / "x.md"), HOOKS) == "ok"
    assert not (agents / "unused.md").exists()


def test_a_hand_written_hooks_block_is_left_alone(tmp_path):
    src, agents = tmp_path / "src", tmp_path / "agents"
    src.mkdir()
    agents.mkdir()
    (src / "x.md").write_text(DEF)
    mine = DEF.replace("tools:", "hooks:\n  pre_tool_use: []\ntools:")
    (agents / "x.md").write_text(mine)
    mod = _load(src, agents)
    assert mod.refresh_from_source(str(agents / "x.md")).startswith("refused")
    assert (agents / "x.md").read_text() == mine
