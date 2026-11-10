"""`rigcore.panel.allmodels` and `models.config_aliases`: the rules behind the `/providers` models table, over plain dicts.

The fixtures name no real provider or model: a config of invented aliases, a lane with fallback links, a name of its own, a lane whose head is a
group of two deployments, a link whose lane is not there. What is held: the kind of each name comes from the shape of the chains alone; the name a
client is handed is an own name first, then a link, then a lane; a tool-call verdict through the gateway outranks the others; the rows of every
provider merge into ONE row per model with a chip per provider (its state now, whether it is used from there, when it returns), the published
rating is the index's own, the lanes are those of every provider, and the default order is available now first, then the coding rating.
(Who is the same model is the core's: the stamp on the catalogue row, `ident_of` below.)
"""
import os
import re
import time

import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
from rigcore.panel import allmodels as am
from rigcore.panel import models as pm

CONFIG = """\
model_list:
- model_name: work
  litellm_params:
    model: acme/one
- model_name: work
  litellm_params:
    model: acme/two
- model_name: work-fb1
  litellm_params:
    model: acme/three
- model_name: solo
  litellm_params:
    model: acme/four
- model_name: stray-fb2
  litellm_params:
    model: acme/five
- model_name: nothing
  litellm_params:
    api_key: os.environ/ACME_KEY
router_settings:
  fallbacks: []
"""


def test_a_names_kind_comes_from_the_shape_of_the_chains():
    kinds = {(e["alias"], e["route"]): (e["kind"], e["lane"], e["pos"]) for e in pm.config_aliases(CONFIG)}
    assert kinds[("work", "acme/one")] == ("lane", "work", "head") and kinds[("work", "acme/two")] == ("lane", "work", "head")
    assert kinds[("work-fb1", "acme/three")] == ("link", "work", "fb1")
    assert kinds[("solo", "acme/four")] == ("own", None, None)
    assert kinds[("stray-fb2", "acme/five")] == ("own", None, None), "a link whose lane does not exist is just a name"
    assert len(kinds) == 5, "an entry with no route is not a name a client can use"
    assert pm.config_aliases("") == [] and pm.config_aliases(None) == []


def test_the_name_handed_to_a_client_is_own_then_link_then_lane():
    kinds = am.kinds_of(pm.config_aliases(CONFIG))
    view, lanes = am.alias_view(["work", "work-fb1", "solo"], kinds, required={"work"})
    assert view["call_as"] == {"name": "solo", "kind": "own"} and [a["name"] for a in view["aliases"]] == ["solo", "work-fb1", "work"]
    assert view["lane_head"] == "work", "the lane it leads: the better default for a client than the link that pins it"
    assert lanes == [{"lane": "work", "pos": "fb1"}, {"lane": "work", "pos": "head"}]
    view, _ = am.alias_view(["work", "work-fb1"], kinds)
    assert view["call_as"] == {"name": "work-fb1", "kind": "link", "lane": "work"}
    view, lanes = am.alias_view(["unknown-name"], kinds)
    assert view == {"call_as": None, "lane_head": None, "aliases": []} and lanes == []


def test_a_tool_verdict_through_the_gateway_outranks_a_direct_one_a_probe_and_a_claim():
    both = {"tools_ok": False, "tools_ok_direct": True, "tools_rate": 0.0, "tools_when": "2026-10-20 01:00"}
    assert am.tools_of({"code": "measured", "from": None}, both)["code"] == "failing"
    assert am.tools_of({"code": "declared", "from": None}, {"tools_ok": None, "tools_ok_direct": True})["via"] == "direct"
    assert am.tools_of({"code": "measured", "from": None}, {})["via"] == "probe"
    assert am.tools_of({"code": "inherited", "from": "x"}, None) == {"code": "claimed", "via": "inherited", "rate": None, "when": None, "from": "x"}
    assert am.tools_of({"code": "refused", "from": None}, None)["code"] == "failing"
    assert am.tools_of(None, None)["code"] == "unmeasured"



# ---------------------------------------------------------------- one model across providers (the table is a row per MODEL)


def row(provider, mid, ident=None, key=None, kind="key", as_="exact", name=None, overall=None, coding=None, imputed=False, source="benchlm", status="available", until=None,
        cost="free", tools="unmeasured", lanes=(), call_as=None, context=None, paid=None):
    """One enriched provider row of `provider_rows`, only what the merge reads."""
    return {"id": mid, "provider": provider,
            "rating": {"overall": overall, "coding": coding, "coding_imputed": imputed, "source": source, "from": None, "measured": None},
            "cost": {"class": cost, "free": cost == "free", "from": "price", "price": None, "paid": paid}, "context": context, "max_output": None,
            "tools": {"code": tools, "via": None, "rate": None, "when": None, "from": None},
            "limits": {"rpm": None, "rpd": None, "tpm": None, "learned": []}, "limits_source": None, "use": None,
            "status": {"code": status, "until": until, "reason": None}, "latency": None,
            "lanes": [{"lane": lane, "pos": pos} for lane, pos in lanes],
            "alias": {"call_as": {"name": call_as, "kind": "own"} if call_as else None, "lane_head": None, "aliases": []},
            "in_use": bool(call_as or lanes),
            "ident": {"k": ident or mid, "name": name or ident or mid, "key": key, "kind": kind if key else None, "as": as_ if key else None}}


