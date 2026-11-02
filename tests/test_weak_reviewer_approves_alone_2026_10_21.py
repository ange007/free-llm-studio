"""rig-review-2026-10-20-a-weaker-reviewer-approves-alone.

pie-js-40, 2026-10-18: the heir merged on the `ok` of a last-chance reviewer, rated far under the review lane, over a blocker an earlier round had
raised; the record said `review_ok: true` and nothing said whose it was. `rigcore.common.reviewstrength` records every landed round's strength (the
reviewer's `overall` rating against the review lane's floor, `independence.review_floor`; an unknown rating is weak), `merge_gate` refuses a weak
`ok`, and `start.second_review` asks once for a review on a model at or over the floor - or leaves the refusal as the owner's card. A weak `no`
blocks as any `no` does. Tier 1, no network, no model names that matter (the ratings are the data)."""
import conftest  # noqa: F401
import pytest

from test_review_calibration_2026_10_06 import PRIOR, _stub_landing  # noqa: F401

HEAD, CID = "ccccccc3", "wk000001-aaaa-bbbb-cccc-000000000001"
INDEX = {"alphalarge": {"overall": 78.0, "agentic": 80.0}, "betamedium": {"overall": 66.0}, "gammasmall": {"overall": 52.0},
         "deltatiny": {"overall": 40.0}, "epsilonmid": {"overall": 60.0}}
FINDING = {"severity": "blocker", "where": "src/annotate.ts:225", "what": "the distance is to the infinite line, not the segment"}


def route(alias, model, paid=False):
    return {"alias": alias, "model": model, "paid": paid, "weight": 20}


# the gateway: five rated models on several lanes, one of them twice
TIERS = [route("code", "x/alpha-large"), route("review", "x/beta-medium"), route("review-fb1", "y/beta-medium"), route("plan", "x/gamma-small"),
         route("strong", "x/delta-tiny"), route("reasoning", "x/epsilon-mid"), route("image", "x/unrated-thing")]


@pytest.fixture
def mods(bridge):
    import rigcore.review.independence as ind
    import rigcore.common.reviewstrength as stg
    import rigcore.review.start as start
    return ind, stg, start


def pick_of(model, overall, floor=60.0, **extra):
    return dict({"lane": "review", "model": model, "overall": overall, "floor": floor, "floor_source": "derived", "reason": "independent"}, **extra)


# ---------------------------------------------------------------------------------------------------- the floor is data
def test_the_floor_is_the_quantile_of_the_overall_ratings_of_the_distinct_models_the_gateway_serves(mods):
    ind, _stg, _start = mods
    floor, why = ind.review_floor(TIERS, INDEX)
    assert floor == 60.0 and "5 models" in why, (floor, why)          # 40, 52, 60, 66, 78 -> the median; a model on two lanes counts once
    assert ind.review_floor(TIERS, INDEX, quantile=0.0)[0] == 40.0 and ind.review_floor(TIERS, INDEX, quantile=1.0)[0] == 78.0


def test_with_too_few_rated_models_there_is_no_floor_and_nothing_to_be_under(mods):
    ind, stg, _start = mods
    floor, why = ind.review_floor(TIERS[:2], INDEX)
    assert floor is None and "no floor" in why
    assert ind.review_floor([], {})[0] is None
    assert stg.assess(pick_of("x/beta-medium", 66.0, floor=None))["strength"] == stg.STRONG


# ---------------------------------------------------------------------------------------------------- strong or weak
def test_a_rating_under_the_floor_is_weak_at_or_over_it_is_strong(mods):
    _ind, stg, _start = mods
    assert stg.assess(pick_of("m", 52.0))["strength"] == stg.WEAK
    assert stg.assess(pick_of("m", 59.9))["strength"] == stg.WEAK
    assert stg.assess(pick_of("m", 60.0))["strength"] == stg.STRONG
    got = stg.assess(pick_of("x/gamma-small", 52.0))
    assert (got["model"], got["rating"], got["floor"]) == ("x/gamma-small", 52.0, 60.0) and "under" in got["why"]


def test_an_unknown_rating_is_weak_and_so_is_a_round_with_no_pick(mods):
    _ind, stg, _start = mods
    assert stg.assess(pick_of("x/unrated-thing", None))["strength"] == stg.WEAK
    assert stg.assess(None)["strength"] == stg.WEAK and stg.assess({})["strength"] == stg.WEAK
    assert stg.assess({"model": "m", "overall": 90.0})["strength"] == stg.STRONG          # rated, and no floor to be under


def test_pick_for_task_carries_the_reviewers_overall_rating_and_the_floor(mods, monkeypatch):
    ind, _stg, _start = mods
    monkeypatch.setattr(ind, "author_served", lambda cid, row, tiers, rows_fn=None: {"model": "x/delta-tiny", "source": "spend", "shares": {}, "calls": 3})
    pick = ind.pick_for_task("c1", {}, tiers=TIERS, index=INDEX)
    assert pick["model"] and pick["overall"] == ind.rating_of(pick["model"], INDEX, ("overall",))
    assert pick["floor"] == 60.0 and pick["floor_source"].startswith("derived")


def test_min_rating_makes_a_lane_under_it_ineligible_and_picks_the_one_at_or_over_it(mods):
    ind, _stg, _start = mods
    tiers = [route("review", "x/gamma-small"), route("strong", "x/alpha-large")]
    free = ind.choose_reviewer_lane("x/delta-tiny", tiers, INDEX, last="review")
    assert free["lane"] == "review"                                                 # without the ask the lane that judged last keeps the seat
    asked = ind.choose_reviewer_lane("x/delta-tiny", tiers, INDEX, last="review", min_rating=60.0)
    assert asked["lane"] == "strong" and asked["reason"] == ind.INDEPENDENT
    none = ind.choose_reviewer_lane("x/delta-tiny", [route("review", "x/gamma-small")], INDEX, min_rating=60.0)
    assert none["reason"] == "lower-rated reviewer"
    unrated = ind.choose_reviewer_lane("x/delta-tiny", [route("review", "x/unrated-thing")], INDEX, min_rating=60.0)
    assert unrated["reason"] == "unrated reviewer"


# ---------------------------------------------------------------------------------------------------- the merge gate
def _record(m, **extra):
    row = {"objective": "x", "projects": ["demo-project"], "branch": "task/demo-branch", "task": "demo-a-task", "review_rounds": 2,
           "review_verdict": "ok", "review_ok": True, "review_ok_head": HEAD, "review_findings": [],
           "review_rounds_history": [{"round": 1, "verdict": "changes", "findings": [FINDING], "at": 1.0},
                                     {"round": 2, "verdict": "ok", "findings": [], "at": 2.0}]}
    row.update(extra)
    m.save_goal(CID, row)


def _gate(m):
    """The gate with every other condition standing aside (a docs-only diff, no overlap): what is left is the review's word."""
    m.branch_head = lambda cid, project: HEAD
    m.diff_is_docs_only = lambda projects, branch: True
    m.owner_merge_overlap = lambda projects, branch: (True, "no overlap")
    return m.merge_allowed(CID)


WEAK_INFO = {"strength": "weak", "model": "x/gamma-small", "rating": 52.0, "floor": 60.0, "floor_source": "derived", "why": "rated 52, under the review lane's floor 60"}


def test_a_weak_approval_does_not_merge_and_the_reason_names_the_model_the_rating_the_floor_and_the_open_finding(bridge):
    m = bridge.module
    _record(m, review_strength="weak", review_strength_info=WEAK_INFO)
    allowed, why = _gate(m)
    assert allowed is False
    assert "x/gamma-small" in why and "52" in why and "60" in why and "src/annotate.ts:225" in why, why
    assert "{" not in why


def test_a_strong_approval_merges(bridge):
    m = bridge.module
    _record(m, review_strength="strong", review_strength_info=dict(WEAK_INFO, strength="strong", rating=78.0))
    assert _gate(m)[0] is True


def test_a_record_from_before_the_strength_was_kept_is_not_judged(bridge):
    m = bridge.module
    _record(m)
    assert _gate(m)[0] is True


def test_the_owners_overrule_still_merges_a_weak_approval(bridge):
    m = bridge.module
    _record(m, review_strength="weak", review_strength_info=WEAK_INFO, review_overruled=True)
    assert _gate(m)[0] is True


def test_a_weak_rejection_blocks_exactly_as_any_rejection_does(bridge):
    m = bridge.module
    _record(m, review_ok=False, review_verdict="changes", review_findings=[FINDING], review_strength="weak", review_strength_info=WEAK_INFO)
    allowed, why = _gate(m)
    assert allowed is False and "просило правки" in why, why                 # the unchanged `merge_gate` sentence, not the weak one
    assert "x/gamma-small" not in why


