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
    assert _lines("land_review_round") <= 90, "land_review_round was 388 lines; the verdict (106), record (142) and log-and-card (127) blocks left it"
    assert [a.arg for a in _function("_normalise_verdict").args.args] == ["d"]
    assert [a.arg for a in _function("_record_round").args.args] == ["d"]
    assert [a.arg for a in _function("_log_and_card").args.args] == ["d"]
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


def _void_findings():
    return [{"severity": "blocker", "where": "the whole module", "what": "wrong approach and it breaks"}]


def _through_the_record(bridge, monkeypatch, cid, row, verdict_model, findings, pick=None, void_why=""):
    """The two first phases, in order, over one goal record: what `land_review_round` runs before the log and the card."""
    import rigcore.review.landing as L
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal(cid, row)
    d = L._Round(cid, "strong", verdict_model, findings, "t", None, pick, void_why)
    L._normalise_verdict(d)
    assert L._record_round(d) is None
    return d


def test_the_record_phase_counts_a_round_with_findings_and_leaves_its_history_entry(bridge, monkeypatch):
    findings = [{"severity": "major", "where": "app/a.py:2", "what": "the value is wrong and breaks"}]
    d = _through_the_record(bridge, monkeypatch, "ph3", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2"},
                            bridge.module.VERDICT_CHANGES, findings, pick={"model": "m1", "same_model": False, "reason": "independent"})
    assert d.verdict == bridge.module.VERDICT_CHANGES and d.void_round is False and d.shown_round == 1 and d.same is False
    assert d.prow["review_rounds"] == 1 and d.prow["review_verdict"] == "changes" and d.prow["review_ok"] is False
    assert d.prow["review_models"] == ["strong"] and d.prow["review_findings"] == findings
    assert d.prow["review_rounds_history"][-1] is d.entry
    assert (d.entry["round"], d.entry["verdict"], d.entry["reviewer_model"], d.entry["independence"]) == (1, "changes", "m1", "independent")
    assert d.entry["filter"] == {} or "dropped_out_of_scope" not in d.entry["filter"]


def test_the_record_phase_does_not_count_a_void_round_and_says_it_on_the_entry(bridge, monkeypatch):
    d = _through_the_record(bridge, monkeypatch, "ph4", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2"},
                            bridge.module.VERDICT_CHANGES, _void_findings(), pick={"model": "kimi-k3"}, void_why="max_steps")
    assert d.verdict == bridge.module.VERDICT_NONE and d.void_round is True and d.shown_round == 1
    assert not d.prow.get("review_rounds") and d.prow["review_void_models"] == ["kimi-k3"]
    assert d.entry["void"] is True and d.entry["void_why"] == "max_steps" and d.strength is None


def test_the_record_phase_lands_ok_when_every_finding_fell_to_the_rules(bridge, monkeypatch):
    findings = [{"severity": "major", "where": "app/a.py:2", "what": "the value is wrong and breaks the caller"}]
    d = _through_the_record(bridge, monkeypatch, "ph5", _second_round_row(), bridge.module.VERDICT_CHANGES, findings)
    assert d.verdict == bridge.module.VERDICT_OK and d.prow["review_ok"] is True and d.prow["review_findings"] == []
    assert d.prow["review_rounds"] == 2 and d.entry["filter"]["dropped_out_of_scope"] == 1


def test_the_card_phase_saves_the_round_log_and_the_head_and_returns_the_recorded_verdict(bridge, monkeypatch):
    import rigcore.review.landing as L
    findings = [{"severity": "major", "where": "app/a.py:2", "what": "the value is wrong and breaks"}]
    d = _through_the_record(bridge, monkeypatch, "ph6", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2"},
                            bridge.module.VERDICT_CHANGES, findings)
    assert L._log_and_card(d) == bridge.module.VERDICT_CHANGES
    saved = bridge.module.recall_goal("ph6")
    assert saved["review_round_log"] == [[1, "changes", None]] and "review_started_head" not in saved
    assert saved["review_last_head"] == "bbbbbbb2" and saved["review_head"] == "bbbbbbb2" and "review_ok_head" not in saved


def test_the_card_phase_stops_a_second_void_round_and_retires_no_reviewer_without_one(bridge, monkeypatch):
    import rigcore.review.landing as L
    d = _through_the_record(bridge, monkeypatch, "ph7", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2",
                                                          "review_void": 1, "review_void_models": ["kimi-k3"]},
                            bridge.module.VERDICT_CHANGES, _void_findings(), pick={"model": "gemini/qwen3.8-27b"})
    assert L._log_and_card(d) == bridge.module.VERDICT_NONE
    saved = bridge.module.recall_goal("ph7")
    assert saved["review_stop"] == "bbbbbbb2" and saved["review_void"] == 2 and not saved.get("review_rounds")


def test_land_review_round_joins_the_three_phases_in_order(monkeypatch):
    import rigcore.review.landing as L
    calls = []
    monkeypatch.setattr(L, "_normalise_verdict", lambda d: calls.append("normalise"))
    monkeypatch.setattr(L, "_record_round", lambda d: calls.append("record"))
    monkeypatch.setattr(L, "_log_and_card", lambda d: calls.append("card") or "the verdict")
    assert L.land_review_round("c1", "m", "ok", [], "t") == "the verdict" and calls == ["normalise", "record", "card"]