def group(provider, *rows):
    return {"id": provider, "name": provider.title(), "rows": list(rows), "paid_on": False}


def test_the_same_model_at_several_providers_is_one_row_with_one_chip_each():
    groups = [group("a", row("a", "vendor/step", ident="step", key="step", overall=77.0, coding=70.0, context=64000, tools="ok")),
              group("b", row("b", "step:free", ident="step", key="step", overall=77.0, coding=70.0, context=128000, tools="claimed", cost="priced"),
                    row("b", "other", ident="other", overall=50.0)),
              group("c", row("c", "step-free", ident="step", overall=None))]
    models, detail = am.merge(groups, {})
    by = {m["k"]: m for m in models}
    assert sorted(by) == ["other", "step"] and by["step"]["n"] == "step"
    assert [c["p"] for c in by["step"]["p"]] == [0, 1, 2] and [c["p"] for c in by["other"]["p"]] == [1]
    assert by["step"]["x"] == 128000 and by["step"]["t"] == "o", "the largest context any provider gives, the best tool verdict of any"
    assert [p["p"] for p in detail["step"]["providers"]] == [0, 1, 2] and [r["id"] for r in detail["step"]["providers"][1]["rows"]] == ["step:free"]
    assert am.detail_of({"detail": detail}, "step")["ok"] is True and am.detail_of({"detail": detail}, "nothing") is None and am.detail_of({"detail": detail}, None) is None


def test_a_chip_says_available_used_held_spent_or_refused_and_when_it_returns():
    one = lambda **kw: am.chip_of(3, [row("p", "m", **kw)])                                                       # noqa: E731
    assert one() == {"p": 3, "s": "a", "c": "f", "t": "u"}
    used = one(call_as="alias-name", tools="ok", cost="priced")
    assert used == {"p": 3, "s": "a", "c": "p", "t": "o", "w": 1, "a": 1}, "● used from this provider: it is under a gateway name"
    assert one(lanes=[("code", "fb2")]) == {"p": 3, "s": "a", "c": "f", "t": "u", "w": 1}, "in a lane without a name of its own is used too, with no alias"
    assert one(status="held", until=500, call_as="x")["s"] == "h" and one(status="held", until=500)["u"] == 500
    assert one(status="spent", until=900)["s"] == "s" and one(status="spent", until=900)["u"] == 900
    refused = one(status="refused")
    assert refused["s"] == "r" and "u" not in refused
    assert one(cost="prepaid")["c"] == "p" and one(cost="unknown")["c"] == "u"
    assert one(tools="failing")["t"] == "f"


def test_several_ids_of_one_model_at_one_provider_are_one_chip_and_the_best_state_wins():
    rows = [row("p", "m:free", status="spent", until=900, cost="priced", tools="failing"),
            row("p", "m", status="available", cost="free", tools="claimed", call_as="x"),
            row("p", "m-batch", status="spent", until=700)]
    chip = am.chip_of(0, rows)
    assert chip == {"p": 0, "s": "a", "c": "f", "t": "c", "w": 1, "a": 1, "n": 3}
    both = am.chip_of(0, [rows[0], rows[2]])
    assert both["s"] == "s" and both["u"] == 700, "no id is available: the soonest return is the one that matters"


def test_chips_come_available_first_then_used_then_in_the_providers_order():
    groups = [group("a", row("a", "m", status="spent", until=9)), group("b", row("b", "m")), group("c", row("c", "m", call_as="n")),
              group("d", row("d", "m", status="refused"))]
    models, _ = am.merge(groups, {})
    assert [(c["p"], c["s"]) for c in models[0]["p"]] == [(2, "a"), (1, "a"), (0, "s"), (3, "r")]


def test_the_published_rating_is_the_quality_indexs_own_not_a_providers_stale_copy():
    index = {"step": {"overall": 65.04, "coding": 62.0, "imputed": ["coding"], "family_key": "f"}, "step-fp8": {"overall": 60.0, "family_key": "f"}}
    rows = [row("a", "step", key="step", overall=64.0, coding=61.0), row("b", "step:free", key="step", overall=63.0, coding=60.0),
            row("c", "step-fp8", ident="step", key="step-fp8", overall=60.0)]
    got = am.published_rating(rows, index)
    assert got == {"overall": 65.0, "coding": 62.0, "coding_imputed": True, "source": "index"}, "the key that IS the identity, not the quantized one"
    assert am.published_rating(rows[2:], index)["overall"] == 60.0, "the only key there is"
    assert am.published_rating(rows[:1], {})["overall"] == 64.0, "no index: the catalogue's own row"


