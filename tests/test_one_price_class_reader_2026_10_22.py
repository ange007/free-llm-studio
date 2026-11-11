"""One rig reader of a price class (audit F2, 2026-10-22): whether a deployment, a lane or a profile may cost money is the planner's word stamped on each
gateway row (`model_info.price_class`: free | included | priced | unknown, `model_info.free`), read in ONE place (`rigcore.common.ladder.deployment_class`) -
never the name of a provider or of a lane. Unknown counts as money; an included row (a subscription's purse) is not free for a money rule; a lane is free
only when every deployment it can reach is.
"""
import importlib

import conftest
import pytest

import test_scout as ts


def _mod(name):
    return importlib.import_module(name)


@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    """A worker that ran a host-script test first holds the INSTALLED rigcore in `sys.modules` (a stale one on CT 109): every test here starts from this checkout's."""
    ts._fresh()


def _data(*rows):
    return {"data": [{"model_name": alias, "litellm_params": {"model": model}, "model_info": info} for alias, model, info in rows]}


ROWS = [
    ("dear", "zeta/big-model", {"price_class": "priced", "input_cost_per_token": 0.000003}),    # a provider no code has ever named
    ("dear-fb1", "yotta/other", {"price_class": "priced"}),
    ("ofree", "openrouter/vendor/model:free", {"price_class": "free", "free": True}),
    ("oalias", "openrouter/openrouter/free", {"price_class": "free", "free": True}),             # stamped free, no `:free` in the name
    ("sub", "openai/qwen3.8-max", {"price_class": "included"}),                                  # a subscription's row, written at zero cost
    ("mixed", "p/a", {"price_class": "free", "free": True}),
    ("mixed-fb1", "p/b", {"price_class": "included"}),
    ("mystery", "q/c", {}),                                                                      # no word at all
    ("zero", "q/d", {"input_cost_per_token": 0, "output_cost_per_token": 0}),                  # zero costs prove nothing
    ("mistral-free", "mistral/free-one", {"price_class": "free", "free": True}),
    ("old", "p/old", {"free": True}),                                                            # written before the stamp: the free word
]


