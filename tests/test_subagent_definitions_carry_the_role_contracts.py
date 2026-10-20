"""rig-prompts-2026-10-14-the-room-brief-asks-stage-0-for-a-green-check, point (3).

The in-room sub-agents reviewer, implementer_writes_tests and planner are static .md files, so they hold a copy of the rig's shared
contract texts (`prompts.STAGE0_RULE`, `MEASURE_RULE`, `CARRIED_TEST_RULE`, `CONSUMERS_RULE_PENDING`, `brief.FINDING_RULE`). When a constant changes, this
test fails until the .md files are updated: no two roles read different contracts. Both directories hold the same files."""
import os

import conftest

import rigcore.common.prompts as prompts
import rigcore.review.brief as brief

DS = os.path.join(conftest.REPO_ROOT, "devtools-stacks")
DIRS = (os.path.join(DS, "oh-subagents"), os.path.join(DS, "openhands", "oh-subagents"))
NEEDS = {
    "reviewer": ("FINDING_RULE", "STAGE0_RULE", "MEASURE_RULE", "CONSUMERS_RULE_PENDING", "CONSUMERS_REVIEW_PENDING"),
    "implementer_writes_tests": ("STAGE0_RULE", "MEASURE_RULE", "CARRIED_TEST_RULE"),
    "planner": ("STAGE0_RULE", "MEASURE_RULE", "CARRIED_TEST_RULE", "CONSUMERS_RULE_PENDING"),
}
TEXT = {"FINDING_RULE": brief.FINDING_RULE, "STAGE0_RULE": prompts.STAGE0_RULE, "MEASURE_RULE": prompts.MEASURE_RULE,
        "CARRIED_TEST_RULE": prompts.CARRIED_TEST_RULE, "CONSUMERS_RULE_PENDING": prompts.CONSUMERS_RULE_PENDING,
        "CONSUMERS_REVIEW_PENDING": prompts.CONSUMERS_REVIEW_PENDING}
# The static .md files carry the PENDING consumers texts, which is what the rig says while `consumer_checks` is `off` or `shadow`. When the
# consumer gate goes `on` these files change to CONSUMERS_RULE_GATED / CONSUMERS_REVIEW_GATED, and this table with them.


def _read(d, name):
    with open(os.path.join(d, name + ".md"), encoding="utf-8") as fh:
        return fh.read()


def test_each_definition_carries_the_current_text_of_its_constants():
    for d in DIRS:
        for name, consts in NEEDS.items():
            text = _read(d, name)
            for c in consts:
                assert TEXT[c] in text, "%s/%s.md lacks the current %s: copy it from the constant" % (d, name, c)


def test_the_reviewer_and_the_others_state_the_scope_rule():
    assert "a finding is only about the task's files and the diff" in _read(DIRS[0], "reviewer")
    assert "caller's line" in _read(DIRS[0], "reviewer")


def test_the_two_directories_are_the_same_files():
    for name in NEEDS:
        assert _read(DIRS[0], name) == _read(DIRS[1], name)
