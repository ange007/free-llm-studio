"""`quota-watch`: one generic watcher that reads every provider's allowance where its registry entry says
(`adapter.quota`) and writes the one quota state. rig-model-2026-10-04-provider-map-s04.

Everything runs on fixtures: a tmp registry, a tmp key file, a tmp policy, a fake `urlopen`, an injected clock and spend
log, a fake plan binary. The provider names below are made up on purpose - the script must work for any registry object.
"""
import ast
import calendar
import io
import json
import os
import stat
import sys
import urllib.error

import conftest

LITELLM = conftest.GATEWAY_DIR
SCRIPT = os.path.join(LITELLM, "quota-watch")
if LITELLM not in sys.path:
    sys.path.insert(0, LITELLM)
NOW = float(calendar.timegm((2026, 9, 21, 12, 0, 0)))
DAY = 86400
MONTH_END = float(calendar.timegm((2026, 10, 1, 0, 0, 0)))
TOMORROW = float((int(NOW) // DAY + 1) * DAY)


def iso(epoch):
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


class Net(object):
    """A fake `urlopen`: `routes[url]` is a JSON-able answer or an exception to raise."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, request, timeout=None):
        self.calls.append(request)
        answer = self.routes[request.full_url]
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(json.dumps(answer).encode("utf-8"))


def http_error(code):
    return urllib.error.HTTPError("http://x", code, "err", {}, None)


class World(object):
    def __init__(self, tmp_path, monkeypatch, providers, env="", policy=""):
        import provider_map
        self.tmp = tmp_path
        self.state = tmp_path / "quota-state.json"
        self.policy = tmp_path / "providers.yaml"
        self.log = tmp_path / "plan.log"
        registry = tmp_path / "registry.json"
        registry.write_text(json.dumps({"version": 4, "providers": providers}), encoding="utf-8")
        (tmp_path / ".env").write_text(env, encoding="utf-8")
        self.policy.write_text(policy, encoding="utf-8")
        plan = tmp_path / "model-plan"
        plan.write_text("#!/bin/sh\necho \"$@\" >> %s\n" % self.log, encoding="utf-8")
        plan.chmod(plan.stat().st_mode | stat.S_IXUSR)
        for key, value in (("PROVIDER_REGISTRY", registry), ("QUOTA_STATE_FILE", self.state), ("POLICY", self.policy),
                           ("QUOTA_WATCH_ENV", tmp_path / ".env"), ("QUOTA_WATCH_PLAN", plan)):
            monkeypatch.setenv(key, str(value))
        provider_map.reset()
        self.module = conftest._load_module_from_path(SCRIPT, "quota_watch", {})
        self.told = []
        self.module.notify = lambda severity, kind, text: self.told.append((kind, text))
        self.spend_hosts = []

    def run(self, net=None, now=NOW, spend=None, argv=None, calls=None, steps=None, signals=None, costs=None):
        def default_spend(hosts, since):
            self.spend_hosts.append(hosts)
            return []
        return self.module.main(argv or [], now=now, opener=net, spend=spend or default_spend,
                                calls=calls or (lambda hosts, since: []), steps=steps or (lambda lanes, hours: None),
                                signals={} if signals is None else signals,      # hermetic: the gate's own record is not read here
                                costs=costs or (lambda hosts, since: 0.0),
                                demand=lambda sql: None)                         # hermetic: the spend log is not asked for lane demand

    def rows(self):
        return json.loads(self.state.read_text(encoding="utf-8"))["baskets"]

    def plan_runs(self):
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []


def qs_module():
    return conftest._load_module_from_path(os.path.join(LITELLM, "quota_state.py"), "quota_state_w", {})


# -------------------------------------------------------------------------------------------------- the registries
def subscription(url="https://alpha.example/usage"):
    return {"id": "alpha", "env": ["ALPHA_KEY"], "allowance": "alpha-plan", "api_base": "https://alpha.example/v1",
            "adapter": {"quota": {"billing": "flat", "meters": [{
                "source": "http", "url": url, "auth": "bearer", "windows_at": "usage",
                "fields": {"percent": "percent", "reset": "resetsAt", "status": "status"}, "unit": "percent",
                "stop_percent": 100,
                "windows": {"rolling": {"usd": 12, "hours": 5}, "weekly": {"usd": 30, "hours": 168},
                            "monthly": {"usd": 60, "hours": 720, "period_end": True}}}]}}}


def metered():
    return {"id": "beta", "env": ["BETA_KEY"], "api_base": "https://beta.example/v1",
            "adapter": {"quota": {"billing": "metered", "guard": {"daily_usd": 0.3, "floor_usd": 1.0}, "meters": [
                {"kind": "free band", "source": "http", "url": "https://beta.example/key", "auth": "bearer", "root": "data",
                 "fields": {"left": "band.remaining", "limit": "band.limit"},
                 "extras": {"daily_usd": "usage_daily", "weekly_usd": "usage_weekly"}, "unit": "requests",
                 "reset": {"calendar": "day"}, "free_only": True},
                {"kind": "credit", "source": "http", "url": "https://beta.example/credits", "auth": "bearer",
                 "root": "data", "fields": {"limit": "total_credits", "used": "total_usage"}, "unit": "usd",
                 "hold": False}]}}}


def beta_net(daily=0.1, credits=10.0, spent=4.0, remaining=900):
    return Net({"https://beta.example/key": {"data": {"band": {"remaining": remaining, "limit": 1000},
                                                       "usage_daily": daily, "usage_weekly": 1.0}},
                "https://beta.example/credits": {"data": {"total_credits": credits, "total_usage": spent}}})


PAID_POLICY = "paid_tiers:\n- plan\npaid:\n  beta: true   # paid for\n  other: true\nmin_context: 25000\n"


def counted(path):
    return {"id": "gamma", "allowance": "gamma-seat", "env": [], "secret": False, "api_base": "https://gamma.example",
            "adapter": {"quota": {"billing": "flat", "scarce_monthly": 2000, "meters": [{
                "kind": "monthly", "source": "file", "path": str(path),
                "fields": {"left": "quotas.chat", "reset": "reset_date", "plan": "sku"}, "unit": "requests",
                "reset": {"field": "reset_date", "else": {"calendar": "month"}}, "period_days": 30,
                "limit_is_largest_seen": True, "owner_reserve": 0.3, "spread_per_day": True,
                "plan_defaults": [["free", 200], ["pro_plus", 1500], ["pro", 300]], "plan_default_unknown": 200}]}}}


def write_token(path, chat=None, sku="free_x", reset=MONTH_END):
    data = {"sku": sku, "reset_date": iso(reset), "token": "do-not-print"}
    if chat is not None:
        data["quotas"] = {"chat": chat}
    path.write_text(json.dumps(data), encoding="utf-8")


def graphql_provider():
    return {"id": "delta", "env": ["DELTA_KEY", "DELTA_ACCT"], "env_plain": ["DELTA_ACCT"],
            "env_derived": {"DELTA_BASE": "https://api.delta.example/v4/accounts/{DELTA_ACCT}/ai/v1"},
            "api_base": "os.environ/DELTA_BASE",
            "models": [{"id": "@m/a", "neurons_in": 1000, "neurons_out": 2000},
                       {"id": "@m/b", "neurons_in": 3000, "neurons_out": 4000}],
            "adapter": {"quota": {"billing": "free", "meters": [{
                "kind": "day", "source": "http", "method": "POST", "url": "https://api.delta.example/graphql",
                "auth": "bearer",
                "body": {"query": "query($a: String!) { v }",
                         "variables": {"account": "{env.DELTA_ACCT}", "since": "{day_start}", "until": "{now_iso}"}},
                "fields": {"used": "data.v.accounts.0.groups.*.sum.n"}, "limit": 10000, "unit": "neurons",
                "reset": {"calendar": "day"}, "floor_share": 0.1,
                "estimate": {"from": "spend_log", "price_in": "neurons_in", "price_out": "neurons_out"}}]}}}


GRAPHQL_URL = "https://api.delta.example/graphql"
DELTA_ENV = "DELTA_KEY='k-1'\nDELTA_ACCT=acct-1\n"


# -------------------------------------------------------------------------------------------------- (1) a subscription
def sub_net(monthly_status="rate-limited", monthly_percent=100):
    return Net({"https://alpha.example/usage": {"usage": {
        "rolling": {"percent": 20, "resetsAt": iso(NOW + 3 * 3600), "status": "ok"},
        "weekly": {"percent": 41, "resetsAt": iso(NOW + 3 * DAY), "status": "ok"},
        "monthly": {"percent": monthly_percent, "resetsAt": iso(MONTH_END), "status": monthly_status}}}})


def test_a_subscription_with_a_rate_limited_monthly_window_is_spent_until_its_reset(tmp_path, monkeypatch, capsys):
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=secret-value\n")
    net = sub_net()
    assert world.run(net) == 0
    row = world.rows()["alpha-plan"]
    assert row["billing"] == "flat" and row["source"] == "http" and row["read_at"] == NOW
    windows = {w["kind"]: w for w in row["windows"]}
    assert set(windows) == {"rolling", "weekly", "monthly"}
    assert windows["rolling"]["percent"] == 20 and windows["rolling"]["usd"] == 12 and windows["rolling"]["hours"] == 5
    assert windows["monthly"]["period_end"] is True and windows["monthly"]["reset"] == MONTH_END
    assert windows["monthly"]["status"] == "rate-limited"
    until, why, free_only = qs_module().spent(row, NOW)[:3]
    assert until == MONTH_END and "monthly" in why and free_only is False
    assert net.calls[0].get_header("Authorization") == "Bearer secret-value"
    assert net.calls[0].get_header("User-agent")                       # a CDN answers 403 to Python-urllib
    out = capsys.readouterr().out
    assert "secret-value" not in out and "end of the paid period" in out


def test_a_subscription_window_crossing_its_stop_mark_is_told_once_per_cycle(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n")
    world.run(sub_net())
    world.run(sub_net(), now=NOW + 300)
    assert [kind for kind, _text in world.told] == ["quota-window-full"]
    world.run(sub_net("ok", 50), now=NOW + 600)                         # back under: nothing to tell
    assert len(world.told) == 1
    assert world.plan_runs() == []                                      # a subscription is never switched


def test_a_subscription_is_not_switched_off_in_the_policy(tmp_path, monkeypatch):
    policy = "paid:\n  alpha-plan: true\n"
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n", policy=policy)
    world.run(sub_net())
    assert world.policy.read_text(encoding="utf-8") == policy and world.plan_runs() == []


# -------------------------------------------------------------------------------------------------- (2) metered + guard
def test_a_metered_provider_reads_a_free_band_and_a_credit_and_holds_only_the_band(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [metered()], env="BETA_KEY=k\n", policy=PAID_POLICY)
    world.run(beta_net())
    row = world.rows()["beta"]
    band, credit = row["windows"]
    assert band["free_only"] is True and band["left"] == 900 and band["limit"] == 1000 and band["percent"] == 10.0
    assert band["reset"] == TOMORROW and band["extra"] == {"daily_usd": 0.1, "weekly_usd": 1.0}
    assert credit["unit"] == "usd" and credit["left"] == 6.0 and credit["used"] == 4.0 and credit["hold"] is False
    assert qs_module().spent(row, NOW) is None
    world.run(beta_net(remaining=0), now=NOW + 60)
    until, _why, free_only = qs_module().spent(world.rows()["beta"], NOW + 60)[:3]
    assert until == TOMORROW and free_only is True                      # the priced models still draw on the credit


def test_the_guard_switches_the_paid_line_off_exactly_once(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [metered()], env="BETA_KEY=k\n", policy=PAID_POLICY)
    os.chmod(str(world.policy), 0o640)
    world.run(beta_net(daily=0.5))
    text = world.policy.read_text(encoding="utf-8")
    assert "  beta: false   # disabled automatically: $0.50 spent today (limit $0.30)" in text
    assert "  other: true" in text and "min_context: 25000" in text
    assert (tmp_path / "providers.yaml.bak-quota-watch").read_text(encoding="utf-8") == PAID_POLICY
    assert stat.S_IMODE(os.stat(str(world.policy)).st_mode) == 0o640
    assert world.plan_runs() == ["--apply --write"]
    assert [kind for kind, _t in world.told] == ["quota-guard"]
    world.run(beta_net(daily=0.5), now=NOW + 300)                       # already off: nothing happens again
    assert world.policy.read_text(encoding="utf-8") == text
    assert world.plan_runs() == ["--apply --write"] and len(world.told) == 1


def test_the_guard_trips_on_a_low_credit_too(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [metered()], env="BETA_KEY=k\n", policy=PAID_POLICY)
    world.run(beta_net(daily=0.1, credits=10.0, spent=9.5))
    assert "beta: false   # disabled automatically: $0.50 left (below $1.00)" in world.policy.read_text(encoding="utf-8")


def test_the_guard_leaves_a_provider_alone_that_is_not_paid_or_is_within_its_limits(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [metered()], env="BETA_KEY=k\n", policy=PAID_POLICY)
    world.run(beta_net())
    assert world.policy.read_text(encoding="utf-8") == PAID_POLICY and world.plan_runs() == []
    off = PAID_POLICY.replace("beta: true", "beta: false")
    world.policy.write_text(off, encoding="utf-8")
    world.run(beta_net(daily=5.0), now=NOW + 60)
    assert world.policy.read_text(encoding="utf-8") == off and world.plan_runs() == []


def test_the_guard_finds_the_line_under_the_allowance_name_too(tmp_path, monkeypatch):
    entry = metered()
    entry["allowance"] = "beta-free"
    policy = PAID_POLICY.replace("  beta:", "  beta-free:")
    world = World(tmp_path, monkeypatch, [entry], env="BETA_KEY=k\n", policy=policy)
    world.run(beta_net(daily=0.5))
    assert "beta-free: false" in world.policy.read_text(encoding="utf-8")


LANES_POLICY = ("paid_tiers:\n- plan\nlanes:\n  beta:\n    free: all\n    paid: strong_last\n    order: 1\n"
                "  other:\n    free: all\n    paid: all\nmin_context: 25000\n")


def test_the_guard_switches_a_lanes_priced_class_off_and_records_it_as_the_owners(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [metered()], env="BETA_KEY=k\n", policy=LANES_POLICY)
    world.run(beta_net(daily=0.5))
    text = world.policy.read_text(encoding="utf-8")
    import yaml
    parsed = yaml.safe_load(text)
    assert parsed["lanes"]["beta"] == {"free": "all", "paid": "off", "order": 1, "owner_set": {"free": False, "paid": True}}
    assert parsed["lanes"]["other"] == {"free": "all", "paid": "all"} and parsed["min_context"] == 25000
    assert (tmp_path / "providers.yaml.bak-quota-watch").read_text(encoding="utf-8") == LANES_POLICY
    assert world.plan_runs() == ["--apply --write"] and [kind for kind, _t in world.told] == ["quota-guard"]
    world.run(beta_net(daily=0.5), now=NOW + 300)                       # already off: nothing happens again
    assert world.policy.read_text(encoding="utf-8") == text and world.plan_runs() == ["--apply --write"]


def test_dry_run_changes_and_writes_nothing(tmp_path, monkeypatch, capsys):
    world = World(tmp_path, monkeypatch, [metered()], env="BETA_KEY=k\n", policy=PAID_POLICY)
    world.run(beta_net(daily=0.5), argv=["--dry-run"])
    assert not world.state.exists() and world.policy.read_text(encoding="utf-8") == PAID_POLICY
    assert world.plan_runs() == [] and world.told == []
    assert "dry-run" in capsys.readouterr().out


# -------------------------------------------------------------------------------------------------- (3) counted, from a file
def test_a_counted_allowance_read_from_a_file_keeps_the_owners_reserve_and_spreads_the_rest(tmp_path, monkeypatch):
    token = tmp_path / "token.json"
    world = World(tmp_path, monkeypatch, [counted(token)])
    write_token(token, chat=100)
    world.run()
    window = world.rows()["gamma-seat"]["windows"][0]
    assert window["limit"] == 100 and window["left"] == 100 and window["reset"] == MONTH_END
    assert window["reserve"] == 30 and window["per_day"] == 7 and window["day_budget"] == 7
    assert window["estimated"] is False and window["plan"] == "free_x" and window["unit"] == "requests"
    assert qs_module().spent(world.rows()["gamma-seat"], NOW) is None
    assert qs_module().is_scarce(world.rows()["gamma-seat"], now=NOW) is True
    assert "do-not-print" not in world.state.read_text(encoding="utf-8")


def test_the_days_budget_is_remembered_across_runs_and_spending_it_holds_until_midnight(tmp_path, monkeypatch):
    token = tmp_path / "token.json"
    world = World(tmp_path, monkeypatch, [counted(token)])
    write_token(token, chat=100)
    world.run()
    write_token(token, chat=90)                                         # ten calls since the day began; the budget was 7
    world.run(now=NOW + 600)
    window = world.rows()["gamma-seat"]["windows"][0]
    assert window["day_budget"] == 7 and window["day_left"] == 100 and window["limit"] == 100
    assert window["per_day"] == 6                                       # the rest, re-spread over the days that are left
    until, why, _free = qs_module().spent(world.rows()["gamma-seat"], NOW + 600)[:3]
    assert until == TOMORROW and "today" in why


def test_a_new_day_gets_a_fresh_budget(tmp_path, monkeypatch):
    token = tmp_path / "token.json"
    world = World(tmp_path, monkeypatch, [counted(token)])
    write_token(token, chat=100)
    world.run()
    write_token(token, chat=90)
    world.run(now=NOW + DAY)
    window = world.rows()["gamma-seat"]["windows"][0]
    assert window["day_left"] == 90 and window["day_budget"] == 6 and window["hold_until"] is None


def test_only_the_owners_reserve_left_is_spent_until_the_monthly_reset(tmp_path, monkeypatch):
    token = tmp_path / "token.json"
    world = World(tmp_path, monkeypatch, [counted(token)])
    write_token(token, chat=100)
    world.run()
    write_token(token, chat=30)
    world.run(now=NOW + 60)
    until, why, _free = qs_module().spent(world.rows()["gamma-seat"], NOW + 60)[:3]
    assert until == MONTH_END and "reserve" in why


def test_the_policy_may_set_the_owners_reserve_per_basket(tmp_path, monkeypatch):
    token = tmp_path / "token.json"
    world = World(tmp_path, monkeypatch, [counted(token)], policy="quota_reserve: {gamma-seat: 0.5}\n")
    write_token(token, chat=100)
    world.run()
    assert world.rows()["gamma-seat"]["windows"][0]["reserve"] == 50
    world.policy.write_text("quota_reserve:\n  gamma-seat: 0.95\n", encoding="utf-8")      # not a share: ignored
    world.run(now=NOW + 60)
    assert world.rows()["gamma-seat"]["windows"][0]["reserve"] == 30


def test_with_no_counter_the_plan_gives_the_allowance_and_the_window_is_an_estimate(tmp_path, monkeypatch):
    token = tmp_path / "token.json"
    world = World(tmp_path, monkeypatch, [counted(token)])
    write_token(token, sku="copilot_pro_plus")
    world.run()
    window = world.rows()["gamma-seat"]["windows"][0]
    assert window["estimated"] is True and window["limit"] == 1500 and window["left"] == 1500
    write_token(token, sku="mystery")
    world.run(now=NOW + 60)
    assert world.rows()["gamma-seat"]["windows"][0]["limit"] == 200


def test_a_reading_whose_period_is_over_is_taken_as_a_renewed_allowance(tmp_path, monkeypatch):
    token = tmp_path / "token.json"
    world = World(tmp_path, monkeypatch, [counted(token)])
    write_token(token, chat=5, reset=NOW - 3600)
    world.run()
    window = world.rows()["gamma-seat"]["windows"][0]
    assert window["estimated"] is True and window["left"] == window["limit"] == 200 and window["reset"] > NOW


# -------------------------------------------------------------------------------------------------- (4) the estimate
def test_a_failing_graphql_answer_falls_back_to_the_estimate_from_the_spend_log(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [graphql_provider()], env=DELTA_ENV)
    net = Net({GRAPHQL_URL: {"data": None, "errors": [{"message": "not authorized"}]}})
    rows = [("openai/@m/a", 1000000, 500000), ("served-name-nobody-priced", 100000, 0)]
    world.run(net, spend=lambda hosts, since: (world.spend_hosts.append(hosts), rows)[1])
    row = world.rows()["delta"]
    window = row["windows"][0]
    assert row["source"] == "estimate" and window["estimated"] is True
    # 1M in * 1000 + 0.5M out * 2000 = 2000 neurons; the unpriced model costs the dearest rate (3000 in): +300
    assert window["used"] == 2300.0 and window["left"] == 7700.0 and window["limit"] == 10000
    assert window["percent"] == 23.0 and window["reset"] == TOMORROW
    assert window["extra"]["unpriced"] == ["served-name-nobody-priced"] and "not authorized" in window["extra"]["primary_error"]
    assert world.spend_hosts == [["api.delta.example"]]                 # the hosts come from the registry entry
    sent = json.loads(net.calls[0].data.decode("utf-8"))
    assert sent["variables"] == {"account": "acct-1", "since": "2026-09-21T00:00:00Z", "until": "2026-09-21T12:00:00Z"}
    assert net.calls[0].get_method() == "POST" and net.calls[0].get_header("Authorization") == "Bearer k-1"


def test_an_http_error_falls_back_too_and_a_spent_estimate_holds_the_provider(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [graphql_provider()], env=DELTA_ENV)
    world.run(Net({GRAPHQL_URL: http_error(403)}), spend=lambda hosts, since: [("@m/b", 1000000, 1250000)])
    row = world.rows()["delta"]
    assert row["windows"][0]["used"] == 8000.0
    assert "HTTP 403" in row["windows"][0]["extra"]["primary_error"]
    assert qs_module().spent(row, NOW) is None                          # 2000 left is above the 10% floor
    world.run(Net({GRAPHQL_URL: http_error(403)}), now=NOW + 60, spend=lambda hosts, since: [("@m/b", 1000000, 1500000)])
    assert qs_module().spent(world.rows()["delta"], NOW + 60)[0] == TOMORROW


def test_the_account_count_is_used_when_the_endpoint_answers(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [graphql_provider()], env=DELTA_ENV)
    answer = {"data": {"v": {"accounts": [{"groups": [{"sum": {"n": 1200}}, {"sum": {"n": 300.5}}]}]}}, "errors": None}

    def forbidden(hosts, since):
        raise AssertionError("the spend log is only for a failed primary source")
    world.run(Net({GRAPHQL_URL: answer}), spend=forbidden)
    row = world.rows()["delta"]
    assert row["source"] == "http" and row["windows"][0]["used"] == 1500.5 and row["windows"][0]["estimated"] is False


def test_an_account_with_no_groups_has_used_nothing(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [graphql_provider()], env=DELTA_ENV)
    world.run(Net({GRAPHQL_URL: {"data": {"v": {"accounts": [{"groups": []}]}}}}))
    assert world.rows()["delta"]["windows"][0]["used"] == 0.0


def test_an_unreadable_spend_log_is_a_failed_read_not_a_made_up_number(tmp_path, monkeypatch, capsys):
    world = World(tmp_path, monkeypatch, [graphql_provider()], env=DELTA_ENV)
    world.run(Net({GRAPHQL_URL: http_error(500)}), spend=lambda hosts, since: None)
    row = world.rows()["delta"]
    assert row["windows"] == [] and "spend log" in row["error"] and row["read_at"] is None


# -------------------------------------------------------------------------------------------------- (5) a new provider
def test_a_provider_added_by_one_registry_object_gets_a_row_and_the_gate_rules_apply(tmp_path, monkeypatch):
    newcomer = {"id": "epsilon", "env": ["EPS_KEY"], "allowance": "eps", "api_base": "https://eps.example/v1",
                "adapter": {"quota": {"billing": "prepaid", "meters": [{
                    "kind": "credit", "source": "http", "url": "https://eps.example/balance", "auth": "bearer",
                    "fields": {"left": "balance.remaining", "limit": "balance.granted"}, "unit": "usd",
                    "reset": {"calendar": "month"}}]}}}
    world = World(tmp_path, monkeypatch, [newcomer], env="EPS_KEY=k\n")
    net = Net({"https://eps.example/balance": {"balance": {"remaining": 0, "granted": 20}}})
    world.run(net)
    row = world.rows()["eps"]
    assert row["billing"] == "prepaid" and row["windows"][0]["percent"] == 100.0
    until, _why, _free = qs_module().spent(row, NOW)[:3]
    assert until == MONTH_END                                           # nothing left holds it to the month's end
    net = Net({"https://eps.example/balance": {"balance": {"remaining": 5, "granted": 20}}})
    world.run(net, now=NOW + 60)
    assert qs_module().spent(world.rows()["eps"], NOW + 60) is None
    assert qs_module().spent_all(NOW + 60, world.rows()) == {}


def test_a_provider_with_no_quota_block_is_not_watched(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [{"id": "plain", "env": ["P_KEY"], "api_base": "https://p.example/v1"}])
    world.run()
    assert world.rows() == {}


# -------------------------------------------------------------------------------------------------- (6) a failed read
def test_a_failed_read_keeps_the_previous_windows_and_says_why(tmp_path, monkeypatch, capsys):
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n")
    world.run(sub_net())
    before = world.rows()["alpha-plan"]
    world.run(Net({"https://alpha.example/usage": http_error(502)}), now=NOW + 600)
    after = world.rows()["alpha-plan"]
    assert after["windows"] == before["windows"] and after["read_at"] == NOW
    assert after["error"] == "HTTP 502"
    assert qs_module().spent(after, NOW + 600) is not None              # a flaky endpoint does not clear a hold
    assert "keeping the last reading" in capsys.readouterr().out
    world.run(sub_net("ok", 10), now=NOW + 1200)
    assert "error" not in world.rows()["alpha-plan"] and world.rows()["alpha-plan"]["read_at"] == NOW + 1200


def test_an_answer_in_a_shape_nobody_expected_is_a_failed_read(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n")
    world.run(Net({"https://alpha.example/usage": {"something": "else"}}))
    assert world.rows()["alpha-plan"]["windows"] == [] and world.rows()["alpha-plan"]["error"]


def test_a_failure_on_the_first_ever_run_leaves_an_empty_row_that_holds_nothing(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n")
    world.run(Net({"https://alpha.example/usage": OSError("connection refused")}))
    row = world.rows()["alpha-plan"]
    assert row["windows"] == [] and "connection refused" in row["error"]
    assert qs_module().spent(row, NOW) is None


# -------------------------------------------------------------------------------------------------- (7) a missing key
def test_a_provider_whose_key_is_missing_is_skipped_and_listed(tmp_path, monkeypatch, capsys):
    world = World(tmp_path, monkeypatch, [subscription(), metered()], env="BETA_KEY=k\nOTHER=1\n")
    net = beta_net()
    world.run(net)
    assert set(world.rows()) == {"beta"}
    assert "skipped alpha-plan: no key ALPHA_KEY" in capsys.readouterr().out
    assert all("alpha" not in call.full_url for call in net.calls)


def test_a_key_the_body_needs_counts_as_missing_too(tmp_path, monkeypatch, capsys):
    world = World(tmp_path, monkeypatch, [graphql_provider()], env="DELTA_KEY=k\n")
    world.run(Net({}))
    assert world.rows() == {} and "DELTA_ACCT" in capsys.readouterr().out


def test_the_key_file_may_quote_and_export_its_values(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [subscription()], env="# keys\nexport ALPHA_KEY=\"a b#c\"\n")
    net = sub_net("ok", 5)
    world.run(net)
    assert net.calls[0].get_header("Authorization") == "Bearer a b#c"


# -------------------------------------------------------------------------------------------------- the output
def test_the_state_file_has_the_documented_shape_and_print_shows_a_table(tmp_path, monkeypatch, capsys):
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n")
    world.run(sub_net())
    data = json.loads(world.state.read_text(encoding="utf-8"))
    assert data["version"] == 1 and data["written"] == NOW and set(data["baskets"]) == {"alpha-plan"}
    assert not (tmp_path / "quota-state.json.tmp").exists()
    capsys.readouterr()
    assert world.run(argv=["--print"]) == 0
    out = capsys.readouterr().out
    assert "alpha-plan" in out and "monthly" in out and "100%" in out and "yes, until" in out and "rolling" in out


# -------------------------------------------------------------------------------------------------- no names in code
PROVIDER_LITERALS = {
    "ollama", "ollama_chat", "lmstudio", "nvidia_nim", "nim", "gemini", "google", "openrouter", "openrouter-free", "mistral",
    "groq", "cloudflare", "opencode-go", "opencode", "github_copilot", "copilot", "llm7", "openai", "vertex_ai", "hosted_vllm",
    "deepinfra", "cerebras", "sambanova", "chutes", "poolside", "anthropic"}
NAMED = PROVIDER_LITERALS | {name + "/" for name in PROVIDER_LITERALS}


def hits(path):
    tree = ast.parse(open(path, encoding="utf-8").read(), path)
    found = set()

    def strings(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value
        elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            for item in node.elts:
                for value in strings(item):
                    yield value

    for node in ast.walk(tree):
        values = []
        if isinstance(node, ast.Compare):
            for side in [node.left] + list(node.comparators):
                values += list(strings(side))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("startswith", "endswith"):
            for arg in node.args:
                values += list(strings(arg))
        elif isinstance(node, ast.Dict):
            values += [key.value for key in node.keys if isinstance(key, ast.Constant) and isinstance(key.value, str)]
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, (ast.Tuple, ast.List, ast.Set)):
            values += list(strings(node.value))
        found |= {value for value in values if value in NAMED}
    return found


def test_the_watcher_and_the_state_module_name_no_provider():
    for name in ("quota-watch", "quota_state.py"):
        assert hits(conftest.gateway_file(name)) == set(), name


def test_no_string_in_the_watcher_is_a_provider_name_at_all():
    tree = ast.parse(open(SCRIPT, encoding="utf-8").read())
    names = {n.value.strip().lower() for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    assert not (names & PROVIDER_LITERALS), names & PROVIDER_LITERALS