def test_without_an_index_key_the_best_evidenced_catalogue_row_is_the_rating():
    family = row("a", "m", overall=70.0, coding=65.0, key="k", kind="family", as_="family")
    exact = row("b", "m", overall=60.0, coding=50.0, key="k", as_="exact", source="arena")
    curated = row("c", "m", overall=62.0, coding=52.0, key="k", as_="exact", source="benchlm")
    assert am.published_rating([family, exact, curated], {})["overall"] == 62.0, "an exact match over a family one, a curated source over another"
    assert am.published_rating([family, exact], {})["overall"] == 60.0
    twin = row("d", "m", overall=62.0, coding=52.0, key="k", as_="exact", source="benchlm")
    other = row("e", "m", overall=64.0, coding=54.0, key="k", as_="exact", source="benchlm")
    assert am.published_rating([other, curated, twin], {})["overall"] == 62.0, "the figure most rows agree on"
    assert am.published_rating([row("f", "m", key="k", overall=61.0), other], {})["overall"] == 64.0, "then the higher one"
    nothing = am.published_rating([row("a", "m"), row("b", "m")], {})
    assert nothing == {"overall": None, "coding": None, "coding_imputed": False, "source": None}


def test_the_lanes_a_model_holds_are_those_of_every_provider_head_first_and_once():
    rows = [row("a", "m", lanes=[("code", "fb2"), ("plan", "head")]), row("b", "m", lanes=[("code", "head"), ("code", "fb2"), ("code", "fb10")])]
    assert am.held_lanes(rows) == [["code", "head"], ["code", "fb2"], ["code", "fb10"], ["plan", "head"]]
    assert am.held_lanes([row("a", "m")]) == []


def test_the_default_order_is_available_now_first_then_the_coding_rating_descending():
    groups = [group("a",
                    row("a", "low-code", overall=80.0, coding=50.0), row("a", "high-code", overall=60.0, coding=90.0),
                    row("a", "no-code-high", overall=99.0), row("a", "no-code-low", overall=40.0), row("a", "unrated"),
                    row("a", "spent-best", overall=99.0, coding=99.0, status="spent", until=5),
                    row("a", "tie-b", overall=70.0, coding=50.0), row("a", "tie-a", overall=70.0, coding=50.0))]
    models, _ = am.merge(groups, {})
    assert [m["k"] for m in models] == ["high-code", "low-code", "tie-a", "tie-b", "no-code-high", "no-code-low", "unrated", "spent-best"], \
        "the one spent now is last whatever its rating; a model with no coding rating follows the rated ones, by overall rating"
    one = am.merge([group("a", row("a", "x", status="spent", until=5)), group("b", row("b", "x"))], {})[0][0]
    assert am.default_key(one)[0] == 0, "available at ONE provider is enough"


def test_models_usable_now_come_first_then_those_usable_after_a_reset_then_paid_off_and_refused():
    groups = [group("a",
                    row("a", "now-low", overall=50.0, coding=40.0), row("a", "now-none"),
                    row("a", "reset-high", overall=90.0, coding=99.0, status="spent", until=5),
                    row("a", "held-mid", overall=80.0, coding=70.0, status="held", until=9),
                    row("a", "off-higher", overall=90.0, coding=98.0, status="paid_off", cost="priced"),
                    row("a", "refused-top", overall=90.0, coding=100.0, status="refused"))]
    models, _ = am.merge(groups, {})
    assert [m["k"] for m in models] == ["now-low", "now-none", "reset-high", "held-mid", "refused-top", "off-higher"], \
        "a model paid-off or refused never outranks one the gateway can use now or after a reset, whatever its rating"


