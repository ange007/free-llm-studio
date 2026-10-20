"""rig-model-2026-10-05-lane-membership-is-one-setting: which lanes a provider is in is ONE setting.

The `lead:` and `last_chance:` blocks of providers.yaml - the ones the /providers page shows and edits - say which
lanes a provider is a member of. Whether a member is an ordinary one or a SCARCE one (a small monthly count of
requests, read by quota-watch into the quota state) is derived from its quota, not from a list of names: a scarce
provider is in no room lane and is the LAST link of exactly the lanes it is a member of. The real `model-plan`
(`main()` with `--apply --write`) on fixtures, the way test_last_chance.py and test_lead_lane.py drive it.
"""
import json
import os
import sys
import time

import yaml

import conftest
from test_last_chance import _catalogue, _model, _policy, _rows, _world, _written   # noqa: F401

LITELLM = conftest.GATEWAY_DIR
NOW = time.time()
RESET = int(NOW) + 10 * 86400
SKU = "free_limited_copilot"


def counted_row(basket="github_copilot", left=200, limit=200, reserve=60, per_day=14, plan=SKU, hold_until=None):
    """A quota-state row of a counted monthly allowance, as quota-watch writes it."""
    return {"basket": basket, "billing": "flat", "read_at": NOW, "source": "file", "plan": plan,
            "windows": [{"kind": "monthly", "unit": "requests", "left": left, "limit": limit, "used": limit - left,
                         "reset": RESET, "period_days": 30, "reserve": reserve, "per_day": per_day,
                         "stop_percent": 100, "floor_share": 0, "hold_until": hold_until,
                         "hold_why": "the owner's reserve is all that is left" if hold_until else ""}]}


def purse_row(percent, basket="opencode-go"):
    """A quota-state row of a flat-rate subscription with three dollar windows given as a share used."""
    def window(kind, usd, hours, used):
        return {"kind": kind, "unit": "percent", "percent": used, "usd": usd, "hours": hours, "stop_percent": 100,
                "reset": int(NOW) + int(hours * 3600 if hours <= 24 else 10 * 86400)}
    return {"basket": basket, "billing": "flat", "read_at": NOW, "source": "http", "plan": None,
            "windows": [window("rolling", 12, 5, 0.0), window("weekly", 30, 168, 0.0),
                        window("monthly", 60, 720, percent)]}


def copilot_rows():
    return [_model("github_copilot", "kimi-k3", quality=99, context=1048576, premium_multiplier=1),
            _model("github_copilot", "gpt-5-mini", quality=70, context=264000),
            _model("github_copilot", "weak-thing", quality=30, context=200000)]


def pol(**extra):
    found = dict(enabled=["nim", "github_copilot"], free_providers=["nim", "github_copilot"], paid={},
                 lead={"github_copilot": 1}, last_chance={"github_copilot": 1})
    found.update(extra)
    return _policy(**found)


def run(tmp_path, monkeypatch, capsys, name, policy, catalogue=None, rows=None, refuses=(), known=None,
        argv=("--apply", "--write", "--no-verify")):
    """`rows`: the quota state (`{basket: row}`; None writes none). `refuses`: the models the plan answers "not
    supported" to; every other verdict call is answered. The call is stubbed, the verdict store is the real one under
    tmp_path, and `module.probed` lists the routes asked. Returns (module, written config, captured output)."""
    root = tmp_path / name
    root.mkdir()
    cat = catalogue if catalogue is not None else dict(_catalogue(), github_copilot=copilot_rows())
    module, _calls = _world(root, monkeypatch, capsys, cat, policy, argv=argv)
    live = os.path.dirname(module.gateway_store.CONFIG)
    if rows is not None:
        json.dump({"version": 1, "written": NOW, "baskets": rows}, open(os.path.join(live, "quota-state.json"), "w"))
    monkeypatch.delenv("QUOTA_STATE_FILE", raising=False)
    monkeypatch.delenv("PLAN_MEMBERSHIP_FILE", raising=False)
    store = os.path.join(live, "model-limits.json")
    monkeypatch.setattr(module.plan_verdicts.plan_limits, "FILE", store)
    if known:       # verdicts kept from an earlier run: {model: usable}
        json.dump({"version": 1, "plans": {"-": {"plan": SKU, "period": RESET, "probes": len(known)}},
                   "models": {"-|" + m: {"key": "-", "model": m, "usable": ok, "at": NOW} for m, ok in known.items()}},
                  open(store, "w", encoding="utf-8"))
    vars(module)["probed"] = []                                  # a list the test owns, not a name of the planner (the shim refuses those)

    def probe(route, **_kw):
        module.probed.append(route)
        if route.split("/", 1)[-1] in refuses:
            return False, "BadRequestError: The requested model is not supported."
        return True, ""
    monkeypatch.setattr(module.plan_verdicts, "probe_call", probe)
    code = module.main()
    out = capsys.readouterr().out
    assert code == 0, out
    return module, _written(module), out


