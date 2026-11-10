"""Tier 2: the data path of the `/providers` models table, against the real review-server and a fixture mirror.

`GET /api/dash/models` (rigcore.panel.allmodels, built on `models.provider_models`) lists every MODEL once - the rows of every provider merged
by the family the core stamped on each catalogue row (`identity.family`) - with its published rating, context, tool-call verdict, the lanes it holds and a chip per
provider that lists it (state now, used from there, when it returns); `?model=<k>` answers what a chip's popover shows (price class, today's use,
learned limits, latency, tool verdict, lanes and the name to send, AT that provider). It replaced the per-card fold and its
`/api/dash/provider-models`, and the per-provider groups. The fixture providers are invented: `acme` (enabled, models of every kind, plus with
`extra` a long tail), `beta` (enabled, its allowance spent until a reset), `gone` (has models but is not enabled) and `idle` (no models at all);
`shared-model` is listed by all three under three ids (one of them with no key) and `quant-model` by two as one model in two precisions. The fixture
catalogue carries the stamps the core's `catalogue_stamp` writes (`stamped`): an identity per row, and a price class from its `free` and `included` flags.
`serve_models` is shared with the tier-3 page test.
"""
import json
import os

import carried_registry_fixture as carried
import re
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
    dict({"id": "m-open", "quality": 60.0, "context": 32000}, **FREE),
    {"id": "m-held", "quality": 55.0, "free": True},
    {"id": "m-unknown", "quality": 50.0, "context": 16000},
    {"id": "m-old", "quality": 45.0, "free": True, "deprecated": "2020-01-01"},
    {"id": "m-inherited", "quality": 40.0, "tools_inherited_from": "elsewhere", "quality_inherited_from": "elsewhere"},
    {"id": "m-refused", "quality": 30.0, "free": True},
    {"id": "m-zero", "quality": 20.0},
    # one model at three providers: the planner's key for two of them, none for the third (it meets them through its normalized id)
    dict({"id": "vendor/shared-model", "quality": 64.0, "categories": {"coding": 61.0}, "context": 100000, "matched_by": "id=sharedmodel",
          "matched_as": "exact", "rating_source": "benchlm"}, **FREE),
    # one model in two precisions: the base key here, the fp8 key at beta
    dict({"id": "quant-model", "quality": 58.0, "categories": {"coding": 54.0}, "context": 50000, "rating_source": "benchlm", "matched_as": "exact",
          "matched_by": "model-plan quantization-variants: base quantkey"}, **FREE),
]
BETA = [dict({"id": "b-top", "quality": 95.0, "categories": {"coding": 93.0}}, **FREE), dict({"id": "b-two", "quality": 90.0}, **FREE),
        dict({"id": "shared-model:free", "quality": 63.0, "categories": {"coding": 60.0}, "matched_by": "id=sharedmodel", "matched_as": "exact",
              "rating_source": "benchlm"}, **FREE),
        dict({"id": "quant-model-fp8", "quality": 57.0, "matched_by": "id=quantkeyfp8", "matched_as": "exact", "rating_source": "benchlm"}, **FREE)]
GONE = [dict({"id": "o-one", "quality": 99.0}, **FREE), dict({"id": "vendor/Shared-Model-free"}, **FREE)]
# the planner's quality index (mirrored as quality-index.json): the published rating, and which keys are one model in several precisions
INDEX = {"sharedmodel": {"overall": 65.0, "coding": 62.0, "family_key": "fam-shared", "source": "benchlm"},
         "quantkey": {"overall": 59.0, "coding": 55.0, "family_key": "fam-quant", "source": "benchlm"},
         "quantkeyfp8": {"overall": 56.0, "coding": 52.0, "family_key": "fam-quant", "source": "benchlm"}}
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
    model: acme/m-open
    api_key: %s
- model_name: plan
  litellm_params:
    model: acme/m-open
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


