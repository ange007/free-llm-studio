"""rig-review-2026-10-24-a-reviewer-answered-by-a-fallback.

2026-10-23 on CT 109: pie-js-30 s4 (2e79ccc0), efi-a11y-combobox s1 (ae9e1bc3) and pie-js-text-styles s1 (bb675915) ended as the owner's cards
(`merge.weak_approval`). The reviewer rooms were sent to lane heads rated 74.7 and 77 against a bar of 72 (floor 61.2, the author's 77 less 5);
every call of those heads failed and a 70.7 link of the same chain answered - the first round and the second review alike, both judged weak by
the model that answered (`independence.judged_pick`, right), `review_second: done`, the owner's. A round answered by another model than the one
asked, while the asked one would have cleared the bar, is now not the reviewer's word on the head: the asked model is left out of the next pick
and a second review that landed that way is asked again, at most `reviewstrength.REASK_MAX` times per head.
Tier 1, no network; the ratings are the evidence's, the model names are not the point."""
import time

import conftest  # noqa: F401
import pytest

from test_weak_reviewer_approves_alone_2026_10_21 import HEAD, _land, _weak_ok_row, asked, mods, pick_of, route  # noqa: F401

# the evidence's ratings: the head the room was sent to (74.7, never answered), the author's model (77), the link that answered (70.7), a model at the bar
INDEX = {"headflash": {"overall": 74.7, "agentic": 66.3}, "authortop": {"overall": 77.0, "agentic": 78.5}, "linkmid": {"overall": 70.7, "agentic": 78.3},
         "otherbar": {"overall": 74.2, "agentic": 60.0}}
FLOOR = 61.2
ASKED = pick_of("g/head-flash", 74.7, floor=FLOOR, author_overall=77.0, author_model="s/author-top")
# the round as the landing judges it: answered by the link, the head it was sent to named and rated
FELL = pick_of("q/link-mid", 70.7, floor=FLOOR, author_overall=77.0, author_model="s/author-top", picked_model="g/head-flash", picked_overall=74.7,
               reviewer_source="spend")
AT_BAR = pick_of("o/other-bar", 74.2, floor=FLOOR, author_overall=77.0, lane="plan")
# a record written before this: the landed info names the asked model but not its rating (2e79ccc0 as it stands, without the owner's overrule)
OLD_DONE = {"strength": "weak", "model": "q/link-mid", "rating": 70.7, "floor": FLOOR, "floor_source": "published by the planner", "author_rating": 77.0,
            "author_tolerance": 5.0, "source": "spend", "picked_model": "g/head-flash", "clause": "below_author", "why": "rated 70.7, under the author's 77 by more than 5"}
SECOND_ASKED = dict(review_second="asked", review_second_head=HEAD, review_min_rating=72.0, review_rounds=1, review_ok=True, review_ok_head=HEAD,
                    review_strength="weak", review_rounds_history=[{"round": 1, "verdict": "ok", "findings": [], "at": 1.0}])


def _guard(ind):
    return {"lane_floors": {"version": 1, "written": time.time(), "lanes": {"review": {"floor": FLOOR, "category": "overall"}}}}


# ---------------------------------------------------------------------------------------------------- who answered against who was asked
def test_the_evidences_reviewer_room_is_judged_by_the_link_and_names_the_head_it_was_sent_to_and_its_rating(mods):
    ind, stg, _start = mods
    rows = lambda alias: ([{"served": "s/author-top", "t": 10 ** 9 + i, "ok": True, "lane": "review"} for i in range(28)]          # noqa: E731
                          + [{"served": "q/link-mid", "t": 10 ** 9 + i, "ok": True, "lane": "review"} for i in range(20)]
                          + [{"served": "q2/link-mid", "t": 10 ** 9 + i, "ok": True, "lane": "review"} for i in range(7)]
                          + [{"served": "g/head-flash", "t": 10 ** 9 + i, "ok": False, "lane": "review"} for i in range(2)])   # the head: two calls, both failed
    judged = ind.judged_pick("rv1", ASKED, INDEX, rows_fn=rows)
    assert (judged["model"], judged["overall"], judged["picked_model"], judged["picked_overall"]) == ("q/link-mid", 70.7, "g/head-flash", 74.7)
    got = stg.assess(judged)
    assert got["strength"] == stg.WEAK and got["clause"] == stg.BELOW_AUTHOR and got["picked_rating"] == 74.7
    assert stg.answered_under_ask(got) is True


