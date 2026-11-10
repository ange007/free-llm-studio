"""The state rule of a provider card (rig-panel-2026-10-04-a-provider-says-its-real-state-and-the-next-step).

`rigcore.panel.provider_state.provider_view(row, policy)` is the one place that decides which chip a
provider wears, why, and whether the owner has a step to take. The page only draws the answer, so the rule is
tested here, with no browser: the live cases it exists for are Mistral (green, 16 of 16 calls failed), NVIDIA
(183 of 548), GitHub Copilot (signed in, no models added, the next step hidden in the folded body) and the
providers that read "waiting" with nothing saying for what.
"""
import json
import os

import carried_registry_fixture as carried
import time

import yaml

import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
from rigcore.panel import provider_state as ps

REGISTRY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "docs", "providers-registry.json")


def view(**row):
    return ps.provider_view(row)


def test_a_lane_the_gateway_calls_working_is_not_green_when_every_call_failed():
    got = view(state="working", seen=True, calls=16, failed=16, percent=0.4)
    assert got["chip"] == "gaveup" and got["needs_you"] is True
    assert got["reason"]["code"] == "all_failing"
    assert got["reason"]["vars"] == {"failed": 16, "calls": 16, "pct": 100}
    assert got["fail_share"] == 1.0


def test_a_third_of_the_calls_failing_is_amber_not_green_and_not_red():
    got = view(state="working", seen=True, calls=548, failed=183, percent=3.2)
    assert got["chip"] == "needs" and got["reason"]["code"] == "degraded"
    assert got["reason"]["vars"]["pct"] == 33 and got["needs_you"] is True


def test_the_quota_share_is_not_a_failure_rate():
    # `percent` is the share of the day's quota. 90 % of the quota used and not one failed call is healthy.
    got = view(state="working", seen=True, calls=400, failed=0, percent=90.0)
    assert got["chip"] == "working" and got["needs_you"] is False and got["fail_share"] == 0.0


def test_a_handful_of_calls_says_nothing_about_a_rate():
    got = view(state="working", seen=True, calls=3, failed=3, percent=0.1)
    assert got["chip"] == "working", "fewer calls than the minimum is not enough to call a provider broken"


def test_signed_in_with_no_models_added_names_the_next_step_only_when_save_would_add_models():
    # GitHub Copilot once it can be listed: enabled, a login, discovery knows how, nothing in the catalogue yet.
    got = view(state="waiting", key_present=True, in_catalogue=0, calls=0, seen=False, enabled=True, listable=True)
    assert got["chip"] == "needs" and got["reason"]["code"] == "press_save" and got["needs_you"] is True


def test_save_is_never_advised_when_it_cannot_change_anything():
    # The three live rows of 2026-10-04 that said "press Save" and could not be helped by it.
    # GitHub Copilot as it was: signed in, enabled, but nothing in the rig can list its models.
    got = view(state="waiting", key_present=True, in_catalogue=0, enabled=True, listable=False, free_provider=True)
    assert (got["chip"], got["reason"]["code"], got["needs_you"]) == ("waiting", "not_supported", False)
    # OpenCode: a paid flat-rate subscription, deliberately off. The reason travels with the code.
    got = view(state="waiting", key_present=True, in_catalogue=0, enabled=False, flat_rate=True, free_provider=False,
               listable=False)
    assert (got["chip"], got["reason"], got["needs_you"]) == (
        "queued", {"code": "off_by_choice", "vars": {"kind": "flat_rate"}}, False)
    got = view(state="waiting", key_present=True, in_catalogue=0, enabled=False, free_provider=False, listable=True)
    assert got["reason"] == {"code": "off_by_choice", "vars": {"kind": "paid"}} and got["needs_you"] is False
    # SambaNova: a key, free, not in `enabled`: off, with a way to switch it on
    got = view(state="waiting", key_present=True, in_catalogue=0, enabled=False, free_provider=True, listable=True)
    assert (got["chip"], got["reason"]["code"], got["needs_you"]) == ("queued", "disabled", False)
    # and where Save does add models, it is still the owner's step
    got = view(state="waiting", key_present=True, in_catalogue=0, enabled=True, free_provider=True, listable=True)
    assert got["needs_you"] is True and got["reason"]["code"] == "press_save"


def test_a_row_with_models_or_traffic_is_untouched_by_the_new_empty_catalogue_rules():
    got = view(state="waiting", key_present=True, in_catalogue=7, calls=0, enabled=False, free_provider=False)
    assert got["chip"] == "waiting" and got["reason"]["code"] == "no_traffic"
    assert view(state="working", seen=True, calls=20, failed=0, enabled=False, free_provider=False)["chip"] == "working"


NOW = 1791102383
UNTIL = 1791849600


def _copilot(**quota):
    base = {"sku": "free_limited_copilot", "source": "token", "total": 200, "left": 200, "reserve": 60,
            "usable": 140, "per_day": 14, "reset": UNTIL, "spent": False, "spent_until": None}
    base.update(quota)
    return base


def test_copilot_shows_working_waiting_for_traffic_or_quota_spent_until_a_date():
    row = dict(key_present=True, in_catalogue=12, enabled=True, listable=True, free_provider=True, quota=_copilot())
    waiting = ps.provider_view(dict(row, state="waiting", calls=0), now=NOW)
    assert (waiting["chip"], waiting["reason"]["code"], waiting["needs_you"]) == ("waiting", "no_traffic", False)
    working = ps.provider_view(dict(row, state="working", seen=True, calls=3, failed=0), now=NOW)
    assert (working["chip"], working["reason"]["code"]) == ("working", "ok")
    spent = _copilot(usable=0, per_day=0, spent=True, spent_until=UNTIL)
    for state, calls in (("working", 3), ("waiting", 0)):
        got = ps.provider_view(dict(row, state=state, seen=bool(calls), calls=calls, failed=0, quota=spent), now=NOW)
        assert (got["chip"], got["reason"]) == ("waiting", {"code": "quota_spent", "vars": {"until": "2026-10-13", "time": "00:00 UTC"}})
        assert got["needs_you"] is False, "a spent allowance comes back by itself: it asks nothing of the owner"
    # a verdict whose time has passed is no verdict
    old = ps.provider_view(dict(row, state="working", seen=True, calls=3, failed=0, quota=spent), now=UNTIL + 5)
    assert old["reason"]["code"] == "ok"
    # a failing lane stays red whatever its quota says
    red = ps.provider_view(dict(row, state="failing", last_error="HTTP 401", quota=spent), now=NOW)
    assert red["chip"] == "gaveup"


