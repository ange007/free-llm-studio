"""rig-core-2026-09-29-step-31: review-server imports the outcome tool's schema and the "## Outcome"
section renderer from `rigcore.outcome` instead of keeping its own verbatim copy.

Task: docs/TASKS/proposed/rig-core-2026-09-29-step-31-the-panel-imports-the-outcome-code-instead-of-copying-it.md

Before this step, review-server carried a byte-for-byte duplicate of bridge.py's OUTCOME_TOOL /
OUTCOME_TOOL_SPEC / OUTCOME_STATES / outcome_tool_call() (rig-panel-34's own "OUTCOME_COPY" block),
plus `outcome_tool_drift()` - an AST-diffing function that existed only to notice the two copies
drifting apart. Now both bridge.py (`from rigcore.outcome import *`, since step 05) and review-server
import the *same* module-level objects from `rigcore.outcome` - there is only one definition of each,
so drift between them is structurally impossible rather than merely detected after the fact.
"""
import conftest


def test_review_server_outcome_tool_objects_are_the_rigcore_ones(review_server):
    """review-server's own OUTCOME_TOOL/OUTCOME_TOOL_SPEC/OUTCOME_STATES/outcome_tool_call/
    render_outcome_section are the exact objects `rigcore.outcome` holds - not equal copies, the same
    objects - proving review-server imports them rather than redefining them under the same names.

    `rigcore.outcome` is imported here, inside the test, AFTER the `review_server` fixture has
    already loaded it - never at module level: `tests/conftest.py` purges and re-imports `rigcore`
    fresh for every `load_*`, so a module-level `import rigcore.outcome` at collection time (before
    any fixture runs) would be silently orphaned by the fixture's own purge and compare against a
    stale module object, failing this test for a reason that has nothing to do with review-server."""
    import rigcore.outcome as _outcome
    rs = review_server
    assert rs.OUTCOME_TOOL is _outcome.OUTCOME_TOOL
    assert rs.OUTCOME_TOOL_SPEC is _outcome.OUTCOME_TOOL_SPEC
    assert rs.OUTCOME_TOOL_NAMES is _outcome.OUTCOME_TOOL_NAMES
    assert rs.OUTCOME_STATES is _outcome.OUTCOME_STATES
    assert rs.OUTCOME_MARKER == _outcome.OUTCOME_MARKER
    assert rs.outcome_tool_call is _outcome.outcome_tool_call
    assert rs.render_outcome_section is _outcome.render_outcome_section


def test_review_server_text_helpers_are_the_rigcore_ones(review_server):
    """_trim_note and latinize come from rigcore.common.text, not a local copy."""
    import rigcore.common.text as _text
    rs = review_server
    assert rs._trim_note is _text._trim_note
    assert rs.latinize is _text.latinize


def test_review_server_carries_no_outcome_copy_scaffolding_any_more(review_server):
    """The verbatim-copy block and its drift parser are gone outright - not merely unused."""
    rs = review_server
    for name in ("outcome_tool_drift", "_outcome_decls", "OUTCOME_COPY_END", "BRIDGE_SRC"):
        assert not hasattr(rs, name), "%r should have been deleted by step 31" % name


def test_dispatch_json_keeps_the_outcome_tool_drift_key_as_a_constant_empty_string(review_server):
    """The dispatch response's own JSON shape (`outcome_tool_drift`) must not change even though the
    function that used to compute it is gone - a panel reading the field still gets a string, just
    always "" now that drift is structurally impossible."""
    rs = review_server
    # dispatch_task is a big function with many early returns; the acceptance only needs the
    # success-path dict literal to still carry the key - grep the file for the exact literal is a
    # false-precision test, so instead prove no callable named outcome_tool_drift survives to be
    # called (the real risk this step could reintroduce), and that the module source's own success
    # dict spells the key with a "" literal, not a function call.
    text = conftest.read_source(rs.__file__)
    assert '"outcome_tool_drift": ""' in text, (
        "the dispatch response's own outcome_tool_drift value must be the constant \"\", not a call")
    assert "def outcome_tool_drift" not in text


def test_bridge_also_imports_outcome_tool_spec_from_rigcore_not_a_copy(bridge):
    """bridge.py's own half of step 05/31: `from rigcore.outcome import *` (source-checked, not just
    behaviour-checked, because `tests/conftest.py` purges and re-imports `rigcore` fresh for every
    `load_*` - two separately loaded processes never share one Python object identity even when both
    read it from the same file, the same way the real container and the real host never do either).
    The two-process drift this step removes (memory/canvas-client-tool-versioning.md) is closed by
    both files reading the *same source*, `rigcore/outcome.py`, not by comparing two copies at
    runtime - which is exactly why `outcome_tool_drift()` could be deleted instead of fixed."""
    import rigcore.outcome as _outcome
    with open(bridge.module.__file__, encoding="utf-8") as fh:
        bridge_src = fh.read()
    assert "from rigcore.outcome import" in bridge_src
    assert bridge.module.OUTCOME_TOOL_SPEC == _outcome.OUTCOME_TOOL_SPEC
    assert bridge.module.OUTCOME_TOOL == _outcome.OUTCOME_TOOL