def test_only_a_weak_round_whose_asked_model_would_have_cleared_the_bar_was_answered_under_the_ask(mods):
    _ind, stg, _start = mods
    assert stg.answered_under_ask(stg.assess(FELL)) is True
    assert stg.answered_under_ask(stg.assess(dict(FELL, picked_overall=70.7))) is False          # the asked one was under the bar too: weak as it is
    assert stg.answered_under_ask(stg.assess(dict(FELL, picked_overall=None))) is False          # nothing known of the asked one
    assert stg.answered_under_ask(stg.assess(dict(FELL, model="o/other-bar", overall=74.2))) is False     # another model answered, at the bar: strong
    assert stg.answered_under_ask(stg.assess(pick_of("q/link-mid", 70.7, floor=FLOOR, author_overall=77.0))) is False   # judged by its head (a static review)
    assert stg.answered_under_ask(stg.assess(dict(FELL, model="u/unrated", overall=None))) is True        # an unrated link answered: unknown, weak, under the ask
    assert stg.answered_under_ask(None) is False and stg.answered_under_ask(OLD_DONE) is False            # a record from before carries no rating of the asked one


def test_the_next_pick_of_the_head_leaves_out_the_lane_head_that_did_not_answer_it(mods, monkeypatch):
    ind, stg, _start = mods
    monkeypatch.delenv("RIG_AUTHOR_TOLERANCE", raising=False)
    monkeypatch.setattr(ind, "author_served", lambda cid, row, tiers, rows_fn=None: {"model": "s/author-top", "source": "spend", "shares": {"s/author-top": 1.0}, "calls": 9})
    tiers = [route("review", "g/head-flash"), route("plan", "o/other-bar"), route("reasoning", "s/author-top"), route("review-fb3", "q/link-mid")]
    row = {"review_ok_head": HEAD, "review_min_rating": 72.0, "review_second": "pending", "review_second_head": HEAD}
    assert ind.pick_for_task("c1", dict(row), tiers=tiers, index=INDEX, guard=_guard(ind))["model"] == "g/head-flash"     # both reach the bar: the head ranks first
    left_out = dict(row, review_unanswered={"head": HEAD, "models": ["g/head-flash"], "asks": 1})
    assert stg.unanswered_models(left_out) == ["g/head-flash"]
    assert ind.pick_for_task("c1", left_out, tiers=tiers, index=INDEX, guard=_guard(ind))["model"] == "o/other-bar"
    other_head = dict(left_out, review_ok_head="0ther000")                                       # it was another head's: not this one's business
    assert stg.unanswered_models(other_head) == [] and ind.pick_for_task("c1", other_head, tiers=tiers, index=INDEX, guard=_guard(ind))["model"] == "g/head-flash"


# ---------------------------------------------------------------------------------------------------- landing: asked again, bounded
def test_a_first_round_answered_by_a_link_asks_the_second_review_without_the_head_that_did_not_answer(bridge, monkeypatch, asked):
    _ind, stg, start = mods_of(asked)
    seen = []
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: seen.append(dict(row)) or AT_BAR)
    _got, saved = _land(bridge, monkeypatch, FELL)
    assert saved["review_strength"] == "weak" and saved["review_strength_info"]["picked_rating"] == 74.7
    assert saved["review_unanswered"] == {"head": HEAD, "models": ["g/head-flash"], "asks": 0}      # a first round: remembered, nothing to ask again
    assert saved["review_second"] == "asked" and len(asked["started"]) == 1
    assert seen and all(stg.unanswered_models(r) == ["g/head-flash"] for r in seen)


