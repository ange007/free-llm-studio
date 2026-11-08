"""rig-autodispatch's budget gate asks the gateway's holds, not a declared day capacity (2026-10-04).

A tick on 2026-10-04 refused for twelve hours: "nim has 5.0% of its day left; google has -350.0%", both from a `capacity:` the owner
had guessed (NIM has no daily quota at all; google's figure was 4.5x too low) while the lane's links answered. The rule now: the lane
has at least one link that is not held or spent until later than a request would wait. Tier 1: the real `budget_ok`, a usage snapshot
written to a tmp file.
"""
import json
import time

import pytest

import conftest

LINKS = [("plan", "nim"), ("plan", "nim"), ("plan-fb1", "google")]
NOW = time.time()                  # module-level only for DAY below; every hold a test checks is built from the clock at that moment (a long suite runs a test 20+ min after import)


def _row(model, until=0, kind="", why=""):
    return {"model": model, "provider": "x", "until": until, "kind": kind, "why": why}


def _snapshot(tmp_path, ad, aliases, known=True, allowances=None, limits=None, written=None):
    data = {"version": 2, "written": written if written is not None else time.time(),
            "allowances": allowances if allowances is not None else [],
            "limits": limits or {"purse": {}, "rows": []},
            "cooldowns": {"known": True, "lanes_out": {}, "holds": {"known": known, "why": "no file", "aliases": aliases}}}
    path = tmp_path / "usage.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    ad.USAGE_MIRROR = str(path)
    ad._LAST.clear()
    return data


GUESSED = [{"provider": "nim", "free": True, "day_capacity": 1000, "percent": 95.0},
           {"provider": "google", "free": True, "day_capacity": 20, "percent": 450.0}]


def test_the_guessed_day_capacity_no_longer_blocks_a_lane_whose_links_answer(autodispatch, tmp_path):
    """The incident: percent 95 and 450 of a declared capacity, nothing held anywhere -> a room may start."""
    _snapshot(tmp_path, autodispatch, {"plan": [_row("glm"), _row("nemotron")], "plan-fb1": [_row("deep")]}, allowances=GUESSED)
    fine, line = autodispatch.budget_ok("plan", LINKS)
    assert fine, line
    assert "can take a room now" in line and "day left" not in line


def test_a_lane_with_no_declared_capacity_at_all_is_still_decided_by_its_holds(autodispatch, tmp_path):
    _snapshot(tmp_path, autodispatch, {"plan": [_row("glm"), _row("nemotron")], "plan-fb1": [_row("deep")]}, allowances=[])
    assert autodispatch.budget_ok("plan", LINKS)[0]


def test_one_free_link_among_held_ones_is_enough(autodispatch, tmp_path):
    day = time.time() + 20 * 3600
    _snapshot(tmp_path, autodispatch, {"plan": [_row("glm", day, "held", "a 429 held it"), _row("nemotron", time.time() + 900, "held")],
                                       "plan-fb1": [_row("deep")]})
    fine, line = autodispatch.budget_ok("plan", LINKS)
    assert fine and "deep" in line


def test_every_link_held_for_longer_than_a_request_waits_refuses_and_names_each_link(autodispatch, tmp_path):
    day = time.time() + 20 * 3600
    _snapshot(tmp_path, autodispatch, {"plan": [_row("glm", day, "held", "a 429 held it"), _row("nemotron", time.time() + 900, "held")],
                                       "plan-fb1": [_row("deep", day, "spent", "the :free band is spent")]})
    fine, line = autodispatch.budget_ok("plan", LINKS)
    assert not fine
    assert "lane plan has no link a room could start on" in line
    assert "glm (nim) is held until" in line and "nemotron (nim) is held until" in line and "deep (google) is spent until" in line
    assert "the :free band is spent" in line
    links = autodispatch._LAST["links"]
    assert [(row["model"], row["kind"]) for row in links] == [("glm", "held"), ("nemotron", "held"), ("deep", "spent")]
    assert autodispatch._LAST["lane"] == "plan"
    assert autodispatch.note_decision("refusing: " + line) is None and autodispatch._LAST["code"] == "lane_held"


def test_a_provider_spent_until_tomorrow_blocks_its_links_and_the_others_carry_the_lane(autodispatch, tmp_path):
    tomorrow = time.time() + 9 * 3600
    spent = _row("deep", tomorrow, "spent", "paused in providers.yaml")
    _snapshot(tmp_path, autodispatch, {"plan": [_row("glm", tomorrow, "spent", "x"), _row("nemotron", tomorrow, "spent", "x")],
                                       "plan-fb1": [spent]})
    assert not autodispatch.budget_ok("plan", LINKS)[0]
    _snapshot(tmp_path, autodispatch, {"plan": [_row("glm", tomorrow, "spent", "x"), _row("nemotron")], "plan-fb1": [spent]})
    assert autodispatch.budget_ok("plan", LINKS)[0]