def test_the_quota_reader_of_the_row_ignores_anything_that_is_not_a_spent_dated_verdict():
    assert ps.quota_spent_until({}, NOW) is None and ps.quota_spent_until({"quota": None}, NOW) is None
    assert ps.quota_spent_until({"quota": {"spent": True, "spent_until": None}}, NOW) is None
    assert ps.quota_spent_until({"quota": {"spent": False, "spent_until": UNTIL}}, NOW) is None
    assert ps.quota_spent_until({"quota": {"spent": True, "spent_until": UNTIL}}, NOW) == UNTIL


def test_a_pending_device_code_is_a_step_of_the_owners():
    got = view(state="waiting", key_present=False, signin={"state": "pending"})
    assert got["chip"] == "needs" and got["reason"]["code"] == "signin_pending"


def test_models_added_and_nothing_routed_is_a_plain_wait():
    got = view(state="waiting", key_present=True, in_catalogue=7, calls=0, seen=False)
    assert got["chip"] == "waiting" and got["reason"]["code"] == "no_traffic" and got["needs_you"] is False


def test_waiting_with_no_key_says_what_it_waits_for():
    got = view(state="waiting", key_present=False, in_catalogue=0)
    assert got["chip"] == "waiting" and got["reason"]["code"] == "no_key_yet"


def test_the_gateways_own_failing_keeps_its_error_and_is_red():
    got = view(state="failing", last_error="HTTP 401: bad token")
    assert got["chip"] == "gaveup" and got["reason"] == {"code": "failing", "vars": {"error": "HTTP 401: bad token"}}


def test_a_provider_with_no_key_is_queued_and_asks_nothing():
    got = view(state="not_added")
    assert got["chip"] == "queued" and got["needs_you"] is False


def test_a_row_with_no_state_falls_back_to_traffic_not_to_green():
    assert view(seen=False)["chip"] == "queued"
    assert view(seen=True, calls=20, failed=0)["chip"] == "working"


def test_the_policy_may_move_the_threshold_and_a_typo_is_ignored():
    row = {"state": "working", "seen": True, "calls": 100, "failed": 10}       # 10 %: below the default
    assert ps.provider_view(row)["chip"] == "working"
    assert ps.provider_view(row, {"panel": {"provider_fail_share": 0.05}})["chip"] == "needs"
    assert ps.provider_view(row, {"panel": {"provider_fail_share": "lots"}})["chip"] == "working"
    assert ps.provider_view(row, {"panel": {"provider_fail_share": 7}})["chip"] == "working"
    few = {"state": "working", "seen": True, "calls": 5, "failed": 5}
    assert ps.provider_view(few, {"panel": {"provider_fail_min_calls": 5}})["chip"] == "gaveup"
    assert ps.thresholds(None) == (ps.FAIL_SHARE, ps.FAIL_MIN_CALLS)


def test_rank_puts_what_is_broken_first_and_the_catalogue_last():
    order = [view(state=s, seen=True, calls=c, failed=f)["rank"] for s, c, f in (
        ("working", 20, 20), ("working", 20, 8), ("waiting", 0, 0), ("working", 20, 0), ("not_added", 0, 0))]
    assert order == sorted(order) and len(set(order)) == 5


POLICY = {"enabled": ["mistral", "github_copilot"], "free_providers": ["mistral", "github_copilot", "sambanova"]}


def flat_registry(tmp_path, ids=("opencode",)):
    """The repo registry with the named entries marked as flat-rate subscriptions the way the registry says it
    (`adapter.quota.billing`), as a scratch file."""
    data = json.load(open(REGISTRY, encoding="utf-8"))
    for item in data["providers"]:
        if item["id"] in ids:
            item.setdefault("adapter", {}).setdefault("quota", {})["billing"] = "flat"
    return carried.write(tmp_path / "registry.json", data)


def _dash(rs, tmp_path, states, policy=POLICY, files=None, results=None):
    """`files`: {name: json} more mirror files (the plan, the catalogue); `results`: {name: json} gateway result files."""
    mirror = tmp_path / "mirror"
    mirror.mkdir(parents=True)
    rs.MIRROR = str(mirror)
    for name, body in (files or {}).items():
        (mirror / name).write_text(json.dumps(body))
    (mirror / "providers-state.json").write_text(json.dumps({"providers": states}))
    (mirror / "providers.yaml").write_text(yaml.safe_dump(policy))
    (mirror / "usage.json").write_text(json.dumps({
        "version": 2, "written": int(time.time()), "models": [], "totals": {}, "limits": {},
        "hour": {"rows": []}, "day": {"rows": []}, "allowances": []}))
    rs.REGISTRY_FILE = flat_registry(tmp_path)
    rs.REQUEST_DIR = str(tmp_path / "requests")
    rs.rig_api = lambda *args, **kwargs: (0, {}, "stubbed")
    os.makedirs(rs.REQUEST_DIR, exist_ok=True)
    for name, body in (results or {}).items():
        (tmp_path / "requests" / name).write_text(json.dumps(body))
    return {row["id"]: row for row in rs.dash_providers()["rows"]}