@pytest.fixture
def rows(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    gw = _mod("rigcore.gateway")

    class Answer:
        def json(self):
            return _data(*ROWS)
    monkeypatch.setattr(gw.requests, "get", lambda *a, **k: Answer())
    return {r["alias"]: r for r in gw.litellm_tiers("http://gateway", "k")}


def test_a_priced_row_of_a_provider_no_code_names_reads_paid(rows):
    assert rows["dear"]["price_class"] == "priced" and rows["dear"]["costs"] is True and rows["dear"]["free"] is False
    assert rows["dear-fb1"]["costs"] is True


def test_a_free_stamp_reads_free_whatever_the_provider_or_the_model_id_says(rows):
    for alias in ("ofree", "oalias", "mistral-free", "old"):
        assert rows[alias]["free"] is True and rows[alias]["costs"] is False, alias
    assert rows["oalias"]["price_class"] == "free" and rows["old"]["price_class"] == "free"


def test_an_included_row_is_not_free_for_a_money_rule(rows):
    ladder = _mod("rigcore.common.ladder")
    assert rows["sub"]["price_class"] == "included" and rows["sub"]["free"] is False and rows["sub"]["costs"] is True
    assert not ladder.deployment_is_free({"price_class": "included", "input_cost_per_token": 0, "output_cost_per_token": 0})
    assert not ladder.deployment_is_free({"price_class": "included", "free": True}), "the stamp is the word"


def test_unknown_reads_paid_and_zero_costs_alone_do_not_make_a_row_free(rows):
    assert rows["mystery"]["price_class"] == "unknown" and rows["mystery"]["costs"] is True and rows["mystery"]["free"] is False
    assert rows["zero"]["price_class"] == "unknown" and rows["zero"]["costs"] is True and rows["zero"]["free"] is False


def test_a_lane_is_free_only_when_every_deployment_it_reaches_is(rows):
    ladder = _mod("rigcore.common.ladder")
    listed = list(rows.values())
    assert ladder.lane_is_free(listed, "ofree") and ladder.lane_is_free(listed, "mistral-free")
    assert not ladder.lane_is_free(listed, "dear") and not ladder.lane_is_free(listed, "sub") and not ladder.lane_is_free(listed, "mystery")
    assert not ladder.lane_is_free(listed, "mixed"), "a free head over an included fallback is a lane that can fall through to the purse"
    assert not ladder.lane_is_free(listed, "mixed-fb1") and not ladder.lane_is_free(listed, "nope")


def test_the_reader_takes_a_stamp_before_a_flag_and_a_price_before_a_flag():
    ladder = _mod("rigcore.common.ladder")
    cls = ladder.deployment_class
    assert [cls({"price_class": c}) for c in ("free", "included", "priced", "unknown")] == ["free", "included", "priced", "unknown"]
    assert cls({"price_class": "metered", "free": True}) == "free", "a stamp that is not one of the four is no stamp"
    assert cls({"free": True, "output_cost_per_token": 0.000002}) == "priced" and cls({"input_cost_per_token": 1e-7}) == "priced"
    assert cls(None) == "unknown" and cls({}) == "unknown" and cls({"free": "yes"}) == "unknown" and cls({"price_class": ["free"]}) == "unknown"
    assert ladder.row_class({"alias": "x", "free": True}) == "free" and ladder.row_class({"alias": "x", "free": True, "costs": True}) == "unknown"
    assert ladder.row_class({"alias": "x", "price_class": "included", "free": True}) == "included" and ladder.row_class(None) == "unknown"


ROUTER = """model_list:
  - model_name: dear
    litellm_params: {model: "zeta/big", input_cost_per_token: 0, output_cost_per_token: 0}
    model_info: {price_class: priced}
  - model_name: sub
    litellm_params: {model: "openai/qwen", input_cost_per_token: 0, output_cost_per_token: 0}
    model_info: {price_class: included}
  - model_name: zero
    litellm_params: {model: "q/d", input_cost_per_token: 0, output_cost_per_token: 0}
  - model_name: ofree
    litellm_params: {model: "openrouter/openrouter/free", input_cost_per_token: 0, output_cost_per_token: 0}
    model_info: {price_class: free, free: true}
  - model_name: mixed
    litellm_params: {model: "p/a"}
    model_info: {price_class: free}
  - model_name: mixed-fb1
    litellm_params: {model: "p/b"}
    model_info: {price_class: included}
router_settings:
  fallbacks:
    - mixed: [mixed-fb1]
"""


def test_the_router_config_reads_the_same_class(tmp_path, monkeypatch):
    ts._ad(tmp_path)
    lr = _mod("rigcore.dispatcher.laneread")
    path = tmp_path / "config.yaml"
    path.write_text(ROUTER, encoding="utf-8")
    monkeypatch.setattr(lr._knobs, "ROUTER_CONFIG", str(path))
    assert lr.router_lane_is_free("ofree")[0] is True
    for lane in ("dear", "sub", "zero", "mixed"):
        assert lr.router_lane_is_free(lane)[0] is False, lane
    assert "p/b" in lr.router_lane_is_free("mixed")[1]


def test_the_money_guards_read_the_row_the_class_made(rows):
    ladder = _mod("rigcore.common.ladder")
    listed = [r for r in rows.values()]
    paid = {str(r["alias"]) for r in listed if r.get("costs")}
    served = {str(r["alias"]) for r in listed}
    # the heir: a lane of a priced, included or unknown row is not inherited; a free-stamped one is
    assert ladder.heir_lane("litellm_proxy/dear", served, paid, "") != "dear"
    assert ladder.heir_lane("litellm_proxy/sub", served, paid, "") != "sub"
    assert ladder.heir_lane("litellm_proxy/oalias", served, paid, "") == "oalias"
    # the reviewer: the head of a lane that is not free is paid
    ind = _mod("rigcore.review.independence")
    assert ind._paid(listed, "dear") and ind._paid(listed, "sub") and ind._paid(listed, "mystery")
    assert not ind._paid(listed, "ofree") and not ind._paid(listed, "oalias")


def test_telegram_lists_as_paid_the_profiles_whose_lane_is_not_free(rows):
    cs = _mod("rigcore.telegram.commands_settings")
    listed = list(rows.values())
    profiles = [{"name": n, "model": "m"} for n in ("dear", "dear-fb1", "ofree", "sub", "mixed", "unlisted", "oalias")]
    assert [p["name"] for p in cs.paid_profiles(profiles, listed)] == ["dear", "dear-fb1", "sub", "mixed"]
    assert cs.paid_profiles(profiles, []) == [], "no answer from the gateway says nothing about price"
    assert not hasattr(cs, "TIER_PAID"), "a list of lane names is not a price"
