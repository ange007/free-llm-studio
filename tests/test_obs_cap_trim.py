"""rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round: `obs-cap.py`'s own
`cap()` used to split a verbose observation into a head half and a tail half by raw character budget,
with failure lines squeezed into whatever was left over. Measured live: `479478ed`'s own PHPUnit run
(`tests/fixtures/phpunit-479478ed-event-00229.txt`, captured verbatim from that room's event file on
109) is 30,000 chars of the SDK's own head-truncation, and the first ~20,000 of those are a single
repeated `WARN Metadata found in doc-comment for method ...` deprecation notice, one per test method -
at the old default `MAX_CHARS=4000`, that spam alone would have filled the whole head budget before the
run's own `Tests: 297 failed, 8 passed` line (right at the very end) or any of its 167 individual
`⨯ <test name>` failure lines ever got a look in.

The fix (`cap()`, `_collapse_warnings()`, `_keep_indices()`, `_group_runs()`) keeps a command line, a
bounded head, a bounded tail, every failure-shaped line with context, and every summary line -
regardless of where any of those fall - and collapses an exactly-repeated warning line to one, with a
count. These tests exercise both a small synthetic case (so the warning-collapse and gap-marker
behaviour is checked exactly) and the two real fixtures (so the rule is proven against what actually
shipped from a room, not just an invented shape).
"""
import importlib.machinery
import importlib.util
import itertools
import os
import sys

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
HOOK_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "devtools-stacks", "canvas-workspace", "obs-cap.py")

_counter = itertools.count()


def _load():
    name = "obs_cap_test_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, HOOK_PATH)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _fixture(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as fh:
        return fh.read()


def test_content_under_the_cap_is_returned_unchanged():
    mod = _load()
    small = "one\ntwo\nthree\n"
    capped, full = mod.cap(small, max_chars=4000)
    assert capped == small
    assert full is None


def test_over_cap_keeps_command_head_tail_failure_and_summary():
    mod = _load()
    # 100 lines of head filler, a failure buried in the middle (no summary/head/tail proximity), 100
    # lines of tail filler, a summary line at the very end.
    lines = ["head filler %d" % i for i in range(100)]
    lines.append("Error: something broke in the middle")
    lines += ["tail filler %d" % i for i in range(100)]
    lines.append("Tests: 1 failed, 0 passed")
    content = "\n".join(lines)

    capped, full = mod.cap(content, max_chars=200, command="run-the-thing")
    assert full == content
    assert capped.splitlines()[0] == "$ run-the-thing"
    assert "Error: something broke in the middle" in capped
    assert "Tests: 1 failed, 0 passed" in capped
    assert "head filler 0" in capped                  # head is kept
    assert "tail filler 99" in capped                  # tail is kept
    assert "... " in capped and "omitted ..." in capped  # the gap between them is marked, not silent


def test_repeated_warning_lines_collapse_with_a_count():
    mod = _load()
    lines = ["WARN deprecated thing happened"] * 10
    lines.append("Error: the one line that matters")
    lines += ["filler %d" % i for i in range(80)]
    content = "\n".join(lines)

    capped, full = mod.cap(content, max_chars=50)
    assert full is not None
    warn_lines = [line for line in capped.splitlines() if line.startswith("WARN deprecated")]
    assert len(warn_lines) == 1, "the repeated warning must collapse to one line, not stay ten deep"
    assert warn_lines[0].endswith("(9 more like this)")
    assert "Error: the one line that matters" in capped


def test_distinct_warning_lines_are_never_collapsed_into_each_other():
    """Two different warnings (different method names) are not the same line - only an exact repeat
    collapses. This is the shape the real PHPUnit fixture actually has: not identical spam, distinct
    messages that happen to share a prefix."""
    mod = _load()
    lines = ["WARN thing one is deprecated", "WARN thing two is deprecated"]
    lines += ["filler %d" % i for i in range(80)]
    content = "\n".join(lines)
    capped, full = mod.cap(content, max_chars=50)
    assert "WARN thing one is deprecated" in capped
    assert "WARN thing two is deprecated" in capped
    assert "more like this" not in capped


def test_real_phpunit_fixture_keeps_every_failing_test_and_the_summary():
    mod = _load()
    text = _fixture("phpunit-479478ed-event-00229.txt")
    assert len(text) > mod.MAX_CHARS, "fixture must actually be over the default cap to prove anything"

    capped, full = mod.cap(text, command="php artisan test")
    assert full == text
    assert capped.splitlines()[0] == "$ php artisan test"
    # Every individual failing-test line (Pest/PHPUnit's own '⨯' glyph, not the ASCII marks the brief
    # named - measured on the real fixture, see obs-cap.py's own FAILURE_RE comment) survives.
    assert text.count("⨯") == capped.count("⨯") == 167
    # The one line the room needs to decide "did this pass" is at the very tail of the raw capture -
    # exactly what the old head-only-feeling char-budget split was at risk of losing.
    assert "Tests:" in capped and "297 failed" in capped
    assert len(capped) < len(text), "some of the deprecation-notice bulk must still be trimmed"


def test_real_vitest_fixture_keeps_the_failure_and_the_test_files_summary():
    mod = _load()
    text = _fixture("vitest-15b65f2a-event-00634.txt")
    assert len(text) > mod.MAX_CHARS

    capped, full = mod.cap(text, command="npm run test")
    assert full == text
    assert "Test Files" in capped and "1 failed" in capped and "72 passed" in capped
    assert "Tests" in capped and "668 passed" in capped
    # The one real failure in this run is a fetch error inside a composable - its own error line and
    # its stack's first frame are what a fix needs.
    assert "HTTP 404 Not Found" in capped
    assert "useDataSource.ts:153" in capped
