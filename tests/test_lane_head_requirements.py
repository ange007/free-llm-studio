"""A lane head meets its role's requirements as MEASURED facts, and one lane books only a share of a provider's band.

Side effects seen in the live `--check` of the deny/scarcity fix (2026-10-12): the plan lane booked 484 of a 500-a-day band, every other
lane saw that provider at 'limit 0%', and review-static / arbiter were headed by routes with no rating (score 0.00) or an unmeasured
tools verdict. `head_gaps` / `measured_head_first` (one place, read from the role in `lane_roles`) and `lane_booking`. Fixtures only.
"""
import conftest


def _row(provider, id_, score=0.7, quality=70.0, **extra):
    row = {"provider": provider, "id": id_, "quality": quality, "_score": score, "context": 100000, "capacity": 500}
    row.update(extra)
    return row


def test_a_tools_lane_is_not_headed_by_an_unmeasured_tools_verdict(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    unknown, measured = _row("a", "x", _tools_unknown=True), _row("b", "y")
    assert module.head_gaps(unknown, "code", {}, {})
    assert module.head_gaps(measured, "code", {}, {}) == []
    assert module.measured_head_first("code", {}, [unknown, measured], {}) == [measured, unknown]   # it may stand later (an audition)


def test_a_measured_link_does_not_lift_across_the_ten_point_gap(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    best, far = _row("a", "x", quality=82.0, _tools_unknown=True), _row("b", "y", quality=70.0)
    assert module.measured_head_first("code", {}, [best, far], {}) == [best, far]          # 12 points: evidence does not lift it
    near = _row("b", "z", quality=78.0)
    assert module.measured_head_first("code", {}, [best, near], {}) == [near, best]        # inside the 5-point window it does


def test_a_role_without_tools_does_not_ask_for_a_tools_verdict(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    assert module.head_gaps(_row("a", "x", _tools_unknown=True), "arbiter", {}, {}) == []


def test_a_rating_ranked_lane_is_not_headed_by_an_unrated_or_zero_score_route(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    unrated, zero, rated = _row("a", "u", score=0.0, quality=None), _row("a", "z", quality=0.0), _row("b", "r", score=0.6)
    for name in ("review-static", "arbiter", "review"):
        assert module.head_gaps(unrated, name, {}, {}) and module.head_gaps(zero, name, {}, {})
        assert module.measured_head_first(name, {}, [unrated, rated], {}) == [rated, unrated]
    assert module.head_gaps(unrated, "code", {}, {}) == []          # a speed-ranked lane does not rank by rating
    assert module.head_gaps(_row("a", "w", score=0.0, quality=40.0), "review", {}, {}) == []   # a pool-relative score of 0 is not a missing rating


def test_a_fitted_rating_with_nothing_served_does_not_head_a_rating_ranked_lane(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    fitted = _row("a", "f", quality=80.0, categories={"reasoning": 80.0, "imputed": ["reasoning"]})
    real = _row("b", "r", quality=60.0, categories={"reasoning": 60.0})
    monkeypatch.setattr(module, "reliability_record", lambda item: {"value": None})
    assert module.head_gaps(fitted, "arbiter", {}, {}) and module.head_gaps(real, "arbiter", {}, {}) == []
    assert module.measured_head_first("arbiter", {}, [fitted, real], {}) == [real, fitted]
    monkeypatch.setattr(module, "reliability_record", lambda item: {"value": 0.97})
    assert module.head_gaps(fitted, "arbiter", {}, {}) == []                      # served calls on record: the estimate has evidence


def test_with_no_qualified_candidate_the_live_head_stays(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    live, other = _row("a", "live", score=0.0, quality=None), _row("b", "new", score=0.0, quality=None)
    picked = [other, live]
    module._PREVIOUS["map"] = {"arbiter": {module.provider_map.route_prefix("a") + "live": 0}}
    assert module.measured_head_first("arbiter", {}, picked, {}) == [live, other]
    module._PREVIOUS["map"] = {}
    assert module.measured_head_first("arbiter", {}, picked, {}) == picked      # nothing live to keep: left as it is


def test_one_lane_books_at_most_a_share_of_its_heads_band(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    head = _row("a", "h", capacity=500)
    assert module.lane_booking(head, 484, {}) == 250                              # default: half the band
    assert module.lane_booking(head, 100, {}) == 100                              # a small lane books what it needs
    assert module.lane_booking(head, 484, {"lane_booking_share": 0.8}) == 400
    assert module.lane_booking(head, 484, {"lane_booking_share": 5}) == 250       # nonsense falls back to the default
    assert module.lane_booking(_row("a", "n", capacity=0), 484, {}) == 484        # no stated band: unchanged
