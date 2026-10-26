"""The panel's i18n tables have every p_* preview state the bridge can produce (bridge.py's preview
state machine sets `pv["state"]` to one of: wanted, building, expired, gone, removed, notree, failed,
lost, refused, up, dropped - see `_preview_set`, `preview_line`, `resolve_preview` in
devtools-stacks/studio-bridge/bridge.py). `p_failed`, `p_up` and `p_ready` were missing until ba3f965
("the panel names the failed, up and ready preview states instead of showing p_failed"); a room whose
preview build failed showed the literal string "p_failed" in the dash's compact preview tag instead of
a real word.

The p_* table lives in the task page's Review section (`rv_p_<state>`), which is `addDict({uk: {...}, en: {...}})`
in `devtools-stacks/review-panel/review.js` - a plain file, checked by literal key-text presence rather than a
full JS parse.
"""
import os

import conftest

REVIEW_PAGE_PATH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "review.js")

# Every state bridge.py's own preview state machine is seen to assign to `pv["state"]`, plus "ready" -
# named explicitly in the historical bug (p_failed, p_up, p_ready were the three missing keys).
BRIDGE_PREVIEW_STATES = ("wanted", "building", "expired", "gone", "removed", "notree", "failed",
                         "lost", "refused", "up", "dropped", "ready")


def test_every_bridge_preview_state_has_a_uk_and_en_label():
    """Each `rv_p_<state>:` key is written once per language inside the same `addDict({uk: {...},
    en: {...}})` call, in the Review section - a count of at least 2 occurrences of the literal key
    (one per language) is what distinguishes "defined in both tables" from "missing entirely" or
    "defined in only one language", without needing a full JS parse of the embedded dictionary
    literal.
    """
    with open(REVIEW_PAGE_PATH, encoding="utf-8") as fh:
        source = fh.read()
    missing = [state for state in BRIDGE_PREVIEW_STATES if source.count("rv_p_%s:" % state) < 2]
    assert not missing, "preview-state label(s) missing from one or both language tables: %r" % missing


def test_p_failed_p_up_p_ready_specifically_are_present():
    """Pinned down individually - these three are exactly what ba3f965 fixed."""
    with open(REVIEW_PAGE_PATH, encoding="utf-8") as fh:
        source = fh.read()
    for key in ("rv_p_failed", "rv_p_up", "rv_p_ready"):
        assert source.count(key + ":") >= 2, "%s must appear in both the uk and en dictionaries" % key


def test_p_failed_pre_fix_is_missing():
    """Proof: one commit before ba3f965, `p_failed` is not in the file at all."""
    old_src = conftest.git_show("ba3f965^:devtools-stacks/host-scripts/review-server")
    assert "p_failed:" not in old_src, (
        "expected the pre-fix review-server to lack p_failed entirely - if it is present, this proof "
        "no longer reproduces the bug ba3f965 fixed")