def test_the_refusal_is_a_decision_for_the_owner_in_both_languages(bridge):
    m = bridge.module
    from rigcore.common import refusal
    _record(m, review_strength="weak", review_strength_info=WEAK_INFO, review_second="none")
    for lang, word in (("uk", "Не злито"), ("en", "Not merged")):
        m.STATE["lang"] = lang
        allowed, why = _gate(m)
        assert allowed is False and why.startswith(word) and "{" not in why and "x/gamma-small" in why, why
    assert refusal.refusal_text_gate(why) == "" and refusal.refusal_gate({"review_ok": True, "merge_why": why}) == "merge_refused_other"


def test_the_refusal_says_whether_a_second_review_is_running(bridge):
    m = bridge.module
    m.STATE["lang"] = "en"
    _record(m, review_strength="weak", review_strength_info=WEAK_INFO, review_second="asked", review_second_head=HEAD)
    assert "second review is running" in _gate(m)[1]
    _record(m, review_strength="weak", review_strength_info=WEAK_INFO, review_second="none")
    assert "your decision" in _gate(m)[1]


# ---------------------------------------------------------------------------------------------------- landing: record, second review, card
def _land(bridge, monkeypatch, pick, verdict="ok", findings=(), **row):
    _stub_landing(bridge, monkeypatch)
    bridge.module.STATE["lang"] = "en"
    base = {"branch": "task/x", "projects": ["demo"], "review_started_head": HEAD}
    base.update(row)
    bridge.module.save_goal("lw1", base)
    got = bridge.module.land_review_round("lw1", "review", verdict, list(findings), "t", pick=pick)
    return got, bridge.module.recall_goal("lw1")


@pytest.fixture
def asked(mods, monkeypatch):
    """What `second_review` does to the world: the reviewers it starts and the card notes it writes."""
    _ind, _stg, start = mods
    out = {"started": [], "notes": []}
    monkeypatch.setattr(start, "start_reviewer", lambda *a, **k: out["started"].append(a) or "rev2")
    monkeypatch.setattr(start._notify, "card_note", lambda cid, text: out["notes"].append(text) or True)
    monkeypatch.setattr(start._independence, "bar_reachable", lambda need, exclude=(): False)       # by default no route of the gateway carries a reader at the bar
    out["start"] = start
    return out


def test_a_landed_round_records_the_reviewer_its_rating_and_the_floor(bridge, monkeypatch, asked):
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/gamma-small", 52.0))
    got, saved = _land(bridge, monkeypatch, pick_of("x/gamma-small", 52.0))
    assert got == "ok" and saved["review_strength"] == "weak"
    info = saved["review_strength_info"]
    assert (info["model"], info["rating"], info["floor"], info["round"]) == ("x/gamma-small", 52.0, 60.0, 1)
    assert saved["review_rounds_history"][-1]["strength"] == "weak"


def test_a_weak_approval_asks_a_second_review_on_a_model_at_or_over_the_floor(bridge, monkeypatch, asked):
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/alpha-large", 78.0, lane="strong"))
    _got, saved = _land(bridge, monkeypatch, pick_of("x/gamma-small", 52.0))
    assert len(asked["started"]) == 1 and saved["review_cid"] == "rev2"
    assert saved["review_second"] == "asked" and saved["review_second_head"] == HEAD and saved["review_min_rating"] == 60.0
    assert any("second review" in n for n in asked["notes"]), asked["notes"]


def test_with_no_model_at_the_floor_nothing_is_asked_and_the_owner_is_told(bridge, monkeypatch, asked):
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/gamma-small", 52.0))
    _got, saved = _land(bridge, monkeypatch, pick_of("x/gamma-small", 52.0))
    assert asked["started"] == [] and saved["review_second"] == "none" and "review_min_rating" not in saved
    assert any("no model at or over the floor" in n or "decision" in n for n in asked["notes"]), asked["notes"]


def test_a_strong_approval_asks_nothing(bridge, monkeypatch, asked):
    def boom(*a, **k):
        raise AssertionError("a strong approval needs no second review")
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", boom)
    _got, saved = _land(bridge, monkeypatch, pick_of("x/alpha-large", 78.0))
    assert saved["review_strength"] == "strong" and asked["started"] == [] and "review_second" not in saved


def test_an_unknown_rating_lands_weak(bridge, monkeypatch, asked):
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/unrated-thing", None))
    _got, saved = _land(bridge, monkeypatch, pick_of("x/unrated-thing", None))
    assert saved["review_strength"] == "weak" and saved["review_strength_info"]["rating"] is None
    assert saved["review_second"] == "none"


def test_a_second_review_is_asked_once_per_head(bridge, monkeypatch, asked):
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/alpha-large", 78.0, lane="strong"))
    _land(bridge, monkeypatch, pick_of("x/gamma-small", 52.0))
    saved = bridge.module.recall_goal("lw1")
    assert asked["start"].second_review("lw1", dict(saved, review_ok_head=HEAD)) is None
    assert len(asked["started"]) == 1


def test_the_second_review_may_read_the_head_the_weak_one_judged(bridge, monkeypatch, asked):
    start = asked["start"]
    row = {"branch": "task/x", "projects": ["demo"], "review_rounds": 1, "review_ok_head": HEAD, "review_last_head": HEAD}
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(start._git, "branch_is_empty", lambda cid, apps, branch, **k: False)
    monkeypatch.setattr(start._git, "branch_head", lambda cid, project: HEAD)
    monkeypatch.setattr(start, "reviewers_of", lambda cid, branch: [])
    assert start.review_refused("cid") != ""                                                    # the same head is not read twice ...
    row["review_min_rating"] = 60.0
    assert start.review_refused("cid") == ""                                                    # ... unless a second review asked for a rating


def test_a_stronger_reader_that_asks_for_changes_withdraws_a_weak_ok_at_once(bridge, monkeypatch, asked):
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/alpha-large", 78.0))
    findings = [{"severity": "blocker", "where": "app/b.py:2", "what": "the new file crashes on import"}]
    got, saved = _land(bridge, monkeypatch, pick_of("x/alpha-large", 78.0), verdict="changes", findings=findings,
                       review_rounds=1, review_verdict="ok", review_ok=True, review_ok_head="aaaaaaa1", review_last_head="aaaaaaa1",
                       review_findings=PRIOR, review_strength="weak", review_second="asked", review_min_rating=60.0,
                       review_rounds_history=[{"round": 1, "verdict": "ok", "findings": [], "at": 1.0}])
    assert got == "changes" and saved["review_ok"] is False and saved["review_strength"] == "strong"
    assert saved["review_second"] == "done" and "review_min_rating" not in saved


# ---------------------------------------------------------------------------------------------------- rig-review-2026-10-21: under the author is weak too
def test_a_rating_under_the_authors_is_weak_with_its_own_clause_and_the_floor_is_read_first(mods):
    _ind, stg, _start = mods
    got = stg.assess(pick_of("m", 64.0, author_overall=70.0))                      # over the floor 60, more than the tolerance (5) under the author 70
    assert got["strength"] == stg.WEAK and got["clause"] == stg.BELOW_AUTHOR and got["author_rating"] == 70.0 and got["author_tolerance"] == 5.0
    assert "more than 5" in got["why"]
    assert stg.assess(pick_of("m", 52.0, author_overall=70.0))["clause"] == stg.BELOW_FLOOR     # under both: the floor says it
    assert stg.assess(pick_of("m", None, author_overall=70.0))["clause"] == stg.UNKNOWN
    assert stg.assess(pick_of("m", 70.0, author_overall=70.0))["strength"] == stg.STRONG        # equal is not under
    assert stg.assess(pick_of("m", 66.0))["strength"] == stg.STRONG                              # author unknown: only the floor clause applies
    assert stg.assess(pick_of("m", 66.0, author_overall=None))["clause"] == ""
    assert stg.needed_rating({"floor": 60.0, "author_rating": 70.0}) == 65.0 and stg.needed_rating({"floor": 60.0}) == 60.0 and stg.needed_rating({}) == 0.0
    assert stg.needed_rating({"floor": 60.0, "author_rating": 77.0}) == 72.0                    # the larger of the floor and the author's rating less the tolerance
    assert stg.needed_rating({"floor": 60.0, "author_rating": 77.0, "author_tolerance": 0}) == 77.0


