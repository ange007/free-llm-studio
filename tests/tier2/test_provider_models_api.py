"""Tier 2: the data path of the `/providers` card's models fold, against the real review-server and a fixture mirror.

`/api/dash/providers` carries only a count per card (`model_count`) - a provider with 250 models must not weigh the page down - and
`/api/dash/provider-models?provider=<id>` returns the joined rows (rigcore.panel.models) when the fold is opened. The fixture provider
`acme` is invented: priced, free, unknown-price, inherited-tools, refused-tools, limit-0 and in-lane / in-no-lane models, plus (with
`extra`) a long tail of generated ones. `serve_models` is shared with the tier-3 page test.
"""
import json
import os
import time

from conftest import get_json

NOW = int(time.time())
PROVIDER = {"id": "acme", "name": "Acme", "prefix": "acme/", "env": ["ACME_KEY"], "api_base": "https://api.acme.test/v1",
            "class": "other", "access": "free_tier", "tags": []}
IDLE = {"id": "idle", "name": "Idle", "prefix": "idle/", "env": ["IDLE_KEY"], "class": "other", "access": "free_tier", "tags": []}
HAND = [
    {"id": "m-priced", "quality": 80.0, "categories": {"agentic": 82.0, "coding": 60.5, "imputed": ["coding"]}, "context": 128000,
     "price_in": 1.5, "price_out": 6.0, "free": False, "tool_call": True, "rating_source": "arena"},
    {"id": "m-free", "quality": 60.0, "context": 32000, "price_in": 0.0, "price_out": 0.0, "free": True},
    {"id": "m-unknown", "quality": 50.0, "context": 16000},
    {"id": "m-inherited", "quality": 40.0, "context": 8000, "tools_inherited_from": "elsewhere", "quality_inherited_from": "elsewhere"},
    {"id": "m-refused", "quality": 30.0, "free": True},
    {"id": "m-zero", "quality": 20.0},
]
CONFIG = """\
model_list:
- model_name: code
  litellm_params:
    model: acme/m-priced
- model_name: plan
  litellm_params:
    model: acme/m-free
router_settings:
  fallbacks: []
"""


def generated(count):
    """`count` more models, each a little worse than the last, all in no lane."""
    return [{"id": "bulk-%03d" % i, "quality": round(19.0 - i * 0.05, 2), "context": 8192, "free": True} for i in range(count)]


def serve_models(rs, tmp_path, extra=0, plan=True):
    mirror = tmp_path / "mirror"
    mirror.mkdir(exist_ok=True)
    rs.MIRROR = str(mirror)
    (tmp_path / "registry.json").write_text(json.dumps({"providers": [PROVIDER, IDLE], "caps": {}, "classes": {}, "tags": {}, "access": {}}))
    rs.REGISTRY_FILE = str(tmp_path / "registry.json")
    catalog = HAND + generated(extra)
    (mirror / "model-catalog.json").write_text(json.dumps({"models": {"acme": catalog}}))
    (mirror / "providers-state.json").write_text(json.dumps({"written": NOW, "providers": {
        "acme": {"state": "waiting", "key_present": True, "in_catalogue": len(catalog)}}}))
    (mirror / "model-limits.json").write_text(json.dumps({"version": 1, "plans": {}, "models": {
        "ACME_KEY|m-free": {"key": "ACME_KEY", "model": "m-free", "at": NOW, "tools": True, "tools_at": NOW, "usable": True},
        "ACME_KEY|m-refused": {"key": "ACME_KEY", "model": "m-refused", "at": NOW, "tools": False, "tools_at": NOW},
        "ACME_KEY|m-zero": {"key": "ACME_KEY", "model": "m-zero", "at": NOW, "usable": False, "limits": {"requests": {"day": 0}}},
    }}))
    (mirror / "health.json").write_text(json.dumps({"version": 2, "written": NOW, "routes": {
        "acme|m-priced": {"basket": "acme", "model": "m-priced", "attempts_24h": 10, "ok_24h": 8, "p90": 12.5}}}))
    (mirror / "config.yaml").write_text(CONFIG)
    plan_file = mirror / "plan-membership.json"
    if plan:
        plan_file.write_text(json.dumps({"version": 1, "written": NOW, "providers": {
            "acme": {"lanes": {"code": ["code"], "plan": ["plan"]}, "why_none": None},
            "idle": {"lanes": {}, "why_none": {"code": "no_key", "vars": {"env": "IDLE_KEY"}}}}}))
    elif plan_file.exists():
        plan_file.unlink()
    rs.REQUEST_DIR = str(tmp_path / "requests")
    rs.rig_api = lambda *args, **kwargs: (0, {}, "stubbed")
    os.makedirs(rs.REQUEST_DIR, exist_ok=True)
    rs._CACHE.clear()


def _models(base_url, token, provider="acme"):
    status, body = get_json(base_url, "/api/dash/provider-models?provider=" + provider, token)
    assert status == 200, body
    return body, {m["id"]: m for m in body["models"]}


def test_the_card_payload_carries_a_count_and_never_the_rows(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, extra=244)
    status, body = get_json(base_url, "/api/dash/providers", token)
    assert status == 200
    rows = {row["id"]: row for row in body["rows"]}
    assert rows["acme"]["model_count"] == 250 and rows["idle"]["model_count"] == 0
    assert "bulk-" not in json.dumps(rows["acme"]), "250 models must not ride on the card payload"