def test_dash_providers_gives_copilot_its_plan_its_listability_and_never_a_wrong_press_save(review_server, tmp_path):
    """The live rows of 2026-10-04, shaped as the gateway writes them: Copilot signed in with an empty catalogue,
    OpenCode (a key, paid, off on purpose) and SambaNova (a key, free, not enabled)."""
    rs = review_server
    states = {"github_copilot": {"state": "waiting", "key_present": True, "in_catalogue": 0},
              "opencode": {"state": "waiting", "key_present": True, "in_catalogue": 0},
              "sambanova": {"state": "waiting", "key_present": True, "in_catalogue": 0}}
    rows = _dash(rs, tmp_path, states)
    assert rows["github_copilot"]["listable"] is True and rows["github_copilot"]["enabled"] is True
    assert (rows["github_copilot"]["chip"], rows["github_copilot"]["reason"]["code"]) == ("needs", "press_save")
    assert rows["opencode"]["reason"] == {"code": "off_by_choice", "vars": {"kind": "flat_rate"}}
    assert rows["opencode"]["needs_you"] is False
    assert (rows["sambanova"]["chip"], rows["sambanova"]["reason"]["code"]) == ("queued", "disabled")
    assert rows["sambanova"]["needs_you"] is False and rows["sambanova"]["enabled"] is False


def test_dash_providers_carries_the_quota_the_gateway_derived_and_shows_a_spent_one(review_server, tmp_path):
    rs = review_server
    quota = _copilot(usable=0, per_day=0, spent=True, spent_until=int(time.time()) + 3 * 86400)
    rows = _dash(rs, tmp_path, {"github_copilot": {"state": "waiting", "key_present": True, "in_catalogue": 12,
                                                    "quota": quota}})
    row = rows["github_copilot"]
    assert row["quota"]["sku"] == "free_limited_copilot" and row["quota"]["reserve"] == 60
    assert row["quota"]["usable"] == 0 and row["chip"] == "waiting" and row["reason"]["code"] == "quota_spent"
    assert row["needs_you"] is False


def test_dash_providers_shows_a_copilot_with_quota_left_as_waiting_for_traffic_with_its_plan(review_server, tmp_path):
    rows = _dash(review_server, tmp_path, {"github_copilot": {"state": "waiting", "key_present": True,
                                                              "in_catalogue": 12, "quota": _copilot()}})
    assert rows["github_copilot"]["reason"]["code"] == "no_traffic"
    assert rows["github_copilot"]["quota"]["per_day"] == 14 and rows["github_copilot"]["quota"]["usable"] == 140


def test_dash_providers_rows_carry_the_answer(review_server, tmp_path):
    """The server puts the rule's answer on every row, so /providers and /dash read one thing."""
    rs = review_server
    mirror = tmp_path / "mirror"
    mirror.mkdir()
    rs.MIRROR = str(mirror)
    (mirror / "providers-state.json").write_text(json.dumps({"providers": {
        "mistral": {"state": "working", "key_present": True, "in_catalogue": 4},
        "github_copilot": {"state": "waiting", "key_present": True, "in_catalogue": 0},
    }}))
    (mirror / "providers.yaml").write_text(yaml.safe_dump(POLICY))
    (mirror / "usage.json").write_text(json.dumps({
        "version": 2, "written": int(time.time()), "models": [], "totals": {}, "limits": {},
        "hour": {"rows": []}, "day": {"rows": []},
        "allowances": [{"provider": "mistral", "calls": 16, "failed": 16, "percent": 0.4}]}))
    rs.REGISTRY_FILE = carried.write(tmp_path / "registry.merged.json")
    rs.REQUEST_DIR = str(tmp_path / "requests")
    rs.rig_api = lambda *args, **kwargs: (0, {}, "stubbed")
    os.makedirs(rs.REQUEST_DIR, exist_ok=True)
    rows = {row["id"]: row for row in rs.dash_providers()["rows"]}
    assert rows["mistral"]["chip"] == "gaveup" and rows["mistral"]["reason"]["code"] == "all_failing"
    assert rows["github_copilot"]["chip"] == "needs" and rows["github_copilot"]["reason"]["code"] == "press_save"
    assert rows["mistral"]["state"] == "working", "the gateway's own state stays on the row, beside the chip"


def test_a_card_says_which_models_the_plan_does_not_give_and_the_limits_it_learned_compactly():
    learned = [{"model": "gpt-4.1", "usable": True, "day": None, "minute": None}] + [
        {"model": m, "usable": False, "day": 0, "minute": 0} for m in ("kimi-k3", "gpt-5-mini", "a", "b", "c", "d")] + [
        {"model": "flash", "usable": None, "day": 20, "minute": 5}]
    got = view(state="working", seen=True, calls=1, failed=0, learned=learned)["models"]
    assert got["usable"] == ["gpt-4.1"] and got["usable_more"] == 0
    assert got["unavailable"] == ["kimi-k3", "gpt-5-mini", "a", "b"] and got["unavailable_more"] == 2
    assert got["limits"] == [{"model": "flash", "day": 20, "minute": 5}] and got["limits_more"] == 0
    assert view(state="working", seen=True, learned=[])["models"] is None, "nothing learned: no line"
    assert view(state="working", seen=True)["models"] is None, "another provider has none"