# ---------------------------------------------------------------------------------------------------- rig-review-2026-10-22: the author clause has a tolerance
def test_a_reviewer_within_the_tolerance_of_the_author_is_strong_and_the_incident_stays_weak(mods):
    """The author of most rooms is the top model (77): no other model reaches it, and the author is refused as its own reader, so an exact `>=` made every merge
    of its work the owner's. 75 vs 77 is strong; pie-js-40's reviewer (70.5 against 77, a gap of 6.5) stays weak."""
    _ind, stg, _start = mods
    assert stg.assess(pick_of("m", 75.0, floor=57.0, author_overall=77.0))["strength"] == stg.STRONG
    assert stg.assess(pick_of("m", 72.0, floor=57.0, author_overall=77.0))["strength"] == stg.STRONG        # the edge: exactly the tolerance under
    got = stg.assess(pick_of("m", 71.9, floor=57.0, author_overall=77.0))
    assert got["strength"] == stg.WEAK and got["clause"] == stg.BELOW_AUTHOR
    incident = stg.assess(pick_of("m", 70.5, floor=57.0, author_overall=77.0))
    assert incident["strength"] == stg.WEAK and incident["clause"] == stg.BELOW_AUTHOR and incident["author_tolerance"] == 5.0
    assert stg.assess(pick_of("m", 56.0, floor=57.0, author_overall=77.0))["clause"] == stg.BELOW_FLOOR       # the floor clause has no tolerance
    assert stg.assess(pick_of("m", 61.0, floor=57.0, author_overall=77.0))["clause"] == stg.BELOW_AUTHOR       # the live cards: 61 against 77 is weak still


def test_the_tolerance_is_data_on_the_pick_and_a_record_without_one_reads_the_default(mods):
    _ind, stg, _start = mods
    assert stg.assess(pick_of("m", 76.0, floor=57.0, author_overall=77.0, author_tolerance=0))["strength"] == stg.WEAK         # no slack at all
    assert stg.assess(pick_of("m", 68.0, floor=57.0, author_overall=77.0, author_tolerance=10))["strength"] == stg.STRONG
    assert stg.tolerance_of({}) == 5.0 and stg.tolerance_of(None) == 5.0 and stg.tolerance_of({"author_tolerance": None}) == 5.0
    assert stg.tolerance_of({"author_tolerance": "3"}) == 3.0 and stg.tolerance_of({"author_tolerance": -1}) == 5.0 and stg.tolerance_of({"author_tolerance": "x"}) == 5.0
    old_info = {"rating": 61.0, "floor": 57.0, "author_rating": 77.0, "clause": "below_author"}          # a record written before the tolerance existed
    assert stg.needed_rating(old_info) == 72.0


def test_author_tolerance_is_read_where_the_floor_is(mods, monkeypatch):
    ind, _stg, _start = mods
    monkeypatch.delenv("RIG_AUTHOR_TOLERANCE", raising=False)
    assert ind.author_tolerance("review", guard={}) == 5.0                                                     # nothing published: the default
    doc = {"lane_floors": {"version": 1, "written": 1, "lanes": {"review": {"floor": 57.0, "category": "overall", "author_tolerance": 3}}}}
    assert ind.author_tolerance("review", guard=doc) == 3.0                                                    # the planner's entry for the lane
    assert ind.author_tolerance("plan", guard=doc) == 5.0                                                      # another lane's entry is not this one's
    monkeypatch.setenv("RIG_AUTHOR_TOLERANCE", "8")
    assert ind.author_tolerance("review", guard={}) == 8.0                                                     # the host's override
    assert ind.author_tolerance("review", guard=doc) == 3.0                                                    # ... which the published entry outranks
    bad = {"lane_floors": {"version": 1, "written": 1, "lanes": {"review": {"author_tolerance": -2}}}}
    assert ind.author_tolerance("review", guard=bad) == 8.0                                                    # a negative or non-number is ignored
    monkeypatch.setenv("RIG_AUTHOR_TOLERANCE", "many")
    assert ind.author_tolerance("review", guard=bad) == 5.0


def test_the_pick_carries_the_tolerance_and_the_bar_is_the_authors_rating_less_it(mods, monkeypatch):
    ind, _stg, _start = mods
    monkeypatch.delenv("RIG_AUTHOR_TOLERANCE", raising=False)
    index = {"topmodel": {"agentic": 77.0, "overall": 77.0}, "nextmodel": {"agentic": 70.0, "overall": 75.0}, "lowmodel": {"agentic": 62.0, "overall": 61.0}}
    tiers = [route("strong", "x/top-model"), route("review", "x/low-model"), route("plan", "x/next-model")]
    got = ind.choose_reviewer_lane("x/top-model", tiers, index, floor=57.0)
    assert got["author_overall"] == 77.0 and got["author_tolerance"] == 5.0 and got["bar"] == 72.0
    assert got["lane"] == "plan" and got["model"] == "x/next-model"                      # 75 is at the bar (72); the 61 head and the author's own lane are not
    assert ind.choose_reviewer_lane("x/top-model", tiers, index, floor=57.0, tolerance=0)["bar"] == 77.0
    served = {"model": "x/top-model", "source": "spend", "shares": {"x/top-model": 1.0}, "calls": 9}
    monkeypatch.setattr(ind, "author_served", lambda cid, row, tiers, rows_fn=None: served)
    guard = {"lane_floors": {"version": 1, "written": ind.time.time(), "lanes": {"review": {"floor": 57.0, "category": "overall", "author_tolerance": 2}}}}
    pick = ind.pick_for_task("c1", {}, tiers=tiers, index=index, guard=guard)
    assert pick["author_tolerance"] == 2.0 and pick["bar"] == 75.0 and pick["floor"] == 57.0 and pick["lane"] == "plan"


def test_pick_for_task_carries_the_authors_best_overall_rating(mods, monkeypatch):
    ind, _stg, _start = mods
    served = {"model": "x/beta-medium", "source": "spend", "shares": {"x/beta-medium": 0.6, "x/alpha-large": 0.4}, "calls": 9}
    monkeypatch.setattr(ind, "author_served", lambda cid, row, tiers, rows_fn=None: served)
    assert ind.pick_for_task("c1", {}, tiers=TIERS, index=INDEX)["author_overall"] == 78.0       # a model with a real share counts as an author too
    served.update(model="", shares={})
    assert ind.pick_for_task("c1", {}, tiers=TIERS, index=INDEX)["author_overall"] is None        # unknown author


def test_a_below_author_approval_does_not_merge_and_names_the_authors_rating(bridge):
    m = bridge.module
    m.STATE["lang"] = "en"
    info = dict(WEAK_INFO, rating=64.0, author_rating=70.0, clause="below_author", model="x/beta-medium")
    _record(m, review_strength="weak", review_strength_info=info, review_second="none")
    allowed, why = _gate(m)
    assert allowed is False and "x/beta-medium" in why and "64" in why and "author" in why and "70" in why and "more than 5" in why, why     # the card names the tolerance
    m.STATE["lang"] = "uk"
    uk = _gate(m)[1]
    assert "автора 70 більш ніж на 5" in uk and "{" not in uk, uk


def test_a_below_author_rejection_still_blocks(bridge):
    m = bridge.module
    info = dict(WEAK_INFO, rating=64.0, author_rating=70.0, clause="below_author")
    _record(m, review_ok=False, review_verdict="changes", review_findings=[FINDING], review_strength="weak", review_strength_info=info)
    allowed, why = _gate(m)
    assert allowed is False and "просило правки" in why, why


def test_a_below_author_ok_asks_a_second_review_on_a_model_at_or_over_the_authors_rating(bridge, monkeypatch, asked):
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task",
                        lambda cid, row, **kw: pick_of("x/alpha-large", 78.0, lane="strong", author_overall=70.0))
    _got, saved = _land(bridge, monkeypatch, pick_of("x/beta-medium", 64.0, author_overall=70.0))
    assert saved["review_strength"] == "weak" and saved["review_strength_info"]["clause"] == "below_author"
    assert saved["review_strength_info"]["author_rating"] == 70.0 and saved["review_rounds_history"][-1]["strength_clause"] == "below_author"
    assert saved["review_strength_info"]["author_tolerance"] == 5.0
    assert len(asked["started"]) == 1 and saved["review_second"] == "asked" and saved["review_min_rating"] == 65.0       # the larger of floor 60 and author 70 less the tolerance 5
    assert any("second review" in n for n in asked["notes"]), asked["notes"]


