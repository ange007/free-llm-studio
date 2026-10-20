"""Tier 2: the data path of the `/providers` models table, against the real review-server and a fixture mirror.

`GET /api/dash/models` (rigcore.panel.allmodels, built on `models.provider_models`) lists every model of every provider that has models in the
catalogue, grouped by provider, with its rating, price class, tool-call verdict, limits and today's use against them, status now, latency,
lanes and the name a client sends as `model`; it replaced the per-card fold and its `/api/dash/provider-models`. The fixture providers are
invented: `acme` (enabled, models of every kind, plus with `extra` a long tail), `beta` (enabled, its allowance spent until a reset), `gone`
(has models but is not enabled) and `idle` (no models at all). `serve_models` is shared with the tier-3 page test.
"""
import json
import os
import time
import types

from conftest import get_json

NOW = int(time.time())
HOUR = 3600


def _entry(pid, name, prefix, key, **extra):
    return dict({"id": pid, "name": name, "prefix": prefix, "env": [key], "api_base": "https://api.%s.test/v1" % pid, "class": "other",
                 "access": "free_tier", "tags": []}, **extra)


REGISTRY = {"providers": [
    _entry("acme", "Acme", "acme/", "ACME_KEY", limits={"rpm": 30, "day": 1000, "source": "documented by Acme"}),
    _entry("beta", "Beta", "beta/", "BETA_KEY"),
    _entry("gone", "Gone", "gone/", "GONE_KEY"),
    _entry("idle", "Idle", "idle/", "IDLE_KEY"),
], "caps": {}, "classes": {}, "tags": {}, "access": {}}
FREE = {"price_in": 0.0, "price_out": 0.0, "free": True}
ACME = [
    {"id": "m-paid-ok", "quality": 85.0, "categories": {"coding": 88.0}, "context": 64000, "price_in": 1.0, "price_out": 2.0, "free": False},
    {"id": "m-priced", "quality": 80.0, "categories": {"agentic": 82.0, "coding": 60.5, "imputed": ["coding"]}, "context": 128000,
     "price_in": 1.5, "price_out": 6.0, "free": False, "tool_call": True, "rating_source": "arena"},
    dict({"id": "m-bench", "quality": 70.0, "categories": {"coding": 66.0}, "context": 32000}, **FREE),
    dict({"id": "m-free", "quality": 60.0, "context": 32000}, **FREE),
    {"id": "m-held", "quality": 55.0, "free": True},
    {"id": "m-unknown", "quality": 50.0, "context": 16000},
    {"id": "m-old", "quality": 45.0, "free": True, "deprecated": "2020-01-01"},
    {"id": "m-inherited", "quality": 40.0, "tools_inherited_from": "elsewhere", "quality_inherited_from": "elsewhere"},
    {"id": "m-refused", "quality": 30.0, "free": True},
    {"id": "m-zero", "quality": 20.0},
]
BETA = [dict({"id": "b-top", "quality": 95.0, "categories": {"coding": 93.0}}, **FREE), dict({"id": "b-two", "quality": 90.0}, **FREE)]
GONE = [dict({"id": "o-one", "quality": 99.0}, **FREE)]
CANARY = "sk-canary-0123456789abcdefABCDEF"
CONFIG = """\
model_list:
- model_name: code
  litellm_params:
    model: acme/m-priced
    api_key: os.environ/ACME_KEY
- model_name: code-fb1
  litellm_params:
    model: acme/m-bench
    api_key: os.environ/ACME_KEY
- model_name: code-fb2
  litellm_params:
    model: beta/b-two
    api_key: os.environ/BETA_KEY
- model_name: pinned
  litellm_params:
    model: acme/m-free
    api_key: %s
- model_name: plan
  litellm_params:
    model: acme/m-free
- model_name: plan-fb1
  litellm_params:
    model: acme/m-held
- model_name: paid-name
  litellm_params:
    model: acme/m-paid-ok
- model_name: beta-top
  litellm_params:
    model: beta/b-top
router_settings:
  fallbacks: []
""" % CANARY


def generated(count):
    """`count` more models, each a little worse than the last, all free, none in a lane."""
    return [dict({"id": "bulk-%03d" % i, "quality": round(19.0 - i * 0.05, 2), "context": 8192}, **FREE) for i in range(count)]