def test_a_row_belongs_to_the_provider_whose_key_variable_it_was_learned_under(tmp_path):
    now = 1_800_000_000
    store = {"models": {
        "G|a": {"key": "GEMINI_API_KEY", "model": "a", "limits": {"requests": {"day": 20, "minute": 5}}, "at": now - 10},
        "G|b": {"key": "GEMINI_API_KEY", "model": "b", "limits": {"requests": {"day": 0}}, "usable": False, "at": now - 10},
        "G|t": {"key": "GEMINI_API_KEY", "model": "t", "limits": {"tokens": {"minute": 250000}}, "at": now - 10},
        "G|old": {"key": "GEMINI_API_KEY", "model": "old", "limits": {"requests": {"day": 1}}, "at": now - 31 * 86400},
        "N|x": {"key": "NVIDIA_NIM_API_KEY", "model": "x", "limits": {"requests": {"day": 9}}, "at": now - 10},
        "K|c": {"key": "-", "model": "c", "provider": "login_provider", "usable": True, "at": now - 10}}}
    google = {"id": "google", "env": ["GEMINI_API_KEY"], "prefix": "gemini/"}
    got = ps.learned_for(store, google, now)
    assert got == [{"model": "a", "usable": None, "day": 20, "minute": 5}, {"model": "b", "usable": False, "day": 0, "minute": None}], \
        "tokens-only rows and a month-old row say nothing about requests"
    assert [r["model"] for r in ps.learned_for(store, {"id": "login", "env": [], "prefix": "login_provider/"}, now)] == ["c"]
    assert ps.learned_for({}, google, now) == [] and ps.learned_for(None, google, now) == []


# ------------------------------------------------------------------ a truthful card: added, lanes, excluded, quota

def planned(**entry):
    return {"plan": dict({"lanes": {}, "why_none": None}, **entry), "plan_written": NOW - 60}


def pv(row, now=NOW):
    return ps.provider_view(row, None, now)


def test_a_provider_with_a_key_and_models_is_never_not_added_whatever_the_gateway_says():
    for state in ("not_added", "waiting", "working", None):
        for enabled in (True, False):
            got = pv({"state": state, "key_present": True, "in_catalogue": 3, "enabled": enabled, "free_provider": False})
            assert got["added"] is True and got["reason"]["code"] != "not_added", (state, enabled, got)
    # a key with an empty catalogue is not "not added" either, and a planned lane makes it added even with no key
    assert pv({"state": "not_added", "key_present": True, "in_catalogue": 0})["reason"]["code"] != "not_added"
    got = pv(dict({"state": "not_added", "key_present": False, "in_catalogue": 0}, **planned(lanes={"code": 2})))
    assert got["added"] is True and got["reason"]["code"] != "not_added"
    # and the one case that stays: no key, no models, no lane
    got = pv({"state": "not_added", "key_present": False, "in_catalogue": 0})
    assert (got["chip"], got["reason"]["code"], got["added"]) == ("queued", "not_added", False)


def test_a_flat_subscription_is_off_by_choice_only_while_the_owner_switch_is_off():
    row = {"state": "waiting", "key_present": True, "in_catalogue": 0, "enabled": False, "flat_rate": True,
           "free_provider": False, "listable": True}
    assert pv(row)["reason"] == {"code": "off_by_choice", "vars": {"kind": "flat_rate"}}
    assert pv(dict(row, paid_on=True))["reason"]["code"] == "disabled"


def test_lanes_are_counts_and_go_stale_after_six_hours():
    got = pv(planned(lanes={"lead": 2, "last-chance": ["a"], "code": 5, "review": 0}))
    assert got["lanes"] == {"lead": 2, "last-chance": 1, "code": 5} and got["lanes_known"] is True
    assert got["lanes_stale"] is False and got["excluded"] is None
    old = dict(planned(lanes={"code": 1}), plan_written=NOW - 7 * 3600)
    assert pv(old)["lanes_stale"] is True
    none = pv({"state": "working", "seen": True})
    assert none["lanes"] == {} and none["lanes_known"] is False and none["lanes_stale"] is False and none["excluded"] is None


def test_every_why_none_code_comes_through_as_data_and_only_for_a_provider_in_no_lane():
    cases = {"paused": {"until": NOW + 3600}, "quota_spent": {"until": UNTIL, "why": "monthly 100 %"},
             "failing": {"error": "HTTP 401"}, "not_enabled": {}, "no_key": {}, "scarce_not_member": {},
             "no_eligible_model": {"n": 4, "reason": "context"}, "refused_by_plan": {}}
    for code, vars_ in cases.items():
        got = pv(planned(why_none={"code": code, "vars": vars_}))
        assert got["excluded"] == {"code": code, "vars": vars_}, code
        assert pv(planned(lanes={"code": 1}, why_none={"code": code, "vars": vars_}))["excluded"] is None
    assert pv(planned(why_none={"code": "paused"}))["excluded"] == {"code": "paused", "vars": {}}
    assert pv(planned())["excluded"] is None


QUOTA = {"billing": "flat", "scarce": False, "spent": False, "spent_until": None, "spent_why": "", "per_day": None,
         "plan": None, "read_at": NOW,
         "windows": [{"kind": "monthly", "unit": "percent", "percent": 100, "left": None, "limit": None,
                      "reset": UNTIL, "status": "rate-limited", "free_only": False, "estimated": False, "period_end": True},
                     {"kind": "day", "unit": "neurons", "percent": None, "left": 8741, "limit": 10000,
                      "reset": NOW + 3600, "status": "ok", "free_only": True, "estimated": True}]}


def test_quota_lines_carry_each_window_and_the_paid_period_only_when_the_registry_marked_it():
    lines = pv({"quota": QUOTA})["quota_lines"]
    windows = [l for l in lines if l["type"] == "window"]
    assert [(w["kind"], w["unit"], w["percent"], w["status"]) for w in windows] == [
        ("monthly", "percent", 100, "rate-limited"), ("day", "neurons", None, "ok")]
    assert windows[1]["left"] == 8741 and windows[1]["limit"] == 10000 and windows[1]["estimated"] is True
    assert [l for l in lines if l["type"] == "paid_until"] == [{"type": "paid_until", "reset": UNTIL}]
    assert not [l for l in lines if l["type"] == "spent"]
    # a flag that is False everywhere: nothing is guessed
    unmarked = dict(QUOTA, windows=[dict(w, period_end=False) for w in QUOTA["windows"]])
    assert not [l for l in pv({"quota": unmarked})["quota_lines"] if l["type"] == "paid_until"]
    # a reading that predates the flag: the monthly window of a flat/prepaid billing; metered billing says nothing
    old = dict(QUOTA, windows=[{k: v for k, v in w.items() if k != "period_end"} for w in QUOTA["windows"]])
    assert [l["type"] for l in pv({"quota": old})["quota_lines"]].count("paid_until") == 1
    assert not [l for l in pv({"quota": dict(old, billing="metered")})["quota_lines"] if l["type"] == "paid_until"]


