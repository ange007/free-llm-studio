"""`rigcore.panel.allmodels` and `models.config_aliases`: the rules behind the `/providers` models table, over plain dicts.

The fixtures name no real provider or model: a config of invented aliases, a lane with fallback links, a name of its own, a lane whose head is a
group of two deployments, a link whose lane is not there. What is held: the kind of each name comes from the shape of the chains alone; the name a
client is handed is an own name first, then a link, then a lane; a tool-call verdict through the gateway outranks the others; a request's
filters drop unknown values and never raise.
"""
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
    assert view["call_as"] == {"name": "work-fb1", "kind": "link"}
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


def test_a_requests_filters_drop_what_they_do_not_know():
    assert am.params_of({})["limit"] == am.CHUNK and am.params_of({})["sort"] == "rating" and am.params_of({})["provider"] == []
    got = am.params_of({"provider": ["a,b", "c"], "cost": ["free,bogus"], "available": ["1"], "tools": "true", "alias": "no", "min_rating": ["x"],
                        "sort": ["speed"], "limit": ["1000"], "offset": ["-5"]})
    assert got["provider"] == ["a", "b", "c"] and got["cost"] == ["free"] and got["available"] and got["tools"] and not got["alias"]
    assert got["min_rating"] is None and got["sort"] == "rating" and got["limit"] == am.CHUNK_MAX and got["offset"] == 0
    assert am.params_of({"min_rating": "62.5"})["min_rating"] == 62.5


def test_a_use_is_counted_against_the_model_limit_else_its_capacity_else_the_providers():
    usage = {"day_capacity": 900, "percent": 3.0, "models": [{"model": "p/m-one", "calls": 5, "day_capacity": 50, "percent": 10.0}]}
    assert am.use_of(usage, "m-one", 20, 9)["limit_from"] == "learned" and am.use_of(usage, "m-one", 20, 9)["percent"] == 25.0
    assert am.use_of(usage, "m-one", None, 9)["limit_from"] == "capacity" and am.use_of(usage, "m-one", None, 9)["percent"] == 10.0
    other = am.use_of(usage, "m-two", None, 9)
    assert (other["calls"], other["limit"], other["shared"]) == (0, 900, True)
    assert am.use_of({"models": []}, "m-two", None, 9) is None and am.use_of(None, "m-one", 5, 9) is None