def test_paid_usable_through_every_lane_ranks_below_free_and_paid_as_a_last_resort_below_both():
    groups = [group("a",
                    row("a", "free-low", overall=40.0, coding=30.0),
                    row("a", "paid-all", overall=90.0, coding=95.0, cost="priced", paid="all"),
                    row("a", "paid-last", overall=95.0, coding=99.0, cost="priced", paid="last"),
                    row("a", "paid-strong", overall=94.0, coding=98.0, cost="unknown", paid="strong_last"),
                    row("a", "spent", overall=99.0, coding=100.0, status="spent", until=5),
                    row("a", "paid-off", overall=99.0, coding=100.0, status="paid_off", cost="priced", paid="off"))]
    models, _ = am.merge(groups, {})
    assert [m["k"] for m in models] == ["free-low", "paid-all", "paid-last", "paid-strong", "spent", "paid-off"], \
        "free usable, then paid through every lane, then paid as a last resort (each by coding rating), then after a reset, then paid-off"
    by = {m["k"]: m["p"][0] for m in models}
    assert "z" not in by["free-low"] and by["paid-all"]["z"] == 1 and by["paid-last"]["z"] == 2 and by["paid-strong"]["z"] == 2
    assert "z" not in by["spent"] and "z" not in by["paid-off"], "only an available chip is graded"
    mixed = am.chip_of(0, [row("a", "m", cost="priced", paid="last"), row("a", "m:free", cost="free")])
    assert "z" not in mixed, "one free row at the provider is enough: the chip is free-usable"
    one = am.merge([group("a", row("a", "x", cost="priced", paid="last")), group("b", row("b", "x", cost="priced", paid="all"))], {})[0][0]
    assert am.default_key(one)[0] == 1, "the better provider decides the model's tier"


def chain(alias, *rows, client=True, tools=False):
    """One lane of `ide_lanes` as `take_now` reads it: the rows of its models in the order the gateway falls back through them."""
    return {"alias": alias, "links": len(rows), "tools_required": tools, "client": client, "head": None, "chain": list(rows)}


def lead(provider, mid, coding, **kw):
    """A row a lane may take: rated, tool calls measured OK. It carries a link name, which the box must never show."""
    kw.setdefault("tools", "ok")
    return row(provider, mid, overall=coding, coding=coding, call_as=mid + "-fb9", **kw)


def test_take_now_names_the_lane_to_call_the_model_leading_it_now_and_the_next_ones():
    a_rows = [lead("a", "gone", 99, status="spent", until=5), lead("a", "unrated", 0), lead("a", "first", 70), lead("a", "second", 60),
              lead("a", "third", 50), lead("a", "fourth", 40), lead("a", "fifth", 30)]
    a_rows[1]["rating"].update(overall=None, coding=None)
    groups = [group("a", *a_rows)]
    got = am.take_now(groups, [chain("code", *a_rows, tools=True)])
    assert len(got) == 1 and got[0]["lane"] == "code" and got[0]["tools_required"] is True and got[0]["links"] == 7
    assert got[0]["now"]["id"] == "first" and got[0]["now"]["provider_name"] == "A" and got[0]["now"]["score"] == 70, \
        "the first of the lane's models the gateway can use: a spent one and an unrated one are passed over, however well rated"
    assert [m["id"] for m in got[0]["then"]] == ["second", "third", "fourth"], "at most TAKE_THEN models behind it, in the lane's own order"
    assert am.TAKE_THEN == 3
    assert "-fb" not in repr(got) and "alias" not in got[0]["now"] and "call_as" not in repr(got), "the lane is the name to call: no link name is ever handed out"


def test_take_now_keeps_the_filters_per_lane_tools_where_required_paid_where_allowed_and_one_row_per_model():
    rows = [lead("a", "claims", 90, tools="claimed"), lead("a", "fails", 90, tools="failing"), lead("a", "paid-off", 90, status="paid_off", cost="priced", paid="off"),
            lead("a", "refused", 90, status="refused"), lead("a", "held", 90, status="held", until=5),
            lead("a", "paid", 80, cost="priced", paid="last"), lead("a", "free", 70)]
    groups = [group("a", *rows)]
    got = am.take_now(groups, [chain("code", *rows, tools=True)])[0]
    assert [got["now"]["id"]] + [m["id"] for m in got["then"]] == ["paid", "free"], "a lane that requires tool calls takes only models measured OK, and only those the chip calls available"
    assert got["now"]["cost"]["paid"] == "last" and got["then"][0]["cost"]["paid"] is None, "the box marks a priced one with `$` from this"
    quick = am.take_now(groups, [chain("fast", *rows)])[0]
    assert [quick["now"]["id"]] + [m["id"] for m in quick["then"]] == ["claims", "paid", "free"], "a lane that does not require tools leaves out only one whose tool calls FAILED"
    twice = [lead("a", "same", 70, ident="one"), lead("b", "same:free", 70, ident="one"), lead("a", "other", 60)]
    got = am.take_now([group("a", twice[0], twice[2]), group("b", twice[1])], [chain("code", *twice, tools=True)])[0]
    assert got["now"]["id"] == "same" and [m["id"] for m in got["then"]] == ["other"], "one model through two links or two providers is one"
    assert am.take_now(groups, [chain("code", rows[1], rows[3], tools=True)]) == [] and am.take_now([], []) == [], "a lane with nothing usable now is not offered"


