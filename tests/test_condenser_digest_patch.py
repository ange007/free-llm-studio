"""2026-10-06: a room condensed every 8-15 actions and read again what it had just read (26% of actions were repeat
file views). The SDK's summary prompt has no place for "files already read, and what they said", so
`canvas_ui_tool._apply_condenser_digest` adds FILES_READ and COMMANDS_RUN to the prompt the summariser is given,
by wrapping `render_template` in the condenser's own module. The SDK is not importable in the test environment, so
the module it patches is a stand-in; the patch itself is the real source text.
"""
import logging
import os
import sys
import types

import conftest

TOOL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace", "rig-tools", "canvas_ui_tool.py")

TEMPLATE = ("Track:\nUSER_CONTEXT: x\n\nExample formats:\nCODE_STATE: y\n\n"
            "<EVENT>\nevent one\n</EVENT>\n<EVENT>\nevent two\n</EVENT>\n\nNow summarize the events using the rules above.\n")


EVENTS_TEMPLATE = ("<EVENT>\nevent one\n</EVENT>\n<EVENT>\nevent two\n</EVENT>\n\n"
                   "Now summarize the events using the rules above.\n")
SYSTEM_TEMPLATE = "You are maintaining a context-aware state summary.\nTrack:\nUSER_CONTEXT: x\n"


def _patch(monkeypatch):
    ns = conftest.load_symbols_from_script(TOOL, ["CONDENSER_DIGEST", "_SUMMARY_TEMPLATES", "_apply_condenser_digest"],
                                           extra_globals={"_logger": logging.getLogger("rig-test")})
    condenser = types.ModuleType("openhands.sdk.context.condenser")
    mod = types.ModuleType("openhands.sdk.context.condenser.llm_summarizing_condenser")
    templates = {"summarizing_prompt.j2": TEMPLATE, "summarizing_events.j2": EVENTS_TEMPLATE,
                 "summarizing_system.j2": SYSTEM_TEMPLATE}
    mod.render_template = lambda *args, **kwargs: next((templates[a] for a in args if a in templates), "other")
    condenser.llm_summarizing_condenser = mod
    for name, module in (("openhands", types.ModuleType("openhands")),
                         ("openhands.sdk", types.ModuleType("openhands.sdk")),
                         ("openhands.sdk.context", types.ModuleType("openhands.sdk.context")),
                         ("openhands.sdk.context.condenser", condenser),
                         ("openhands.sdk.context.condenser.llm_summarizing_condenser", mod)):
        monkeypatch.setitem(sys.modules, name, module)
    return ns, mod


def test_the_digest_sits_with_the_instructions_ahead_of_the_first_event(monkeypatch):
    ns, mod = _patch(monkeypatch)
    assert ns["_apply_condenser_digest"]().startswith("patched")
    text = mod.render_template("dir", "summarizing_prompt.j2", events=["a", "b"])
    assert text.index("FILES_READ:") < text.index("COMMANDS_RUN:") < text.index("<EVENT>")
    assert text.count("FILES_READ:") == 1 and text.count("<EVENT>") == 2
    assert text.rstrip().endswith("Now summarize the events using the rules above.")   # the SDK's ending is kept


def test_on_the_split_prompt_of_sdk_1_50_the_digest_goes_ahead_of_the_events_and_the_system_part_is_left_alone(monkeypatch):
    """SDK >= 1.50 renders `summarizing_system.j2` (instructions) and `summarizing_events.j2` (the `<EVENT>` blocks) apart."""
    ns, mod = _patch(monkeypatch)
    assert ns["_apply_condenser_digest"]().startswith("patched")
    events = mod.render_template("dir", "summarizing_events.j2", events=["a", "b"])
    assert events.index("FILES_READ:") < events.index("COMMANDS_RUN:") < events.index("<EVENT>")
    assert events.count("FILES_READ:") == 1 and events.count("<EVENT>") == 2
    assert events.rstrip().endswith("Now summarize the events using the rules above.")
    assert mod.render_template("dir", "summarizing_system.j2") == SYSTEM_TEMPLATE
    assert mod.render_template("dir", "summarizing_events.j2").count("FILES_READ:") == 1       # no stacking


def test_other_templates_are_left_alone_and_a_second_apply_does_not_stack(monkeypatch):
    ns, mod = _patch(monkeypatch)
    ns["_apply_condenser_digest"]()
    assert ns["_apply_condenser_digest"]() == "already applied"
    assert mod.render_template("dir", "something_else.j2") == "other"
    assert mod.render_template("dir", "summarizing_prompt.j2").count("FILES_READ:") == 1


def test_an_sdk_without_that_module_leaves_the_server_starting(monkeypatch):
    ns, _ = _patch(monkeypatch)
    monkeypatch.setitem(sys.modules, "openhands.sdk.context.condenser", types.ModuleType("openhands.sdk.context.condenser"))
    monkeypatch.delitem(sys.modules, "openhands.sdk.context.condenser.llm_summarizing_condenser")
    assert "left unpatched" in ns["_apply_condenser_digest"]()


def test_the_summary_is_asked_to_copy_the_task_verbatim_before_anything_else(monkeypatch):
    """rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers: a weak model once restated the task id in its own
    words under USER_CONTEXT. The summary template now opens with TASK_VERBATIM and tells USER_CONTEXT not to restate the task."""
    ns, mod = _patch(monkeypatch)
    ns["_apply_condenser_digest"]()
    text = mod.render_template("dir", "summarizing_prompt.j2", events=["a"])
    assert text.index("TASK_VERBATIM:") < text.index("FILES_READ:") < text.index("<EVENT>")
    for field in ("TASK:", "DONE WHEN:", "FILES:", "BRANCH:", "PLAN:"):
        assert "  " + field in text
    assert "CHARACTER FOR CHARACTER" in text and "see TASK_VERBATIM" in text
    assert text.count("TASK_VERBATIM:") == 1
