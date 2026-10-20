"""Where GitHub Copilot stands in the lanes, and which of its models are placed.

rig-model-2026-10-04-github-copilot-last-hope, reworked by rig-model-2026-10-05-lane-membership-is-one-setting:
Copilot is a member of `lead` and `last-chance` through the same `lead:` / `last_chance:` blocks every provider uses,
and its allowance (a small monthly count of requests, in the quota state) makes it SCARCE - the last link of those
lanes, never a link of a room lane (test_lane_membership.py). Here: its capacity is the quota state's daily spread,
and only the models its plan has been shown to allow are placed (`tail_verified` / `copilot_quota.verified`).
The real `model-plan` (`main()` with `--apply --write`) on fixtures.
"""
import json
import os

import conftest
from test_last_chance import _catalogue, _model, _rows                       # noqa: F401
from test_lane_membership import RESET, SKU, copilot_rows, counted_row, pol, run

LITELLM = conftest.GATEWAY_DIR
QUOTA = {"github_copilot": counted_row()}


def test_with_nothing_else_marked_the_queue_is_copilot_alone_and_a_marked_priced_provider_still_ends_it(
        tmp_path, monkeypatch, capsys):
    _module, cfg, out = run(tmp_path, monkeypatch, capsys, "alone", pol(), rows=QUOTA)
    assert [m for _n, m in _rows(cfg, "last-chance")] == ["github_copilot/kimi-k3", "github_copilot/gpt-5-mini"]
    assert "scarce: after the free links, no money" in out
    policy = pol(enabled=["nim", "openrouter", "github_copilot"], paid={"openrouter": True},
                 last_chance={"openrouter": 1, "github_copilot": 2})
    _module, cfg, _out = run(tmp_path, monkeypatch, capsys, "priced", policy, rows=QUOTA)
    assert [m.split("/")[0] for _n, m in _rows(cfg, "last-chance")] == [
        "github_copilot", "github_copilot", "openrouter", "openrouter"]


def test_a_long_free_chain_cannot_push_copilot_off_the_end_of_lead(tmp_path, monkeypatch, capsys):
    many = {"nim": [_model("nim", "nvidia/m%d" % n, quality=80 - n) for n in range(12)], "github_copilot": copilot_rows()}
    _module, cfg, out = run(tmp_path, monkeypatch, capsys, "long", pol(lead_chain_max=3), catalogue=many, rows=QUOTA)
    lead = [m for _n, m in _rows(cfg, "lead")]
    assert lead[-2:] == ["github_copilot/kimi-k3", "github_copilot/gpt-5-mini"] and lead[0].startswith("nvidia_nim/")
    assert not any("weak-thing" in m for m in lead), "under the lane's quality floor"
    assert "scarce: the last links" in out


def test_the_capacity_is_the_quota_states_daily_spread_divided_by_what_a_call_costs(tmp_path, monkeypatch, capsys):
    module, _cfg, _out = run(tmp_path, monkeypatch, capsys, "cap", pol(), rows=QUOTA)
    assert module.scarce_capacity("github_copilot", {}) == 14
    assert module.scarce_capacity("github_copilot", {"premium_multiplier": 3}) == 4
    assert module.scarce_capacity("nim", {}) is None, "an account with no counted reading keeps the policy's figure"
    module.QUOTA_ROWS.clear()
    os.remove(os.path.join(os.path.dirname(module.gateway_store.CONFIG), "quota-state.json"))
    assert module.scarce_capacity("github_copilot", {}) is None, "an unreadable quota invents nothing"


def test_a_spent_account_has_no_links_until_its_reset(tmp_path, monkeypatch, capsys):
    spent = {"github_copilot": counted_row(left=60, per_day=0, hold_until=RESET)}
    module, cfg, _out = run(tmp_path, monkeypatch, capsys, "spent", pol(), rows=spent,
                            known={"kimi-k3": True, "gpt-5-mini": True})
    assert not any("github_copilot" in e["litellm_params"]["model"] for e in cfg["model_list"]), \
        "out of every lane until the reset (the quota gate drops it at call time by the same record); quota-replan re-plans when it is due"
    assert module.probed == [], "a spent account is not asked anything"
    _module, cfg, _out = run(tmp_path, monkeypatch, capsys, "spent-unasked", pol(), rows=spent)
    assert not any("github_copilot" in e["litellm_params"]["model"] for e in cfg["model_list"]), \
        "no verdict and nothing to spend on asking: left out until the reset"


# ------------------------------------------------------------------- only models the plan has shown it allows