def test_a_second_pick_over_the_floor_but_under_the_author_is_not_asked_and_the_card_names_the_clause(bridge, monkeypatch, asked):
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/beta-medium", 63.0))     # no author known on the second pick
    _got, saved = _land(bridge, monkeypatch, pick_of("x/beta-medium", 64.0, author_overall=70.0))
    assert asked["started"] == [] and saved["review_second"] == "none" and "review_min_rating" not in saved
    assert any("under the author's 70 by more than 5" in n for n in asked["notes"]), asked["notes"]


def test_the_second_reviews_bar_is_the_floor_or_the_authors_rating_less_the_tolerance(bridge, monkeypatch, asked):
    """pie-js-30-s3 / pie-js-40-s1, 2026-10-22: a 61 approval over a 77 author. The bar of the second review is max(floor 57, 77 - 5) = 72: a 75 reads, a 70.5 does not."""
    strong = pick_of("x/next-model", 75.0, floor=57.0, lane="plan", author_overall=77.0)
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: strong)
    _got, saved = _land(bridge, monkeypatch, pick_of("x/low-model", 61.0, floor=57.0, author_overall=77.0))
    assert saved["review_strength"] == "weak" and saved["review_strength_info"]["clause"] == "below_author"
    assert len(asked["started"]) == 1 and saved["review_second"] == "asked" and saved["review_min_rating"] == 72.0
    assert any("under the author's 77 by more than 5" in n for n in asked["notes"]), asked["notes"]
    asked["started"].clear()
    weak = pick_of("x/mid-model", 70.5, floor=57.0, lane="plan", author_overall=77.0)
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: weak)
    _got, saved = _land(bridge, monkeypatch, pick_of("x/low-model", 61.0, floor=57.0, author_overall=77.0))
    assert asked["started"] == [] and saved["review_second"] == "none" and "review_min_rating" not in saved          # 70.5 is the incident: not asked

def test_with_the_author_unknown_only_the_floor_clause_applies(bridge, monkeypatch, asked):
    def boom(*a, **k):
        raise AssertionError("over the floor, author unknown: a strong approval needs no second review")
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", boom)
    _got, saved = _land(bridge, monkeypatch, pick_of("x/beta-medium", 66.0, author_overall=None))
    assert saved["review_strength"] == "strong" and asked["started"] == []


def test_a_round_whose_pick_predates_this_is_not_judged(bridge, monkeypatch, asked):
    """A reviewer in flight at the install carries a pick with no `overall`: the record is read as one from before (no strength, no second review)."""
    old_pick = {"lane": "review", "model": "x/gamma-small", "rating": 52.0, "reason": "independent"}
    _got, saved = _land(bridge, monkeypatch, old_pick, review_strength="weak", review_strength_info=WEAK_INFO)
    assert "review_strength" not in saved and "review_strength_info" not in saved and asked["started"] == [] and saved["review_ok"] is True
    assert "strength" not in saved["review_rounds_history"][-1]


# ---------------------------------------------------------------------------------------------------- review fixes A and B: the record says only what is true
def _weak_ok_row(m, cid="lw2", **extra):
    row = {"branch": "task/x", "projects": ["demo"], "review_ok": True, "review_ok_head": HEAD, "review_rounds": 1, "review_verdict": "ok",
           "review_strength": "weak", "review_strength_info": dict(WEAK_INFO, clause="below_floor", author_rating=None)}
    row.update(extra)
    m.STATE["lang"] = "en"
    m.save_goal(cid, row)
    return row


def test_a_second_review_that_cannot_start_yet_stays_pending_and_is_asked_again(bridge, monkeypatch, asked):
    start, m = asked["start"], bridge.module
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/alpha-large", 78.0, lane="strong"))
    monkeypatch.setattr(start, "start_reviewer", lambda *a, **k: asked["started"].append(a) or None)          # no free place, a reviewer still due, ...
    row = _weak_ok_row(m)
    assert start.second_review("lw2", row, now=1000.0) is None
    saved = m.recall_goal("lw2")
    assert saved["review_second"] == "pending" and saved["review_second_head"] == HEAD and saved["review_min_rating"] == 60.0     # not `none`, not `asked`
    assert asked["notes"] == [] and len(asked["started"]) == 1
    assert start.sweep_second_review("lw2", saved, now=1100.0) == 0                                                         # too soon
    assert start.sweep_second_review("lw2", saved, now=1000.0 + start.SECOND_RETRY_S + 1) == 1 and len(asked["started"]) == 2   # the next pass asks again
    monkeypatch.setattr(start, "start_reviewer", lambda *a, **k: "rev9")
    start.sweep_second_review("lw2", m.recall_goal("lw2"), now=2000.0)
    saved = m.recall_goal("lw2")
    assert saved["review_second"] == "asked" and saved["review_cid"] == "rev9"                                               # asked only once a reviewer exists
    assert any("second review" in n for n in asked["notes"])


def test_a_second_review_that_never_starts_becomes_the_owners_after_the_limit(bridge, monkeypatch, asked):
    start, m = asked["start"], bridge.module
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/alpha-large", 78.0, lane="strong"))
    monkeypatch.setattr(start, "start_reviewer", lambda *a, **k: None)
    row = _weak_ok_row(m)
    start.second_review("lw2", row, now=1000.0)
    start.sweep_second_review("lw2", m.recall_goal("lw2"), now=1000.0 + start.SECOND_PENDING_MAX_S + 10)
    saved = m.recall_goal("lw2")
    assert saved["review_second"] == "none" and "review_min_rating" not in saved and any("decision" in n for n in asked["notes"])


def test_the_readers_at_the_bar_are_the_routes_of_the_review_lanes_whatever_heads_them_now(mods):
    ind, _stg, _start = mods
    tiers = TIERS + [route("review-fb5", "z/alpha-large"), route("plan-fb2", "x/delta-tiny", paid=True), route("strong-fb1", "x/epsilon-mid")]
    assert ind.readers_at_bar(tiers, INDEX, 72.0) == ["alphalarge"]                  # one model on two lanes counts once; `image` is no review lane
    assert ind.readers_at_bar(tiers, INDEX, 60.0) == ["alphalarge", "betamedium", "epsilonmid"]
    assert ind.readers_at_bar(tiers, INDEX, 72.0, exclude=("x/alpha-large",)) == []     # a model that gave no verdict is no reader
    assert ind.readers_at_bar(tiers, INDEX, 90.0) == [] and ind.readers_at_bar([], INDEX, 1.0) == []
    assert ind.readers_at_bar([route("review-fb1", "p/alpha-large", paid=True)], INDEX, 70.0) == []     # a paid route reads no review


def test_a_second_review_with_no_reader_at_the_bar_stays_pending_until_the_wait_runs_out(bridge, monkeypatch, asked):
    """pie-js-30-s4 / 47b80640 / 522f75d0, 2026-10-23: the review head answered 429, no head reached the bar at that second, and the owner's card went at once
    with no retry. A reader at the bar that is only away is waited for (`pending`, asked again by the sweep); the card comes after `SECOND_PENDING_MAX_S`."""
    start, m = asked["start"], bridge.module
    monkeypatch.setattr(start._independence, "bar_reachable", lambda need, exclude=(): True)       # a route of a review lane carries one
    far = pick_of("x/low-model", 61.0, floor=57.0, lane="review", author_overall=77.0)
    near = pick_of("x/next-model", 75.0, floor=57.0, lane="plan", author_overall=77.0)
    now_pick = {"pick": far}
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: now_pick["pick"])        # under the bar for the first read and for the own-model read
    row = _weak_ok_row(m, review_strength_info=dict(WEAK_INFO, model="x/low-model", rating=61.0, floor=57.0, author_rating=77.0, clause="below_author"))
    assert start.second_review("lw2", row, now=1000.0) is None
    saved = m.recall_goal("lw2")
    assert saved["review_second"] == "pending" and saved["review_min_rating"] == 72.0 and "review_second_same" not in saved
    assert asked["started"] == [] and asked["notes"] == []                                         # no reviewer, and no card to the owner
    assert start.sweep_second_review("lw2", saved, now=1100.0) == 0                                # not yet
    assert start.sweep_second_review("lw2", saved, now=1000.0 + start.SECOND_RETRY_S + 1) == 1       # asked again: still nobody
    saved = m.recall_goal("lw2")
    assert saved["review_second"] == "pending" and saved["review_second_since"] == 1000.0 and asked["notes"] == []
    now_pick["pick"] = near                                                                       # the head is back
    assert start.sweep_second_review("lw2", saved, now=1000.0 + 2 * start.SECOND_RETRY_S + 2) == 1
    saved = m.recall_goal("lw2")
    assert saved["review_second"] == "asked" and saved["review_cid"] == "rev2" and len(asked["started"]) == 1
    assert any("second review" in n for n in asked["notes"]), asked["notes"]


