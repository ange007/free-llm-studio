"""A first review a lane hands to the author's own model through a fallback is weak (rig-review-2026-10-24-a-first-review-on-the-authors-model-counts-as-strong):
SAME_FRESH - the author's model in a fresh room - is the second review's last resort only (`review_second_same` on the record)."""
import conftest  # noqa: F401

import rigcore.common.reviewstrength as stg

PICK = {"model": "m-author", "overall": 70.0, "floor": 50.0, "author_overall": 70.0, "author_tolerance": 5.0, "same_model": True}


def test_a_first_round_answered_by_the_authors_model_is_weak_and_says_why():
    prow, entry = {}, {"round": 1}
    got = stg.note_strength(prow, entry, dict(PICK))
    assert got["strength"] == stg.WEAK and got["clause"] == stg.SAME_FIRST
    assert prow["review_strength"] == stg.WEAK and entry["strength"] == stg.WEAK
    assert stg.bar_text(prow["review_strength_info"])                          # the refusal has words for it


def test_the_second_reviews_last_resort_on_the_authors_model_stays_strong():
    prow, entry = {"review_second_same": True}, {"round": 2}
    got = stg.note_strength(prow, entry, dict(PICK))
    assert got["strength"] == stg.STRONG and got["clause"] == stg.SAME_FRESH


def test_a_first_review_started_on_the_authors_model_in_a_fresh_room_is_strong_2026_10_26():
    """rig-review-2026-10-26: no other model at the bar - the deliberate fresh-room choice (`pick.fresh_same`) is strong, the accidental one above stays weak."""
    got = stg.note_strength({}, {"round": 1}, dict(PICK, fresh_same=True))
    assert got["strength"] == stg.STRONG and got["clause"] == stg.SAME_FRESH
    assert stg.note_strength({}, {"round": 1}, dict(PICK))["clause"] == stg.SAME_FIRST
    assert stg.note_strength({}, {"round": 1}, dict(PICK, fresh_same=True, overall=40.0))["strength"] == stg.WEAK       # the floor is never weakened


def test_another_model_is_judged_as_before():
    got = stg.note_strength({}, {"round": 1}, dict(PICK, model="m-other", same_model=False))
    assert got["strength"] == stg.STRONG and got["clause"] == ""