def outside(cfg):
    return [(e["model_name"], e["litellm_params"]["model"]) for e in cfg["model_list"]
            if not e["model_name"].startswith(("lead", "last-chance"))]


# --------------------------------------------------------------------------------------------------- (i)

def test_a_scarce_member_of_both_lanes_is_the_last_link_of_exactly_those_and_in_no_room_lane(tmp_path, monkeypatch,
                                                                                             capsys):
    policy = pol(enabled=["nim", "openrouter", "groq", "github_copilot"], paid={"openrouter": True},
                 last_chance={"groq": 1, "openrouter": 2, "github_copilot": 3})
    module, cfg, out = run(tmp_path, monkeypatch, capsys, "both", policy, rows={"github_copilot": counted_row()})
    lead = [m for _n, m in _rows(cfg, "lead")]
    assert lead[-2:] == ["github_copilot/kimi-k3", "github_copilot/gpt-5-mini"], lead
    assert lead[0].startswith("nvidia_nim/") and not any("github_copilot" in m for m in lead[:-2])
    queue = [m for _n, m in _rows(cfg, "last-chance")]
    assert [m.split("/")[0] for m in queue] == ["groq", "groq", "github_copilot", "github_copilot",
                                                "openrouter", "openrouter"], queue
    room = outside(cfg)
    assert room and {n for n, _m in room} >= {"code", "plan"}
    assert not any("github_copilot" in m for _n, m in room), room
    assert module.last_chance_violations(cfg, policy) == [], "a member of both may sit in `lead`"
    assert "github_copilot is scarce" in out and module.probed == ["github_copilot/kimi-k3", "github_copilot/gpt-5-mini"]


# --------------------------------------------------------------------------------------------------- (ii)

def test_a_scarce_member_of_lead_only_is_absent_from_the_last_chance_queue(tmp_path, monkeypatch, capsys):
    policy = pol(enabled=["nim", "groq", "github_copilot"], last_chance={"groq": 1})
    _module, cfg, _out = run(tmp_path, monkeypatch, capsys, "lead-only", policy, rows={"github_copilot": counted_row()})
    assert [m for _n, m in _rows(cfg, "lead")][-2:] == ["github_copilot/kimi-k3", "github_copilot/gpt-5-mini"]
    queue = [m for _n, m in _rows(cfg, "last-chance")]
    assert queue and not any("github_copilot" in m for m in queue), queue
    assert not any("github_copilot" in m for _n, m in outside(cfg))


def test_a_scarce_provider_that_is_a_member_of_no_lane_is_in_no_lane_at_all(tmp_path, monkeypatch, capsys):
    _module, cfg, _out = run(tmp_path, monkeypatch, capsys, "none", pol(lead={}, last_chance={}),
                             rows={"github_copilot": counted_row()})
    assert not any("github_copilot" in e["litellm_params"]["model"] for e in cfg["model_list"])
    membership = json.load(open(os.path.join(os.path.dirname(_module.gateway_store.CONFIG), "plan-membership.json")))
    assert membership["providers"]["github_copilot"]["why_none"]["code"] == "scarce_not_member"


# --------------------------------------------------------------------------------------------------- (iii)

def test_a_member_whose_quota_is_not_scarce_is_an_ordinary_member_and_not_a_tail(tmp_path, monkeypatch, capsys):
    """The same provider, read with a large monthly count: the quota decides, not its name."""
    big = counted_row(left=5000, limit=5000, per_day=150)
    module, cfg, out = run(tmp_path, monkeypatch, capsys, "plenty", pol(last_chance={}),
                           rows={"github_copilot": big})
    assert [m for _n, m in _rows(cfg, "lead")][0] == "github_copilot/kimi-k3", "a marked lead provider heads the lane"
    assert "github_copilot is scarce" not in out and module.probed == [], "only a scarce tail is verified by a call"
    # and a non-scarce member that never had a quota reading at all is an ordinary member as well
    _m, cfg, _out = run(tmp_path, monkeypatch, capsys, "groq", _policy(enabled=["nim", "groq"], lead={"groq": 1}))
    assert [m for _n, m in _rows(cfg, "lead")][0].startswith("groq/")