def test_a_second_review_answered_by_a_link_under_the_bar_is_asked_again_not_done(bridge, monkeypatch, asked):
    """2e79ccc0 round 3, ae9e1bc3 round 3, bb675915 round 2: the second review also fell to the 70.7 link and was `done` - the owner's card."""
    _ind, stg, start = mods_of(asked)
    seen = []
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: seen.append(dict(row)) or AT_BAR)
    _got, saved = _land(bridge, monkeypatch, FELL, **SECOND_ASKED)
    assert saved["review_second"] == "asked" and saved["review_cid"] == "rev2" and len(asked["started"]) == 1
    assert saved["review_unanswered"] == {"head": HEAD, "models": ["g/head-flash"], "asks": 1} and saved["review_min_rating"] == 72.0
    assert seen and stg.unanswered_models(seen[-1]) == ["g/head-flash"]
    assert stg.waiting_for_second(saved) is True                                                   # the rig's wait, not a decision for the owner
    assert any("second review" in n for n in asked["notes"]), asked["notes"]


def test_the_second_review_is_asked_again_at_most_reask_max_times_per_head(bridge, monkeypatch, asked):
    _ind, stg, start = mods_of(asked)
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: AT_BAR)
    spent = {"head": HEAD, "models": ["g/head-flash", "o/other-bar"], "asks": stg.REASK_MAX}
    _got, saved = _land(bridge, monkeypatch, dict(FELL, picked_model="p/third-head"), review_unanswered=spent, **SECOND_ASKED)
    assert saved["review_second"] == "done" and asked["started"] == []                              # the bound is reached: the owner's
    assert saved["review_unanswered"]["asks"] == stg.REASK_MAX and saved["review_unanswered"]["models"][-1] == "p/third-head"
    assert stg.next_key(saved) == "merge.weak_short"                                                # and the card says every answer stayed under the bar


def test_a_second_review_answered_at_the_bar_is_done(bridge, monkeypatch, asked):
    _ind, _stg, start = mods_of(asked)
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: AT_BAR)
    _got, saved = _land(bridge, monkeypatch, AT_BAR, **SECOND_ASKED)
    assert saved["review_strength"] == "strong" and saved["review_second"] == "done" and asked["started"] == [] and "review_unanswered" not in saved


# ---------------------------------------------------------------------------------------------------- 2026-10-26: a second review counts only at the bar
# 1e09d3a4 (bar 72: the author's 77 less 5) and 5f91db9d (bar 65.6: 70.6 less 5): the second review was sent to a 61.1 head and answered by it (1e09d3a4)
# or by the author's own model through a fallback link (5f91db9d) - `answered_under_ask` saw a head under the bar and the round was `done`, `asks: 0`.
LOW = pick_of("n/low-head", 61.1, floor=57.5, author_overall=77.0, author_model="s/author-top", lane="strong")


def test_a_second_review_answered_by_the_model_asked_under_the_bar_is_asked_again(bridge, monkeypatch, asked):
    """1e09d3a4: round 2 answered by the 61.1 model it was sent to (picked_model == model), bar 72; `review_second: done`, `asks: 0`."""
    _ind, stg, start = mods_of(asked)
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: AT_BAR)
    answered = dict(LOW, picked_model="n/low-head", picked_overall=61.1, reviewer_source="spend", answered_other=False)
    _got, saved = _land(bridge, monkeypatch, answered, **SECOND_ASKED)
    assert saved["review_strength"] == "weak" and stg.lands_short(saved["review_strength_info"], True)
    assert saved["review_second"] == "asked" and saved["review_cid"] == "rev2" and len(asked["started"]) == 1
    assert saved["review_unanswered"] == {"head": HEAD, "models": ["n/low-head"], "asks": 1}


