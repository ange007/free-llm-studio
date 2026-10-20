"""A credits provider is metered in dollars, from its own API when it has one
(rig-model-2026-10-07-a-credits-provider-is-metered-in-dollars-from-its-own-api).

Live evidence 2026-10-07: a provider answered every call 402 `billing_api_budget_exhausted` ("API budget exhausted") while the registry
counted an invented 1,500 requests a day. The allowance is a dollar budget: its window is our spend-log cost in the period, its limit is
learned from the spend at the first `budget exhausted` refusal, and an optional `http` meter reads the provider's own API with a
separate credential. Provider names are made up; no API is called (fixtures only)."""
import calendar
import json

from test_402_owner_step import _gate
from test_quota_watch import LITELLM, Net, World, http_error, qs_module

OCT = float(calendar.timegm((2026, 10, 7, 12, 0, 0)))
NOV = float(calendar.timegm((2026, 11, 1, 0, 0, 0)))
WHY = "HTTP 402, a budget spent (the monthly allowance renews on the 1st (UTC))"
USAGE_URL = "https://omega.example/v1/admin/usage?month=10&year=2026"
LIMIT_URL = "https://omega.example/v1/admin/spend-limit"
ENV = "OMEGA_KEY=k\nOMEGA_ADMIN_KEY=admin-secret\n"


def credits(optional=True):
    return {"id": "omega", "env": ["OMEGA_KEY"], "api_base": "https://omega.example/v1",
            "adapter": {"quota": {"billing": "free", "meters": [{
                "kind": "month", "source": "http", "auth": "bearer", "env": "OMEGA_ADMIN_KEY", "env_optional": optional,
                "url": "https://omega.example/v1/admin/usage?month={month}&year={year}",
                "also": [{"url": LIMIT_URL, "into": "spend_limit"}],
                "fields": {"used": "total_cost", "limit": "spend_limit.limit", "currency": "currency"}, "currency": "USD",
                "estimate": {"cost": True}, "unit": "usd", "reset": {"calendar": "month"}, "period_days": 30}]}}}


def api(spent=3.5, limit=10.0, currency="USD"):
    return Net({USAGE_URL: {"total_cost": spent, "currency": currency}, LIMIT_URL: {"limit": limit}})


def costs_of(amount):
    return lambda hosts, since: amount


def window(w):
    return w.rows()["omega"]["windows"][0]


# ------------------------------------------------------------------------------------------ the estimate, in dollars
def test_without_the_admin_credential_the_window_is_our_spend_in_dollars_and_says_why(tmp_path, monkeypatch, capsys):
    w = World(tmp_path, monkeypatch, [credits()], env="OMEGA_KEY=k\n")
    w.run(Net({}), now=OCT, costs=costs_of(4.5))
    got = window(w)
    assert got["unit"] == "usd" and got["used"] == 4.5 and got["estimated"] is True and got["limit"] is None and got["percent"] is None
    assert got["source"] == "estimate" and "OMEGA_ADMIN_KEY" in got["source_why"] and got["reset"] == int(NOV)
    assert w.rows()["omega"]["source"] == "estimate"
    assert capsys.readouterr().out.count("reads our own estimate") == 1
    w.run(Net({}), now=OCT + 600, costs=costs_of(4.6))
    assert "reads our own estimate" not in capsys.readouterr().out, "said once, not at every reading"


def test_calls_the_spend_log_has_no_price_for_are_counted_so_a_zero_is_not_read_as_nothing_spent(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, [credits()], env="OMEGA_KEY=k\n")
    w.run(Net({}), now=OCT, costs=lambda hosts, since: (0.0, 3582))
    got = window(w)
    assert got["used"] == 0.0 and got["unpriced_calls"] == 3582 and got["estimated"] is True


def test_a_required_credential_still_skips_the_provider(tmp_path, monkeypatch, capsys):
    w = World(tmp_path, monkeypatch, [credits(optional=False)], env="OMEGA_KEY=k\n")
    w.run(Net({}), now=OCT, costs=costs_of(1.0))
    assert w.rows() == {} and "no key OMEGA_ADMIN_KEY" in capsys.readouterr().out


def test_the_spend_log_that_cannot_be_read_is_a_failed_read_not_a_made_up_number(tmp_path, monkeypatch, capsys):
    w = World(tmp_path, monkeypatch, [credits()], env="OMEGA_KEY=k\n")
    w.run(Net({}), now=OCT, costs=lambda hosts, since: None)
    assert "spend log cannot be read" in capsys.readouterr().out


def test_a_budget_exhausted_refusal_learns_the_limit_in_dollars_and_the_next_month_counts_against_it(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, [credits()], env="OMEGA_KEY=k\n")
    w.run(Net({}), now=OCT, costs=costs_of(10.02), signals={"omega": (NOV, WHY)})
    got = window(w)
    assert got["left"] == 0 and got["status"] == "spent" and got["hold_until"] == int(NOV) and got["limit"] == 10.02
    assert got["unit"] == "usd" and got["percent"] == 100.0
    learned = qs_module().load_learned(str(w.state))["omega|month"]
    assert learned["limit"] == 10.02 and learned["source"] == "spent signal"
    w.run(Net({}), now=NOV + 3600, costs=costs_of(0.5))
    got = window(w)
    assert got["limit"] == 10.02 and got["used"] == 0.5 and abs(got["left"] - 9.52) < 1e-9 and got["hold_until"] is None


