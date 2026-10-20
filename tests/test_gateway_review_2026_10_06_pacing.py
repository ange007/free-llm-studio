"""Item 4 and the step size of the gateway review of 2026-10-06: `quota-watch` paces EVERY window that lasts more than a day (not only the
ones the registry marks `spread_per_day`), counts a free allowance that has no meter from our own spend log, and publishes the measured
size of a room step; the planner keeps part of a paced premium window for the lanes of one completion per call.

Fixtures only (the harness of test_quota_watch.py): made-up providers, a fake `urlopen`, an injected clock and spend log.
"""
import calendar
import json
import os

import conftest
from test_quota_watch import DAY, MONTH_END, NOW, Net, World, iso, qs_module, subscription, sub_net   # noqa: F401
from test_gateway_review_2026_10_06_planner import _pol, _row                                          # noqa: F401

LITELLM = conftest.GATEWAY_DIR
TOMORROW = float((int(NOW) // DAY + 1) * DAY)


def _net(monthly, weekly=40, rolling=20):
    return Net({"https://alpha.example/usage": {"usage": {
        "rolling": {"percent": rolling, "resetsAt": iso(NOW + 3 * 3600), "status": "ok"},
        "weekly": {"percent": weekly, "resetsAt": iso(NOW + 3 * DAY), "status": "ok"},
        "monthly": {"percent": monthly, "resetsAt": iso(MONTH_END), "status": "ok"}}}})


def _windows(world):
    return {w["kind"]: w for w in world.rows()["alpha-plan"]["windows"]}


# ------------------------------------------------------------------------------------ every window with days in it is paced

def test_a_share_used_window_gets_a_days_budget_and_a_short_window_does_not(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n")
    world.run(_net(monthly=62))
    windows = _windows(world)
    # 9.5 days to the reset -> 10 days left; 38 points of the month left -> 3.8 points a day
    assert windows["monthly"]["day_budget"] == 3.8 and windows["monthly"]["day_left"] == 38.0
    assert windows["monthly"]["hold_until"] is None and "per_day" not in {k for k, v in windows["monthly"].items() if v}
    assert windows["weekly"]["day_budget"] == 20.0              # 60 points over the 3 days to its reset
    assert "day_budget" not in windows["rolling"], "a window that resets within a day refills too soon to pace"


def test_a_window_ahead_of_pace_is_held_until_midnight_and_the_budget_does_not_move_during_the_day(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n")
    world.run(_net(monthly=62))
    world.run(_net(monthly=67), now=NOW + 600)                  # five points in ten minutes against a day's 3.8
    monthly = _windows(world)["monthly"]
    assert monthly["day_budget"] == 3.8 and monthly["day_left"] == 38.0 and monthly["day_used"] == 5.0
    until, why, _free = qs_module().spent(world.rows()["alpha-plan"], NOW + 600)[:3]
    assert until == TOMORROW and "pace" in why
    world.run(_net(monthly=67), now=NOW + DAY + 5)              # the next UTC day: a fresh budget from what is left
    again = _windows(world)["monthly"]
    assert again["day_left"] == 33.0 and again["hold_until"] is None
    assert qs_module().spent(world.rows()["alpha-plan"], NOW + DAY + 5) is None


def test_a_window_the_registry_never_paces_by_hand_burns_no_faster_than_its_days(tmp_path, monkeypatch):
    # the measured failure: a monthly window burned in three weeks - nothing held it, because only `spread_per_day` meters were paced
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n")
    world.run(_net(monthly=10))
    world.run(_net(monthly=25), now=NOW + 3600)
    assert qs_module().spent(world.rows()["alpha-plan"], NOW + 3600) is not None


def test_a_meter_may_opt_out_and_a_window_that_never_holds_is_not_paced(tmp_path, monkeypatch):
    entry = subscription()
    entry["adapter"]["quota"]["meters"][0]["pace"] = False
    world = World(tmp_path, monkeypatch, [entry], env="ALPHA_KEY=k\n")
    world.run(_net(monthly=62))
    world.run(_net(monthly=90), now=NOW + 600)
    assert "day_budget" not in _windows(world)["monthly"]
    assert qs_module().spent(world.rows()["alpha-plan"], NOW + 600) is None


# ------------------------------------------------------------------------------------ a free allowance with no meter, counted

def _counted_free():
    return {"id": "eps", "allowance": "eps-free", "env": [], "secret": False, "api_base": "https://api.eps.example/v1",
            "adapter": {"reset": "calendar_month", "quota": {"billing": "free", "meters": [{
                "kind": "month", "source": "estimate", "estimate": {"calls": True, "per_day": 100}, "unit": "requests",
                "reset": {"calendar": "month"}, "period_days": 30}]}}}


def test_a_free_allowance_with_no_meter_is_counted_from_the_spend_log_and_paced(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [_counted_free()])
    since = calendar.timegm((2026, 9, 1, 0, 0, 0))
    asked = []

    def calls(hosts, start):
        asked.append((hosts, start))
        return [("m-a", 20), ("m-b", 10)]
    world.run(calls=calls)
    window = world.rows()["eps-free"]["windows"][0]
    assert asked == [(["api.eps.example"], float(since))]
    assert window["estimated"] is True and window["unit"] == "requests" and window["reset"] == MONTH_END
    assert window["limit"] == 3000 and window["used"] == 30 and window["left"] == 2970
    assert window["day_budget"] == 2970 / 10.0 and window["hold_until"] is None


def test_three_thousand_calls_in_one_day_hold_a_counted_allowance_until_midnight(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [_counted_free()])
    world.run(calls=lambda hosts, since: [("m", 0)])
    world.run(now=NOW + 3600, calls=lambda hosts, since: [("m", 400)])                  # a day is 300 (3000 over ten days)
    until, why, _free = qs_module().spent(world.rows()["eps-free"], NOW + 3600)[:3]
    assert until == TOMORROW and "pace" in why


def test_a_counted_meter_with_no_declared_allowance_is_an_error_not_a_guess(tmp_path, monkeypatch, capsys):
    entry = _counted_free()
    entry["adapter"]["quota"]["meters"][0]["estimate"] = {"calls": True}
    world = World(tmp_path, monkeypatch, [entry])
    world.run()
    assert "declares no allowance" in capsys.readouterr().out


def test_the_shipped_registry_meters_the_free_credits_in_dollars_not_an_invented_request_count():
    with open(os.path.join(LITELLM, "providers-registry.json"), encoding="utf-8") as handle:
        entries = {e["id"]: e for e in json.load(handle)["providers"]}
    meter = entries["mistral"]["adapter"]["quota"]["meters"][0]
    assert meter["unit"] == "usd" and meter["estimate"] == {"cost": True} and meter["reset"] == {"calendar": "month"}
    assert "per_day" not in meter["estimate"] and "our_day" not in entries["mistral"]["limits"]
    assert meter["env"] == "MISTRAL_ADMIN_API_KEY" and meter["env_optional"] is True and meter["currency"] == "USD"
    assert "Admin API key" in entries["mistral"]["why"] and "MISTRAL_ADMIN_API_KEY" in entries["mistral"]["why"]
    assert entries["mistral"]["adapter"]["quota"]["billing"] == "free"
    assert entries["mistral"]["adapter"]["reset"] == "calendar_month", "the 402 return time still reads this"


# ------------------------------------------------------------------------------------ the measured step is published

def test_the_step_size_is_published_from_the_spend_log_and_kept_when_it_cannot_be_read(tmp_path, monkeypatch):
    target = tmp_path / "step-size.json"
    monkeypatch.setenv("STEP_SIZE_FILE", str(target))
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n", policy="require_tool_calls:\n- code\n- review\n")
    seen = []

    def steps(lanes, hours):
        seen.append((tuple(lanes), hours))
        return 6612, 46000, 52648
    world.run(_net(monthly=50), steps=steps)
    data = json.loads(target.read_text(encoding="utf-8"))
    assert seen == [(("code", "review"), 48)] and data["p90"] == 52648 and data["calls"] == 6612 and data["written"] == NOW
    qs = qs_module()
    assert qs.step_tokens({"step_context_tokens": 100000}, str(target), NOW + 60) == 53000
    world.run(_net(monthly=50), now=NOW + 120, steps=lambda lanes, hours: None)        # the log cannot be read: the file stands
    assert json.loads(target.read_text(encoding="utf-8"))["p90"] == 52648


def test_the_condense_size_is_measured_over_every_call_asked_and_kept_when_it_cannot_be_read(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n")
    module = world.module
    assert "status = 'success'" in module.STEP_SQL and "status" not in module.ASKED_SQL, "a refusal carries the size that overflowed"
    target = str(tmp_path / "step-size.json")
    steps = lambda lanes, hours: (100, 40000, 50000)                              # noqa: E731
    module.publish_step_size(target, ("code",), NOW, steps, lambda lanes, hours: (246, 5000, 9853) if lanes == ("condense",) else None)
    assert json.loads(open(target, encoding="utf-8").read())["condense"] == {"calls": 246, "p50": 5000, "p90": 9853}
    module.publish_step_size(target, ("code",), NOW + 60, steps, lambda lanes, hours: None)
    assert json.loads(open(target, encoding="utf-8").read())["condense"]["p90"] == 9853, "the last reading stands"


def test_the_step_lanes_default_to_the_room_lanes_and_never_carry_a_regex_character(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n")
    assert world.module.step_lanes("") == ("code", "plan", "review", "reasoning", "strong"), "the roles that loop on tool calls"
    assert world.module.step_lanes("require_tool_calls: []\n") == world.module.step_lanes(""), "an empty list is no step lanes: the shipped ones"
    assert world.module.step_lanes("require_tool_calls:\n- code\n- 'a|b'\n- plan-x\n") == ("code", "plan-x")
    assert "model_group ~" in world.module.STEP_SQL and "(-fb[0-9]+)?" in world.module.STEP_SQL


# ------------------------------------------------------------------------------------ the planner keeps part of a premium window

def test_a_paced_premium_window_gives_a_room_lane_only_its_share_of_the_day(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    pol = _pol(enabled=["nim"], tiers={"reasoning": {"want": "quality", "rating_category": "agentic", "min_quality": 55,
                                                     "request_tokens": 70000, "min_capacity": 1000}},
               require_tool_calls=[], window_room_share=0.5)
    paced = _row("nim", "premium", agentic=72.0, capacity=1500)
    paced["_paced"] = True
    plain = _row("nim", "plain", agentic=70.0, capacity=1500)
    picked, _full = module.plan_lane("reasoning", pol["tiers"]["reasoning"], [paced, plain], pol)
    by_id = {m["id"]: m for m in picked}
    assert picked[0]["id"] == "plain" and by_id["premium"].get("_low_capacity") is True      # 1500 * 0.5 = 750 < the 1000 a head needs
    assert module.window_room_share({}) == 0.5 and module.window_room_share({"window_room_share": 7}) == 1.0
    assert module.window_room_share({"window_room_share": "x"}) == 0.5


def test_only_prepaid_or_flat_accounts_with_a_daily_budget_are_paced_names(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    module.QUOTA_ROWS.update({
        "sub": {"billing": "flat", "windows": [{"kind": "monthly", "day_budget": 3.8}]},
        "free": {"billing": "free", "windows": [{"kind": "month", "day_budget": 100}]},
        "bare": {"billing": "flat", "windows": [{"kind": "rolling"}]}})
    names = module.paced_names()
    assert "sub" in names and "free" not in names and "bare" not in names
