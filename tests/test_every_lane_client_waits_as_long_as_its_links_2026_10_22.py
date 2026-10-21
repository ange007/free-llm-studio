"""2026-10-22: the planner writes a reasoning role's head (review, plan, arbiter, ...) with its role's bound, 300 s, and the lane a chain budget of
450 s, so a slow but strong model may lead it. The rig's clients gave up sooner: a room's LLM client at SDK_LLM_TIMEOUT (270 s, longer only on
the strong rung) and a single completion at 150 s. Every lane is now read the same way (`gateway.lane_timeout` -> `ladder.rung_timeout`):
never below the usual timeout, longer where the lane's own links may take longer. Tier 1, no network."""
import rigcore.gateway as gateway

ROWS = [{"alias": "code", "timeout": 120}, {"alias": "code-fb1", "timeout": 120},
        {"alias": "review", "timeout": 300}, {"alias": "review-fb1", "timeout": 120},
        {"alias": "strong", "timeout": 120, "p90": 200}]


def test_a_room_lane_keeps_the_usual_timeout():
    assert gateway.lane_timeout("code", base=270, rows=ROWS) == 270


def test_a_reasoning_lane_with_a_slow_head_gets_a_client_that_waits_for_it():
    assert gateway.lane_timeout("review", base=270, rows=ROWS) >= 450
    assert gateway.lane_timeout("review-fb1", base=270, rows=ROWS) >= 450, "a link is read as its lane"


def test_a_single_completion_on_a_slow_lane_waits_longer_than_its_150_s_default():
    assert gateway.lane_timeout("review", base=150, rows=ROWS) >= 450
    assert gateway.lane_timeout("code", base=150, rows=ROWS) == 180, "1.5 x the 120 s link, rounded to the step"


def test_an_unlisted_lane_or_no_lane_keeps_the_base():
    assert gateway.lane_timeout("nowhere", base=270, rows=ROWS) == 270
    assert gateway.lane_timeout("", base=150, rows=ROWS) == 150