def test_the_fold_gets_one_joined_row_per_model_best_quality_first(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, extra=244)
    body, by_id = _models(base_url, token)
    assert body["ok"] is True and body["count"] == 250 and body["lanes_known"] is True
    assert body["models"][0]["id"] == "m-priced" and [m["id"] for m in body["models"][:6]] == [m["id"] for m in HAND]
    qualities = [m["quality"] for m in body["models"]]
    assert qualities == sorted(qualities, reverse=True)

    priced = by_id["m-priced"]
    assert (priced["free"], priced["price"], priced["lanes"], priced["in_lane"]) == (False, {"in": 1.5, "out": 6.0}, ["code"], True)
    assert (priced["calls"], priced["failed"], priced["p90_s"]) == (10, 2, 12.5)
    assert priced["categories"] == {"agentic": 82.0, "coding": 60.5} and priced["rating_source"] == "arena"
    assert by_id["m-free"]["lanes"] == ["plan"] and by_id["m-free"]["tools"]["code"] == "measured"
    assert by_id["m-unknown"]["free"] is None and by_id["m-unknown"]["price"] is None
    assert by_id["m-unknown"]["why_none"] == {"code": "not_chosen", "vars": {}}
    assert by_id["m-inherited"]["tools"] == {"code": "inherited", "from": "elsewhere"}
    assert by_id["m-refused"]["tools"]["code"] == "refused" and by_id["m-refused"]["why_none"]["code"] == "no_tools"
    zero = by_id["m-zero"]
    assert zero["unavailable"] is True and zero["why_none"]["code"] == "plan_unavailable"
    assert zero["limits"] == [{"unit": "requests", "window": "day", "value": 0}] and zero["limits_source"]["how"] == "429"


def test_a_provider_without_models_or_with_a_reason_for_none_and_unknown_ids(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    body, _ = _models(base_url, token, "idle")
    assert body["ok"] is True and body["count"] == 0 and body["models"] == []
    status, body = get_json(base_url, "/api/dash/provider-models?provider=nobody", token)
    assert status == 400 and body["ok"] is False
    status, body = get_json(base_url, "/api/dash/provider-models", token)
    assert status == 400


def test_without_the_plan_file_or_the_config_no_lane_is_invented(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, plan=False)
    body, by_id = _models(base_url, token)
    assert body["lanes_known"] is False
    assert by_id["m-priced"]["lanes"] == [] and by_id["m-priced"]["why_none"] is None
    serve_models(rs, tmp_path)
    os.unlink(os.path.join(rs.MIRROR, "config.yaml"))
    rs._CACHE.clear()
    body, by_id = _models(base_url, token)
    assert body["lanes_known"] is False and by_id["m-unknown"]["why_none"] is None, "lanes exist but the config is missing: unknown"
    for name in ("model-limits.json", "health.json", "model-catalog.json"):
        os.unlink(os.path.join(rs.MIRROR, name))
    rs._CACHE.clear()
    body, _ = _models(base_url, token)
    assert body["ok"] is True and body["count"] == 0


def test_a_model_with_no_price_is_free_through_the_account_unless_the_account_itself_said_otherwise(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    (tmp_path / "mirror" / "providers.yaml").write_text("free_providers: [acme]\npaid: {acme: false}\n")
    (tmp_path / "mirror" / "quota-state.json").write_text(json.dumps({"version": 1, "written": NOW, "baskets": {}, "kinds": {
        "ACME_KEY|m-unknown": {"kind": "paid", "at": NOW, "source": "refusal text"}}}))
    rs._CACHE.clear()
    _body, by_id = _models(base_url, token)
    assert (by_id["m-priced"]["free"], by_id["m-priced"]["free_from"]) == (False, "price"), "a priced model is never made free by the account"
    assert (by_id["m-zero"]["free"], by_id["m-zero"]["free_from"]) == (True, "account"), "no price stated, and the policy calls the account free"
    assert (by_id["m-unknown"]["free"], by_id["m-unknown"]["free_from"]) == (False, "learned"), "the account's own refusal says it is paying"
    # the recommendation is the gateway's (`lane_policy.recommend_for`), published in providers-state.json; the card shows it as it is
    published = {"free": "all", "paid": "last", "free_reason": {"code": "enough_allowance", "vars": {}},
                 "paid_reason": {"code": "priced_strong", "vars": {"n": 1, "best": 80.0, "free_best": 70.0}}}
    state = json.loads((tmp_path / "mirror" / "providers-state.json").read_text())
    state["providers"]["acme"]["recommended"] = published
    (tmp_path / "mirror" / "providers-state.json").write_text(json.dumps(state))
    rs._CACHE.clear()
    status, cards = get_json(base_url, "/api/dash/providers", token)
    assert status == 200
    acme = {row["id"]: row for row in cards["rows"]}["acme"]
    assert acme["model_split"] == {"free": 4, "paid": 2}, "m-free, m-refused, m-inherited and m-zero are free; m-priced and m-unknown are not"
    assert acme["paid_on"] is False
    assert acme["recommended"] == published, "the card shows what the gateway published, never a recommendation of its own"