def test_take_now_offers_only_the_lanes_a_client_is_told_to_call_the_tool_lanes_and_the_better_leader_first():
    a = [lead("a", "slow", 50), lead("a", "mid", 60), lead("a", "top", 80), lead("a", "judge", 99)]
    groups = [group("a", *a)]
    lanes = [chain("review", a[3], client=False, tools=True), chain("fast", a[1]), chain("code", a[0], tools=True), chain("strong", a[2], tools=True)]
    assert [one["lane"] for one in am.take_now(groups, lanes)] == ["strong", "code", "fast"], \
        "a lane that is not a client's is left out, however well it is rated; tool lanes first, then the better model leading it"


def test_the_lanes_a_client_may_call_are_the_cores_role_data_else_the_one_list():
    assert am.client_lanes(None) == set(am.CLIENT_LANES) == {"interactive", "code", "strong", "reasoning", "fast"}
    assert am.client_lanes({"lanes": {"plan": {"shape": "loop"}}}) == set(am.CLIENT_LANES), "role data that says nothing of clients leaves the list"
    roles = {"version": 1, "lanes": {"code": {"client": "agent"}, "plan": {"client": "no"}, "solo": {"client": "quick"}, "odd": {}}}
    assert am.client_lanes(roles) == {"code", "solo"}, "once the core publishes the role it is the role: `no` is not a client lane"


def test_a_lanes_chain_is_head_then_its_links_in_order_and_client_lanes_come_first():
    config = ("model_list:\n- model_name: work-fb2\n  litellm_params:\n    model: acme/c\n- model_name: work\n  litellm_params:\n    model: acme/a\n"
              "- model_name: work-fb1\n  litellm_params:\n    model: acme/b\n- model_name: work-fb10\n  litellm_params:\n    model: acme/d\n"
              "- model_name: aside\n  litellm_params:\n    model: acme/a\n- model_name: aside-fb1\n  litellm_params:\n    model: acme/b\n"
              "- model_name: solo\n  litellm_params:\n    model: acme/a\nrouter_settings:\n  fallbacks: []\n")
    rows = {mid: lead("a", mid, 10) for mid in "abcd"}
    got = am.ide_lanes(pm.config_aliases(config), lambda e: ("a", e["route"].split("/")[1]), lambda p, mid: rows.get(mid), {"aside"}, {"work"})
    assert [one["alias"] for one in got] == ["work", "aside"], "the client lane first, though the other one requires tool calls"
    assert [r["id"] for r in got[0]["chain"]] == ["a", "b", "c", "d"] and got[0]["links"] == 4 and got[0]["client"] is True and got[1]["client"] is False
    assert got[0]["head"]["id"] == "a" and got[1]["tools_required"] is True
    public = am.public_lanes(got)
    assert all("chain" not in one for one in public) and public[0]["client"] is True, "the chain is internal: the answer carries the lane, not the rows"


def test_a_recent_refusal_the_gateway_recorded_for_a_route_is_read_from_its_own_files():
    now = 1_800_000_000
    day = lambda days: time.strftime("%Y-%m-%d %H:%M", time.gmtime(now - days * 86400))            # noqa: E731
    note = 'HTTP 403 {"error":{"message":"Free tier users do not have access to this model. Upgrade to paid credits","type":"x"}}'
    got = am.refusal_of({"tools_direct_note": note, "tools_direct_when": day(1)}, None, None, now)
    assert (got["http"], got["kind"], got["source"]) == (403, "entitlement", "verify") and got["at"] == (now - 86400) // 60 * 60
    assert "Free tier users do not have access" in got["why"] and "{" not in got["why"] and '"' not in got["why"], "the provider's own words, without the JSON scaffolding"
    assert am.refusal_of({"tools_direct_note": note, "tools_direct_when": day(8)}, None, None, now) is None, "older than a week: the route is tried again"
    assert am.refusal_of({"tools_direct_note": note, "when": day(2)}, None, None, now)["kind"] == "entitlement", "the row's own date when the attempt has none"
    for text, kind in (("HTTP 402 payment required", "payment"), ("HTTP 401 bad key", "auth"), ("HTTP 404 model not found", "gone"), ("HTTP 410 gone", "gone")):
        assert am.refusal_of({"tools_direct_note": text, "when": day(1)}, None, None, now)["kind"] == kind
    for text in ("HTTP 400 bad request", "HTTP 429 slow down", "HTTP 500 oops", "3/3", "unrouted: no gateway address", "", None):
        assert am.refusal_of({"tools_direct_note": text, "when": day(1)}, None, None, now) is None, text
    assert am.refusal_of({"big_error": "HTTP 403 nope", "when": day(1)}, None, None, now)["http"] == 403
    probe = {"ok": False, "error": "HTTP 403 not in your tier", "ts": now - 3600}
    assert am.refusal_of(None, None, probe, now)["source"] == "probe" and am.refusal_of(None, None, dict(probe, ts=now - 9 * 86400), now) is None
    assert am.refusal_of(None, None, dict(probe, ok=True), now) is None
    health = {"kinds_24h": {"entitlement": 2, "throttled": 5}, "ok_24h": 0}
    log = am.refusal_of(None, health, None, now, health_at=now - 60)
    assert (log["kind"], log["http"], log["source"]) == ("entitlement", None, "log"), "the log's own class: no status code, no text"
    assert am.refusal_of(None, {"kinds_24h": {"throttled": 9}, "ok_24h": 0}, None, now, health_at=now) is None, "a rate limit is not a refusal of access"
    assert am.refusal_of(None, dict(health, ok_24h=3), None, now, health_at=now) is None, "it answered since: cleared"
    assert am.refusal_of(None, health, None, now) is None, "no date for the log: not held against the route"
    # a later success clears it
    row_ = {"tools_direct_note": note, "tools_direct_when": day(2), "tools_ok": True, "tools_when": day(1)}
    assert am.refusal_of(row_, None, None, now) is None, "the gateway's own verdict came after the refusal"
    assert am.refusal_of(dict(row_, tools_when=day(3)), None, None, now) is not None, "...but not one that came before it"
    assert am.refusal_of({"tools_direct_note": note, "tools_direct_when": day(2), "tools_ok": False, "tools_when": day(1)}, None, None, now) is not None
    assert am.refusal_of(note, 5, [], now) is None and am.refusal_of(None, None, None, now) is None, "garbage in the files is no evidence"
    assert am.refusal_of({"tools_direct_note": note, "tools_direct_when": day(2)}, dict(health, ok_24h=1), None, now) is None, "answered through the gateway since"