def test_a_reader_that_is_only_away_is_waited_for_no_longer_than_the_pending_limit(bridge, monkeypatch, asked):
    start, m = asked["start"], bridge.module
    monkeypatch.setattr(start._independence, "bar_reachable", lambda need, exclude=(): True)
    far = pick_of("x/low-model", 61.0, floor=57.0, lane="review", author_overall=77.0)
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: far)
    row = _weak_ok_row(m, review_strength_info=dict(WEAK_INFO, model="x/low-model", rating=61.0, floor=57.0, author_rating=77.0, clause="below_author"))
    start.second_review("lw2", row, now=1000.0)
    assert m.recall_goal("lw2")["review_second"] == "pending" and asked["notes"] == []
    start.sweep_second_review("lw2", m.recall_goal("lw2"), now=1000.0 + start.SECOND_PENDING_MAX_S + 10)
    saved = m.recall_goal("lw2")
    assert saved["review_second"] == "none" and "review_min_rating" not in saved and asked["started"] == []
    assert any("decision" in n for n in asked["notes"]), asked["notes"]


def test_the_authors_own_model_is_asked_on_a_retry_when_it_heads_a_lane_by_then(bridge, monkeypatch, asked):
    start, m = asked["start"], bridge.module
    monkeypatch.setattr(start._independence, "bar_reachable", lambda need, exclude=(): True)
    far = pick_of("x/low-model", 61.0, floor=57.0, lane="review", author_overall=77.0)
    near = pick_of("x/top-model", 77.0, floor=57.0, lane="strong", author_overall=77.0, same_model=True, reason="same-model review")
    state = {"pick": _own_model_only_when_allowed(far, far)}
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: state["pick"](cid, row))
    row = _weak_ok_row(m, review_strength_info=dict(WEAK_INFO, model="x/low-model", rating=61.0, floor=57.0, author_rating=77.0, clause="below_author"))
    start.second_review("lw2", row, now=1000.0)
    assert m.recall_goal("lw2")["review_second"] == "pending" and "review_second_same" not in m.recall_goal("lw2")      # nothing says the author's own model reads
    state["pick"] = _own_model_only_when_allowed(far, near)
    assert start.sweep_second_review("lw2", m.recall_goal("lw2"), now=1000.0 + start.SECOND_RETRY_S + 1) == 1
    saved = m.recall_goal("lw2")
    assert saved["review_second"] == "asked" and saved["review_second_same"] is True and len(asked["started"]) == 1


def test_no_lane_answering_at_all_is_not_a_decision_about_the_lanes(bridge, monkeypatch, asked):
    start, m = asked["start"], bridge.module
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: pick_of("", None, lane="review"))        # the gateway gave no tiers
    row = _weak_ok_row(m)
    start.second_review("lw2", row, now=1000.0)
    assert m.recall_goal("lw2")["review_second"] == "pending" and asked["notes"] == []


def test_a_start_that_raises_leaves_a_pending_ask_never_a_claim_that_one_runs(bridge, monkeypatch, asked):
    start, m = asked["start"], bridge.module
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/alpha-large", 78.0, lane="strong"))

    def boom(*a, **k):
        raise RuntimeError("canvas down")
    monkeypatch.setattr(start, "start_reviewer", boom)
    start.second_review("lw2", _weak_ok_row(m), now=1000.0)
    assert m.recall_goal("lw2")["review_second"] == "pending" and "review_cid" not in m.recall_goal("lw2")


def test_a_second_reviewer_that_voids_out_with_no_other_to_follow_hands_the_merge_to_the_owner(bridge, monkeypatch, asked):
    start, m = asked["start"], bridge.module
    _stub_landing(bridge, monkeypatch)
    monkeypatch.setattr(start, "retry_void_round", lambda cid, prow: None)                       # no other model for a retry
    m.STATE["lang"] = "en"
    _weak_ok_row(m, cid="lw3", review_second="asked", review_second_head=HEAD, review_min_rating=60.0, review_started_head=HEAD, review_void=1)
    m.land_review_round("lw3", "review", m.VERDICT_NONE, [], "t", pick=pick_of("x/alpha-large", 78.0))
    saved = m.recall_goal("lw3")
    assert saved["review_second"] == "none" and "review_min_rating" not in saved
    from rigcore.common import reviewstrength as stg
    assert stg.waiting_for_second(saved) is False


# ---------------------------------------------------------------------------------------------------- review fix C: the rig's wait is not the owner's card
def test_while_a_second_review_is_asked_or_pending_for_this_head_the_refusal_is_the_rigs_wait(bridge):
    from rigcore.common import cause, refusal
    base = {"review_ok": True, "review_ok_head": HEAD, "review_strength": "weak", "review_strength_info": WEAK_INFO, "review_second_head": HEAD}
    for state in ("asked", "pending"):
        row = dict(base, review_second=state, merge_why="Not merged: weak")
        assert refusal.refusal_gate(row) == "second_review"
    assert refusal.refusal_gate(dict(base, review_second="none")) == "merge_refused_other"                      # nobody could be asked: the owner's
    assert refusal.refusal_gate(dict(base, review_second="asked", review_second_head="other")) == "merge_refused_other"   # another head's ask is not this head's
    assert refusal.refusal_gate(dict(base, review_second="asked", review_overruled=True, merge_why="")) != "second_review"
    row = dict(base, review_second="asked", review_verdict="ok", merge_ok=False)
    assert cause.gate_of(row) == cause.SECOND_REVIEW


def test_the_gate_text_ignores_a_second_review_of_another_head_and_says_pending(bridge):
    m = bridge.module
    m.STATE["lang"] = "en"
    _record(m, review_strength="weak", review_strength_info=WEAK_INFO, review_second="asked", review_second_head="0ther000")
    assert "your decision" in _gate(m)[1]
    _record(m, review_strength="weak", review_strength_info=WEAK_INFO, review_second="pending", review_second_head=HEAD)
    assert "as soon as a place" in _gate(m)[1]


def test_the_second_review_is_asked_before_the_verdict_card_and_a_weak_ok_with_one_on_the_way_gets_no_card(bridge, monkeypatch, asked):
    import rigcore.review.landing as L
    _stub_landing(bridge, monkeypatch)
    bridge.module.STATE["lang"] = "en"
    cards = []
    monkeypatch.setattr(L._cards, "say_verdict", lambda *a, **k: cards.append(a))
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/alpha-large", 78.0, lane="strong"))
    bridge.module.save_goal("lw5", {"branch": "task/x", "projects": ["demo"], "review_started_head": HEAD})
    bridge.module.land_review_round("lw5", "review", "ok", [], "t", pick=pick_of("x/gamma-small", 52.0))
    assert cards == [] and len(asked["started"]) == 1
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/gamma-small", 52.0))
    bridge.module.save_goal("lw6", {"branch": "task/x", "projects": ["demo"], "review_started_head": HEAD})
    bridge.module.land_review_round("lw6", "review", "ok", [], "t", pick=pick_of("x/gamma-small", 52.0))          # nobody to ask: the card is the owner's
    assert len(cards) == 1


# ---------------------------------------------------------------------------------------------------- review fix D: the first pick aims at a strong review
def test_the_first_pick_prefers_a_lane_that_reaches_the_bar_by_overall_over_the_agentic_ranking(mods):
    ind, _stg, _start = mods
    index = {"authormodel": {"agentic": 60.0, "overall": 65.0}, "hiagentic": {"agentic": 90.0, "overall": 50.0},
             "hioverall": {"agentic": 70.0, "overall": 80.0}}
    tiers = [route("strong", "x/hi-agentic"), route("review", "x/hi-overall")]
    plain = ind.choose_reviewer_lane("x/unknown-author", tiers, index)           # no floor, an unrated author: no bar, the agentic ranking decides
    assert plain["lane"] == "strong" and plain["bar"] == 0.0
    chosen = ind.choose_reviewer_lane("x/unknown-author", tiers, index, floor=60.0)
    assert chosen["lane"] == "review"                                              # only `review` reaches the floor by overall: picked from first
    by_author = ind.choose_reviewer_lane("x/author-model", tiers, index)           # the author's overall (65) less the tolerance (5) is a bar of its own
    assert by_author["lane"] == "review" and by_author["author_overall"] == 65.0 and by_author["bar"] == 60.0
    assert ind.choose_reviewer_lane("x/author-model", tiers, index, tolerance=0)["bar"] == 65.0
    assert ind.choose_reviewer_lane("x/author-model", [route("strong", "x/hi-agentic")], index, floor=60.0)["lane"] == "strong"   # none reaches it: the ranking stands
    kept = ind.choose_reviewer_lane("x/author-model", tiers, index, floor=60.0, last="strong")
    assert kept["lane"] == "review"                                                   # stickiness does not hold the seat for a lane under the bar