def test_a_spent_quota_always_reads_as_spent_with_or_without_the_plan_file():
    spent = dict(QUOTA, spent=True, spent_until=UNTIL, spent_why="monthly allowance")
    for row in ({"quota": spent}, dict({"quota": spent}, **planned(lanes={"code": 1}))):
        line = [l for l in pv(row)["quota_lines"] if l["type"] == "spent"]
        assert line == [{"type": "spent", "until": UNTIL, "why": "monthly allowance"}]
    assert pv({})["quota_lines"] == [] and pv({"quota": None})["quota_lines"] == []
    assert [l["type"] for l in pv({"quota": {"plan": "pro", "per_day": 14}})["quota_lines"]] == ["plan"]


def test_dash_providers_derives_flat_rate_from_the_registry_and_reads_the_plans_membership(review_server, tmp_path):
    rs = review_server
    states = {"opencode": {"state": "waiting", "key_present": True, "in_catalogue": 3, "quota": dict(QUOTA)},
              "github_copilot": {"state": "waiting", "key_present": True, "in_catalogue": 3,
                                 "quota": dict(QUOTA, billing="prepaid", scarce=True)}}
    policy = dict(POLICY, lead={"github_copilot": 1, "opencode-go": 1}, last_chance={"github_copilot": 1, "opencode-go": 1})
    rows = _dash(rs, tmp_path, states, policy)
    assert rows["opencode"]["flat_rate"] is True and rows["mistral"]["flat_rate"] is False
    assert "last_hope" not in rows["opencode"] and rows["opencode"]["lanes_known"] is False
    assert rows["github_copilot"]["lead"] and rows["github_copilot"]["last_chance"]
    (tmp_path / "mirror" / "plan-membership.json").write_text(json.dumps({"version": 1, "written": int(time.time()), "providers": {
        "github_copilot": {"lanes": {"lead": 2, "last-chance": 1}, "why_none": None},
        "opencode-go": {"lanes": {}, "why_none": {"code": "quota_spent", "vars": {"until": UNTIL, "why": "monthly"}}}}}))
    rs._CACHE.pop("dash_providers", None)
    rows = {row["id"]: row for row in rs.dash_providers()["rows"]}
    assert rows["github_copilot"]["lanes"] == {"lead": 2, "last-chance": 1} and rows["github_copilot"]["lanes_stale"] is False
    assert rows["opencode"]["excluded"] == {"code": "quota_spent", "vars": {"until": UNTIL, "why": "monthly"}}


# ------------------------------------------------------------------ one state for "the allowance is spent until a known reset"

def _spent(why):
    return {"spent": True, "spent_until": UNTIL, "spent_why": why, "billing": None, "windows": []}


# three providers in the same situation, as the owner saw them on 2026-10-05: each is out of allowance until a known reset, and the page
# showed them three ways. Fixtures only; no provider is named.
MONTHLY_402 = dict(state="failing", key_present=True, in_catalogue=46, calls=120, failed=120, seen=True, enabled=True, free_provider=True,
                   last_error='HTTP 402 {"message":"API budget exhausted"}',
                   quota=_spent("HTTP 402, an allowance spent (the monthly allowance renews on the 1st (UTC))"))
TRIAL_MONTHLY = dict(state="working", key_present=True, in_catalogue=35, calls=40, failed=36, seen=True, enabled=True, free_provider=True,
                     last_error="HTTP 429 trial key: monthly limit reached",
                     quota=_spent("monthly: the provider says rate-limited"))
SUBSCRIPTION_WINDOW = dict(state="waiting", key_present=True, in_catalogue=0, calls=0, seen=False, enabled=False, flat_rate=True,
                           free_provider=False, paid_on=True, listable=False,
                           quota=dict(_spent("monthly window 100% used (stops at 100%)"), billing="flat",
                                      windows=[{"kind": "monthly", "unit": "percent", "percent": 100.0, "reset": UNTIL}]))


def test_three_providers_out_of_allowance_land_in_the_same_state_not_in_failing_or_off():
    for name, row in (("402 monthly", MONTHLY_402), ("trial monthly", TRIAL_MONTHLY), ("subscription window", SUBSCRIPTION_WINDOW)):
        got = ps.provider_view(dict(row), now=NOW)
        assert (got["chip"], got["reason"]) == ("waiting", {"code": "quota_spent", "vars": {"until": "2026-10-13", "time": "00:00 UTC"}}), name
        assert got["needs_you"] is False and got["rank"] == ps.CHIP_RANK["waiting"], "%s: it comes back by itself" % name


def test_a_spent_allowance_is_never_failing_or_degraded_however_many_calls_failed_for_it():
    got = ps.provider_view(dict(MONTHLY_402, calls=500, failed=500, state="working"), now=NOW)
    assert got["reason"]["code"] == "quota_spent", "nine in ten calls failing is the quota, not a fault"
    got = ps.provider_view(dict(TRIAL_MONTHLY, calls=100, failed=40), now=NOW)
    assert got["reason"]["code"] == "quota_spent", "amber 'degraded' is for faults, not for a spent allowance"


