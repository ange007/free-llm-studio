"""rig-core-2026-10-07-every-flow-has-one-builder, step 6: the steps and the assumptions a task file holds reach every room of the task through ONE
builder (`rigcore.common.prompts`). The first room's brief (`panel.brief.worker_brief`) had them; an heir, a fix round and a clean round
(`prompts.task_block`, over `gate.check.task_facts`) lost them."""
import conftest  # noqa: F401

import rigcore.common.prompts as prompts
import rigcore.panel.brief as brief

FACTS = {"task": "x-1-thing", "title": "Thing", "taskfile": "docs/TASKS/x-1-thing.md", "check": "", "acceptance": "it works",
         "files": ["src/a.ts"], "steps": ["Add the guard", "Test it"], "assumptions": ["Keep the API", "No new deps"]}


def test_the_successor_block_carries_the_steps_and_the_assumptions():
    block = prompts.task_block(FACTS)
    assert prompts.assumptions_line(FACTS["assumptions"]) in block
    assert "  1. Add the guard" in block and "  2. Test it" in block
    plain = prompts.task_block(dict(FACTS, steps=[], assumptions=[]))
    assert "ASSUMPTIONS" not in plain and "STEPS" not in plain


def test_the_brief_and_the_block_share_one_text():
    assert brief.WORKER_STEPS_FIRST is prompts.WORKER_STEPS_FIRST and brief.WORKER_STEPS_LAST is prompts.WORKER_STEPS_LAST
    assert prompts.worker_steps(["a"]) == [prompts.WORKER_STEPS_FIRST, "a", prompts.WORKER_STEPS_LAST]
    assert prompts.worker_steps(None)[1:-1] == list(prompts.WORKER_STEPS_DEFAULT)
    assert brief._brief_list("a, b") == prompts.text_list("a, b") == ["a", "b"]
    assert "ASSUMPTIONS (" not in open(brief.__file__, encoding="utf-8").read(), "the line is prompts.assumptions_line's, not a second copy"