def stamped(rows, free_account=False):
    """The rows with the two stamps the core writes beside each: `identity` (family: no vendor directory, `:tag`, `-free` or precision tail; name: the same
    with the precision kept) and `price_class` (a stated free flag is free, a stated not-free is priced, nothing stated is unknown - or free through the account
    when the owner lists it as a free one, which is what the core's `price_class` says of an unpriced row there)."""
    out = []
    for one in rows:
        name = re.sub(r"-free$", "", one["id"].lower().rsplit("/", 1)[-1].split(":", 1)[0])
        klass = "included" if one.get("included") and one.get("free") is not True else {True: "free", False: "priced", None: "unknown"}[one.get("free")]
        klass, source = (("free", "account") if klass == "unknown" and free_account else (klass, "flag"))
        out.append(dict(one, identity={"product": one["id"].lower(), "line": one["id"].lower(), "family": re.sub(r"-fp8$", "", name), "name": name},
                        price_class={"class": klass, "source": source}))
    return out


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
    rs.REGISTRY_FILE = carried.write(tmp_path / "registry.json", REGISTRY)
    acme = ACME + generated(extra)
    free_account = "free_providers: [acme]" in policy
    (mirror / "model-catalog.json").write_text(json.dumps({"policy": {"require_tool_calls": ["code"]},
                                                           "models": {"acme": stamped(acme, free_account), "beta": stamped(BETA), "gone": stamped(GONE)}}))
    (mirror / "quality-index.json").write_text(json.dumps(INDEX))
    (mirror / "providers.yaml").write_text(policy)
    (mirror / "providers-state.json").write_text(json.dumps({"written": NOW, "providers": {
        "acme": {"state": "working", "key_present": True, "in_catalogue": len(acme)},
        "beta": {"state": "working", "key_present": True, "in_catalogue": len(BETA),
                 "quota": {"spent": True, "spent_until": NOW + 2 * HOUR, "spent_why": "the daily allowance is used"}}}}))
    (mirror / "model-limits.json").write_text(json.dumps({"version": 1, "plans": {}, "models": {
        "ACME_KEY|m-open": {"key": "ACME_KEY", "model": "m-open", "at": NOW, "tools": True, "tools_at": NOW, "usable": True},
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
        "acme/m-open": {"n": 9, "p50": 3.0, "p95": 6.5, "ttft": {"p50": 1.0, "p95": 2.2}}}}}))
    (mirror / "usage.json").write_text(json.dumps({
        "version": 2, "written": NOW, "limits": {"rows": []},
        "allowances": [{"provider": "acme", "served_as": ["acme"], "calls": 60, "failed": 2, "day_capacity": 1000, "percent": 6.0, "rpm": 30,
                        "day_start": NOW - 100, "resets_at": NOW + 10 * HOUR, "day_label": "00:00 UTC", "day_zone": None,
                        "models": [{"model": "acme/m-bench", "calls": 40, "failed": 1, "tok_in": 5000, "day_capacity": 1000, "percent": 4.0},
                                   {"model": "acme/m-open", "calls": 20, "failed": 1, "tok_in": 100, "day_capacity": 500, "percent": 4.0}]}],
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


def key(name):
    """The identity of a fixture model with no variant: its lower-case name (the family the catalogue stamp carries)."""
    return name.lower()


def ask(base_url, token, query=""):
    status, body = get_json(base_url, "/api/dash/models" + ("?" + query if query else ""), token)
    assert status == 200, body
    return body


def models_of(body):
    """The table's rows by canonical name."""
    return {m["n"]: m for m in body["models"]}


def detail(base_url, token, name):
    """What the popover of one model's chips shows: `{provider index: [rows]}` (the model is asked for by the identity its row carries)."""
    status, body = get_json(base_url, "/api/dash/models?model=" + models_of(ask(base_url, token))[name]["k"], token)
    assert status == 200, body
    return {one["p"]: one["rows"] for one in body["providers"]}


def chips(body, name):
    return models_of(body)[name]["p"]


def test_the_card_payload_carries_no_rows_and_no_per_card_fold(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, extra=244)
    status, body = get_json(base_url, "/api/dash/providers", token)
    assert status == 200
    acme = {row["id"]: row for row in body["rows"]}["acme"]
    assert "model_count" not in acme and "bulk-" not in json.dumps(acme), "250 models must not ride on the card payload"
    assert acme["model_split"] == {"free": 251, "paid": 5}, "the card keeps its free / paid lines; only the rows moved to the table"
    status, gone = get_json(base_url, "/api/dash/provider-models?provider=acme", token)
    assert status == 404, "the per-card fold's endpoint is gone"


def test_one_row_per_model_with_the_provider_headers_the_chips_point_at(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    body = ask(base_url, token)
    assert body["ok"] is True and body["base_url"] == "http://gateway.test:4000/v1"
    assert body["counts"] == {"models": 15, "rows": 18, "providers": 3, "available": 5, "exposed": 7, "merged": 2}, \
        "18 provider rows are 15 models: the shared one at three providers, the one in two precisions at two"
    assert [p["id"] for p in body["providers"]] == ["acme", "beta", "gone"] and [p["count"] for p in body["providers"]] == [12, 4, 2], "a provider with no models is no header"
    acme, beta, gone = body["providers"]
    assert acme["limits"]["documented"] == {"rpm": 30, "day": 1000, "source": "documented by Acme"}
    assert (acme["limits"]["rpm"], acme["limits"]["day_capacity"], acme["limits"]["percent"], acme["limits"]["calls"]) == (30, 1000, 6.0, 60)
    assert acme["day"] == {"label": "00:00 UTC", "resets_at": NOW + 10 * HOUR, "zone": None}, "the provider's own day, for the popover"
    assert acme["enabled"] is True and acme["active"] is True and acme["chip"] in ("working", "waiting") and acme["spent"] is None
    assert beta["spent"]["until"] == NOW + 2 * HOUR and beta["active"] is False
    assert gone["enabled"] is False and gone["active"] is False
    assert all("rows" not in p for p in body["providers"]), "the rows ride in the models, not in the headers"
    assert [m["n"] for m in body["models"]] == [
        "m-bench", "shared-model", "quant-model", "m-open", "m-refused",
        "b-top", "b-two", "m-held",
        "m-paid-ok", "m-priced", "o-one", "m-unknown", "m-old", "m-inherited", "m-zero"], \
        "default order: usable now (by coding rating; the unrated after), then usable after a reset (spent, held), then paid-off and refused - " \
        "the priced models of acme (paid setting off) are no more usable than a refused one, whatever their rating"


def test_one_model_at_several_providers_merges_with_its_published_rating_and_every_chip(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    body = ask(base_url, token)
    shared = models_of(body)["shared-model"]
    assert (shared["o"], shared["c"], shared["x"]) == (65.0, 62.0, 100000), "the index's own figures, not the 64 / 63 the catalogue copies carry"
    assert shared["p"] == [{"p": 0, "s": "a", "c": "f", "t": "u"},
                           {"p": 1, "s": "s", "u": NOW + 2 * HOUR, "c": "f", "t": "u"},
                           {"p": 2, "s": "r", "c": "f", "t": "u"}], "one chip per provider: available at acme, spent at beta, refused at gone"
    rows = detail(base_url, token, "shared-model")
    assert [r["id"] for r in rows[0]] == ["vendor/shared-model"] and [r["id"] for r in rows[1]] == ["shared-model:free"]
    assert [r["id"] for r in rows[2]] == ["vendor/Shared-Model-free"], "the row with no key meets the others through the family the catalogue stamped"
    quant = models_of(body)["quant-model"]
    assert (quant["o"], quant["c"]) == (59.0, 55.0), "the unquantized key is the rating"
    assert [(c["p"], c["s"]) for c in quant["p"]] == [(0, "a"), (1, "s")]
    assert [r["id"] for r in detail(base_url, token, "quant-model")[1]] == ["quant-model-fp8"], "two precisions, one model"
    assert [m["n"] for m in body["models"] if len(m["p"]) > 1] == ["shared-model", "quant-model"]


def test_without_the_index_the_precisions_are_still_one_model_and_the_rating_is_the_catalogues(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    os.unlink(os.path.join(rs.MIRROR, "quality-index.json"))
    rs._CACHE.clear()
    body = ask(base_url, token)
    by = models_of(body)
    assert "quant-model" in by and body["counts"]["merged"] == 2, "who is one model is the catalogue's stamp, not the index"
    assert by["shared-model"]["o"] == 64.0, "no index: the best-evidenced catalogue row (exact, curated; the higher of two)"


def test_the_chip_of_each_provider_says_used_available_spent_held_or_refused(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    body = ask(base_url, token)
    by = models_of(body)
    assert chips(body, "m-bench") == [{"p": 0, "s": "a", "c": "f", "t": "o", "w": 1, "a": 1, "m": {"rpm": 20, "rpd": 100, "tpm": 90000, "at": NOW, "how": "429"}}], "● used: it is under a gateway name"
    assert chips(body, "m-priced") == [{"p": 0, "s": "o", "c": "p", "t": "c", "w": 1, "a": 1}], "$ priced, and acme's paid setting is off: the gateway will not take it"
    assert chips(body, "m-paid-ok") == [{"p": 0, "s": "o", "c": "p", "t": "o", "w": 1, "a": 1}]
    assert chips(body, "m-unknown") == [{"p": 0, "s": "o", "c": "u", "t": "u"}], "no price anywhere: the lane policy counts it as priced"
    assert chips(body, "shared-model")[0] == {"p": 0, "s": "a", "c": "f", "t": "u"}, "○ available now, nobody uses it"
    assert chips(body, "m-held") == [{"p": 0, "s": "h", "u": NOW + HOUR // 2, "c": "f", "t": "u", "w": 1, "a": 1}], "◌ held after a 429, with its return"
    assert chips(body, "b-top") == [{"p": 1, "s": "s", "u": NOW + 2 * HOUR, "c": "f", "t": "o", "w": 1, "a": 1}], "◌ its provider's allowance is spent"
    assert chips(body, "m-zero")[0]["s"] == "r" and chips(body, "m-old")[0]["s"] == "r" and chips(body, "o-one")[0]["s"] == "r", "✕"
    assert "u" not in chips(body, "m-zero")[0], "a refusal has no return time"
    assert chips(body, "m-refused") == [{"p": 0, "s": "a", "c": "f", "t": "f"}], "a failing tool verdict is not a refusal of the model"
    assert chips(body, "m-inherited")[0]["t"] == "c" and chips(body, "m-open")[0]["t"] == "o"
    assert (by["m-bench"]["x"], by["m-bench"]["o"], by["m-bench"]["c"], by["m-bench"]["l"]) == (32000, 70.0, 66.0, [["code", "fb1"]])
    priced = by["m-priced"]
    assert (priced["c"], priced["ci"], priced["l"]) == (60.5, 1, [["code", "head"]]), "the coding figure is an estimate: marked"
    assert "ci" not in by["m-bench"] and by["m-open"]["c"] is None and by["m-open"]["l"] == [["plan", "head"]]
    assert by["m-unknown"]["l"] == [] and by["m-held"]["l"] == [["plan", "fb1"]]
    assert body["counts"]["available"] == 5, "the models the gateway can use now: the free ones; the priced ones wait for the paid setting"
    assert [m["n"] for m in body["models"] if any(c["s"] == "o" for c in m["p"])] == ["m-paid-ok", "m-priced", "m-unknown", "m-inherited"]


def test_the_popover_of_a_chip_has_the_model_at_that_provider(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    bench = detail(base_url, token, "m-bench")[0][0]
    assert bench["id"] == "m-bench" and bench["cost"] == {"class": "free", "free": True, "from": "price", "price": {"in": 0.0, "out": 0.0}, "paid": None}
    assert bench["context"] == 32000
    assert (bench["tools"]["code"], bench["tools"]["via"], bench["tools"]["rate"], bench["tools"]["when"]) == ("ok", "proxy", 1.0, "2026-10-20 04:48")
    assert (bench["limits"]["rpm"], bench["limits"]["rpd"], bench["limits"]["tpm"]) == (20, 100, 90000)
    assert bench["limits_source"]["how"] == "429", "where the learned limits came from"
    assert bench["use"] == {"calls": 40, "failed": 1, "tok_in": 5000, "limit": 100, "limit_from": "learned", "percent": 40.0, "shared": False,
                            "resets_at": NOW + 10 * HOUR}, "the model's own learned per-day limit is what its day is counted against"
    assert bench["latency"] == {"n": 12, "p50": 0.9, "p95": 2.0, "ttft_p95": 1.1}
    assert bench["lanes"] == [{"lane": "code", "pos": "fb1"}] and bench["alias"]["call_as"] == {"name": "code-fb1", "kind": "link", "lane": "code"}
    assert bench["status"] == {"code": "available", "until": None, "reason": None} and bench["in_use"] is True
    free = detail(base_url, token, "m-open")[0][0]
    assert (free["use"]["calls"], free["use"]["limit"], free["use"]["limit_from"]) == (20, 500, "capacity")
    assert free["alias"]["call_as"] == {"name": "pinned", "kind": "own"} and free["lanes"] == [{"lane": "plan", "pos": "head"}]
    assert free["alias"]["lane_head"] == "plan", "it leads a lane too: a client may name the lane and let the gateway fall back"
    assert free["tools"]["code"] == "ok" and free["tools"]["via"] == "probe"
    priced = detail(base_url, token, "m-priced")[0][0]
    assert (priced["cost"]["class"], priced["cost"]["price"], priced["cost"]["paid"]) == ("priced", {"in": 1.5, "out": 6.0}, "off")
    assert priced["status"] == {"code": "paid_off", "until": None, "reason": {"code": "paid_off", "vars": {}}}
    assert priced["tools"]["code"] == "claimed" and priced["tools"]["via"] == "claim"
    assert priced["lanes"] == [{"lane": "code", "pos": "head"}] and priced["alias"]["call_as"] == {"name": "code", "kind": "lane"}
    assert priced["use"]["shared"] is True and priced["use"]["limit"] == 1000 and priced["latency"] is None
    assert detail(base_url, token, "m-paid-ok")[0][0]["tools"]["via"] == "direct"
    assert detail(base_url, token, "m-inherited")[0][0]["tools"] == {"code": "claimed", "via": "inherited", "rate": None, "when": None, "from": "elsewhere"}
    unknown = detail(base_url, token, "m-unknown")[0][0]
    assert unknown["cost"]["class"] == "unknown" and unknown["alias"] == {"call_as": None, "lane_head": None, "aliases": []} and unknown["lanes"] == []
    assert detail(base_url, token, "b-two")[1][0]["alias"]["call_as"] == {"name": "code-fb2", "kind": "link", "lane": "code"}
    status, none = get_json(base_url, "/api/dash/models?model=nothingofthatname", token)
    assert status == 404 and none["ok"] is False


def test_the_status_now_in_the_popover_names_the_reason_and_the_return(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    held = detail(base_url, token, "m-held")[0][0]["status"]
    assert held["code"] == "held" and held["until"] == NOW + HOUR // 2 and held["reason"]["code"] == "held"
    assert detail(base_url, token, "m-zero")[0][0]["status"] == {"code": "refused", "until": None, "reason": {"code": "plan_unavailable", "vars": {}}}
    assert detail(base_url, token, "m-old")[0][0]["status"]["reason"] == {"code": "deprecated", "vars": {"date": "2020-01-01"}}
    spent = detail(base_url, token, "b-top")[1][0]["status"]
    assert spent["code"] == "spent" and spent["until"] == NOW + 2 * HOUR and spent["reason"]["code"] == "quota"
    refused = detail(base_url, token, "o-one")[2][0]["status"]
    assert refused["code"] == "refused" and refused["reason"]["code"] == "provider" and refused["reason"]["vars"]["code"] == "not_added"


def with_lanes(rs):
    """The written config with more lanes behind the fixture's: `code` gets two more links (`m-open`, then `m-paid-ok`), `strong` is a lane of its own (its
    head is `beta`'s spent `b-top`, then `m-bench`), and `bulk` is a lane no client is told to call (`m-open`, then `m-bench`). Call it after `serve_models`."""
    path = os.path.join(rs.MIRROR, "config.yaml")
    names = "".join("- model_name: %s\n  litellm_params:\n    model: %s\n    api_key: os.environ/%s_KEY\n" % (name, route, route.split("/")[0].upper())
                    for name, route in (("code-fb3", "acme/m-open"), ("code-fb4", "acme/m-paid-ok"), ("strong", "beta/b-top"), ("strong-fb1", "acme/m-bench"),
                                        ("bulk", "acme/m-open"), ("bulk-fb1", "acme/m-bench")))
    with open(path) as handle:
        text = handle.read()
    with open(path, "w") as handle:
        handle.write(text.replace("router_settings:", names + "router_settings:"))
    rs._CACHE.clear()


def lane_models(take, lane):
    """The models the take-now box gives under one lane: the one leading it, then the ones behind it."""
    one = next((entry for entry in take if entry["lane"] == lane), None)
    return None if one is None else [one["now"]["id"]] + [m["id"] for m in one["then"]]


def test_the_take_now_box_names_the_lanes_to_call_and_the_model_leading_each_not_a_link(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    take = ask(base_url, token)["take"]
    assert [one["lane"] for one in take] == ["code"], "the lane a client calls, not `plan` (not for a client) and not a link or a name of one model"
    assert lane_models(take, "code") == ["m-bench"], "m-priced heads it but only claims tools and acme's paid switch is off; beta's b-two is spent"
    assert take[0]["now"]["provider"] == "acme" and take[0]["now"]["score"] == 66.0 and take[0]["tools_required"] is True and take[0]["then"] == []
    with_lanes(rs)
    take = ask(base_url, token)["take"]
    assert [one["lane"] for one in take] == ["code", "strong"], "tool lanes first; `bulk` and `plan` are not lanes of a client"
    assert lane_models(take, "code") == ["m-bench", "m-open"], "m-paid-ok is priced and acme's paid switch is off"
    assert lane_models(take, "strong") == ["m-bench"], "its head b-top is spent: the model leading it now is the one behind"
    assert take[1]["tools_required"] is False and take[0]["now"]["tools"]["code"] == "ok" and take[0]["then"][0]["score"] == 60.0, "no coding rating: the overall one"
    for one in take:                           # a lane is the name to call: no link name is anywhere in the box, however it was reached
        assert "-fb" not in json.dumps(one) and "alias" not in one["now"] and "call_as" not in json.dumps(one)
    # the owner's paid switch for that provider allows its priced models
    serve_models(rs, tmp_path, policy="enabled: [acme, beta]\npaid: {acme: true}\n")
    with_lanes(rs)
    take = ask(base_url, token)["take"]
    assert lane_models(take, "code") == ["m-bench", "m-open", "m-paid-ok"], "the lane's own order: the priced one is its last link"
    assert take[0]["then"][1]["cost"]["class"] == "priced" and take[0]["then"][1]["cost"]["paid"] == "all" and take[0]["now"]["cost"]["paid"] is None
    serve_models(rs, tmp_path, policy=PAID_ON["last"])
    with_lanes(rs)
    take = ask(base_url, token)["take"]
    assert lane_models(take, "code") == ["m-bench", "m-open", "m-paid-ok"] and take[0]["then"][1]["cost"]["paid"] == "last", "a last resort is marked"
    body = ask(base_url, token)
    providers = [p["id"] for p in body["providers"]]
    for entry in take:                         # the box and the chips are one reading: whatever is taken is a chip that is available now
        for m in [entry["now"]] + entry["then"]:
            chip = next(c for row in body["models"] for c in row["p"] if providers[c["p"]] == m["provider"] and row["n"] == m["id"])
            assert chip["s"] == "a", m["id"]
    # a filter is the page's business: whatever the query, the table is one answer
    assert ask(base_url, token, "provider=beta&min_rating=99") == ask(base_url, token)


def test_the_lanes_a_client_is_told_to_call_are_the_cores_role_data_once_it_publishes_it(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    with_lanes(rs)
    body = ask(base_url, token)
    assert {lane["alias"]: lane["client"] for lane in body["ide_lanes"]} == {"code": True, "strong": True, "bulk": False, "plan": False}
    assert [lane["alias"] for lane in body["ide_lanes"]] == ["code", "strong", "bulk", "plan"], "the lanes of a client first, in the lanes box too"
    assert "rows" not in json.dumps(body["ide_lanes"]) and all("chain" not in lane for lane in body["ide_lanes"])
    roles = {"version": 1, "lanes": {"code": {"client": "agent"}, "bulk": {"client": "quick"}, "plan": {"client": "no"}, "strong": {"client": "no"}}}
    (tmp_path / "mirror" / "guard.json").write_text(json.dumps({"lane_roles": roles}))
    rs._CACHE.clear()
    body = ask(base_url, token)
    assert {lane["alias"]: lane["client"] for lane in body["ide_lanes"]} == {"code": True, "bulk": True, "strong": False, "plan": False}
    assert [one["lane"] for one in body["take"]] == ["code", "bulk"], "what the core says is a client lane replaces the panel's own list"
    assert lane_models(body["take"], "bulk") == ["m-open", "m-bench"]


def test_the_table_is_one_compact_answer_however_many_models_there_are(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, extra=244)
    body = ask(base_url, token)
    assert body["counts"]["models"] == 259 and len(body["models"]) == 259, "every model rides: the page filters and sorts them itself, so a filter costs no request"
    assert len(json.dumps(body)) < 90000, "a model is one compact row with its chips, ~150 bytes"
    assert "bulk-" not in json.dumps(body["providers"]) and all("rows" not in p for p in body["providers"])
    status, popover = get_json(base_url, "/api/dash/models?model=" + key("bulk-017"), token)
    assert status == 200 and len(json.dumps(popover)) < 3000, "the popover of a model is its own rows only"


def test_without_the_plan_file_or_the_config_no_lane_or_name_is_invented(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, plan=False)
    assert models_of(ask(base_url, token))["m-priced"]["l"] == [["code", "head"]], "the written config alone says where a model is"
    serve_models(rs, tmp_path)
    os.unlink(os.path.join(rs.MIRROR, "config.yaml"))
    rs._CACHE.clear()
    body = ask(base_url, token)
    priced = models_of(body)["m-priced"]
    assert priced["l"] == [] and "a" not in priced["p"][0] and "w" not in priced["p"][0] and body["ide_lanes"] == []
    assert detail(base_url, token, "m-priced")[0][0]["alias"]["call_as"] is None
    for name in ("model-limits.json", "health.json", "bench-big.json", "reliability.json", "usage.json", "model-catalog.json", "quality-index.json"):
        path = os.path.join(rs.MIRROR, name)
        if os.path.exists(path):
            os.unlink(path)
    rs._CACHE.clear()
    body = ask(base_url, token)
    assert body["ok"] is True and body["models"] == [] and body["providers"] == [] and body["take"] == []


def test_the_ide_lanes_name_the_head_and_the_base_url_is_the_rigs_own(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    body = ask(base_url, token)
    assert body["base_url"] == "http://gateway.test:4000/v1"
    lanes = {lane["alias"]: lane for lane in body["ide_lanes"]}
    assert set(lanes) == {"code", "plan"}, "own names are not lanes; a lane is a name with links behind it"
    assert [lane["alias"] for lane in body["ide_lanes"]] == ["code", "plan"], "the lane the policy wants tool calls on comes first"
    assert lanes["code"]["links"] == 3 and lanes["code"]["tools_required"] is True and lanes["plan"]["tools_required"] is False
    assert lanes["code"]["client"] is True and lanes["plan"]["client"] is False, "`plan` is not a lane a client is told to call"
    assert lanes["code"]["head"]["id"] == "m-priced" and lanes["code"]["head"]["provider"] == "acme"
    assert lanes["plan"]["links"] == 2 and lanes["plan"]["head"]["id"] == "m-open"
    rs.rigconf = types.SimpleNamespace(get=lambda name, default="": default)
    rs._CACHE.clear()
    assert ask(base_url, token)["base_url"] == "", "no address in the rig config: none is invented"


def test_no_key_and_no_key_name_and_no_address_is_in_the_answer_or_a_popover(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, extra=5)
    body = ask(base_url, token)
    text = json.dumps(body)
    for model in body["models"]:
        text += json.dumps(get_json(base_url, "/api/dash/models?model=" + model["k"], token)[1])
    assert len(text) > 8000, "every model's popover was read"
    for secret in (CANARY, "ACME_KEY", "BETA_KEY", "GONE_KEY", "os.environ", "api_key", "api.acme.test", "authorization"):
        assert secret not in text, secret


def test_the_cost_of_a_row_is_the_class_the_core_stamped_with_where_it_came_from(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, policy="enabled: [acme, beta]\npaid: {acme: false}\n")
    path = tmp_path / "mirror" / "model-catalog.json"
    catalogue = json.loads(path.read_text())
    stamps = {"m-priced": ("priced", "price"), "m-zero": ("free", "account"), "m-inherited": ("free", "account"), "m-unknown": ("priced", "kind"),
              "m-held": ("included", "account")}
    for row in catalogue["models"]["acme"]:
        if row["id"] in stamps:
            row["price_class"] = dict(zip(("class", "source"), stamps[row["id"]]))
    path.write_text(json.dumps(catalogue))
    rs._CACHE.clear()
    cost = lambda name: detail(base_url, token, name)[0][0]["cost"]                                              # noqa: E731
    assert (cost("m-priced")["free"], cost("m-priced")["from"]) == (False, "price"), "a priced row"
    assert (cost("m-zero")["class"], cost("m-zero")["from"]) == ("free", "account"), "the core settled it free through the account"
    assert (cost("m-unknown")["class"], cost("m-unknown")["from"]) == ("priced", "learned"), "the account's own refusal (a learned kind) says it is paying"
    assert (cost("m-held")["class"], cost("m-held")["from"]) == ("prepaid", "prepaid"), "included in a subscription: prepaid, of the priced class"
    assert chips(ask(base_url, token), "m-unknown")[0]["c"] == "p" and chips(ask(base_url, token), "m-zero")[0]["c"] == "f"
    status, cards = get_json(base_url, "/api/dash/providers", token)
    assert status == 200
    card = {row["id"]: row for row in cards["rows"]}["acme"]
    assert card["model_split"]["paid"] == 3 and card["paid_on"] is False, "m-paid-ok, m-priced and m-unknown are paid"


def test_a_client_that_accepts_gzip_gets_the_big_table_packed_and_a_small_answer_or_a_client_that_does_not_get_it_plain(review_server_live):
    import gzip
    import urllib.request
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, extra=244)

    def fetch(path, headers):
        request = urllib.request.Request(base_url + path, headers=dict(headers, **{"X-Panel-Token": token}))
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.headers, answer.read()

    plain_headers, plain = fetch("/api/dash/models", {})
    packed_headers, packed = fetch("/api/dash/models", {"Accept-Encoding": "gzip, deflate, br"})
    assert plain_headers.get("Content-Encoding") is None and packed_headers.get("Content-Encoding") == "gzip"
    assert json.loads(gzip.decompress(packed)) == json.loads(plain) and len(packed) * 3 < len(plain), "the repeating small keys pack to a fraction"
    assert packed_headers.get("Content-Length") == str(len(packed)) and "Accept-Encoding" in packed_headers.get("Vary", "")
    small_headers, small = fetch("/api/dash/models?model=m-bench", {"Accept-Encoding": "gzip"})
    assert small_headers.get("Content-Encoding") is None and json.loads(small)["ok"] is True, "a small answer is not worth packing"


PAID_ON = {"all": "enabled: [acme, beta]\npaid: {acme: true}\n",
           "strong_last": "enabled: [acme, beta]\nlanes:\n  acme:\n    free: all\n    paid: strong_last\n",
           "last": "enabled: [acme, beta]\nlanes:\n  acme:\n    free: all\n    paid: last\n"}


def test_a_priced_chip_is_usable_where_the_paid_setting_allows_it_in_some_lane_and_not_where_it_is_off(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    priced = ("m-paid-ok", "m-priced", "m-unknown", "m-inherited")
    serve_models(rs, tmp_path)
    body = ask(base_url, token)
    assert [chips(body, n)[0]["s"] for n in priced] == ["o"] * 4 and body["counts"]["available"] == 5, "paid off: none of them is available"
    off_first = [m["n"] for m in body["models"]].index("m-paid-ok")
    assert off_first > [m["n"] for m in body["models"]].index("m-held"), "and a paid-off model sorts after the ones that return after a reset"
    for setting, policy in PAID_ON.items():
        serve_models(rs, tmp_path, policy=policy)
        body = ask(base_url, token)
        assert [chips(body, n)[0]["s"] for n in priced] == ["a"] * 4, setting
        assert chips(body, "m-paid-ok")[0]["c"] == "p" and body["counts"]["available"] == 9, "still marked priced; usable, so available and sorted among the usable"
        assert detail(base_url, token, "m-paid-ok")[0][0]["cost"]["paid"] == setting
        assert detail(base_url, token, "m-paid-ok")[0][0]["status"]["code"] == "available"
        assert [chips(body, n)[0]["z"] for n in priced] == [1 if setting == "all" else 2] * 4, "paid through every lane, or only as a last resort"
        assert [m["n"] for m in body["models"]][:9] == ["m-bench", "shared-model", "quant-model", "m-open", "m-refused",
                                                          "m-paid-ok", "m-priced", "m-unknown", "m-inherited"], \
            "the free models usable now first, whatever a priced one is rated; then the priced ones, by coding rating"
    # past the owner's money ceiling the gateway holds the account until 00:00 UTC: an allowed priced model is spent, a paid-off one still is not usable
    for setting, policy in (("last", PAID_ON["last"]), ("off", "enabled: [acme, beta]\n")):
        serve_models(rs, tmp_path, policy=policy)
        state_file = tmp_path / "mirror" / "providers-state.json"
        state = json.loads(state_file.read_text())
        state["providers"]["acme"]["quota"] = {"spent": True, "spent_until": NOW + HOUR, "spent_why": "daily money ceiling"}
        state_file.write_text(json.dumps(state))
        rs._CACHE.clear()
        body = ask(base_url, token)
        assert chips(body, "m-paid-ok")[0]["s"] == ("s" if setting == "last" else "o"), setting
        assert chips(body, "m-open")[0]["s"] == "s", "the free ones of the spent account wait too"
        assert body["counts"]["available"] == 0, "acme is spent and so is beta: nothing is usable now, whatever the paid setting"
    assert models_of(body)["shared-model"]["p"][0]["s"] == "s"


def _day(days):
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(NOW - days * 86400))


FREE_TIER_403 = 'HTTP 403 {"error":{"message":"Free tier users do not have access to this model. Upgrade to paid credits","type":"forbidden"}}'


def _write(rs, tmp_path, name, change):
    path = tmp_path / "mirror" / name
    data = json.loads(path.read_text()) if path.exists() else {}
    change(data)
    path.write_text(json.dumps(data))
    rs._CACHE.clear()


def test_a_route_the_gateway_recorded_as_refused_is_a_cross_with_its_reason_until_it_answers(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path, policy=PAID_ON["all"])
    with_lanes(rs)
    state = lambda name="m-open": chips(ask(base_url, token), name)[0]["s"]                                   # noqa: E731
    assert state() == "a" and chips(ask(base_url, token), "m-open")[0]["w"] == 1
    assert lane_models(ask(base_url, token)["take"], "code") == ["m-bench", "m-open", "m-paid-ok"]
    # the verify's direct call: HTTP 403 "free tier users do not have access", yesterday
    _write(rs, tmp_path, "bench-big.json", lambda d: d.setdefault("acme|m-open", {}).update({"tools_direct_note": FREE_TIER_403, "tools_direct_when": _day(1)}))
    body = ask(base_url, token)
    assert state() == "r" and "u" not in chips(body, "m-open")[0] and body["counts"]["available"] == 8
    assert "Free tier" not in json.dumps(body), "the provider's words ride only in the popover's rows, not in the table"
    status = detail(base_url, token, "m-open")[0][0]["status"]
    assert status["code"] == "refused" and status["until"] is None and status["reason"]["code"] == "route_refused"
    assert status["reason"]["vars"]["http"] == 403 and status["reason"]["vars"]["kind"] == "entitlement" and status["reason"]["vars"]["source"] == "verify"
    assert "Free tier users do not have access" in status["reason"]["vars"]["why"] and "{" not in status["reason"]["vars"]["why"]
    assert lane_models(ask(base_url, token)["take"], "code") == ["m-bench", "m-paid-ok"], "a refused route is not taken, however it is rated"
    # a priced route the provider does not serve: not "paid, off", the gateway's own record says what it is
    _write(rs, tmp_path, "bench-big.json", lambda d: d.setdefault("acme|m-unknown", {}).update({"tools_direct_note": "HTTP 404 model not found", "when": _day(2)}))
    assert state("m-unknown") == "r" and detail(base_url, token, "m-unknown")[0][0]["status"]["reason"]["vars"]["kind"] == "gone"
    # a later success through the gateway clears it; an older one does not
    _write(rs, tmp_path, "bench-big.json", lambda d: d["acme|m-open"].update({"tools_ok": True, "tools_when": _day(2)}))
    assert state() == "r"
    _write(rs, tmp_path, "bench-big.json", lambda d: d["acme|m-open"].update({"tools_ok": True, "tools_when": _day(0)}))
    assert state() == "a", "it answered after the refusal"
    # older than a week: tried again
    _write(rs, tmp_path, "bench-big.json", lambda d: d["acme|m-open"].update({"tools_ok": None, "tools_when": None, "tools_direct_when": _day(8)}))
    assert state() == "a"
    # the gateway's error log (`health.json`, the kind it classed) and the probe (`probe.json`)
    _write(rs, tmp_path, "bench-big.json", lambda d: d.pop("acme|m-open"))
    _write(rs, tmp_path, "health.json", lambda d: d.setdefault("routes", {}).update(
        {"acme|m-open": {"basket": "acme", "model": "m-open", "attempts_24h": 2, "ok_24h": 0, "kinds_24h": {"entitlement": 2}}}))
    assert state() == "r"
    reason = detail(base_url, token, "m-open")[0][0]["status"]["reason"]["vars"]
    assert (reason["source"], reason["kind"], reason["http"]) == ("log", "entitlement", None)
    _write(rs, tmp_path, "health.json", lambda d: d["routes"]["acme|m-open"].update({"ok_24h": 1, "attempts_24h": 3}))
    assert state() == "a", "an answer came back"
    _write(rs, tmp_path, "health.json", lambda d: d["routes"].pop("acme|m-open"))
    _write(rs, tmp_path, "probe.json", lambda d: d.update({"acme|m-open": {"ok": False, "error": "HTTP 402 payment required", "ts": NOW - 3600}}))
    assert state() == "r" and detail(base_url, token, "m-open")[0][0]["status"]["reason"]["vars"]["kind"] == "payment"
    _write(rs, tmp_path, "probe.json", lambda d: d.update({"acme|m-open": {"ok": False, "error": "HTTP 402 payment required", "ts": NOW - 9 * 86400}}))
    assert state() == "a"
    _write(rs, tmp_path, "probe.json", lambda d: d.update({"acme|m-open": {"ok": False, "error": "HTTP 429 slow down", "ts": NOW - 60}}))
    assert state() == "a", "a rate limit is not a refusal of access"
    # no evidence at all: today's rule, nothing is invented
    os.unlink(tmp_path / "mirror" / "probe.json")
    rs._CACHE.clear()
    assert state() == "a" and state("m-bench") == "a"



# ---------------------------------------------------------------- one provider, two ids of one model: a priced one its spent window holds, a free one it does not
DUAL_POLICY = "enabled: [acme, beta]\npaid: {acme: true, beta: true}\n"


def serve_dual(rs, tmp_path, scope="paid", billing="flat"):
    """`beta` is a subscription (`billing`) whose spent window (`scope`: what the gateway's `quota.spent_scope` says it holds out) is spent, and lists ONE model under
    two ids: `dual-model` (priced, included in the subscription) and `dual-model-free` (the vendor's own free row: it names where it read that). Each id has a
    gateway name of its own. `scope=None` leaves the window as one that holds the whole provider (the answer before the gateway said otherwise)."""
    serve_models(rs, tmp_path, policy=DUAL_POLICY)
    both = {"quality": 77.0, "categories": {"coding": 70.0}, "context": 64000, "included": True}

    def catalogue(data):
        data["models"]["beta"] += stamped([dict(both, id="dual-model", price_in=1.0, price_out=2.0, free=False),
                                           dict(both, id="dual-model-free", free=True, price_source="the vendor's free marker")])

    def state(data):
        quota = {"billing": billing, "spent": True, "spent_until": NOW + 2 * HOUR, "spent_why": "today's pace: 3 of 2.48 percent used", "spent_kind": "paced"}
        if scope:
            quota["spent_scope"] = scope
        data["providers"]["beta"]["quota"] = quota
        data["providers"]["beta"]["in_catalogue"] += 2

    def plan(data):
        data["providers"]["beta"]["lanes"].update({"dual-paid-name": ["dual-paid-name"], "dual-free-name": ["dual-free-name"]})

    _write(rs, tmp_path, "model-catalog.json", catalogue)
    _write(rs, tmp_path, "providers-state.json", state)
    _write(rs, tmp_path, "plan-membership.json", plan)
    path = tmp_path / "mirror" / "config.yaml"        # the panel reads the written file by lines (`models._entries`): an entry starts with its `model_name`
    names = "".join("- model_name: %s\n  litellm_params:\n    model: beta/%s\n    api_key: os.environ/BETA_KEY\n" % pair
                    for pair in (("dual-paid-name", "dual-model"), ("dual-free-name", "dual-model-free")))
    path.write_text(path.read_text().replace("router_settings:", names + "router_settings:"))
    rs._CACHE.clear()


def test_a_spent_window_of_money_holds_the_priced_id_not_the_free_one_so_the_chip_is_usable_and_has_no_dollar(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_dual(rs, tmp_path)
    body = ask(base_url, token)
    one = chips(body, "dual-model")
    assert len(one) == 1, "two ids of one model at one provider are one chip"
    rows = detail(base_url, token, "dual-model")[1]
    by = {r["id"]: r for r in rows}
    assert one[0]["s"] == "a" and one[0]["c"] == "f" and "z" not in one[0] and one[0]["n"] == 2 and one[0].get("w") == 1 and "u" not in one[0], \
        ("the best state among its ids: the free id is available, the priced one is spent, and the chip is the free one's: no $", one, [(r["id"], r["alias"], r["lanes"], r["in_use"]) for r in rows])
    assert sorted(by) == ["dual-model", "dual-model-free"], "the popover lists both ids"
    assert by["dual-model"]["status"]["code"] == "spent" and by["dual-model"]["status"]["until"] == NOW + 2 * HOUR and by["dual-model"]["cost"]["class"] == "prepaid"
    assert by["dual-model-free"]["status"]["code"] == "available" and by["dual-model-free"]["cost"]["class"] == "free" and by["dual-model-free"]["cost"]["paid"] is None
    assert by["dual-model"]["alias"]["call_as"]["name"] == "dual-paid-name" and by["dual-model-free"]["alias"]["call_as"]["name"] == "dual-free-name", "each id has its own gateway name"
    # the same provider and the same window when the gateway does not say what it holds (an older answer): the whole provider waits, as before
    serve_dual(rs, tmp_path, scope=None)
    body = ask(base_url, token)
    assert chips(body, "dual-model")[0]["s"] == "s" and chips(body, "dual-model")[0]["u"] == NOW + 2 * HOUR
    # a free band: only the free id waits, the priced one is usable (the provider's paid setting allows it)
    serve_dual(rs, tmp_path, scope="free")
    one = chips(ask(base_url, token), "dual-model")[0]
    assert one["s"] == "a" and one["c"] == "p" and one["z"] == 1, "the free id is spent: the chip is the priced one's, and shows its $"
    by = {r["id"]: r for r in detail(base_url, token, "dual-model")[1]}
    assert by["dual-model"]["status"]["code"] == "available" and by["dual-model-free"]["status"]["code"] == "spent"


def test_a_limit_nobody_measured_is_not_a_blank_the_figures_the_chip_has_are_in_the_answer(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    serve_models(rs, tmp_path)
    body = ask(base_url, token)
    assert chips(body, "m-bench")[0]["m"] == {"rpm": 20, "rpd": 100, "tpm": 90000, "at": NOW, "how": "429"}, "what its own 429s named, and when: for the chip's tooltip"
    assert "m" not in chips(body, "m-open")[0] and "m" not in chips(body, "b-top")[0], "nothing measured: the page says so in words (the provider's own figures, or that none is known)"
    assert detail(base_url, token, "b-two")[1][0]["limits"] == {"rpm": None, "rpd": None, "tpm": None, "learned": []}
