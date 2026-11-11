"""rig-model-2026-10-21-the-planner-publishes-each-lanes-derived-floor.

The floor of the review lane is derived by the planner on every run (a quantile of the pool that passes its hard checks) and was printed in the report
only; `independence.review_floor` stood in with the same quantile over the models the gateway serves and got 59.9 against the planner's 57 (live,
2026-10-21). The planner now writes each lane's floor into guard.json (`lane_floors`, core `modelplan.lane_rules.publish_floors`); the reader takes the
review lane's number from there and keeps its quantile for a gateway whose file is missing or older than a day. Tier 1, no network, no I/O but a temp file.
"""
import json
import time

import conftest  # noqa: F401
import pytest

NOW = 1_800_000_000.0
INDEX = {"alphalarge": {"overall": 78.0}, "betamedium": {"overall": 66.0}, "gammasmall": {"overall": 52.0}, "deltatiny": {"overall": 40.0},
         "epsilonmid": {"overall": 60.0}}


def route(alias, model):
    return {"alias": alias, "model": model, "costs": False, "weight": 20}


TIERS = [route("code", "x/alpha-large"), route("review", "x/beta-medium"), route("plan", "x/gamma-small"), route("strong", "x/delta-tiny"),
         route("reasoning", "x/epsilon-mid")]


def document(written=NOW - 600, **review):
    """guard.json as the planner leaves it: the guard's own keys beside `lane_floors` (the shape `tests/lane-floors-published.py` pins in the core)."""
    entry = dict({"floor": 57.0, "category": "overall", "source": "derived",
                  "why": "derived 57: the 0.5 quantile of overall on 21 routes that pass the hard checks (window 70000)"}, **review)
    return {"version": 1, "written": 1, "lanes": {"review": {"verdict": "ok"}}, "floors": {"plan": 60},
            "lane_floors": {"version": 1, "written": written, "lanes": {"review": entry, "plan": {"floor": 60.0, "category": "overall", "source": "pinned", "why": "pinned"}}}}


@pytest.fixture
def ind(bridge):
    import rigcore.review.independence as module
    return module


def test_the_floor_the_planner_published_is_read_with_its_own_sentence(ind):
    got = ind.published_floor("review", document(), now=NOW)
    assert got[0] == 57.0 and got[1].startswith("published by the planner (derived 57: the 0.5 quantile of overall on 21 routes"), got
    assert ind.published_floor("plan", document(), now=NOW)[0] == 60.0                       # any lane's, by name


def test_the_reader_prefers_the_published_number_to_its_own_quantile(ind):
    own = ind.review_floor(TIERS, INDEX)
    assert own[0] == 60.0 and own[1].startswith("derived")                                   # the stand-in, as before (60 here, 57 in the planner)
    published = ind.published_floor("review", document(), now=NOW)
    assert ind.review_floor(TIERS, INDEX, published=published) == published and published[0] == 57.0
    assert ind.review_floor(TIERS, INDEX, published=None) == own                              # nothing published: the stand-in


@pytest.mark.parametrize("what, guard", [
    ("no document at all", {}),
    ("a document with no lane_floors", {"version": 1, "floors": {}}),
    ("older than a day", document(written=NOW - 86400 - 1)),
    ("stamped from the future by more than a day", document(written=NOW + 86400 + 1)),
    ("another version", {"lane_floors": {"version": 2, "written": NOW, "lanes": {"review": {"floor": 57.0, "category": "overall"}}}}),
    ("no stamp", {"lane_floors": {"version": 1, "lanes": {"review": {"floor": 57.0, "category": "overall"}}}}),
    ("no entry for the lane", {"lane_floors": {"version": 1, "written": NOW, "lanes": {"plan": {"floor": 60.0, "category": "overall"}}}}),
    ("read in another rating than overall", document(category="agentic")),
    ("a number that is not one", document(floor="high")),
    ("lanes that are not a mapping", {"lane_floors": {"version": 1, "written": NOW, "lanes": []}}),
])
def test_a_floor_that_is_missing_stale_or_not_in_the_reviews_rating_is_no_floor_published(ind, what, guard):
    assert ind.published_floor("review", guard, now=NOW) is None, what


def test_a_planner_with_no_derived_floor_is_an_answer_not_a_gap(ind):
    guard = document(floor=None, source="none", why="no derived floor: 2 rated route(s) pass the hard checks (3 needed) - nothing is refused on rating")
    got = ind.published_floor("review", guard, now=NOW)
    assert got is not None and got[0] is None and "no derived floor" in got[1], got
    assert ind.review_floor(TIERS, INDEX, published=got)[0] is None                           # nothing to be under: not the stand-in's 60


def test_pick_for_task_carries_the_published_floor_and_where_it_came_from(ind, monkeypatch):
    monkeypatch.setattr(ind, "author_served", lambda cid, row, tiers, rows_fn=None: {"model": "x/delta-tiny", "source": "spend", "shares": {}, "calls": 3})
    pick = ind.pick_for_task("c1", {}, tiers=TIERS, index=INDEX, guard=document(written=time.time() - 60))
    assert pick["floor"] == 57.0 and pick["floor_source"].startswith("published by the planner"), (pick["floor"], pick["floor_source"])
    stale = ind.pick_for_task("c1", {}, tiers=TIERS, index=INDEX, guard=document(written=time.time() - 2 * 86400))
    assert stale["floor"] == 60.0 and stale["floor_source"].startswith("derived"), (stale["floor"], stale["floor_source"])      # the stand-in
    assert ind.pick_for_task("c1", {}, tiers=TIERS, index=INDEX, guard={})["floor"] == 60.0


def test_the_document_is_read_from_the_file_the_environment_names_and_a_bad_file_is_nothing(ind, monkeypatch, tmp_path):
    path = tmp_path / "guard.json"
    monkeypatch.setenv("RIG_GUARD", str(path))
    assert ind.guard_paths() == (str(path),) and ind.load_guard() == {}                       # absent
    path.write_text("{not json", encoding="utf-8")
    assert ind.load_guard() == {}                                                              # unreadable
    path.write_text(json.dumps(document(written=time.time() - 5)), encoding="utf-8")
    assert ind.published_floor("review")[0] == 57.0                                           # read, no document passed
    monkeypatch.delenv("RIG_GUARD")
    assert ind.guard_paths() == ind.GUARD_PATHS and "/guard.json" in ind.GUARD_PATHS           # the bridge container's mount is looked at first