def test_a_refused_route_is_refused_whatever_the_provider_settings_say():
    refusal = {"http": 403, "kind": "entitlement", "why": "Free tier users", "at": 5, "source": "verify"}
    for setting in ("off", "all", "last"):
        for joined in ({"id": "m", "free": True}, {"id": "m", "free": False}):
            prow = {"enabled": True, "lanes_setting": {"paid": {"value": setting}}}
            for spent in (None, {"until": 5000}):
                got = am.status_of(joined, None, prow, spent, {}, 1000, refusal)
                assert got["code"] == "refused" and got["reason"] == {"code": "route_refused", "vars": refusal}, (setting, joined, spent)
    assert am.status_of({"id": "m", "free": True}, None, {"enabled": True}, None, {}, 1000, None)["code"] == "available"
    chip = am.chip_of(0, [row("a", "m", status="refused", cost="free")])
    assert chip["s"] == "r" and "z" not in chip


def test_a_priced_model_is_usable_only_where_the_paid_lane_setting_allows_it_and_not_past_the_ceiling():
    status = lambda joined, setting="off", spent=None, **prow: am.status_of(                                    # noqa: E731
        joined, None, dict({"enabled": True, "lanes_setting": {"paid": {"value": setting}}}, **prow), spent, {}, 1000)["code"]
    priced, unknown, free, prepaid = {"id": "m", "free": False}, {"id": "m", "free": None}, {"id": "m", "free": True}, \
        {"id": "m", "free": False, "free_from": "prepaid"}
    for joined in (priced, unknown, prepaid):
        assert status(joined, "off") == "paid_off", "a priced model, one of unknown price (the lane policy counts it as priced) or a subscription's"
        for setting in ("all", "strong_last", "last"):
            assert status(joined, setting) == "available", "allowed in some lane, even only the last-chance one"
            assert status(joined, setting, spent={"until": 5000, "why": "daily money ceiling"}) == "spent", "past the ceiling: held until it is reset"
        assert status(joined, "off", spent={"until": 5000}) == "paid_off", "off: nothing returns by itself"
        assert status(dict(joined, unavailable=True), "all") == "refused" and status(dict(joined, unavailable=True), "off") == "refused"
    assert status(free, "off") == "available", "the paid setting says nothing of a free model"
    assert am.cost_of(priced, {"lanes_setting": {"paid": {"value": "last"}}})["paid"] == "last" and am.cost_of(free, {})["paid"] is None
    assert am.paid_setting({}) == "all" and am.paid_setting({"paid_on": False}) == "off", "a card with no setting is not blocked; the old flag is read"
    chip = am.chip_of(0, [row("a", "m", status="paid_off", cost="priced", call_as="x")])
    assert chip == {"p": 0, "s": "o", "c": "p", "t": "u", "w": 1, "a": 1} and "u" not in chip, "no return time: nothing returns by itself"