def test_the_policy_threshold_overrides_the_registry_one(tmp_path, monkeypatch, capsys):
    """`scarce_monthly_requests` in the policy: 200 requests a month is not scarce for a rig that says 100 is."""
    module = conftest.load_model_plan(tmp_path)
    live = os.path.dirname(module.gateway_store.CONFIG)
    json.dump({"version": 1, "baskets": {"github_copilot": counted_row()}}, open(os.path.join(live, "quota-state.json"), "w"))
    monkeypatch.delenv("QUOTA_STATE_FILE", raising=False)
    assert "github_copilot" in module.scarce_baskets({})
    module.QUOTA_ROWS.clear()
    assert "github_copilot" not in module.scarce_baskets({"scarce_monthly_requests": 100})


def test_without_a_reading_a_provider_the_registry_calls_scarce_is_held_scarce(tmp_path, monkeypatch, capsys):
    """No quota-watch run yet: the allowance is unknown, so it stays out of the room lanes, and with nothing to verify
    its models by it is placed nowhere."""
    module, cfg, _out = run(tmp_path, monkeypatch, capsys, "unread", pol(), rows=None)
    assert "github_copilot" in module.scarce_baskets(pol())
    assert not any("github_copilot" in e["litellm_params"]["model"] for e in cfg["model_list"])
    assert module.probed == []


# --------------------------------------------------------------------------------------------------- (iv)

def test_no_last_hope_key_is_read_anywhere():
    for name in ("model-plan", "model-widen"):
        source = open(conftest.gateway_file(name), encoding="utf-8").read()
        assert "last_hope" not in source, name
    policy = yaml.safe_load(open(os.path.join(conftest.RIG_GATEWAY_DIR, "providers.yaml"), encoding="utf-8"))
    for key in ("last_hope", "copilot_owner_reserve", "flat_rate_providers", "opencode_purse"):
        assert key not in policy, key
    widen = open(os.path.join(LITELLM, "model-widen"), encoding="utf-8").read()
    assert "planner.scarce_names(policy)" in widen and "provider in scarce" in widen


# --------------------------------------------------------------------------------------------------- (v)

def test_the_page_reads_the_same_membership_the_planner_plans_from(tmp_path):
    """The single source: the /providers page's lead and last-chance switches read the blocks of the repo policy, and
    they list the scarce provider in both."""
    conftest.load_review_server(tmp_path)
    lanes = sys.modules["rigcore.panel.lane_setting"]
    policy = yaml.safe_load(open(os.path.join(conftest.RIG_GATEWAY_DIR, "providers.yaml"), encoding="utf-8"))
    view = lanes.lane_view(policy, {"id": "github_copilot"})        # the old blocks or `lanes:`: the card reads both
    assert view["lead"] and view["last_chance"]
    assert "github_copilot" in policy["enabled"] and policy["lanes"]["opencode-go"]["paid"] != "off"


# --------------------------------------------------------------------------------------------------- (vi)

def test_a_used_up_subscription_window_is_in_no_lane_and_a_fresh_one_plans_normally(tmp_path, monkeypatch, capsys):
    catalogue = {"nim": _catalogue()["nim"],
                 "opencode-go": [_model("opencode-go", "glm-x", quality=95, free=False)]}
    policy = _policy(enabled=["nim"], paid={"opencode-go": True}, paid_tiers=["plan"])
    module, cfg, out = run(tmp_path, monkeypatch, capsys, "fresh", policy, catalogue=catalogue,
                           rows={"opencode-go": purse_row(10.0)})
    assert "openai/glm-x" in [m for _n, m in _rows(cfg, "plan")]
    assert "used-up quota window" not in out
    assert module.purse_capacity({"provider": "opencode-go", "purse_in": 1.0, "purse_out": 2.0}, policy) > 0
    assert module.spent_quotas() == {}

    module, cfg, out = run(tmp_path, monkeypatch, capsys, "spent", policy, catalogue=catalogue,
                           rows={"opencode-go": purse_row(100.0)})
    assert "opencode-go has a used-up quota window" in out
    assert module.purse_capacity({"provider": "opencode-go", "purse_in": 1.0, "purse_out": 2.0}, policy) == 0
    assert set(module.spent_quotas()) == {"opencode-go"}
    plan = [m for _n, m in _rows(cfg, "plan")]
    assert plan and "openai/glm-x" not in plan and "in no lane until then" in out, out[-3000:]     # out of every chain until the reset, not demoted in them


def test_flat_rate_accounts_come_from_the_registry_billing(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    flat = module.flat_rate_baskets()
    assert {"opencode-go", "github_copilot"} <= flat and "openrouter" not in flat
