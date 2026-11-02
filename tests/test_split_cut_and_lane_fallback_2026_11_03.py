"""The splitter's failures, measured 2026-10-27..11-02 (gateway spend log, caller rig-autodispatch-split; CT 109 journal).

205 split calls: 54 of them spent the whole 12000-token budget (reasoning models: the reasoning is almost all of it), and a task's next ask carried the same budget, so
`no usable plan after 3 attempts (cut off, cut off, cut off)` went to a person. 23 of 66 results were "the lead lane did not answer: timed out" and the other lane
was never asked. Rules here: a cut answer is asked again with a larger budget; a lane that does not answer is followed by the other lane while time is left.

Tier 1: a fake model, real git repositories in tmp_path, no network.
"""
import importlib
import json

import conftest  # noqa: F401
from test_task_split import BIG, GOOD, PROJECT, _repo, _split


def _cut():
    out = _split().Answer("")
    out.finish = "length"
    return out


def _go(tmp_path, root, complete, **kw):
    return _split().run_split(str(root), PROJECT, "big-1", complete, str(tmp_path / "projects"), date="2026-11-03", **kw)


def _good():
    return "```json\n%s\n```" % json.dumps(GOOD)


def test_the_budget_doubles_with_each_cut_up_to_a_ceiling():
    sp = _split()
    assert [sp.budget_after_cuts(n) for n in (0, 1, 2, 3, 9)] == [12000, 24000, 36000, 36000, 36000]
    assert sp.budget_after_cuts(0) == sp.MAX_TOKENS and sp.MAX_TOKENS_CEIL == 3 * sp.MAX_TOKENS


def test_a_cut_answer_is_asked_again_with_a_larger_budget(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    budgets = []

    def lead(system, user, max_tokens=None):
        budgets.append(("lead", max_tokens))
        return _cut()

    def other(system, user, max_tokens=None):
        budgets.append(("other", max_tokens))
        return _good()
    res = _go(tmp_path, root, lead, complete_alt=other)
    assert res["status"] == "split", res.get("why")
    assert budgets == [("lead", None), ("lead", 24000), ("other", 36000)], "the first ask is the default; each cut raises the next one, the other lane's too"


def test_a_completion_without_a_budget_argument_is_called_as_before(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    answers, asked = [_cut(), _good()], []

    def complete(system, user):
        asked.append(user)
        return answers.pop(0)
    assert _go(tmp_path, root, complete)["status"] == "split" and len(asked) == 2


def test_an_answer_that_was_merely_wrong_does_not_raise_the_budget(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    answers, budgets = ["no json here", _good()], []

    def complete(system, user, max_tokens=None):
        budgets.append(max_tokens)
        return answers.pop(0)
    assert _go(tmp_path, root, complete)["status"] == "split" and budgets == [None, None]


def test_the_dispatchers_completions_take_the_budget_and_hand_it_to_the_gateway(monkeypatch):
    scouting = importlib.import_module("rigcore.dispatcher.scouting")
    sp = _split()
    seen = []
    monkeypatch.setattr(scouting._optional.rig_split, "gateway_complete", lambda *a, **kw: seen.append(kw) or "{}")
    scouting.split_complete_for("t")("s", "u", max_tokens=24000)
    scouting.split_alt_complete_for("t")("s", "u", max_tokens=36000)
    scouting.split_complete_for("t")("s", "u")
    assert [kw.get("max_tokens") for kw in seen] == [24000, 36000, None]
    assert seen[1]["lane"] == sp.FALLBACK_LANE and "lane" not in seen[0]


def test_the_first_lane_never_takes_the_other_lanes_share_of_the_deadline(monkeypatch):
    scouting = importlib.import_module("rigcore.dispatcher.scouting")
    knobs = importlib.import_module("rigcore.dispatcher.knobs")
    seen = []
    monkeypatch.setattr(scouting._optional.rig_split, "gateway_complete", lambda *a, **kw: seen.append(kw.get("deadline")) or "{}")
    monkeypatch.setattr(scouting, "step_deadline", lambda own_s: 1000.0 + own_s)
    scouting.split_complete_for("t")("s", "u")
    scouting.split_alt_complete_for("t")("s", "u")
    assert seen == [1000.0 + knobs.SPLIT_DEADLINE_S - knobs.SPLIT_ALT_RESERVE_S, 1000.0 + knobs.SPLIT_DEADLINE_S]
    assert 0 < knobs.SPLIT_ALT_RESERVE_S < knobs.SPLIT_DEADLINE_S


def test_a_lead_lane_that_timed_out_is_followed_by_the_other_lane(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    lanes = []

    def lead(system, user):
        lanes.append("lead")
        raise TimeoutError("timed out")

    def other(system, user):
        lanes.append("other")
        return _good()
    res = _go(tmp_path, root, lead, complete_alt=other)
    assert res["status"] == "split", res.get("why")
    assert lanes == ["lead", "other"]


def test_both_lanes_failing_is_unavailable_and_names_both(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})

    def lead(system, user):
        raise TimeoutError("timed out")

    def other(system, user):
        raise TimeoutError("the call's deadline is spent")
    res = _go(tmp_path, root, lead, complete_alt=other)
    assert res["status"] == "unavailable"
    assert "lead lane did not answer: timed out" in res["why"] and "deadline is spent" in res["why"]


def test_without_another_lane_a_lead_that_did_not_answer_is_unavailable_as_before(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})

    def lead(system, user):
        raise TimeoutError("timed out")
    res = _go(tmp_path, root, lead)
    assert res["status"] == "unavailable" and res["why"].endswith("timed out")