def test_only_a_step_the_owner_can_take_keeps_a_provider_in_needs_you():
    # a refused key is the owner's, even beside a spent allowance (the quota does not explain a 401)
    got = ps.provider_view(dict(MONTHLY_402, last_error="HTTP 401 invalid api key"), now=NOW)
    assert (got["chip"], got["reason"]["code"], got["needs_you"]) == ("gaveup", "failing", True)
    # any other error text is what a spent provider answers too (OpenCode Go, 2026-10-05: a probe's JSON failure body)
    for error in ('{"status": "failure", "max_retries": 2}', "HTTP 503", "HTTP 500 upstream"):
        got = ps.provider_view(dict(MONTHLY_402, last_error=error), now=NOW)
        assert (got["reason"]["code"], got["needs_you"]) == ("quota_spent", False), error
    # a 402 that is NOT a spent allowance the gateway can date (quota-replan saw it stay after the return time): credit to top up
    got = ps.provider_view(dict(MONTHLY_402, quota={"spent": False, "spent_until": None}), now=NOW)
    assert (got["chip"], got["reason"]["code"], got["needs_you"]) == ("gaveup", "failing", True)
    # a reset that has passed says nothing
    assert ps.provider_view(dict(TRIAL_MONTHLY, state="working", last_error="HTTP 500 upstream"), now=UNTIL + 5)["reason"]["code"] == "all_failing"
    # no key, no sign-in: the owner's step, and a spent reading cannot hide it
    got = ps.provider_view(dict(MONTHLY_402, key_present=False, state="failing", last_error="no key"), now=NOW)
    assert got["reason"]["code"] != "quota_spent"
    assert ps.provider_view(dict(state="working", seen=True, calls=9, failed=0, key_present=True), now=NOW)["reason"]["code"] == "ok"


def test_off_names_the_switch_that_is_off():
    paid = view(state="waiting", key_present=True, in_catalogue=0, enabled=False, free_provider=False, listable=True)
    assert paid["reason"] == {"code": "off_by_choice", "vars": {"kind": "paid"}}
    free = view(state="waiting", key_present=True, in_catalogue=0, enabled=False, free_provider=True, listable=True)
    assert free["reason"]["code"] == "disabled"
    page = open(os.path.join(os.path.dirname(REGISTRY), "..", "devtools-stacks", "review-panel", "pages", "providers.html"),
                encoding="utf-8").read()
    for key in ("why_off_by_choice_paid", "why_off_by_choice_flat_rate"):
        assert page.count(key + ': "') == 2 and "платні моделі" in page.split(key + ': "')[1].split('"')[0]
    assert "безкоштовні моделі" in page.split('why_disabled: "')[1].split('"')[0]