def test_pick_for_task_hands_the_floor_and_the_whole_room_author_bar_to_the_pick(mods, monkeypatch):
    ind, _stg, _start = mods
    monkeypatch.setattr(ind, "author_served", lambda cid, row, tiers, rows_fn=None: {
        "model": "x/gamma-small", "source": "spend", "shares": {"x/gamma-small": 1.0}, "whole_shares": {"x/gamma-small": 0.5, "x/alpha-large": 0.5}, "calls": 8})
    pick = ind.pick_for_task("c1", {}, tiers=TIERS, index=INDEX)
    assert pick["author_overall"] == 78.0 and pick["bar"] == 73.0 and pick["floor"] == 60.0       # the author's best (78) less the tolerance (5)


# ---------------------------------------------------------------------------------------------------- review fix E: judged by who answered the reviewer room
def test_a_lane_that_fell_to_a_weak_link_is_judged_by_that_link(mods):
    ind, stg, _start = mods
    pick = pick_of("x/alpha-large", 78.0)                                                  # the lane head, strong
    rows = lambda alias: [{"served": "y/gamma-small", "t": 10 ** 9 + i, "ok": True, "lane": "review"} for i in range(8)] + \
                         [{"served": "x/alpha-large", "t": 10 ** 9 + i, "ok": True, "lane": "review"} for i in range(2)]
    judged = ind.judged_pick("rv1", pick, INDEX, rows_fn=rows)
    assert judged["model"] == "y/gamma-small" and judged["overall"] == 52.0 and judged["reviewer_source"] == "spend" and judged["picked_model"] == "x/alpha-large"
    assert stg.assess(judged)["strength"] == stg.WEAK and stg.assess(judged)["clause"] == stg.BELOW_FLOOR


def test_the_weakest_model_with_a_real_share_decides_and_a_stray_call_does_not(mods):
    ind, _stg, _start = mods
    pick = pick_of("x/alpha-large", 78.0)
    rows = lambda alias: [{"served": "x/alpha-large", "t": 10 ** 9 + i, "ok": True, "lane": "review"} for i in range(9)] + \
                         [{"served": "y/gamma-small", "t": 10 ** 9, "ok": True, "lane": "review"}]
    assert ind.judged_pick("rv1", pick, INDEX, rows_fn=rows)["overall"] == 78.0              # 10% is not a real share
    rows2 = lambda alias: [{"served": "x/alpha-large", "t": 10 ** 9 + i, "ok": True, "lane": "review"} for i in range(6)] + \
                          [{"served": "y/unrated-thing", "t": 10 ** 9 + i, "ok": True, "lane": "review"} for i in range(4)]
    assert ind.judged_pick("rv1", pick, INDEX, rows_fn=rows2)["overall"] is None             # a real share by an unrated model: unknown, weak


def test_with_no_call_known_or_a_pick_from_before_the_lane_head_stands(mods):
    ind, _stg, _start = mods
    pick = pick_of("x/alpha-large", 78.0)
    assert ind.judged_pick("rv1", pick, INDEX, rows_fn=lambda alias: []) is pick
    legacy = {"lane": "review", "model": "x/alpha-large"}
    assert ind.judged_pick("rv1", legacy, INDEX, rows_fn=lambda alias: [{"served": "y/gamma-small", "t": 1, "ok": True}]) is legacy
    assert ind.judged_pick("rv1", None, INDEX) is None


def test_landing_judges_a_reviewer_room_by_its_served_model(bridge, monkeypatch, asked):
    import rigcore.review.landing as L
    monkeypatch.setattr(L._revwatch, "retire_reviewer", lambda rcid: True)
    monkeypatch.setattr(L._independence, "load_ratings", lambda *a, **k: INDEX)
    monkeypatch.setattr(L._independence, "spend_rows_for", lambda cid, row, alias, days=3: [
        {"served": "y/gamma-small", "t": 10 ** 9 + i, "ok": True, "lane": "review"} for i in range(5)])
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: pick_of("x/alpha-large", 78.0, lane="strong"))
    bridge.module.save_goal("rv1", {"review_of": "lw1", "review_started": 1.0, "review_lane": "review"})
    _stub_landing(bridge, monkeypatch)
    bridge.module.STATE["lang"] = "en"
    bridge.module.save_goal("lw1", {"branch": "task/x", "projects": ["demo"], "review_started_head": HEAD})
    bridge.module.land_review_round("lw1", "review", "ok", [], "t", rcid="rv1", pick=pick_of("x/alpha-large", 78.0))
    saved = bridge.module.recall_goal("lw1")
    assert saved["review_strength"] == "weak" and saved["review_strength_info"]["model"] == "y/gamma-small"
    assert saved["review_strength_info"]["source"] == "spend" and saved["review_strength_info"]["picked_model"] == "x/alpha-large"
    assert saved["review_rounds_history"][-1]["reviewer_model"] == "x/alpha-large"          # the round still names the lane head it was sent to


# ---------------------------------------------------------------------------------------------------- review fix F: the author bar is the whole room's work
def test_the_author_bar_counts_the_whole_room_and_only_its_work_lanes(mods):
    ind, _stg, _start = mods
    early = [{"served": "x/beta-medium", "t": 500 + i, "ok": True, "lane": "code"} for i in range(6)]            # before the last round
    late = [{"served": "x/gamma-small", "t": 2000 + i, "ok": True, "lane": "code"} for i in range(4)]          # since it
    helper = [{"served": "x/alpha-large", "t": 2100 + i, "ok": True, "lane": "condense"} for i in range(30)]    # the condenser's calls are nobody's work
    row = {"review_rounds_history": [{"round": 1, "verdict": "changes", "at": 1000.0}]}
    served = ind.author_served("c1", row, TIERS, rows_fn=lambda alias: early + late + helper, now=3000.0)
    assert served["model"] == "x/gamma-small" and served["shares"] == {"x/gamma-small": 1.0}
    assert served["whole_shares"] == {"x/beta-medium": 0.6, "x/gamma-small": 0.4}
    pick = ind.pick_for_task("c1", row, tiers=TIERS, index=INDEX, rows_fn=lambda alias: early + late + helper)
    assert pick["author_overall"] == 66.0                                         # the whole room's best (beta 66), not the condenser's alpha 78
    assert ind.work_rows([{"lane": "condense"}, {"lane": "code"}, {"lane": ""}, {}]) == [{"lane": "code"}, {"lane": ""}, {}]


# ---------------------------------------------------------------------------------------------------- rig-review-2026-10-22: the author's own model, fresh, as the last resort
TOP = {"topmodel": {"agentic": 77.0, "overall": 77.0}, "nextmodel": {"agentic": 70.0, "overall": 75.0}, "lowmodel": {"agentic": 62.0, "overall": 61.0}}


def _floor_57(ind):
    return {"lane_floors": {"version": 1, "written": ind.time.time(), "lanes": {"review": {"floor": 57.0, "category": "overall"}}}}


def _own_model_only_when_allowed(far, near):
    """pick_for_task as the live one answers it: the author's own model (`near`) only once the record leaves it (`review_second_same`), else `far`."""
    return lambda cid, row, **kw: near if row.get("review_second_same") else far


def test_a_first_pick_prefers_a_different_model_and_the_authors_own_is_allowed_only_when_asked(mods):
    ind, _stg, _start = mods
    tiers = [route("strong", "x/top-model"), route("review", "x/low-model")]
    first = ind.choose_reviewer_lane("x/top-model", tiers, TOP, floor=57.0, min_rating=72.0)
    assert first["lane"] == "review" and first["same_model"] is False and first["model"] == "x/low-model"      # a different model, whatever its rating
    last = ind.choose_reviewer_lane("x/top-model", tiers, TOP, floor=57.0, min_rating=72.0, allow_same=True)
    assert last["lane"] == "strong" and last["same_model"] is True and last["reason"] == ind.SAME_MODEL and last["bar"] == 72.0
    both = ind.choose_reviewer_lane("x/top-model", tiers + [route("plan", "x/next-model")], TOP, floor=57.0, min_rating=72.0, allow_same=True)
    assert both["lane"] == "plan" and both["same_model"] is False                                              # a different model at the bar is still picked first


