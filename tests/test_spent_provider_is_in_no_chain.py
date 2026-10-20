"""A provider whose quota is used up until a known time is in NO chain until that time (wave 1 of the model-allocation review, change 2).

It used to be demoted: planned at zero capacity, kept at the back of every chain, and kept as the LAST link of a lane that had no other. The
gateway's quota gate drops it at call time by the same record (`quota_state.spent_all`), so the planned links were dead until the reset -
5 of review's 7 links on 2026-10-07 while the provider had served nothing for 15 days. Now the planner reads that record and the provider's
models are not candidates at all; the reset passes, the state says nothing, and the next plan places them again.

The real `model-plan` on fixtures, driven the way test_lane_membership.py drives it (`run`: a fixture catalogue, policy and quota state).
"""
from test_gateway_paid_free_audit import _spent_world
from test_lane_membership import NOW


def _routes(cfg, needle):
    """`[(row name, route)]` of every deployment of the written config whose route contains `needle`, in any lane."""
    return [(e["model_name"], e["litellm_params"]["model"]) for e in cfg["model_list"] if needle in e["litellm_params"]["model"]]


def test_a_spent_provider_is_in_no_lane_while_a_fresh_one_is_in_the_lane_it_rates_highest_in(tmp_path, monkeypatch, capsys):
    module, cfg, out = _spent_world(tmp_path, monkeypatch, capsys, "fresh", 10.0)
    assert _routes(cfg, "glm-x"), "control: unspent, the subscription's model is planned"
    module, cfg, out = _spent_world(tmp_path, monkeypatch, capsys, "spent", 100.0)
    assert _routes(cfg, "glm-x") == [], "spent until the reset: no row of any lane, head or tail - a link the gate drops is not a link"
    assert "opencode-go has a used-up quota window" in out and "in no lane until then" in out
    assert "left out of every lane" in out
    assert _routes(cfg, "free-"), "the lanes are still served by the provider that has quota"


def test_the_provider_returns_by_itself_when_the_state_stops_saying_it_is_spent(tmp_path, monkeypatch, capsys):
    module, cfg, _out = _spent_world(tmp_path, monkeypatch, capsys, "spent", 100.0)
    assert set(module.spent_quotas(now=NOW)) == {"opencode-go"} and _routes(cfg, "glm-x") == []
    assert module.spent_quotas(now=NOW + 11 * 86400) == {}, "past the window's reset the record says nothing: the next plan places it"
    _module, cfg, out = _spent_world(tmp_path, monkeypatch, capsys, "after", 10.0)         # the state a re-plan at the reset reads
    assert _routes(cfg, "glm-x") and "used-up quota window" not in out


def test_a_paced_subscription_keeps_the_models_its_catalogue_marks_free(tmp_path, monkeypatch, capsys):
    """Calls to a vendor-marked free model do not move the subscription's usage meter, so a used-up window leaves them planned."""
    from test_gateway_paid_free_audit import _catalogue, _model, _policy, purse_row, run
    catalogue = {"nim": _catalogue()["nim"],
                 "opencode-go": [_model("opencode-go", "glm-x", quality=95, free=False, included=True),
                                 _model("opencode-go", "kimi-free", quality=90, free=True, included=True)]}
    policy = _policy(enabled=["nim"], paid={"opencode-go": True}, paid_tiers=["plan"])
    _module, cfg, out = run(tmp_path, monkeypatch, capsys, "paced", policy, catalogue=catalogue, rows={"opencode-go": purse_row(100.0)})
    assert "opencode-go has a used-up quota window" in out
    assert _routes(cfg, "kimi-free"), "the free model stays in a lane while the window is used up: %s" % out[-2000:]
    assert _routes(cfg, "glm-x") == [], "the paid model is out until the reset"
    assert "opencode-go: 1 model(s) left out of every lane" in out