def test_a_second_review_the_authors_model_answered_through_a_fallback_is_asked_again(bridge, monkeypatch, asked):
    """5f91db9d: sent to the 61.1 head, answered by the author's own model (70.6) through a link - weak `same_model_first`, `done`, `asks: 0`."""
    _ind, _stg, start = mods_of(asked)
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: AT_BAR)
    own = dict(LOW, model="q/author-mid", overall=70.6, author_overall=70.6, author_model="q/author-mid", same_model=True,
               picked_model="n/low-head", picked_overall=61.1, reviewer_source="spend", answered_other=True)
    _got, saved = _land(bridge, monkeypatch, own, **dict(SECOND_ASKED, review_min_rating=65.6))
    assert saved["review_strength_info"]["clause"] == "same_model_first"
    assert saved["review_second"] == "asked" and len(asked["started"]) == 1 and saved["review_unanswered"]["asks"] == 1


def test_a_first_round_under_the_bar_asked_of_a_head_under_it_is_only_weak(mods):
    """The landing rule for a FIRST round is unchanged: it asks the second review, it is not asked again itself."""
    _ind, stg, _start = mods
    got = stg.assess(dict(LOW, picked_model="n/low-head", picked_overall=61.1))
    assert got["strength"] == stg.WEAK and stg.lands_short(got, False) is False and stg.lands_short(got, True) is True
    assert stg.lands_short(stg.assess(AT_BAR), True) is False and stg.lands_short(None, True) is False


def test_whether_another_model_answered_is_read_through_the_one_identity(mods):
    """`judged_pick` says `answered_other` by `canonical`: a lane head and the spend log that spell one model two ways are one model."""
    ind, stg, _start = mods
    index = dict(INDEX, qwen3827b={"overall": 70.6})
    rows = lambda alias: [{"served": "openai/Qwen3.8-27B", "t": 10 ** 9 + i, "ok": True, "lane": "review"} for i in range(5)]     # noqa: E731
    asked_pick = pick_of("openai/Qwen/Qwen3.8-27B", 70.6, floor=FLOOR, author_overall=77.0)
    judged = ind.judged_pick("rv1", asked_pick, index, rows_fn=rows)
    assert judged["answered_other"] is False
    got = stg.assess(judged)
    assert got["answered_other"] is False and stg.answered_under_ask(got) is False      # weak (70.6 < 72) as itself, not "answered under the ask"


def test_the_reader_a_second_review_starts_must_reach_the_bar(mods):
    _ind, stg, start = mods
    assert stg.reaches_bar(AT_BAR, 72.0) is True and stg.reaches_bar(LOW, 72.0) is False
    own = pick_of("s/author-top", 77.0, floor=FLOOR, author_overall=77.0, same_model=True, lane="lead")
    assert stg.reaches_bar(own, 72.0) is False and stg.reaches_bar(own, 72.0, same_ok=True) is True
    second = {"review_min_rating": 72.0}
    assert start.second_reader_short("c1", second, LOW) and not start.second_reader_short("c1", second, AT_BAR)
    assert start.second_reader_short("c1", dict(second, review_second_same=True), own) == ""
    assert start.second_reader_short("c1", {}, LOW) == "", "a first review is not held to the second review's bar"