def test_what_a_popover_needs_is_in_the_detail_and_no_key_or_address_is():
    secret = "sk-canary-0123456789abcdef"
    hot = row("a", "vendor/m", ident="m", lanes=[("code", "head")], call_as="code", tools="ok", context=9000)
    hot["use"] = {"calls": 4, "limit": 10, "limit_from": "learned", "percent": 40.0, "shared": False, "resets_at": 99}
    hot["limits"]["rpm"] = 20
    models, detail = am.merge([group("a", hot)], {})
    one = detail["m"]["providers"][0]["rows"][0]
    assert set(one) == set(am.DETAIL_KEYS) and one["id"] == "vendor/m" and one["use"]["percent"] == 40.0 and one["lanes"] == [{"lane": "code", "pos": "head"}]
    assert one["alias"]["call_as"]["name"] == "code" and one["limits"]["rpm"] == 20 and one["tools"]["code"] == "ok" and one["status"]["code"] == "available"
    assert "ident" not in one and "rating" not in one, "the popover is about the model AT the provider; the identity stays on the server"
    assert secret not in repr((models, detail))

def test_a_use_is_counted_against_the_model_limit_else_its_capacity_else_the_providers():
    usage = {"day_capacity": 900, "percent": 3.0, "models": [{"model": "p/m-one", "calls": 5, "day_capacity": 50, "percent": 10.0}]}
    assert am.use_of(usage, "m-one", 20, 9)["limit_from"] == "learned" and am.use_of(usage, "m-one", 20, 9)["percent"] == 25.0
    assert am.use_of(usage, "m-one", None, 9)["limit_from"] == "capacity" and am.use_of(usage, "m-one", None, 9)["percent"] == 10.0
    other = am.use_of(usage, "m-two", None, 9)
    assert (other["calls"], other["limit"], other["shared"]) == (0, 900, True)
    assert am.use_of({"models": []}, "m-two", None, 9) is None and am.use_of(None, "m-one", 5, 9) is None


# ---------------------------------------------------------------- one provider, two ids of one model: the chip is the id that makes it usable


def test_the_chip_is_the_best_state_among_a_providers_ids_and_its_dollar_is_the_usable_ids():
    spent_paid = row("p", "m", ident="m", status="spent", until=900, cost="prepaid", tools="claimed")
    free_open = row("p", "m-free", ident="m", status="available", cost="free", call_as="x")
    chip = am.chip_of(0, [spent_paid, free_open])
    assert chip == {"p": 0, "s": "a", "c": "f", "t": "c", "w": 1, "a": 1, "n": 2}, "an available free id beats a spent priced one: ● and no $, and no return time of the spent one"
    free_spent = row("p", "m-free", status="spent", until=800, cost="free")
    priced_open = row("p", "m", status="available", cost="priced", paid="all")
    chip = am.chip_of(0, [free_spent, priced_open])
    assert chip["s"] == "a" and chip["c"] == "p" and chip["z"] == 1, "the free id is the one that waits: the chip is the priced id's, and shows its $"
    both_spent = am.chip_of(0, [free_spent, row("p", "m", status="spent", until=700, cost="priced")])
    assert both_spent["s"] == "s" and both_spent["u"] == 700 and both_spent["c"] == "f", "nothing is usable: the soonest return, and the cheaper of the ids that wait"
    one = am.merge([group("p", spent_paid, free_open)], {})[1]
    assert [r["id"] for r in one["m"]["providers"][0]["rows"]] == ["m", "m-free"] and [r["status"]["code"] for r in one["m"]["providers"][0]["rows"]] == ["spent", "available"], \
        "the popover lists each id with its own state"
    assert [r["cost"]["class"] for r in one["m"]["providers"][0]["rows"]] == ["prepaid", "free"]


def test_a_spent_window_holds_the_rows_its_scope_says_and_a_money_window_leaves_the_free_ones():
    priced, free = {"id": "m", "free": False}, {"id": "m-free", "free": True}
    prow = {"enabled": True, "lanes_setting": {"paid": {"value": "all"}}}

    def code(joined, scope):
        spent = {"until": 5000, "why": "x"}
        if scope:
            spent["scope"] = scope
        return am.status_of(joined, None, prow, spent, {}, 1000)["code"]

    assert (code(priced, "paid"), code(free, "paid")) == ("spent", "available"), "money: a call that costs nothing does not move it"
    assert (code(priced, "free"), code(free, "free")) == ("available", "spent"), "a free band holds the free rows only"
    assert (code(priced, None), code(free, None), code(priced, "all"), code(free, "all")) == ("spent",) * 4, "no scope said: the whole provider, as before"
    assert code(dict(free, free_from="prepaid", free=False), "paid") == "spent" and code({"id": "u", "free": None}, "paid") == "spent", "prepaid and unknown price are of the priced class"


def test_the_gateways_scope_of_a_spent_window_reaches_the_row_through_the_allowance_reading():
    from rigcore.panel import allowance
    now = 1000
    quota = {"spent": True, "spent_until": 5000, "spent_why": "x", "spent_scope": "paid", "billing": "flat"}
    assert allowance.reading(quota, now=now)["spent"] == {"until": 5000, "why": "x", "scope": "paid"}
    assert "scope" not in allowance.reading(dict(quota, spent_scope="all"), now=now)["spent"] and "scope" not in allowance.reading(dict(quota, spent_scope=None), now=now)["spent"]
    assert allowance.reading(dict(quota, spent_scope="free"), now=now)["spent"]["scope"] == "free"