def test_the_gateway_card_object_takes_the_quota_gates_reading_for_a_provider_with_no_windows_of_its_own(tmp_path):
    import importlib.machinery
    import importlib.util
    import sys
    path = os.path.join(os.path.dirname(REGISTRY), "..", "core", "litellm", "provider-state")
    loader = importlib.machinery.SourceFileLoader("t_provider_state_quota", os.path.abspath(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    tool = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = tool
    spec.loader.exec_module(tool)
    item = {"id": "acme_x", "allowance": "acme"}
    name = tool.quota_gate._name("acme")
    gate = {name: (NOW + 3600, "HTTP 402, an allowance spent (the monthly allowance renews on the 1st (UTC))", False)}
    assert tool.quota_of(item, {}, NOW, None) is None, "nothing known, nothing said"
    got = tool.quota_of(item, {}, NOW, gate)
    assert got["spent"] is True and got["spent_until"] == NOW + 3600 and "402" in got["spent_why"] and got["windows"] == []
    row = {"acme": {"billing": "flat", "read_at": NOW, "windows": [{"kind": "monthly", "unit": "percent", "percent": 100.0,
                                                                    "status": "rate-limited", "reset": NOW + 7200}]}}
    got = tool.quota_of(item, row, NOW, {})
    assert got["spent"] is True and got["spent_until"] == NOW + 7200 and got["billing"] == "flat", "the quota state's own window still says it"
    assert tool.quota_of(item, {"acme": {"billing": "free", "windows": []}}, NOW, {})["spent"] is False


def test_a_trial_limit_with_no_dated_reading_is_still_the_spent_state_never_failing():
    # Cohere-like: the gateway holds no window and no 402 for it, only the refusal's own words
    trial = dict(state="failing", key_present=True, in_catalogue=35, calls=40, failed=40, seen=True, enabled=True,
                 last_error="HTTP 429 Trial key, limited to 1000 API calls / month", quota=None)
    got = ps.provider_view(trial, now=NOW)
    assert (got["chip"], got["reason"]["code"], got["needs_you"]) == ("waiting", "quota_spent_estimated", False)
    assert got["reason"]["vars"]["until"] == "2026-11-01" and got["reason"]["vars"]["time"] == "00:00 UTC", "the first of the next UTC month"
    degraded = ps.provider_view(dict(trial, state="working", failed=15), now=NOW)
    assert degraded["reason"]["code"] == "quota_spent_estimated", "a share of failed calls that the refusal explains is not 'degraded'"
    daily = ps.provider_view(dict(trial, last_error="HTTP 429 daily limit reached"), now=NOW)
    assert daily["reason"]["code"] == "quota_spent_estimated" and daily["reason"]["vars"]["time"] == "00:00 UTC"
    unknown = ps.provider_view(dict(trial, last_error="HTTP 429 Trial key limit"), now=NOW)
    assert (unknown["chip"], unknown["reason"]["code"]) == ("waiting", "quota_spent_unknown")
    assert unknown["reason"]["vars"] == {"error": "HTTP 429 Trial key limit"}, "the provider's own words stay on the card"
    # what stays a fault: a bare rate limit, a refused key, a payment refusal a person tops up, and a healthy lane
    for error in ("HTTP 429 rate limit exceeded", "HTTP 401 invalid api key", "HTTP 402 payment required"):
        assert ps.provider_view(dict(trial, last_error=error), now=NOW)["reason"]["code"] == "failing", error
    assert ps.provider_view(dict(trial, state="working", failed=1), now=NOW)["reason"]["code"] == "ok"
    # a dated reading, when the gateway has one, is used instead of the estimate
    dated = ps.provider_view(dict(trial, quota=_spent("monthly")), now=NOW)
    assert dated["reason"]["code"] == "quota_spent" and dated["reason"]["vars"]["until"] == "2026-10-13"


def test_a_daily_refusal_comes_back_at_the_end_of_the_providers_own_day_not_at_00_00_utc():
    # 2026-10-20: a provider whose allowance renews at midnight Pacific time (07:00 UTC) was told on the card it was back at 00:00 UTC, seven hours
    # early. The gateway publishes the end of the provider's own day (`allowances[].resets_at`, its `day_window`); the card reads that.
    trial = dict(state="failing", key_present=True, in_catalogue=35, calls=40, failed=40, seen=True, enabled=True,
                 last_error="HTTP 429 daily limit reached", quota=None)
    midnight = int(NOW // 86400 + 1) * 86400
    own_day_end = midnight + 7 * 3600
    got = ps.provider_view(dict(trial, day_resets_at=own_day_end), now=NOW)
    assert got["reason"]["code"] == "quota_spent_estimated"
    assert got["reason"]["vars"]["time"] == "07:00 UTC" and got["reason"]["vars"]["until"] == time.strftime("%Y-%m-%d", time.gmtime(own_day_end))
    for none in (None, NOW - 5, True):         # nothing published, a day that is already over, a bool: the UTC midnight, as before
        again = ps.provider_view(dict(trial, day_resets_at=none), now=NOW)
        assert again["reason"]["vars"]["time"] == "00:00 UTC", none
    assert ps.allowance_reset("HTTP 429 daily limit reached", NOW, own_day_end) == own_day_end
    assert ps.allowance_reset("HTTP 429 daily limit reached", NOW) == midnight
    monthly = ps.allowance_reset("HTTP 429 Trial key, limited to 1000 API calls / month", NOW, own_day_end)
    assert monthly != own_day_end, "a monthly refusal is not a day"


# ------------------------------------------------------------------ the card defects of the 2026-10-05 audit

def test_a_provider_the_plan_routes_is_on_and_says_what_put_it_there():
    plan = {"lanes": {"plan": 2, "code": ["a", "b"]}, "why_none": None}
    row = dict(state="working", seen=True, calls=20, failed=0, plan=plan, plan_written=NOW)
    listed = ps.provider_view(dict(row, enabled=True, paid_on=True), now=NOW)
    assert (listed["enabled"], listed["enabled_why"]) == (True, "listed"), "the list is the first reason"
    for extra, why in (({"paid_on": True}, "paid_switch"), ({"lead": True}, "lead_or_last_chance"),
                       ({"last_chance": True}, "lead_or_last_chance"), ({}, "planned")):
        got = ps.provider_view(dict(row, enabled=False, **extra), now=NOW)
        assert (got["enabled"], got["enabled_why"]) == (True, why), extra
    off = ps.provider_view(dict(row, enabled=False, plan={"lanes": {}, "why_none": None}), now=NOW)
    assert (off["enabled"], off["enabled_why"]) == (False, None), "no lane, no list: off"


def test_a_plan_exclusion_no_allowance_explains_outranks_the_quota_guess_from_the_error_text():
    trial = "HTTP 429 - You are using a Trial key, which is limited to 1000 API calls / month."
    why = {"code": "no_eligible_model", "vars": {"n": 35, "reason": "tool calling is not shown for it"}}
    row = dict(state="failing", key_present=True, in_catalogue=35, calls=0, failed=0, last_error=trial,
               plan={"lanes": {}, "why_none": why}, plan_written=NOW)
    got = ps.provider_view(row, now=NOW)
    assert (got["chip"], got["reason"]["code"], got["needs_you"]) == ("queued", "unused", False), "no call behind the error: not in use, not broken"
    assert got["reason"]["vars"] == {"ex_code": "no_eligible_model", "ex_vars": why["vars"], "error": trial[:120]}
    failing = ps.provider_view(dict(row, calls=20, failed=10), now=NOW)
    assert (failing["chip"], failing["reason"]["code"], failing["needs_you"]) == ("gaveup", "plan_excluded", True), "a measured failure stays one"
    assert failing["reason"]["vars"] == {"ex_code": "no_eligible_model", "ex_vars": why["vars"]}
    explained = ps.provider_view(dict(row, plan={"lanes": {}, "why_none": {"code": "quota_spent", "vars": {}}}), now=NOW)
    assert explained["reason"]["code"] == "quota_spent_estimated", "an exclusion the quota explains keeps the quota words"
    assert ps.provider_view(dict(row, plan=None), now=NOW)["reason"]["code"] == "quota_spent_estimated", "no plan, no exclusion"
    refused = ps.provider_view(dict(row, last_error="HTTP 401", plan={"lanes": {}, "why_none": why}), now=NOW)
    assert refused["reason"]["code"] == "failing", "a refused key stays the owner's step"


def test_a_provider_left_out_of_every_lane_with_no_measured_failure_reads_as_unused_not_as_broken():
    """2026-10-20, the Vercel AI Gateway card: «не працює» for a provider the gateway answered with HTTP 200, left out of every lane
    because no model was admitted. A neutral chip until calls say it fails; a refusal by the plan or a refused key stays a failure."""
    why = {"code": "no_eligible_model", "vars": {"n": 10, "reason": "it fails the lane's rating, capacity or modality conditions"}}
    row = dict(state="failing", key_present=True, in_catalogue=10, enabled=True, calls=0, failed=0, last_error="HTTP 503",
               plan={"lanes": {}, "why_none": why}, plan_written=NOW)
    got = ps.provider_view(row, now=NOW)
    assert (got["chip"], got["reason"]["code"], got["needs_you"], got["rank"]) == ("queued", "unused", False, ps.CHIP_RANK["queued"])
    assert got["reason"]["vars"]["ex_code"] == "no_eligible_model" and got["excluded"] == why
    few = ps.provider_view(dict(row, calls=3, failed=3), now=NOW)
    assert few["reason"]["code"] == "unused", "three calls say nothing about a rate"
    assert ps.provider_view(dict(row, calls=20, failed=19), now=NOW)["reason"]["code"] == "plan_excluded"
    refused = ps.provider_view(dict(row, plan={"lanes": {}, "why_none": {"code": "refused_by_plan", "vars": {}}}), now=NOW)
    assert (refused["chip"], refused["reason"]["code"]) == ("gaveup", "plan_excluded"), "the plan's own refusal is a fact the owner must read"
    assert ps.provider_view(dict(row, last_error="HTTP 401 unauthorized"), now=NOW)["reason"]["code"] == "failing", "a refused key stays the owner's step"


def test_a_plan_older_than_the_change_that_contradicts_it_says_so_instead_of_giving_the_old_reason():
    """2026-10-20: Vercel was enabled at 23:20, plan-membership.json was written before, and the card said «провайдера не ввімкнено»."""
    old = NOW - 3600
    base = dict(state="failing", key_present=True, in_catalogue=10, calls=0, failed=0, last_error="HTTP 503", plan_written=old)
    enabled_since = ps.provider_view(dict(base, enabled=True, plan={"lanes": {}, "why_none": {"code": "not_enabled", "vars": {}}}), now=NOW)
    assert enabled_since["excluded"] == {"code": "not_enabled", "vars": {}, "stale": True}
    assert enabled_since["reason"]["code"] == "probe_only", "no rule leans on an older plan's reason"
    keyed_since = ps.provider_view(dict(base, enabled=True, plan={"lanes": {}, "why_none": {"code": "no_key", "vars": {"env": "X"}}}), now=NOW)
    assert keyed_since["excluded"]["stale"] is True
    still = ps.provider_view(dict(base, enabled=False, plan={"lanes": {}, "why_none": {"code": "not_enabled", "vars": {}}}), now=NOW)
    assert "stale" not in still["excluded"], "the plan and the policy agree: nothing outdated"
    assert still["reason"]["code"] == "unused"
    assert ps.plan_outdated(None, {"enabled": True}) is False
    assert ps.plan_outdated({"code": "paused"}, {"enabled": True, "key_present": True}) is False


def test_save_is_not_advised_once_discovery_has_already_listed_nothing():
    row = dict(state="waiting", key_present=True, in_catalogue=0, enabled=True, listable=True)
    assert ps.provider_view(row, now=NOW)["reason"]["code"] == "press_save"
    got = ps.provider_view(dict(row, discovery_tried=True), now=NOW)
    assert (got["chip"], got["reason"]["code"], got["needs_you"]) == ("waiting", "discovery_empty", False)
    assert ps.provider_view(dict(row, enabled=False, free_provider=True, discovery_tried=True), now=NOW)["reason"]["code"] == "disabled", \
        "a switch Save would turn on is still advice that can work"


def test_the_corrected_state_of_a_keyless_runtime_is_added_and_off_not_not_added():
    got = ps.provider_view(dict(state="not_added", key_present=True, in_catalogue=0, enabled=False, free_provider=False), now=NOW)
    assert got["chip"] == "queued" and got["reason"]["code"] == "off_by_choice", "the page files by the reason, not by the raw state"


def test_dash_providers_reads_billing_plan_and_results_into_the_card(review_server, tmp_path):
    now = int(time.time())
    policy = dict(POLICY, enabled=POLICY["enabled"] + ["sambanova"], paid={"opencode-go": True})
    # what the gateway's one recommender (`lane_policy.recommend_for`) published for it in providers-state.json
    published = {"free": "off", "paid": "last", "free_reason": {"code": "no_free_models", "vars": {}},
                 "paid_reason": {"code": "prepaid_strong", "vars": {"n": 2, "best": 90.0, "free_best": None}}}
    states = {"opencode": {"state": "working", "key_present": True, "in_catalogue": 2, "recommended": published},
              "sambanova": {"state": "waiting", "key_present": True, "in_catalogue": 0}}
    files = {"model-catalog.json": {"models": {"opencode-go": [{"id": "a", "free": True, "price_class": {"class": "included", "source": "account"}},
                                                                    {"id": "b", "free": True, "quality": 90.0, "price_class": {"class": "included", "source": "account"}}]}},
             "plan-membership.json": {"written": now, "providers": {"opencode-go": {"lanes": {"plan": ["plan"]}, "why_none": None}}}}
    results = {"sambanova-1.result.json": {"action": "apply", "provider": "sambanova", "ok": True,
                                           "did": ["route check: HTTP 200", "discovery: the endpoint lists no models"]}}
    rows = _dash(review_server, tmp_path, states, policy, files, results)
    sub = rows["opencode"]
    assert sub["flat_rate"] is True and sub["model_split"] == {"free": 0, "paid": 0, "prepaid": 2}, "a subscription's models are prepaid"
    assert sub["recommended"] == published, "the card shows what the gateway published, never a second recommendation"
    assert rows["sambanova"]["recommended"] is None, "nothing published: nothing shown"
    assert (sub["enabled"], sub["enabled_why"]) == (True, "paid_switch"), "on because of its switch, not the policy list"
    assert "state_age_h" not in sub, "the age of the whole file said nothing about the mark"
    assert (rows["sambanova"]["chip"], rows["sambanova"]["reason"]["code"]) == ("waiting", "discovery_empty")
