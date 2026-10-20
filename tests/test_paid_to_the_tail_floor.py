"""`paid_to_the_tail` (model-plan) moves a free deployment in front of a paid one only if that free deployment may LEAD the lane.

Measured 2026-10-06 22:58 on the gateway: `code`, `reasoning` and `review` were led by a weak lite model and `arbiter`'s strong
head was replaced by a flash one, because the pass moved every paid row behind ANY free row, whatever the lane's floor said.
The pass now asks the ranking's own head admission (`may_lead`: not `head_blocked`, rated at or above the lane's `min_quality`)
and moves nothing else. Fixtures only.
"""
import conftest
from test_model_plan_quality_first import _evidence, _pol, _row

LANE = "reasoning"
FLOOR = {"want": "quality", "request_tokens": 70000, "rating_category": "agentic", "min_quality": 55}
PAID = "opencode-go"


def _world(tmp_path, order):
    """A module, a policy where `reasoning` is paid-fallback-only, and the lane written in `order`: a list of rows."""
    module = conftest.load_model_plan(tmp_path)
    pol = _pol(paid={PAID: True}, paid_tiers=[LANE], paid_fallback_only=[LANE], tiers={LANE: FLOOR},
               enabled=["nim", "groq", PAID])
    _evidence(module, proven=[(row["provider"], row["id"]) for row in order])
    cfg = {"model_list": [module.as_entry(LANE if n == 0 else "%s-fb%d" % (LANE, n), row) for n, row in enumerate(order)],
           "router_settings": {"fallbacks": []}}
    return module, pol, cfg


def _paid(id_="strong-paid"):
    return _row(PAID, id_, agentic=90.0, free=False)


def _models(cfg):
    return [e["litellm_params"]["model"].split("/")[-1] for e in cfg["model_list"]]


def _tail(module, pol, cfg, order):
    leads = {LANE: module.leading_deployments(order, LANE, pol)}
    module.paid_to_the_tail(cfg, pol, leads)
    return leads


def test_a_weak_free_model_does_not_take_the_head_from_a_paid_one(tmp_path):
    order = [_paid(), _row("nim", "weak-lite", agentic=11.2)]
    module, pol, cfg = _world(tmp_path, order)
    leads = _tail(module, pol, cfg, order)
    assert leads[LANE] == set(), "nothing in this lane may lead but the paid row"
    assert _models(cfg) == ["strong-paid", "weak-lite"], "the paid head stays: a free model under the floor never leads"
    assert module.paid_fallback_violations(cfg, pol, leads) == [], "and that is not an offence"
    assert module.paid_fallback_violations(cfg, pol), "while a file checked without the lane's plan still counts every free row"


def test_an_unrated_free_model_does_not_take_the_head_either(tmp_path):
    order = [_paid(), _row("nim", "unrated", quality=None)]
    module, pol, cfg = _world(tmp_path, order)
    _tail(module, pol, cfg, order)
    assert _models(cfg) == ["strong-paid", "unrated"]


def test_a_free_model_that_clears_the_floor_goes_in_front_and_the_weak_one_stays_behind_the_paid_row(tmp_path):
    order = [_paid(), _row("nim", "weak-lite", agentic=11.2), _row("groq", "good-free", agentic=70.0)]
    module, pol, cfg = _world(tmp_path, order)
    leads = _tail(module, pol, cfg, order)
    assert _models(cfg) == ["good-free", "strong-paid", "weak-lite"]
    assert module.paid_fallback_violations(cfg, pol, leads) == []


def test_only_the_paid_rows_are_moved_a_lane_with_no_paid_row_keeps_its_order(tmp_path):
    order = [_row("nim", "weak-lite", agentic=11.2), _row("groq", "good-free", agentic=70.0)]
    module, pol, cfg = _world(tmp_path, order)
    _tail(module, pol, cfg, order)
    assert _models(cfg) == ["weak-lite", "good-free"], "this pass is not a ranking; it never promotes one free row over another"


def test_a_weak_head_the_ranking_chose_stays_and_the_good_free_row_still_passes_the_paid_one(tmp_path):
    order = [_row("nim", "weak-lite", agentic=11.2), _paid(), _row("groq", "good-free", agentic=70.0)]
    module, pol, cfg = _world(tmp_path, order)
    _tail(module, pol, cfg, order)
    assert _models(cfg) == ["weak-lite", "good-free", "strong-paid"]


def test_a_lane_this_run_did_not_plan_is_left_alone(tmp_path):
    order = [_paid(), _row("groq", "good-free", agentic=70.0)]
    module, pol, cfg = _world(tmp_path, order)
    assert module.paid_to_the_tail(cfg, pol, {}) == []
    assert _models(cfg) == ["strong-paid", "good-free"]