def test_pick_for_task_lets_the_authors_own_model_read_only_while_a_second_review_asks_for_it(mods, monkeypatch):
    ind, _stg, _start = mods
    monkeypatch.delenv("RIG_AUTHOR_TOLERANCE", raising=False)
    monkeypatch.setattr(ind, "author_served", lambda cid, row, tiers, rows_fn=None: {"model": "x/top-model", "source": "spend", "shares": {"x/top-model": 1.0}, "calls": 9})
    tiers = [route("strong", "x/top-model"), route("review", "x/low-model")]
    allowed = {"review_min_rating": 72.0, "review_second_same": True, "review_second": "pending"}
    pick = ind.pick_for_task("c1", dict(allowed), tiers=tiers, index=TOP, guard=_floor_57(ind))
    assert pick["lane"] == "strong" and pick["same_model"] is True and pick["overall"] == 77.0
    for gone in ({"review_second": "none"}, {"review_second_same": False}, {"review_min_rating": None}, {"review_second": "done"}):
        pick = ind.pick_for_task("c1", dict(allowed, **gone), tiers=tiers, index=TOP, guard=_floor_57(ind))
        assert pick["lane"] == "review" and pick["same_model"] is False, gone


def test_the_authors_own_model_that_reads_afresh_is_strong_with_a_clause_that_says_so(mods):
    ind, stg, _start = mods
    got = stg.assess(pick_of("x/top-model", 77.0, floor=57.0, author_overall=77.0, same_model=True))
    assert got["strength"] == stg.STRONG and got["clause"] == stg.SAME_FRESH == "same_model_fresh"
    assert stg.assess(pick_of("m", 75.0, floor=57.0, author_overall=77.0))["clause"] == ""
    assert stg.assess(pick_of("x/low-model", 61.0, floor=57.0, author_overall=77.0, same_model=True))["strength"] == stg.WEAK       # a weak model is weak whoever it is
    pick = dict(pick_of("x/top-model", 77.0, floor=57.0, author_overall=77.0, same_model=True), author_model="x/top-model")
    rows = lambda alias: [{"served": "y/next-model", "t": 10 ** 9 + i, "ok": True, "lane": "review"} for i in range(5)]
    judged = ind.judged_pick("rv1", pick, TOP, rows_fn=rows)
    assert judged["model"] == "y/next-model" and judged["same_model"] is False and stg.assess(judged)["clause"] == ""            # another model answered: read again


def test_with_no_other_model_at_the_bar_the_authors_own_model_is_asked_in_a_fresh_room_and_the_card_says_so(bridge, monkeypatch, asked):
    far = pick_of("x/low-model", 61.0, floor=57.0, lane="review", author_overall=77.0)
    near = pick_of("x/top-model", 77.0, floor=57.0, lane="strong", author_overall=77.0, same_model=True, reason="same-model review")
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", _own_model_only_when_allowed(far, near))
    _got, saved = _land(bridge, monkeypatch, pick_of("x/low-model", 61.0, floor=57.0, author_overall=77.0))
    assert len(asked["started"]) == 1 and saved["review_second"] == "asked" and saved["review_cid"] == "rev2"
    assert saved["review_second_same"] is True and saved["review_min_rating"] == 72.0
    assert any("author's own model" in n and "fresh room" in n and "more than 5" in n for n in asked["notes"]), asked["notes"]
    m = bridge.module
    _record(m, review_strength="weak", review_strength_info=WEAK_INFO, review_second="asked", review_second_head=HEAD, review_second_same=True)
    m.STATE["lang"] = "en"
    assert "author's own model in a fresh room" in _gate(m)[1]
    m.STATE["lang"] = "uk"
    assert "самій моделі автора" in _gate(m)[1]
    _record(m, review_strength="weak", review_strength_info=WEAK_INFO, review_second="asked", review_second_head=HEAD)
    assert "самій моделі автора" not in _gate(m)[1]                                                                 # another model asked: the plain sentence


def test_the_authors_own_model_that_lands_its_approval_is_strong_and_the_leave_is_spent(bridge, monkeypatch, asked):
    def boom(*a, **k):
        raise AssertionError("a strong approval needs no second review")
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", boom)
    near = pick_of("x/top-model", 77.0, floor=57.0, lane="strong", author_overall=77.0, same_model=True, reason="same-model review")
    _got, saved = _land(bridge, monkeypatch, near, review_second="asked", review_second_head=HEAD, review_second_same=True, review_min_rating=72.0)
    assert saved["review_ok"] is True and saved["review_strength"] == "strong" and saved["review_strength_info"]["clause"] == "same_model_fresh"
    assert saved["review_rounds_history"][-1]["strength_clause"] == "same_model_fresh" and saved["review_rounds_history"][-1]["same_model"] is True
    assert saved["review_second"] == "done" and "review_second_same" not in saved and "review_min_rating" not in saved and asked["started"] == []


def test_with_neither_another_model_nor_the_authors_own_it_is_the_owners_card(bridge, monkeypatch, asked):
    far = pick_of("x/low-model", 61.0, floor=57.0, lane="review", author_overall=77.0)
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", _own_model_only_when_allowed(far, far))        # the author's model heads no lane
    _got, saved = _land(bridge, monkeypatch, pick_of("x/low-model", 61.0, floor=57.0, author_overall=77.0))
    assert asked["started"] == [] and saved["review_second"] == "none" and "review_second_same" not in saved and "review_min_rating" not in saved
    assert any("nor the author's own model in a fresh room" in n for n in asked["notes"]), asked["notes"]


def test_another_model_at_the_bar_comes_before_the_authors_own(bridge, monkeypatch, asked):
    calls = []
    near = pick_of("x/next-model", 75.0, floor=57.0, lane="plan", author_overall=77.0)
    monkeypatch.setattr(asked["start"]._independence, "pick_for_task", lambda cid, row, **kw: calls.append(dict(row)) or near)
    _got, saved = _land(bridge, monkeypatch, pick_of("x/low-model", 61.0, floor=57.0, author_overall=77.0))
    assert saved["review_second"] == "asked" and "review_second_same" not in saved and len(calls) == 1
    assert "review_second_same" not in calls[0] and not any("author's own model" in n for n in asked["notes"]), asked["notes"]


def test_the_reviewer_room_is_a_fresh_conversation_that_holds_only_the_reviewers_brief(bridge):
    """The same model reading its own work must not read it as the author: a reviewer room is a NEW conversation, made from the reviewer's brief (the diff and the
    task as any reviewer gets them) with no parent, no heir link and no copy of the author's conversation - checked on the spec/body the builder makes and on the call
    `start_reviewer` makes."""
    import inspect
    import rigcore.dispatch as D
    import rigcore.review.start as start
    author, new = "aaaaaaaa-1111-2222-3333-444444444444", "bbbbbbbb-1111-2222-3333-444444444444"
    spec = D.room_spec("reviewer", "THE REVIEWER BRIEF", ["vicus"], title="review", of=author, tools_profile="review", work_dir="/tmp/tree",
                       agent_profile="reviewer", hook_config={}, room_cid=new, key=False)
    assert spec.parent is None and spec.inherit_from is None and spec.of == author
    body = D.create_body(spec, "", {}, settings={})
    assert "parent_conversation_id" not in body and body["conversation_id"] == new != author
    assert body["initial_message"]["content"] == [{"type": "text", "text": "THE REVIEWER BRIEF"}]
    call = inspect.getsource(start.start_reviewer).split("_dispatch.start_conversation(")[1].split("**kin)")[0]
    assert "parent=" not in call and "inherit_from=" not in call and "reviewer=True" in call and 'role="reviewer"' in call and "of=cid" in call


# ---------------------------------------------------------------------------------------------------- rig-review-2026-10-22: a refusal carded under the old rule is judged once more
OLD_NONE = dict(WEAK_INFO, model="x/low-model", rating=61.0, floor=57.0, author_rating=77.0, clause="below_author")        # as written before the tolerance: no `author_tolerance`


@pytest.fixture
def rejudging(mods, monkeypatch, asked):
    """`asked` plus a fixed tolerance, and the gate publication recorded instead of run."""
    ind, _stg, start = mods
    import rigcore.merge.policy as policy
    monkeypatch.setattr(ind, "load_guard", lambda paths=None: {})
    monkeypatch.delenv("RIG_AUTHOR_TOLERANCE", raising=False)
    asked["published"] = []
    monkeypatch.setattr(policy, "publish_merge_gate", lambda cid: asked["published"].append(cid))
    return asked