def test_who_a_row_is_comes_from_the_catalogue_stamp_and_which_rating_it_answers_to_from_matched_by():
    stamped = {"identity": {"family": "step-5", "name": "step-5-preview"}, "matched_by": "id=step5", "matched_as": "exact"}
    assert am.ident_of(stamped, "vendor/Step-5-Preview") == {"k": "step-5", "name": "step-5-preview", "key": "step5", "kind": "key", "as": "exact"}
    assert am.ident_of(None, "Vendor/Step-5") == {"k": "vendor/step-5", "name": "vendor/step-5", "key": None, "kind": None, "as": None}, "no stamp: its own model, by its id"
    forms = {"id=kimi26": ("kimi26", "key"), "openrouter:hugging_face_id=qwen3.827b": ("qwen3.827b", "key"), "id~nemotron3ultra+550b-a55b": ("nemotron3ultra", "key"),
             "id:gpt-4o~gpt-4o": ("gpt-4o", "family"), "model-plan near key kimik2.7code": ("kimik2.7code", "key"),
             "model-plan quantization-variants: base beam1.0501ba23b": ("beam1.0501ba23b", "key"),
             "model-plan quantization-variants: lowest of beam1.0501ba23bfp8, beam1.0501ba23bnvfp4": ("beam1.0501ba23bfp8", "variants"),
             "id=gemini3.5flash (moving alias)": ("gemini3.5flash", "key"), "": (None, None), None: (None, None), "something nobody wrote": (None, None)}
    for text, want in forms.items():
        assert am.index_key(text) == want, text
    assert am.display_name(["b-x", "a-xy", "b-x", "a-xy"]) == "b-x" and am.display_name(["zz", "a"]) == "a" and am.display_name([]) == ""


def test_the_limits_a_chip_carries_are_those_its_own_429s_named_and_nothing_when_none_were():
    learned = row("p", "m", cost="free")
    learned["limits"] = {"rpm": 20, "rpd": None, "tpm": 90000, "learned": []}
    learned["limits_source"] = {"how": "429", "at": 1700000000.5, "why": None}
    assert am.chip_of(0, [learned])["m"] == {"rpm": 20, "tpm": 90000, "at": 1700000000.5, "how": "429"}
    assert "m" not in am.chip_of(0, [row("p", "m")]), "nothing measured: no figure is invented, the page says so in words"


# ---------------------------------------------------------------- the words of a limit nobody measured, in both languages


PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "devtools-stacks", "review-panel", "pages", "providers.html")


def test_the_unknown_limit_and_the_unmeasured_tools_are_said_in_ukrainian_and_in_english():
    text = open(PAGE, encoding="utf-8").read()
    assert re.findall(r'\blimUnknown: "([^"]*)"', text) == ["ліміт невідомий — не виміряно; шлюз вивчить його з першої відмови 429",
                                                           "limit unknown - not measured; the gateway learns it from the first 429"]
    assert re.findall(r'\bpopTools: "([^"]*)", popToolsNone: "([^"]*)"', text) == [("виклики інструментів", "не виміряно"), ("tool calls", "not measured")]
    for key in ("limSrcReg", "limSrcPolicy", "limSrc429At"):
        assert len(re.findall(r"\b%s: \"" % key, text)) == 2, "%s is worded in both languages" % key
    assert all("{date}" in found for found in re.findall(r'\blimSrc429At: "([^"]*)"', text)), "the day it was learned"
    assert "mNoLimits" not in text and "mLimSrc429:" not in text, "what the new words replace is gone"


def test_the_take_now_and_link_words_are_in_both_languages_and_the_box_has_no_link_name_to_call():
    text = open(PAGE, encoding="utf-8").read()
    for key in ("takeLeads", "takeThen", "takeNone", "takeSub", "akLinkOf", "laneNotIde"):
        assert len(re.findall(r"\b%s: \"" % key, text)) == 2, "%s is worded in both languages" % key
    assert all("{lane}" in found for found in re.findall(r'\bakLinkOf: "([^"]*)"', text)), "a link is labelled with its lane: the one to call instead"
    assert all("{list}" in found for found in re.findall(r'\btakeThen: "([^"]*)"', text))
    assert "viaLane" not in text and "ak_link" not in text, "what the lane-first box and the labelled link replace is gone"
    box = text[text.index("const allmTake"):text.index("const allmLaneRow")]
    assert "call_as" not in box and "alias" not in box, "the box draws lanes and models: no name of a link"
