"""rig-review-2026-11-21-land-review-round-*: `land_review_round` (388 lines on origin/future) is cut into named phases over a `_Round` carrier, the way
`rigcore/loop.py` cut `events_loop`. Each phase holds the statements of its block unchanged; these tests pin that the phases exist, that
`land_review_round` keeps only the lines that join them, and that a phase called with stubs leaves what the block left."""
import ast
import os

import conftest  # noqa: F401

from test_review_calibration_2026_10_06 import _second_round_row, _stub_landing  # noqa: F401

LANDING = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "devtools-stacks", "rig-core", "rigcore", "review", "landing.py")


def _function(name):
    tree = ast.parse(open(LANDING, encoding="utf-8").read())
    return next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)


def _lines(name):
    node = _function(name)
    return node.end_lineno - node.lineno + 1


def test_land_review_round_is_shorter_than_it_was_and_the_verdict_phase_exists():
    assert _lines("land_review_round") <= 300, "land_review_round was 388 lines; the verdict block (106) left it"
    assert [a.arg for a in _function("_normalise_verdict").args.args] == ["d"]
    assert any(n.name == "_Round" for n in ast.parse(open(LANDING, encoding="utf-8").read()).body if isinstance(n, ast.ClassDef))


def test_the_verdict_phase_drops_what_a_re_review_already_judged_and_says_how_many(bridge, monkeypatch):
    import rigcore.review.landing as L
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("ph1", _second_round_row())
    findings = [{"severity": "major", "where": "app/a.py:2", "what": "the value is wrong and breaks the caller"}]
    d = L._Round("ph1", "strong", bridge.module.VERDICT_CHANGES, findings, "t", None, None, "")
    assert L._normalise_verdict(d) is None
    assert d.findings == [] and d.filtered_all is True and d.no_verdict is False and d.off_task == []
    assert d.filter_counts["dropped_out_of_scope"] == 1
    assert d.prev_round is None and d.flip is False and d.flip_held == [] and d.same_head is False
    assert d.judged_head == "bbbbbbb2" and d.prow["review_started_head"] == "bbbbbbb2"


def test_the_verdict_phase_keeps_a_finding_of_a_first_round_and_touches_no_filter_without_one(bridge, monkeypatch):
    import rigcore.review.landing as L
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("ph2", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2"})
    findings = [{"severity": "major", "where": "app/a.py:2", "what": "the value is wrong and breaks"}]
    d = L._Round("ph2", "strong", bridge.module.VERDICT_CHANGES, list(findings), "t", None, None, "")
    L._normalise_verdict(d)
    assert d.findings == findings and d.filtered_all is False and d.had_findings is True
    assert d.filter_counts["dropped_out_of_scope"] == 0
    clean = L._Round("ph2", "strong", bridge.module.VERDICT_OK, [], "t", None, None, "")
    L._normalise_verdict(clean)
    assert clean.findings == [] and clean.filter_counts is None and clean.had_findings is False and clean.revived == []