def test_an_old_none_refusal_whose_reviewer_passes_the_tolerance_is_lifted_and_the_merge_goes_through_the_gate(bridge, monkeypatch, rejudging):
    m, start = bridge.module, rejudging["start"]
    _record(m, review_strength="weak", review_strength_info=dict(OLD_NONE, model="x/next-model", rating=75.0), review_second="none", review_second_head=HEAD)
    m.STATE["lang"] = "en"
    assert _gate(m)[0] is False                                                                    # held under the old rule's record
    boom = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a lifted refusal asks nothing"))     # noqa: E731
    monkeypatch.setattr(start._independence, "pick_for_task", boom)
    assert start.sweep_second_review(CID, m.recall_goal(CID), now=5000.0) == 1
    saved = m.recall_goal(CID)
    assert saved["review_strength"] == "strong" and saved["review_strength_info"]["rejudged"] == 5000.0 and saved["review_strength_info"]["author_tolerance"] == 5.0
    assert saved["review_strength_info"]["rating"] == 75.0 and saved["review_strength_info"]["clause"] == ""
    assert "review_second" not in saved and saved["review_rejudged_head"] == HEAD and saved["review_ok"] is True and not saved.get("merged")      # nothing merged here
    assert _gate(m)[0] is True and rejudging["published"] == [CID] and rejudging["started"] == []
    assert any("refusal is lifted" in n and "75" in n and "77" in n for n in rejudging["notes"]), rejudging["notes"]
    assert start.sweep_second_review(CID, saved, now=9000.0) == 0                                  # strong now: the sweep leaves it


def test_an_old_none_refusal_still_weak_asks_the_second_review_when_a_lane_reaches_the_new_bar(bridge, monkeypatch, rejudging):
    m, start = bridge.module, rejudging["start"]
    _weak_ok_row(m, review_second="none", review_second_head=HEAD, review_strength_info=OLD_NONE)
    near = pick_of("x/next-model", 75.0, floor=57.0, lane="plan", author_overall=77.0)
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: near)
    assert start.sweep_second_review("lw2", m.recall_goal("lw2"), now=5000.0) == 1
    saved = m.recall_goal("lw2")
    assert saved["review_second"] == "asked" and saved["review_second_head"] == HEAD and saved["review_min_rating"] == 72.0 and saved["review_cid"] == "rev2"
    assert "review_second_same" not in saved and saved["review_strength"] == "weak" and saved["review_rejudged_head"] == HEAD
    assert len(rejudging["started"]) == 1 and any("second review" in n for n in rejudging["notes"]), rejudging["notes"]


def test_an_old_none_refusal_with_no_lane_even_now_stays_none_says_nothing_and_is_judged_once(bridge, monkeypatch, rejudging):
    m, start = bridge.module, rejudging["start"]
    _weak_ok_row(m, review_second="none", review_second_head=HEAD, review_strength_info=OLD_NONE)
    far = pick_of("x/low-model", 61.0, floor=57.0, lane="review", author_overall=77.0)
    calls = []
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: calls.append(1) or far)
    assert start.sweep_second_review("lw2", m.recall_goal("lw2"), now=5000.0) == 1
    saved = m.recall_goal("lw2")
    assert saved["review_second"] == "none" and saved["review_rejudged_head"] == HEAD and "review_min_rating" not in saved and "review_second_same" not in saved
    assert rejudging["started"] == [] and rejudging["notes"] == [] and len(calls) == 2                      # the owner holds that card already; both reads were made
    assert start.sweep_second_review("lw2", saved, now=9000.0) == 0 and len(calls) == 2                      # bounded: each head once


def test_an_old_none_refusal_with_no_other_lane_asks_the_authors_own_model_in_a_fresh_room(bridge, monkeypatch, rejudging):
    m, start = bridge.module, rejudging["start"]
    _weak_ok_row(m, review_second="none", review_second_head=HEAD, review_strength_info=OLD_NONE)
    far = pick_of("x/low-model", 61.0, floor=57.0, lane="review", author_overall=77.0)
    near = pick_of("x/top-model", 77.0, floor=57.0, lane="strong", author_overall=77.0, same_model=True, reason="same-model review")
    monkeypatch.setattr(start._independence, "pick_for_task", _own_model_only_when_allowed(far, near))
    assert start.sweep_second_review("lw2", m.recall_goal("lw2"), now=5000.0) == 1
    saved = m.recall_goal("lw2")
    assert saved["review_second"] == "asked" and saved["review_second_same"] is True and saved["review_min_rating"] == 72.0
    assert any("author's own model" in n for n in rejudging["notes"]), rejudging["notes"]


def test_a_head_already_judged_again_and_an_overruled_one_are_left_alone(bridge, monkeypatch, rejudging):
    m, start = bridge.module, rejudging["start"]
    boom = lambda *a, **k: (_ for _ in ()).throw(AssertionError("judged already"))                 # noqa: E731
    monkeypatch.setattr(start._independence, "pick_for_task", boom)
    row = _weak_ok_row(m, review_second="none", review_second_head=HEAD, review_strength_info=OLD_NONE, review_rejudged_head=HEAD)
    assert start.sweep_second_review("lw2", row, now=5000.0) == 0
    row = _weak_ok_row(m, review_second="none", review_second_head=HEAD, review_strength_info=OLD_NONE, review_overruled=True)
    assert start.sweep_second_review("lw2", row, now=5000.0) == 0                                  # the owner's overrule: nothing to judge


# ---------------------------------------------------------------------------------------------------- rig-review-2026-10-26: no weak first reviewer that decides nothing
def _first(ind, monkeypatch, tiers, row=None, author="x/alpha-large"):
    monkeypatch.delenv("RIG_AUTHOR_TOLERANCE", raising=False)
    monkeypatch.setattr(ind, "author_served", lambda cid, row, tiers, rows_fn=None: {"model": author, "source": "spend", "shares": {author: 1.0}, "calls": 9})
    return ind.first_review_pick("c1", dict(row or {}), tiers=tiers, index=INDEX, guard={})


def test_with_no_other_model_at_the_bar_the_first_review_is_the_authors_own_model_in_a_fresh_room_and_strong(mods, monkeypatch):
    ind, stg, _start = mods
    tiers = [route("review", "x/beta-medium"), route("plan", "x/gamma-small"), route("strong", "x/alpha-large")]        # author 78, bar 73: only the author's model reaches it
    pick = _first(ind, monkeypatch, tiers)
    assert pick["model"] == "x/alpha-large" and pick["same_model"] is True and pick["fresh_same"] is True and pick["lane"] == "strong"
    assert pick["overall"] >= 73.0                                                                                        # the weak `review` lane (66) is never started
    got = stg.note_strength({}, {"round": 1}, pick)
    assert got["strength"] == stg.STRONG and got["clause"] == stg.SAME_FRESH                                              # strong at once: no second review follows


def test_with_a_model_at_the_bar_the_first_review_is_picked_as_before(mods, monkeypatch):
    ind, stg, _start = mods
    monkeypatch.setitem(INDEX, "zetahigh", {"overall": 76.0, "agentic": 70.0})
    tiers = [route("review", "x/beta-medium"), route("plan", "x/zeta-high"), route("strong", "x/alpha-large")]
    pick = _first(ind, monkeypatch, tiers)
    assert pick["model"] == "x/zeta-high" and not pick.get("same_model") and not pick.get("fresh_same")
    assert stg.note_strength({}, {"round": 1}, pick)["clause"] == ""


def test_the_authors_own_model_is_not_chosen_when_it_gave_no_verdict_or_heads_no_lane(mods, monkeypatch):
    ind, _stg, _start = mods
    tiers = [route("review", "x/beta-medium"), route("plan", "x/gamma-small"), route("strong", "x/alpha-large")]
    barred = _first(ind, monkeypatch, tiers, row={"review_void_models": ["x/alpha-large"]})
    assert barred["model"] != "x/alpha-large" and not barred.get("fresh_same")                                           # today's path: the pick as it stands
    absent = _first(ind, monkeypatch, [route("review", "x/beta-medium"), route("plan", "x/gamma-small")])
    assert absent["model"] != "x/alpha-large" and not absent.get("fresh_same")


def test_a_second_review_is_left_to_second_review(mods, monkeypatch):
    ind, _stg, _start = mods
    tiers = [route("review", "x/beta-medium"), route("strong", "x/alpha-large")]
    got = _first(ind, monkeypatch, tiers, row={"review_min_rating": 73.0})
    assert not got.get("fresh_same")                                                                                     # the record flags decide there, not the first-review door