class _Conf:
    """The rig config with one address of ours: what a client is told to send its requests to."""
    def __init__(self, real):
        self.real = real

    def get(self, name, default=""):
        return "http://gateway.test:4000/" if name == "LITELLM_URL" else self.real.get(name, default)

    def __getattr__(self, name):
        return getattr(self.real, name)


def serve_models(rs, tmp_path, extra=0, policy="enabled: [acme, beta]\n", plan=True):
    mirror = tmp_path / "mirror"
    mirror.mkdir(exist_ok=True)
    rs.MIRROR = str(mirror)
    if not isinstance(rs.rigconf, _Conf):
        rs.rigconf = _Conf(rs.rigconf)
    (tmp_path / "registry.json").write_text(json.dumps(REGISTRY))
    rs.REGISTRY_FILE = str(tmp_path / "registry.json")
    acme = ACME + generated(extra)
    (mirror / "model-catalog.json").write_text(json.dumps({"policy": {"require_tool_calls": ["code"]},
                                                           "models": {"acme": acme, "beta": BETA, "gone": GONE}}))
    (mirror / "providers.yaml").write_text(policy)
    (mirror / "providers-state.json").write_text(json.dumps({"written": NOW, "providers": {
        "acme": {"state": "working", "key_present": True, "in_catalogue": len(acme)},
        "beta": {"state": "working", "key_present": True, "in_catalogue": len(BETA),
                 "quota": {"spent": True, "spent_until": NOW + 2 * HOUR, "spent_why": "the daily allowance is used"}}}}))
    (mirror / "model-limits.json").write_text(json.dumps({"version": 1, "plans": {}, "models": {
        "ACME_KEY|m-free": {"key": "ACME_KEY", "model": "m-free", "at": NOW, "tools": True, "tools_at": NOW, "usable": True},
        "ACME_KEY|m-refused": {"key": "ACME_KEY", "model": "m-refused", "at": NOW, "tools": False, "tools_at": NOW},
        "ACME_KEY|m-zero": {"key": "ACME_KEY", "model": "m-zero", "at": NOW, "usable": False, "limits": {"requests": {"day": 0}}},
        "ACME_KEY|m-bench": {"key": "ACME_KEY", "model": "m-bench", "at": NOW, "usable": True,
                             "limits": {"requests": {"minute": 20, "day": 100}, "tokens": {"minute": 90000}}},
    }}))
    (mirror / "health.json").write_text(json.dumps({"version": 2, "written": NOW, "routes": {
        "acme|m-priced": {"basket": "acme", "model": "m-priced", "attempts_24h": 10, "ok_24h": 8, "p90": 12.5}}}))
    (mirror / "bench-big.json").write_text(json.dumps({
        "acme|m-bench": {"tools_ok": True, "tools_rate": 1.0, "tools_when": "2026-10-20 04:48", "tools_ok_direct": None},
        "acme|m-paid-ok": {"tools_ok": None, "tools_ok_direct": True, "tools_direct_rate": 1.0, "tools_direct_when": "2026-10-19 10:00"},
        "beta|b-top": {"tools_ok": True, "tools_rate": 1.0, "tools_when": "2026-10-20 05:00"},
        "beta|b-two": {"tools_ok": False, "tools_rate": 0.0, "tools_when": "2026-10-20 05:00"}}))
    (mirror / "reliability.json").write_text(json.dumps({"_meta": {}, "_latency": {"window_days": 3, "deployments": {
        "acme/m-bench": {"n": 12, "p50": 0.9, "p95": 2.0, "ttft": {"p50": 0.5, "p95": 1.1}},
        "acme/m-free": {"n": 9, "p50": 3.0, "p95": 6.5, "ttft": {"p50": 1.0, "p95": 2.2}}}}}))
    (mirror / "usage.json").write_text(json.dumps({
        "version": 2, "written": NOW, "limits": {"rows": []},
        "allowances": [{"provider": "acme", "served_as": ["acme"], "calls": 60, "failed": 2, "day_capacity": 1000, "percent": 6.0, "rpm": 30,
                        "day_start": NOW - 100, "resets_at": NOW + 10 * HOUR, "day_label": "00:00 UTC", "day_zone": None,
                        "models": [{"model": "acme/m-bench", "calls": 40, "failed": 1, "tok_in": 5000, "day_capacity": 1000, "percent": 4.0},
                                   {"model": "acme/m-free", "calls": 20, "failed": 1, "tok_in": 100, "day_capacity": 500, "percent": 4.0}]}],
        "cooldowns": {"known": True, "holds": {"known": True, "aliases": {"pinned": [
            {"model": "m-held", "provider": "acme", "until": NOW + HOUR // 2, "why": "a 429 held it", "kind": "held"}]}}}}))
    (mirror / "config.yaml").write_text(CONFIG)
    plan_file = mirror / "plan-membership.json"
    if plan:
        plan_file.write_text(json.dumps({"version": 1, "written": NOW, "providers": {
            "acme": {"lanes": {"code": ["code", "code-fb1"], "pinned": ["pinned"], "paid-name": ["paid-name"]}, "why_none": None},
            "beta": {"lanes": {"code": ["code-fb2"], "beta-top": ["beta-top"]}, "why_none": None},
            "gone": {"lanes": {}, "why_none": {"code": "no_key", "vars": {}}}}}))
    elif plan_file.exists():
        plan_file.unlink()
    rs.REQUEST_DIR = str(tmp_path / "requests")
    rs.rig_api = lambda *args, **kwargs: (0, {}, "stubbed")
    os.makedirs(rs.REQUEST_DIR, exist_ok=True)
    rs._CACHE.clear()


def ask(base_url, token, query=""):
    status, body = get_json(base_url, "/api/dash/models" + ("?" + query if query else ""), token)
    assert status == 200, body
    return body


def rows_of(body, provider):
    group = next(g for g in body["groups"] if g["id"] == provider)
    return {r["id"]: r for r in group["rows"]}


def test_the_card_payload_carries_no_rows_and_no_per_card_fold(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, extra=244)
    status, body = get_json(base_url, "/api/dash/providers", token)
    assert status == 200
    acme = {row["id"]: row for row in body["rows"]}["acme"]
    assert "model_count" not in acme and "bulk-" not in json.dumps(acme), "250 models must not ride on the card payload"
    assert acme["model_split"] == {"free": 249, "paid": 5}, "the card keeps its free / paid lines; only the rows moved to the table"
    status, gone = get_json(base_url, "/api/dash/provider-models?provider=acme", token)
    assert status == 404, "the per-card fold's endpoint is gone"


def test_groups_by_provider_with_the_provider_state_and_limits_on_the_header(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    body = ask(base_url, token)
    assert body["ok"] is True and body["base_url"] == "http://gateway.test:4000/v1"
    assert [g["id"] for g in body["groups"]] == ["acme", "gone", "beta"], "a group with a model available now first, then the best rated; a provider with no models is no group"
    assert body["counts"]["models"] == 13 and body["counts"]["providers"] == 3
    assert [p["id"] for p in body["providers"]] == ["acme", "beta", "gone"] and body["providers"][0]["count"] == 10
    acme = next(g for g in body["groups"] if g["id"] == "acme")
    assert acme["limits"]["documented"] == {"rpm": 30, "day": 1000, "source": "documented by Acme"}
    assert (acme["limits"]["rpm"], acme["limits"]["day_capacity"], acme["limits"]["percent"], acme["limits"]["calls"]) == (30, 1000, 6.0, 60)
    assert acme["day"] == {"label": "00:00 UTC", "resets_at": NOW + 10 * HOUR, "zone": None}
    assert acme["enabled"] is True and acme["active"] is True and acme["chip"] in ("working", "waiting")
    assert acme["counts"]["total"] == 10 and acme["counts"]["tools_ok"] == 3
    beta = next(g for g in body["groups"] if g["id"] == "beta")
    assert beta["spent"]["until"] == NOW + 2 * HOUR and beta["active"] is False and beta["reason"]["code"] == "quota_spent"
    gone = next(g for g in body["groups"] if g["id"] == "gone")
    assert gone["enabled"] is False and gone["active"] is False and gone["rows"][0]["status"]["code"] == "refused"
    assert gone["rows"][0]["status"]["reason"]["code"] == "provider" and gone["rows"][0]["status"]["reason"]["vars"]["code"] == "not_added"


def test_one_row_carries_the_rating_cost_context_tools_limits_use_latency_lanes_and_name(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    acme = rows_of(ask(base_url, token), "acme")
    bench = acme["m-bench"]
    assert bench["rating"]["overall"] == 70.0 and bench["rating"]["coding"] == 66.0 and bench["rating"]["coding_imputed"] is False
    assert bench["cost"] == {"class": "free", "free": True, "from": "price", "price": {"in": 0.0, "out": 0.0}} and bench["context"] == 32000
    assert (bench["tools"]["code"], bench["tools"]["via"], bench["tools"]["rate"], bench["tools"]["when"]) == ("ok", "proxy", 1.0, "2026-10-20 04:48")
    assert (bench["limits"]["rpm"], bench["limits"]["rpd"], bench["limits"]["tpm"]) == (20, 100, 90000)
    assert bench["use"] == {"calls": 40, "failed": 1, "tok_in": 5000, "limit": 100, "limit_from": "learned", "percent": 40.0, "shared": False,
                            "resets_at": NOW + 10 * HOUR}, "the model's own learned per-day limit is what its day is counted against"
    assert bench["latency"] == {"n": 12, "p50": 0.9, "p95": 2.0, "ttft_p95": 1.1}
    assert bench["lanes"] == [{"lane": "code", "pos": "fb1"}] and bench["alias"]["call_as"] == {"name": "code-fb1", "kind": "link"}
    free = acme["m-free"]
    assert (free["use"]["calls"], free["use"]["limit"], free["use"]["limit_from"]) == (20, 500, "capacity")
    assert free["alias"]["call_as"] == {"name": "pinned", "kind": "own"} and free["lanes"] == [{"lane": "plan", "pos": "head"}]
    assert free["alias"]["lane_head"] == "plan", "it leads a lane too: a client may name the lane and let the gateway fall back"
    assert free["tools"]["code"] == "ok" and free["tools"]["via"] == "probe"
    priced = acme["m-priced"]
    assert priced["rating"]["coding"] == 60.5 and priced["rating"]["coding_imputed"] is True and priced["rating"]["source"] == "arena"
    assert (priced["cost"]["class"], priced["cost"]["price"]) == ("priced", {"in": 1.5, "out": 6.0})
    assert priced["tools"]["code"] == "claimed" and priced["tools"]["via"] == "claim"
    assert priced["lanes"] == [{"lane": "code", "pos": "head"}] and priced["alias"]["call_as"] == {"name": "code", "kind": "lane"}
    assert priced["use"]["shared"] is True and priced["use"]["limit"] == 1000 and priced["latency"] is None
    assert acme["m-paid-ok"]["tools"]["code"] == "ok" and acme["m-paid-ok"]["tools"]["via"] == "direct"
    assert acme["m-inherited"]["tools"] == {"code": "claimed", "via": "inherited", "rate": None, "when": None, "from": "elsewhere"}
    assert acme["m-refused"]["tools"]["code"] == "failing" and acme["m-unknown"]["tools"]["code"] == "unmeasured"
    unknown = acme["m-unknown"]
    assert unknown["cost"]["class"] == "unknown" and unknown["alias"] == {"call_as": None, "lane_head": None, "aliases": []}
    assert unknown["in_use"] is False and priced["alias"]["lane_head"] == "code" and bench["alias"]["lane_head"] is None
    assert unknown["lanes"] == []
    beta = rows_of(ask(base_url, token), "beta")
    assert beta["b-two"]["tools"]["code"] == "failing" and beta["b-two"]["alias"]["call_as"] == {"name": "code-fb2", "kind": "link"}
    assert beta["b-top"]["alias"]["call_as"] == {"name": "beta-top", "kind": "own"}


def test_the_status_now_is_available_held_spent_or_refused_with_its_reason(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    body = ask(base_url, token)
    acme, beta = rows_of(body, "acme"), rows_of(body, "beta")
    assert acme["m-priced"]["status"] == {"code": "available", "until": None, "reason": None}
    held = acme["m-held"]["status"]
    assert held["code"] == "held" and held["until"] == NOW + HOUR // 2 and held["reason"]["code"] == "held"
    zero = acme["m-zero"]["status"]
    assert zero["code"] == "refused" and zero["reason"] == {"code": "plan_unavailable", "vars": {}}
    old = acme["m-old"]["status"]
    assert old["code"] == "refused" and old["reason"] == {"code": "deprecated", "vars": {"date": "2020-01-01"}}
    for row in beta.values():
        assert row["status"]["code"] == "spent" and row["status"]["until"] == NOW + 2 * HOUR and row["status"]["reason"]["code"] == "quota"
    assert body["counts"]["available"] == 13 - 1 - 1 - 1 - 2 - 1, "held, zero, old, the two spent and the one of a provider that is not enabled"


def test_the_take_now_box_ranks_the_available_free_tool_checked_exposed_models_by_coding_rating(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    take = ask(base_url, token)["take"]
    assert [m["id"] for m in take] == ["m-bench", "m-free"], "m-priced only claims tools, m-paid-ok is priced and acme's paid switch is off, beta is spent"
    assert take[0]["alias"]["call_as"]["name"] == "code-fb1" and take[0]["provider"] == "acme" and take[0]["score"] == 66.0
    assert take[1]["score"] == 60.0, "no coding rating: the overall one"
    # the owner's paid switch for that provider allows its priced models
    serve_models(rs, tmp_path, policy="enabled: [acme, beta]\npaid: {acme: true}\n")
    take = ask(base_url, token)["take"]
    assert [m["id"] for m in take] == ["m-paid-ok", "m-bench", "m-free"] and take[0]["alias"]["call_as"]["name"] == "paid-name"
    assert take[0]["cost"]["class"] == "priced"
    # the box does not move with the filters of the table
    assert [m["id"] for m in ask(base_url, token, "provider=beta&min_rating=99")["take"]] == ["m-paid-ok", "m-bench", "m-free"]


def test_a_filter_narrows_the_rows_and_filters_combine(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, extra=30)

    def ids(query, provider="acme"):
        return [r["id"] for r in next((g for g in ask(base_url, token, query)["groups"] if g["id"] == provider), {"rows": []})["rows"]]

    assert [g["id"] for g in ask(base_url, token, "provider=beta")["groups"]] == ["beta"]
    assert [g["id"] for g in ask(base_url, token, "provider=beta,gone")["groups"]] == ["gone", "beta"], "providers are a multi-select"
    assert [g["id"] for g in ask(base_url, token, "active=1")["groups"]] == ["acme"], "beta is spent, gone is not enabled"
    assert "m-priced" not in ids("cost=free&limit=100") and "m-unknown" not in ids("cost=free&limit=100") and "m-bench" in ids("cost=free&limit=100")
    assert set(ids("cost=priced&limit=100")) == {"m-priced", "m-paid-ok"}
    assert set(ids("cost=unknown&limit=100")) == {"m-unknown", "m-inherited", "m-zero"}
    assert set(ids("tools=1&limit=100")) == {"m-paid-ok", "m-bench", "m-free"}
    assert set(ids("alias=1&limit=100")) == {"m-paid-ok", "m-priced", "m-bench", "m-free", "m-held"}
    assert set(ids("inuse=1&limit=100")) == set(ids("alias=1&limit=100"))
    assert "m-held" not in ids("available=1&limit=100") and "m-zero" not in ids("available=1&limit=100") and "m-bench" in ids("available=1&limit=100")
    assert ids("min_rating=60&limit=100") == ["m-paid-ok", "m-priced", "m-bench", "m-free"]
    assert ids("provider=acme&cost=free&tools=1&available=1&alias=1&min_rating=65") == ["m-bench"], "every filter must hold"
    assert ask(base_url, token, "min_rating=100")["groups"] == [] and ask(base_url, token, "min_rating=100")["matching"] == 0
    assert ids("sort=latency&alias=1&tools=1") == ["m-bench", "m-free", "m-paid-ok"], "measured latency first, fastest first; the unmeasured last"
    assert ids("bogus=1&cost=nonsense&sort=nonsense&limit=zzz&min_rating=abc")[:2] == ["m-paid-ok", "m-priced"], "an unknown value is dropped, not an error"


def test_a_group_is_paged_and_the_answer_says_how_many_match(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, extra=244)
    acme = next(g for g in ask(base_url, token)["groups"] if g["id"] == "acme")
    assert len(acme["rows"]) == 10 and acme["matching"] == 254 and acme["offset"] == 0, "one chunk, never 254 rows"
    second = next(g for g in ask(base_url, token, "provider=acme&offset=10&limit=10")["groups"] if g["id"] == "acme")
    assert second["offset"] == 10 and [r["id"] for r in second["rows"]][:1] != [r["id"] for r in acme["rows"]][:1]
    seen = [r["id"] for r in acme["rows"]] + [r["id"] for r in second["rows"]]
    assert len(set(seen)) == 20, "the next chunk continues; it does not repeat"
    last = next(g for g in ask(base_url, token, "provider=acme&offset=250&limit=100")["groups"] if g["id"] == "acme")
    assert len(last["rows"]) == 4
    assert len(json.dumps(ask(base_url, token))) < 150000, "the default answer stays small however many models there are"


def test_without_the_plan_file_or_the_config_no_lane_or_name_is_invented(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, plan=False)
    acme = rows_of(ask(base_url, token), "acme")
    assert acme["m-priced"]["lanes"] == [{"lane": "code", "pos": "head"}], "the written config alone says where a model is"
    serve_models(rs, tmp_path)
    os.unlink(os.path.join(rs.MIRROR, "config.yaml"))
    rs._CACHE.clear()
    body = ask(base_url, token)
    acme = rows_of(body, "acme")
    assert acme["m-priced"]["lanes"] == [] and acme["m-priced"]["alias"]["call_as"] is None and body["ide_lanes"] == []
    for name in ("model-limits.json", "health.json", "bench-big.json", "reliability.json", "usage.json", "model-catalog.json"):
        path = os.path.join(rs.MIRROR, name)
        if os.path.exists(path):
            os.unlink(path)
    rs._CACHE.clear()
    body = ask(base_url, token)
    assert body["ok"] is True and body["groups"] == [] and body["take"] == []


def test_the_ide_lanes_name_the_head_and_the_base_url_is_the_rigs_own(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    body = ask(base_url, token)
    assert body["base_url"] == "http://gateway.test:4000/v1"
    lanes = {lane["alias"]: lane for lane in body["ide_lanes"]}
    assert set(lanes) == {"code", "plan"}, "own names are not lanes; a lane is a name with links behind it"
    assert [lane["alias"] for lane in body["ide_lanes"]] == ["code", "plan"], "the lane the policy wants tool calls on comes first"
    assert lanes["code"]["links"] == 3 and lanes["code"]["tools_required"] is True and lanes["plan"]["tools_required"] is False
    assert lanes["code"]["head"]["id"] == "m-priced" and lanes["code"]["head"]["provider"] == "acme"
    assert lanes["plan"]["links"] == 2 and lanes["plan"]["head"]["id"] == "m-free"
    rs.rigconf = types.SimpleNamespace(get=lambda name, default="": default)
    rs._CACHE.clear()
    assert ask(base_url, token)["base_url"] == "", "no address in the rig config: none is invented"


def test_no_key_and_no_key_name_and_no_address_is_in_the_answer(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, extra=5)
    text = json.dumps(ask(base_url, token, "limit=100")) + json.dumps(ask(base_url, token, "provider=beta,gone,acme"))
    for secret in (CANARY, "ACME_KEY", "BETA_KEY", "GONE_KEY", "os.environ", "api_key", "api.acme.test", "authorization"):
        assert secret not in text, secret


def test_a_model_with_no_price_is_free_through_the_account_unless_the_account_itself_said_otherwise(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, policy="enabled: [acme, beta]\nfree_providers: [acme]\npaid: {acme: false}\n")
    (tmp_path / "mirror" / "quota-state.json").write_text(json.dumps({"version": 1, "written": NOW, "baskets": {}, "kinds": {
        "ACME_KEY|m-unknown": {"kind": "paid", "at": NOW, "source": "refusal text"}}}))
    rs._CACHE.clear()
    acme = rows_of(ask(base_url, token), "acme")
    assert (acme["m-priced"]["cost"]["free"], acme["m-priced"]["cost"]["from"]) == (False, "price"), "a priced model is never made free by the account"
    assert (acme["m-zero"]["cost"]["class"], acme["m-zero"]["cost"]["from"]) == ("free", "account"), "no price stated, and the policy calls the account free"
    assert (acme["m-unknown"]["cost"]["class"], acme["m-unknown"]["cost"]["from"]) == ("priced", "learned"), "the account's own refusal says it is paying"
    status, cards = get_json(base_url, "/api/dash/providers", token)
    assert status == 200
    card = {row["id"]: row for row in cards["rows"]}["acme"]
    assert card["model_split"]["paid"] == 3 and card["paid_on"] is False, "m-paid-ok, m-priced and m-unknown are paid"
