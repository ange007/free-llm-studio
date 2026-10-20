"""Tier 2: /api/dash/providers tells the truth about each card - added or not, which lanes the plan really gave it, why it
has none, and the quota the provider itself reports.

Four fixtures against the real review-server: an OpenCode-like subscription (key, models, a monthly window at 100 %
rate-limited, period end 11 Oct), a scarce Copilot-like provider (in lead and last chance on purpose), a provider with a key
and models that the plan put in no lane, and one that is truly not added. `serve_four` is shared with the tier-3 page test.
"""
import json
import os
import time

import yaml

from conftest import get_json

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRY = os.path.join(ROOT, "docs", "providers-registry.json")
# six days ahead at 22:23 UTC, whatever day the suite runs (the card prints a time only when the reset is under 24 h away)
PERIOD_END = int(time.time() // 86400 + 6) * 86400 + 22 * 3600 + 23 * 60
PERIOD_TEXT = time.strftime("%d.%m %H:%M UTC", time.gmtime(PERIOD_END))


def _window(**fields):
    base = {"kind": "monthly", "unit": "percent", "percent": None, "left": None, "limit": None, "reset": None,
            "status": "ok", "free_only": False, "estimated": False, "period_end": False}
    base.update(fields)
    return base


def _quota(billing, windows, **fields):
    base = {"billing": billing, "scarce": False, "spent": False, "spent_until": None, "spent_why": "", "per_day": None,
            "plan": None, "read_at": int(time.time()), "windows": windows}
    base.update(fields)
    return base


def serve_four(rs, tmp_path, plan=True, written=None):
    """Write the mirror and point the server at it. Returns nothing; read /api/dash/providers afterwards."""
    mirror = tmp_path / "mirror"
    mirror.mkdir(exist_ok=True)
    rs.MIRROR = str(mirror)
    registry = json.load(open(REGISTRY, encoding="utf-8"))
    for item in registry["providers"]:
        if item["id"] == "opencode":
            item.setdefault("adapter", {}).setdefault("quota", {})["billing"] = "flat"
    (tmp_path / "registry.json").write_text(json.dumps(registry))
    rs.REGISTRY_FILE = str(tmp_path / "registry.json")
    now = int(time.time())
    (mirror / "providers-state.json").write_text(json.dumps({"written": now, "providers": {
        "opencode": {"state": "waiting", "key_present": True, "in_catalogue": 6, "quota": _quota(
            "flat", [_window(percent=100, reset=PERIOD_END, status="rate-limited", period_end=True),
                     _window(kind="day", unit="neurons", left=8741, limit=10000, reset=now + 7200, estimated=True)],
            spent=True, spent_until=PERIOD_END, spent_why="monthly allowance used")},
        "github_copilot": {"state": "waiting", "key_present": True, "in_catalogue": 4, "quota": _quota(
            "prepaid", [_window(kind="day", unit="requests", left=14, limit=50, reset=now + 7200)], scarce=True,
            per_day=14, plan="free_limited_copilot")},
        "mistral": {"state": "waiting", "key_present": True, "in_catalogue": 4},
        "sambanova": {"state": "not_added", "key_present": False, "in_catalogue": 0},
    }}))
    (mirror / "providers.yaml").write_text(yaml.safe_dump({
        "enabled": ["opencode-go", "github_copilot", "mistral"], "free_providers": ["github_copilot", "mistral", "sambanova"],
        "paid": {"opencode-go": True}, "lead": {"github_copilot": 1}, "last_chance": {"github_copilot": 1}}))
    (mirror / "usage.json").write_text(json.dumps({"version": 2, "written": now, "models": [], "totals": {}, "limits": {},
                                                    "hour": {"rows": []}, "day": {"rows": []}, "allowances": []}))
    plan_file = mirror / "plan-membership.json"
    if plan:
        plan_file.write_text(json.dumps({"version": 1, "written": written or now, "providers": {
            "opencode-go": {"lanes": {}, "why_none": {"code": "quota_spent", "vars": {"until": PERIOD_END, "why": "monthly"}}},
            "github_copilot": {"lanes": {"lead": 2, "last-chance": 1}, "why_none": None},
            "mistral": {"lanes": {}, "why_none": {"code": "no_eligible_model", "vars": {"n": 4, "reason": "контекст замалий"}}},
        }}))
    elif plan_file.exists():
        plan_file.unlink()
    rs.REQUEST_DIR = str(tmp_path / "requests")
    rs.rig_api = lambda *args, **kwargs: (0, {}, "stubbed")
    os.makedirs(rs.REQUEST_DIR, exist_ok=True)
    rs._CACHE.pop("dash_providers", None)


def _rows(base_url, token):
    status, body = get_json(base_url, "/api/dash/providers", token)
    assert status == 200
    return {row["id"]: row for row in body["rows"]}


def test_each_card_states_whether_it_is_added_its_lanes_its_exclusion_and_its_quota(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_four(rs, tmp_path)
    rows = _rows(base_url, token)

    sub = rows["opencode"]
    assert sub["added"] is True and sub["flat_rate"] is True and sub["reason"]["code"] != "not_added"
    assert sub["lanes"] == {} and sub["lanes_known"] is True and sub["lanes_stale"] is False
    assert sub["excluded"]["code"] == "quota_spent" and sub["excluded"]["vars"]["until"] == PERIOD_END
    kinds = [line["type"] for line in sub["quota_lines"]]
    assert kinds.count("window") == 2 and "paid_until" in kinds and "spent" in kinds
    month = next(l for l in sub["quota_lines"] if l["type"] == "window" and l["kind"] == "monthly")
    assert (month["percent"], month["status"], month["reset"]) == (100, "rate-limited", PERIOD_END)
    day = next(l for l in sub["quota_lines"] if l["type"] == "window" and l["kind"] == "day")
    assert (day["left"], day["limit"], day["unit"], day["estimated"]) == (8741, 10000, "neurons", True)

    scarce = rows["github_copilot"]
    assert scarce["added"] is True and scarce["lanes"] == {"lead": 2, "last-chance": 1} and scarce["excluded"] is None
    assert scarce["lead"] is True and scarce["last_chance"] is True
    assert "last_hope" not in scarce and scarce["quota"]["scarce"] is True

    idle = rows["mistral"]
    assert idle["added"] is True and idle["reason"]["code"] != "not_added" and idle["lanes"] == {}
    assert idle["excluded"] == {"code": "no_eligible_model", "vars": {"n": 4, "reason": "контекст замалий"}}

    gone = rows["sambanova"]
    assert (gone["added"], gone["chip"], gone["reason"]["code"], gone["lanes"], gone["excluded"], gone["quota_lines"]) == (
        False, "queued", "not_added", {}, None, [])
    others = [r for r in rows.values() if r["id"] != "sambanova" and (r.get("key_present") or r["lanes"])]
    assert others and all(r["reason"]["code"] != "not_added" for r in others)


def test_without_plan_membership_the_card_invents_no_lanes_and_an_old_file_is_stale(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_four(rs, tmp_path, plan=False)
    rows = _rows(base_url, token)
    for name in ("opencode", "github_copilot", "mistral"):
        assert rows[name]["lanes"] == {} and rows[name]["lanes_known"] is False and rows[name]["excluded"] is None
    serve_four(rs, tmp_path, written=int(time.time()) - 7 * 3600)
    rows = _rows(base_url, token)
    assert rows["github_copilot"]["lanes_stale"] is True and rows["github_copilot"]["lanes"] == {"lead": 2, "last-chance": 1}


def test_a_daily_refusal_reads_the_end_of_the_providers_own_day_from_the_gateways_allowance_row(review_server_live):
    """The card says when a daily allowance comes back: the end of the provider's own day as the gateway published it (`allowances[].resets_at`),
    not a UTC midnight the provider does not use (2026-10-20: a provider that renews at midnight Pacific time read 00:00 UTC)."""
    base_url, token, rs, tmp_path = review_server_live
    serve_four(rs, tmp_path, plan=False)
    now = int(time.time())
    own_day_end = int(now // 86400 + 1) * 86400 + 7 * 3600                  # 07:00 UTC after the next midnight
    state_file = tmp_path / "mirror" / "providers-state.json"
    state = json.loads(state_file.read_text())
    state["providers"]["mistral"] = {"state": "failing", "key_present": True, "in_catalogue": 4, "last_error": "HTTP 429 daily limit reached"}
    state_file.write_text(json.dumps(state))
    usage_file = tmp_path / "mirror" / "usage.json"
    usage = json.loads(usage_file.read_text())
    usage["allowances"] = [{"provider": "mistral", "calls": 40, "failed": 40, "percent": 5.0, "resets_at": own_day_end,
                            "day_start": own_day_end - 86400, "day_zone": "America/Los_Angeles"}]
    usage_file.write_text(json.dumps(usage))
    rs._CACHE.pop("dash_providers", None)
    row = _rows(base_url, token)["mistral"]
    assert row["day_resets_at"] == own_day_end
    assert row["reason"]["code"] == "quota_spent_estimated" and row["reason"]["vars"]["time"] == "07:00 UTC", row["reason"]


def serve_three_spent(rs, tmp_path):
    """The owner's 2026-10-05 case: a 402 monthly provider, a trial key with a monthly allowance, a subscription at 100 % of its monthly
    window. In `serve_four` terms: mistral, cohere and opencode - each out of allowance until a known reset, and each used to look different."""
    serve_four(rs, tmp_path)
    now = int(time.time())
    spent_402 = _quota(None, [], spent=True, spent_until=PERIOD_END, spent_why="HTTP 402, an allowance spent (the monthly allowance renews on the 1st (UTC))")
    trial = _quota("free", [_window(percent=100, reset=PERIOD_END, status="rate-limited")], spent=True, spent_until=PERIOD_END,
                   spent_why="monthly: the provider says rate-limited")
    (tmp_path / "mirror" / "providers-state.json").write_text(json.dumps({"written": now, "providers": {
        "opencode": {"state": "waiting", "key_present": True, "in_catalogue": 6, "quota": _quota(
            "flat", [_window(percent=100, reset=PERIOD_END, status="rate-limited", period_end=True)],
            spent=True, spent_until=PERIOD_END, spent_why="monthly allowance used")},
        "mistral": {"state": "failing", "key_present": True, "in_catalogue": 46, "last_error": 'HTTP 402 {"message":"API budget exhausted"}',
                    "quota": spent_402},
        "cohere": {"state": "working", "key_present": True, "in_catalogue": 35, "last_error": "HTTP 429 trial key: monthly limit reached",
                   "quota": trial},
        "groq": {"state": "failing", "key_present": True, "in_catalogue": 11, "last_error": "HTTP 401 invalid api key"},
    }}))
    rs._CACHE.pop("dash_providers", None)


def test_providers_out_of_allowance_share_one_state_and_a_refused_key_stays_the_owners(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_three_spent(rs, tmp_path)
    rows = _rows(base_url, token)
    for name in ("opencode", "mistral", "cohere"):
        row = rows[name]
        assert (row["chip"], row["reason"]["code"], row["needs_you"]) == ("waiting", "quota_spent", False), name
        assert row["reason"]["vars"]["until"] == time.strftime("%Y-%m-%d", time.gmtime(PERIOD_END)), name
        assert row["reason"]["vars"]["time"] == time.strftime("%H:%M UTC", time.gmtime(PERIOD_END)), name
    assert (rows["groq"]["chip"], rows["groq"]["reason"]["code"], rows["groq"]["needs_you"]) == ("gaveup", "failing", True)


def serve_paced(rs, tmp_path):
    """The owner's 2026-10-18 case: a subscription whose 3 % share of the day is used, the month at 27 %: held to the next midnight, spent nothing."""
    serve_four(rs, tmp_path)
    now = int(time.time())
    midnight = (now // 86400 + 1) * 86400
    month = _window(percent=27.0, reset=now + 24 * 86400, period_end=True, day_used=3.0, day_budget=3.0, hold_kind="pace")
    (tmp_path / "mirror" / "providers-state.json").write_text(json.dumps({"written": now, "providers": {
        "opencode": {"state": "waiting", "key_present": True, "in_catalogue": 6, "quota": _quota(
            "flat", [month], spent=True, spent_until=midnight, spent_kind="paced",
            spent_why="today's pace: 3 of 3 percent used (the rest of the window is spread over 25 more days)")}}}))
    rs._CACHE.pop("dash_providers", None)
    return midnight


def test_a_provider_held_by_the_days_pace_is_paced_not_spent(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    midnight = serve_paced(rs, tmp_path)
    row = _rows(base_url, token)["opencode"]
    assert (row["chip"], row["reason"]["code"], row["needs_you"]) == ("waiting", "quota_paced", False)
    assert row["reason"]["vars"]["time"] == time.strftime("%H:%M UTC", time.gmtime(midnight))
    assert (row["reason"]["vars"]["day_used"], row["reason"]["vars"]["day_budget"], row["reason"]["vars"]["used"]) == (3.0, 3.0, 27.0)
    assert [l for l in row["quota_lines"] if l["type"] == "spent"][0]["paced"] is True