def test_a_short_hold_counts_as_available_because_lane_wait_covers_it(autodispatch, tmp_path):
    soon = time.time() + autodispatch.SHORT_HOLD_S - 20
    _snapshot(tmp_path, autodispatch, {"plan": [_row("glm", soon, "held"), _row("nemotron", soon, "held")],
                                       "plan-fb1": [_row("deep", soon, "held")]})
    assert autodispatch.budget_ok("plan", LINKS)[0]
    later = time.time() + autodispatch.SHORT_HOLD_S + 60
    _snapshot(tmp_path, autodispatch, {"plan": [_row("glm", later, "held"), _row("nemotron", later, "held")],
                                       "plan-fb1": [_row("deep", later, "held")]})
    assert not autodispatch.budget_ok("plan", LINKS)[0]


def test_a_hold_that_ended_since_the_snapshot_was_written_does_not_count(autodispatch, tmp_path):
    _snapshot(tmp_path, autodispatch, {"plan": [_row("glm", time.time() - 60, "held"), _row("nemotron", time.time() - 60, "held")],
                                       "plan-fb1": [_row("deep", time.time() - 5, "held")]})
    assert autodispatch.budget_ok("plan", LINKS)[0]


PAID_LINKS = [("review", "opencode"), ("review-fb1", "nim")]
PAID_ALLOWANCES = [{"provider": "opencode", "free": False}, {"provider": "nim", "free": True}]
DAY = NOW + 20 * 3600


def _paid_rows(on):
    return {"rows": [{"lane": "opencode", "lane_on": on}], "purse": {"rolling": {"percent": 10}}}


def test_a_paid_link_counts_only_when_its_lane_is_on_and_the_purse_is_not_spent(autodispatch, tmp_path):
    aliases = {"review": [_row("sub")], "review-fb1": [_row("nemo", DAY, "held")]}
    _snapshot(tmp_path, autodispatch, aliases, allowances=PAID_ALLOWANCES, limits=_paid_rows(True))
    fine, line = autodispatch.budget_ok("review", PAID_LINKS)
    assert fine, line
    _snapshot(tmp_path, autodispatch, aliases, allowances=PAID_ALLOWANCES, limits=_paid_rows(False))
    fine, line = autodispatch.budget_ok("review", PAID_LINKS)
    assert not fine and "the paid link is not switched on" in line
    spent = {"rows": [{"lane": "opencode", "lane_on": True}], "purse": {"rolling": {"percent": 99}}}
    _snapshot(tmp_path, autodispatch, aliases, allowances=PAID_ALLOWANCES, limits=spent)
    fine, line = autodispatch.budget_ok("review", PAID_LINKS)
    assert not fine and "paid purse is 99%" in line


def test_a_free_link_still_works_while_the_purse_is_spent(autodispatch, tmp_path):
    spent = {"rows": [{"lane": "opencode", "lane_on": True}], "purse": {"rolling": {"percent": 99}}}
    _snapshot(tmp_path, autodispatch, {"review": [_row("sub")], "review-fb1": [_row("nemo")]}, allowances=PAID_ALLOWANCES, limits=spent)
    fine, line = autodispatch.budget_ok("review", PAID_LINKS)
    assert fine and "nemo (nim)" in line and "paid purse is 99%" in line


def test_holds_the_gateway_has_not_published_refuse_rather_than_guess(autodispatch, tmp_path):
    _snapshot(tmp_path, autodispatch, {}, known=False)
    fine, line = autodispatch.budget_ok("plan", LINKS)
    assert not fine and "has not said which links it holds" in line and "no file" in line


def test_a_snapshot_without_a_holds_section_refuses_the_same_way(autodispatch, tmp_path):
    data = _snapshot(tmp_path, autodispatch, {})
    del data["cooldowns"]["holds"]
    (tmp_path / "usage.json").write_text(json.dumps(data), encoding="utf-8")
    assert not autodispatch.budget_ok("plan", LINKS)[0]


def test_a_config_the_gateway_does_not_list_is_unreadable_not_free(autodispatch, tmp_path):
    day = time.time() + 20 * 3600
    _snapshot(tmp_path, autodispatch, {"plan": [_row("glm", day, "held")]})
    fine, line = autodispatch.budget_ok("plan", LINKS)
    assert not fine and "unreadable:" in line and "the gateway lists 1 deployment(s)" in line


def test_the_old_day_left_gate_is_gone(autodispatch):
    assert not hasattr(autodispatch, "MIN_HEADROOM")
    assert "AUTODISPATCH_MIN_HEADROOM" not in open(conftest.AUTODISPATCH_PATH, encoding="utf-8").read()


@pytest.mark.parametrize("age_min", [0, 59])
def test_the_snapshot_checks_before_the_lane_are_unchanged(autodispatch, tmp_path, age_min):
    _snapshot(tmp_path, autodispatch, {"plan": [_row("glm")], "plan-fb1": [_row("d")]}, written=time.time() - age_min * 60)
    assert autodispatch.budget_ok("plan", [("plan", "nim"), ("plan-fb1", "google")])[0]
    _snapshot(tmp_path, autodispatch, {}, written=time.time() - 3 * 3600)
    fine, line = autodispatch.budget_ok("plan", LINKS)
    assert not fine and "min old" in line