# ------------------------------------------------------------------------------------------ the provider's own API
def test_the_http_meter_reads_spend_and_budget_from_two_endpoints_with_its_own_credential(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, [credits()], env=ENV)
    net = api(spent=3.5, limit=10.0)
    w.run(net, now=OCT, costs=costs_of(99.0))
    got = window(w)
    assert got["source"] == "api" and "source_why" not in got and got["estimated"] is False
    assert got["used"] == 3.5 and got["limit"] == 10.0 and got["left"] == 6.5 and got["percent"] == 35.0 and got["unit"] == "usd"
    assert [c.full_url for c in net.calls] == [USAGE_URL, LIMIT_URL]
    assert all(c.get_header("Authorization") == "Bearer admin-secret" for c in net.calls), "the admin key, not the serving key"
    assert w.rows()["omega"]["source"] == "http"


def test_a_refused_admin_key_falls_back_to_the_estimate_and_says_so_once(tmp_path, monkeypatch, capsys):
    w = World(tmp_path, monkeypatch, [credits()], env=ENV)
    w.run(Net({USAGE_URL: http_error(401)}), now=OCT, costs=costs_of(2.25))
    got = window(w)
    assert got["source"] == "estimate" and got["used"] == 2.25 and got["estimated"] is True
    assert "HTTP 401" in got["source_why"] and "OMEGA_ADMIN_KEY" in got["source_why"]
    assert "admin-secret" not in json.dumps(w.rows()) and "admin-secret" not in capsys.readouterr().out
    w.run(Net({USAGE_URL: http_error(403)}), now=OCT + 60, costs=costs_of(2.3))
    assert "HTTP 403" in window(w)["source_why"]


def test_an_answer_in_another_currency_is_not_read_as_dollars(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, [credits()], env=ENV)
    w.run(api(currency="EUR"), now=OCT, costs=costs_of(1.0))
    got = window(w)
    assert got["source"] == "estimate" and "EUR" in got["source_why"] and got["used"] == 1.0


def test_an_answer_with_the_wrong_shape_falls_back_too(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, [credits()], env=ENV)
    w.run(Net({USAGE_URL: {"unexpected": 1}, LIMIT_URL: {"nothing": 1}}), now=OCT, costs=costs_of(1.0))
    assert window(w)["source"] == "estimate" and window(w)["source_why"]


# ------------------------------------------------------------------------------------------ the 402 classifier
BODY = '{"type":"billing_api_budget_exhausted","message":"API budget exhausted","code":"2303"}'


def test_a_budget_exhausted_body_is_a_spent_budget_not_an_owner_step(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch)
    got = gate.classify_402("HTTP 402 - " + BODY)
    assert got["kind"] == "spent" and got["budget"] is True
    assert gate.classify_402('{"type":"billing_api_budget_exhausted"}')["budget"] is True
    assert gate.classify_402("API budget exhausted")["budget"] is True
    assert gate.classify_402("Insufficient credits")["budget"] is False
    assert gate.classify_402("Please add a credit card to continue")["budget"] is False
    row = {"kind": "spent", "budget": True, "source": "the monthly allowance renews on the 1st (UTC)"}
    assert gate.spent_402_why(row) == WHY
    assert gate.spent_402_why(dict(row, budget=False)).startswith("HTTP 402, an allowance spent")


def test_the_shipped_registry_has_no_invented_request_count_for_the_credits_provider():
    with open(LITELLM + "/providers-registry.json", encoding="utf-8") as handle:
        entry = next(p for p in json.load(handle)["providers"] if p["id"] == "mistral")
    meter = entry["adapter"]["quota"]["meters"][0]
    assert "per_day" not in meter["estimate"] and "our_day" not in entry["limits"] and meter["unit"] == "usd"
    with open(LITELLM + "/../../docs/providers-registry.json", encoding="utf-8") as handle:
        again = next(p for p in json.load(handle)["providers"] if p["id"] == "mistral")
    assert again == entry, "the copy under docs/ is the same entry"


def test_a_limit_learned_in_requests_is_not_a_limit_in_dollars(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, [credits()], env="OMEGA_KEY=k\n")
    w.run(Net({}), now=OCT, costs=costs_of(1.0))
    data = json.loads(w.state.read_text(encoding="utf-8"))
    data["learned"] = {"omega|month": {"limit": 3582.0, "at": OCT, "date": "2026-10-07", "reset": int(NOV), "source": "spent signal"}}
    w.state.write_text(json.dumps(data), encoding="utf-8")                  # a row from before dollar budgets: no unit, it counted requests
    w.run(Net({}), now=OCT + 600, costs=costs_of(1.0))
    assert window(w)["limit"] is None, "3582 requests is not 3582 dollars"
    w.run(Net({}), now=OCT + 700, costs=costs_of(10.02), signals={"omega": (NOV, WHY)})
    learned = qs_module().load_learned(str(w.state))["omega|month"]
    assert learned["limit"] == 10.02 and learned["unit"] == "usd" and window(w)["limit"] == 10.02