def test_the_models_the_plan_refuses_are_not_placed_and_the_one_it_answers_takes_their_place(
        tmp_path, monkeypatch, capsys):
    """Measured 2026-10-04 on free_limited_copilot: kimi-k3 and gpt-5-mini answer "not supported", gpt-4.1 answers."""
    cat = dict(_catalogue(), github_copilot=copilot_rows() + [_model("github_copilot", "gpt-4.1", quality=60)])
    module, cfg, out = run(tmp_path, monkeypatch, capsys, "refused", pol(), catalogue=cat, rows=QUOTA,
                           refuses=("kimi-k3", "gpt-5-mini"))
    assert [m for _n, m in _rows(cfg, "lead")][-1:] == ["github_copilot/gpt-4.1"]
    assert [m for _n, m in _rows(cfg, "last-chance")] == ["github_copilot/gpt-4.1"]
    assert not any("kimi-k3" in e["litellm_params"]["model"] or "gpt-5-mini" in e["litellm_params"]["model"]
                   for e in cfg["model_list"])
    assert module.probed == ["github_copilot/kimi-k3", "github_copilot/gpt-5-mini", "github_copilot/gpt-4.1"], \
        "best first, one call each through the provider's own prefix, none asked twice"
    assert "github_copilot refused on free_limited_copilot: kimi-k3, gpt-5-mini" in out


def test_last_chance_judges_a_tail_model_on_leads_rating_so_an_imputed_agentic_score_does_not_drop_it(
        tmp_path, monkeypatch, capsys):
    """Measured 2026-10-04: gpt-4.1 (overall 49, agentic 21.2 imputed) and gpt-4o (47, agentic 4.7 imputed) were
    placed in `lead` (overall, floor 40) and vanished from `last-chance` (agentic, floor 50) before the verdicts
    were read, so the queue said no Copilot model was usable."""
    imputed = {"agentic": 21.2, "imputed": ["agentic"]}
    cat = dict(_catalogue(), github_copilot=[
        _model("github_copilot", "gpt-4.1", quality=49.0, context=128000, categories=dict(imputed)),
        _model("github_copilot", "gpt-4o", quality=47.0, context=128000, categories=dict(imputed, agentic=4.7)),
        _model("github_copilot", "gpt-4o-mini", quality=30.0, context=128000)])
    _module, cfg, out = run(tmp_path, monkeypatch, capsys, "overall", pol(), catalogue=cat, rows=QUOTA)
    assert [m for _n, m in _rows(cfg, "lead")][-2:] == ["github_copilot/gpt-4.1", "github_copilot/gpt-4o"]
    assert [m for _n, m in _rows(cfg, "last-chance")] == ["github_copilot/gpt-4.1", "github_copilot/gpt-4o"]
    assert "is left out" not in out


def test_the_probes_stop_at_two_usable_models_and_a_later_run_asks_nothing_again(tmp_path, monkeypatch, capsys):
    module, cfg, _out = run(tmp_path, monkeypatch, capsys, "enough", pol(), rows=QUOTA)
    assert module.probed == ["github_copilot/kimi-k3", "github_copilot/gpt-5-mini"], \
        "two usable ends the search; weak-thing is under the floor"
    assert [m for _n, m in _rows(cfg, "lead")][-2:] == ["github_copilot/kimi-k3", "github_copilot/gpt-5-mini"]
    verdicts = json.load(open(module.plan_verdicts.plan_limits.FILE, encoding="utf-8"))
    assert verdicts["plans"]["-"] == {"plan": SKU, "period": RESET, "probes": 2}
    assert set(verdicts["models"]) == {"-|kimi-k3", "-|gpt-5-mini"}
    assert {row["provider"] for row in verdicts["models"].values()} == {"github_copilot"}
    module.probed.clear()
    answer = module.verify_answer(module.quota_row("github_copilot"))
    assert answer == {"sku": SKU, "reset": RESET, "spent": False, "usable": 140}
    module.plan_verdicts.verified(["kimi-k3", "gpt-5-mini"], answer, prefix="github_copilot/")
    assert module.probed == [], "the verdicts are kept"


def test_with_no_usable_copilot_model_copilot_is_left_out_and_the_reason_is_logged(tmp_path, monkeypatch, capsys):
    _module, cfg, out = run(tmp_path, monkeypatch, capsys, "none", pol(), rows=QUOTA, refuses=("kimi-k3", "gpt-5-mini"))
    assert not any("github_copilot" in e["litellm_params"]["model"] for e in cfg["model_list"])
    assert not _rows(cfg, "last-chance")
    assert "no github_copilot model is usable on free_limited_copilot - github_copilot is left out" in out


def test_only_a_provider_whose_quota_says_verify_call_is_asked(tmp_path):
    """The verdict call is registry data (`adapter.quota.verify`), not a name in the planner."""
    module = conftest.load_model_plan(tmp_path)
    assert module.quota_spec("github_copilot").get("verify") == "call"
    rows = [_model("nim", "nvidia/a")]
    assert module.tail_verified(rows, "lead") == rows, "a provider with no verify mark passes untouched"
