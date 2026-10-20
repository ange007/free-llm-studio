"""The readers of the one quota state (rig-model-2026-10-04-provider-map-s04): `quota_gate` holds a provider whose window
in `quota-state.json` is spent, and `quota_rows` (what `model-usage-json` writes as `limits.rows`, `limits.purse` and
`lanes`) shows every window the same way whatever the provider. Fixtures only, no provider's endpoint, no gateway."""
import os

import conftest
from test_quota_gate import CF, FREE_OR, NIM, NOW, PAID_OR, RESET, _dep, _filter, _gate, _write

LITELLM = conftest.GATEWAY_DIR
OPENCODE = _dep("openai/glm-5", api_base="https://opencode.ai/zen/go/v1")


def _qr():
    return conftest._load_module_from_path(os.path.join(LITELLM, "quota_rows.py"), "quota_rows_t", {})


def _state(module, baskets):
    _write(module.QUOTA_FILE, {"version": 1, "written": NOW, "baskets": baskets})


def _subscription(percent, status=None):
    return {"basket": "opencode-go", "billing": "flat", "read_at": NOW, "windows": [
        {"kind": "rolling", "unit": "percent", "percent": 3.0, "reset": NOW + 3600, "stop_percent": 100.0},
        {"kind": "weekly", "unit": "percent", "percent": percent, "status": status, "reset": RESET,
         "stop_percent": 100.0}]}


# ------------------------------------------------------------------ the gate