def test_a_static_second_read_that_does_not_land_starts_no_room_under_the_bar(mods, monkeypatch):
    """1e09d3a4 (11:03 UTC 2026-10-26) and aa54c740 (19:26 UTC 2026-10-25): the second review's pick was the author's own model on `lead` (77, bar 72);
    the static read did not land (one and two `lead` calls on the bridge key), the agent-pool pick fell back to its ranking and a room was started on
    `strong`, headed by the 61.1 model. Now nothing starts: `second_review` keeps the ask `pending` and asks again."""
    _ind, _stg, start = mods
    row = {"branch": "task/x", "projects": ["demo"], "review_min_rating": 72.0, "review_second": "pending", "review_second_head": HEAD,
           "review_second_same": True, "review_ok_head": HEAD}
    own = pick_of("s/author-top", 77.0, floor=FLOOR, author_overall=77.0, same_model=True, lane="lead", reason="same-model review",
                  author_model="s/author-top", author_source="spend")
    picks = [own, dict(LOW, reason="lower-rated reviewer", author_source="spend")]
    pools = []
    monkeypatch.setattr(start, "drop_review_if_subject_over", lambda cid: "")
    monkeypatch.setattr(start, "review_refused", lambda cid, projects, branch: "")
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(start._records, "update_goal", lambda cid, fn: fn(dict(row)))
    monkeypatch.setattr(start._git, "branch_head", lambda cid, project: HEAD)
    monkeypatch.setattr(start._recheck, "state", lambda r, head: None)
    monkeypatch.setattr(start._independence, "first_review_pick", lambda cid, r, pool=None: pools.append(pool) or picks[len(pools) - 1])
    monkeypatch.setattr(start._static, "run_static_review", lambda *a, **kw: None)
    monkeypatch.setattr(start._dispatch, "start_conversation", lambda *a, **kw: pytest.fail("no reviewer room under the bar"))
    assert start.start_reviewer("c1", ["demo"], "task/x", "t") is None
    assert pools == [None, start._independence.AGENT_POOL]


def test_the_wait_for_a_reader_does_not_count_a_head_that_did_not_answer(bridge, monkeypatch, asked):
    _ind, _stg, start = mods_of(asked)
    m = bridge.module
    excluded = []
    monkeypatch.setattr(start._independence, "bar_reachable", lambda need, exclude=(): excluded.append(list(exclude)) or False)
    far = pick_of("q/link-mid", 70.7, floor=FLOOR, author_overall=77.0)
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **kw: far)
    row = _weak_ok_row(m, review_strength_info=dict(OLD_DONE, picked_rating=74.7), review_unanswered={"head": HEAD, "models": ["g/head-flash"], "asks": 1},
                       review_void_models=["v/void-one"])
    start.second_review("lw2", row, now=1000.0)
    assert excluded == [["v/void-one", "g/head-flash"]] and m.recall_goal("lw2")["review_second"] == "none"


def test_the_three_rooms_the_owner_overruled_are_left_alone(bridge, monkeypatch, asked):
    """2e79ccc0, ae9e1bc3 and bb675915 were overruled from the panel at 23:54 UTC on 2026-10-23: the owner's word, nothing is asked again."""
    _ind, _stg, start = mods_of(asked)
    m = bridge.module
    boom = lambda *a, **k: (_ for _ in ()).throw(AssertionError("an overruled approval is the owner's"))    # noqa: E731
    monkeypatch.setattr(start._independence, "pick_for_task", boom)
    monkeypatch.setattr(start._independence, "load_ratings", boom)
    row = _weak_ok_row(m, review_strength_info=OLD_DONE, review_second="done", review_second_head=HEAD, review_overruled=True, review_overruled_by="panel")
    assert start.sweep_second_review("lw2", row, now=5000.0) == 0 and "review_unanswered" not in m.recall_goal("lw2")


def mods_of(asked_fixture):
    """The modules the `asked` fixture works on (the `mods` fixture's triple)."""
    start = asked_fixture["start"]
    import rigcore.common.reviewstrength as stg
    return start._independence, stg, start


def test_a_first_review_answered_by_the_authors_model_through_a_fallback_stays_weak_2026_10_26(mods):
    """The fresh-room door is a choice made at the pick (`fresh_same`); a link that fell to the author's model is judged without it."""
    _ind, stg, _start = mods
    fell = dict(FELL, model="s/author-top", overall=77.0, same_model=True)
    got = stg.note_strength({}, {"round": 1}, fell)
    assert got["strength"] == stg.WEAK and got["clause"] == stg.SAME_FIRST