def test_a_subscription_window_used_up_holds_the_provider_until_that_windows_reset(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    _state(module, {"opencode-go": _subscription(100.0, "rate-limited")})
    assert _filter(module, [OPENCODE, NIM]) == [NIM]
    hit = module.spent_now(now=NOW, policy=str(tmp_path / "none"))["opencode-go"]
    assert hit[0] == RESET and hit[2] is False and "weekly" in hit[1]
    module._clock["now"] = RESET + 1
    assert _filter(module, [OPENCODE, NIM]) == [OPENCODE, NIM], "back at the window's reset, not before"


def test_a_subscription_with_room_in_every_window_is_not_held(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    _state(module, {"opencode-go": _subscription(70.0)})
    assert _filter(module, [OPENCODE, NIM]) == [OPENCODE, NIM]


def test_a_free_only_window_takes_out_the_free_deployments_and_nothing_priced(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    _state(module, {"openrouter": {"billing": "metered", "read_at": NOW, "windows": [
        {"kind": "free band", "unit": "requests", "left": 0, "limit": 1000, "reset": RESET, "free_only": True}]}})
    assert _filter(module, [FREE_OR, PAID_OR, NIM]) == [PAID_OR, NIM]


def test_a_floor_share_holds_a_counted_window_before_it_is_empty(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    day = {"kind": "day", "unit": "neurons", "limit": 10000, "reset": RESET, "floor_share": 0.1}
    _state(module, {"cloudflare": {"billing": "free", "read_at": NOW, "windows": [dict(day, left=999)]}})
    assert _filter(module, [CF, NIM]) == [NIM]
    _state(module, {"cloudflare": {"billing": "free", "read_at": NOW, "windows": [dict(day, left=5000)]}})
    assert _filter(module, [CF, NIM]) == [CF, NIM]


def test_a_402_takes_its_return_time_from_the_quota_state(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    rows = {"mistral": {"windows": [{"kind": "monthly", "unit": "requests", "left": 3, "limit": 100, "reset": RESET + 5 * 86400},
                                    {"kind": "day", "unit": "requests", "left": 3, "limit": 10, "reset": RESET}]}}
    retry_at, _next, source = module.return_time("mistral", NOW, NOW, quota=rows)
    assert retry_at == RESET and "quota-state" in source, "the soonest window reset after the 402"
    assert "quota-state" not in module.return_time("mistral", NOW, NOW, quota={})[2], "no row, no evidence from it"


# ------------------------------------------------------------------ the panel rows

def test_a_share_used_window_is_a_purse_row_with_the_stop_as_its_ceiling():
    rows = _qr().quota_rows({"opencode-go": _subscription(76.0)}, {"opencode-go": True}, NOW)
    weekly = next(r for r in rows if r["kind"] == "purse: weekly")
    assert weekly["lane"] == "opencode-go" and weekly["percent"] == 76.0 and weekly["ceiling_percent"] == 100.0
    assert weekly["resets_at"] == RESET and weekly["lane_on"] is True and weekly["known"] is True


def test_a_counted_window_is_a_daily_allowance_when_it_resets_within_a_day():
    state = {"cloudflare": {"windows": [{"kind": "day", "unit": "neurons", "limit": 10000, "used": 2500, "left": 7500,
                                         "reset": NOW + 3600, "estimated": True}]},
             "mistral": {"windows": [{"kind": "monthly", "unit": "requests", "limit": 100, "left": 40,
                                      "reset": NOW + 20 * 86400}]}}
    rows = {r["lane"]: r for r in _qr().quota_rows(state, {}, NOW)}
    assert rows["cloudflare"]["kind"] == "daily allowance" and rows["cloudflare"]["left"] == 7500
    assert rows["cloudflare"]["estimated"] is True and rows["cloudflare"]["unit"] == "neurons"
    assert rows["cloudflare"]["lane_on"] is True, "a lane with no paid: entry has no switch to be off"
    assert rows["mistral"]["kind"] == "monthly" and rows["mistral"]["limit"] == 100


def test_a_dollar_credit_is_a_balance_row_with_what_was_spent_today():
    state = {"openrouter": {"windows": [{"kind": "credit", "unit": "usd", "limit": 5.0, "used": 5.2, "hold": False,
                                         "extra": {"daily_usd": 0.12}, "floor_usd": 1.0}]}}
    row = _qr().quota_rows(state, {"openrouter": False}, NOW)[0]
    assert row["kind"] == "balance" and round(row["value"], 2) == -0.2 and row["unit"] == "$"
    assert row["spent_today"] == 0.12 and row["floor"] == 1.0 and row["lane_on"] is False


def test_a_paid_lane_without_a_row_is_no_reader_and_a_window_already_over_is_not_shown():
    state = {"cloudflare": {"windows": [{"kind": "day", "unit": "neurons", "limit": 10, "left": 10, "reset": NOW - 5}]}}
    rows = _qr().quota_rows(state, {"opencode-go": True}, NOW)
    assert [(r["lane"], r["kind"], r["known"]) for r in rows] == [("opencode-go", "no reader", False)]


def test_the_purse_is_the_first_baskets_share_used_windows_and_nothing_when_there_are_none():
    qr = _qr()
    state = {"cloudflare": {"windows": [{"kind": "day", "unit": "neurons", "left": 1, "limit": 2, "reset": NOW + 5}]},
             "opencode-go": _subscription(40.0)}
    assert qr.purse_of(state) == {"rolling": {"percent": 3.0, "resets_at": NOW + 3600},
                                  "weekly": {"percent": 40.0, "resets_at": RESET}}
    assert qr.purse_of({"cloudflare": state["cloudflare"]}) == {}


def test_lanes_say_which_lanes_each_basket_is_a_link_of_without_the_fallback_suffix():
    config = [{"model_name": "code", "litellm_params": {"model": "nvidia_nim/a"}},
              {"model_name": "code-fb1", "litellm_params": {"model": "nvidia_nim/b"}},
              {"model_name": "code-fb2", "litellm_params": {"model": "mistral/c"}},
              {"model_name": "fast", "litellm_params": {"model": "nvidia_nim/d"}},
              {"model_name": "x", "litellm_params": {"model": "openai/e"}}]
    heads = lambda params: params["model"].split("/")[0] if not params["model"].startswith("openai/") else ""   # noqa: E731
    assert _qr().lanes_of(config, heads) == {"nvidia_nim": {"code": 2, "fast": 1}, "mistral": {"code": 1}}
