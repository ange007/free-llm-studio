"""`model-outcomes`: per lane and per ROUTE, the evidence `model-plan` reads (docs/plans/PLAN-code-lane-by-coding-evidence.md).

A room rotated off a lane by failed rounds (`model_switches`) is a failure of that lane's routes even when it merged on the next lane;
a switch that did not take and an outage switch move nothing; a gateway outage is nobody's outcome; a model's merged tokens are its own.
"""
import conftest


def _goal(merged=False, **extra):
    row = {"merged": merged, "outcome": None, "escalated": False, "review_rounds": 0, "review_verdict": None,
           "review_rounds_history": [], "auto_fix_rounds": 0, "branch": "b", "test_line": None, "test_green": None,
           "projects": ["demo"], "task": None}
    row.update(extra)
    return row


def _routes_room(routes):
    """A usage entry whose calls are {lane: {route: calls}}, with the per-model view derived from it."""
    models = {}
    for lane, served in routes.items():
        for route, calls in served.items():
            models[route] = {"alias": lane, "calls": calls, "tok": calls * 1000}
    return {"calls": sum(n for s in routes.values() for n in s.values()), "tok_in": 0, "tok_out": 0,
            "models": models, "routes": routes}


def test_a_merged_room_credits_the_route_that_did_the_lanes_work(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    usage = {"aaaaaaaa": _routes_room({"code": {"nvidia_nim/m1": 8, "openrouter/m1:free": 2}})}
    out = module.build({"aaaaaaaa": _goal(merged=True)}, usage, 30, check_infra=False)["lane_routes"]["code"]
    assert out["nvidia_nim/m1"]["merged_rooms"] == 1 and out["openrouter/m1:free"]["merged_rooms"] == 0
    assert round(out["nvidia_nim/m1"]["merged"], 2) == 0.8 and round(out["openrouter/m1:free"]["n"], 2) == 0.2   # keyed by route, split by calls


def test_a_room_rotated_off_code_and_merged_on_strong_is_a_failure_of_the_code_routes(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    usage = {"bbbbbbbb": _routes_room({"code": {"nvidia_nim/m1": 5}, "strong": {"nvidia_nim/big": 3}})}
    goal = _goal(merged=True, model_switches=[{"from": "code", "to": "strong", "failed_rounds": 2, "why": "x"}])
    out = module.build({"bbbbbbbb": goal}, usage, 30, check_infra=False)["lane_routes"]
    assert out["code"]["nvidia_nim/m1"]["merged_rooms"] == 0 and out["code"]["nvidia_nim/m1"]["left_rooms"] == 1
    assert out["code"]["nvidia_nim/m1"]["merged"] == 0
    assert out["strong"]["nvidia_nim/big"]["merged_rooms"] == 1


def test_a_switch_that_did_not_take_or_an_outage_switch_is_not_a_failure_and_infra_is_nobodys(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    usage = {"cccccccc": _routes_room({"code": {"p/m": 4}}), "dddddddd": _routes_room({"code": {"p/m": 4}})}
    one = _goal(merged=True, model_switches=[{"from": "code", "to": "strong", "failed": True},
                                              {"from": "code", "to": "plan", "kind": "outage"}])
    out = module.build({"cccccccc": one}, usage, 30, check_infra=False)
    assert out["lane_routes"]["code"]["p/m"]["merged_rooms"] == 1 and out["lane_routes"]["code"]["p/m"]["left_rooms"] == 0

    class FakeInfra:
        @staticmethod
        def infra_fault(cid):
            return (cid == "dddddddd"), "x"

    module.infra_fault = FakeInfra
    out = module.build({"dddddddd": _goal(review_rounds=1, test_line="Tests: 1 failed")}, usage, 30, check_infra=True)
    assert out["lane_routes"] == {}


def test_the_spend_entry_carries_routes_and_each_models_own_tokens_and_merged_tokens_are_not_the_rooms(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    module.spend_deployment = lambda r: r["served"]
    module.spend_time = lambda r: 1.0
    rows = [{"served": "p/a", "group": "code", "in": 900, "out": 100, "ok": True},
            {"served": "p/b", "group": "code-fb1", "in": 90, "out": 10, "ok": True}]
    entry = module.usage_entry_from_spend(rows)
    assert entry["routes"] == {"code": {"p/a": 1, "p/b": 1}}
    assert entry["models"]["p/a"]["tok"] == 1000 and entry["models"]["p/b"]["tok"] == 100
    entry["models"]["p/a"]["calls"] = 9                                      # p/a is the primary model of the room
    out = module.build({"eeeeeeee": _goal(merged=True)}, {"eeeeeeee": entry}, 30, check_infra=False)
    assert out["models"]["p/a"]["merged_tokens_median"] == 1000.0          # its own tokens, not the room's 1100


def test_a_room_that_may_still_be_working_is_no_failure_of_its_routes_yet(tmp_path):
    """Not merged and called a model inside SETTLE_HOURS: counted for no route (`settling_rooms`); a merged room counts at once, and an old one is a failure."""
    module = conftest.load_model_outcomes(tmp_path)
    now = 1_800_000_000.0

    def room(age_s):
        entry = _routes_room({"code": {"p/m": 4}})
        entry["last_call"] = now - age_s
        return entry

    rows = {"aaaaaaaa": _goal(), "bbbbbbbb": _goal(merged=True), "cccccccc": _goal(), "dddddddd": _goal()}
    usage = {"aaaaaaaa": room(3600), "bbbbbbbb": room(60), "cccccccc": room(7 * 3600), "dddddddd": _routes_room({"code": {"p/m": 4}})}
    out = module.build(rows, usage, 30, check_infra=False, now=now)
    cell = out["lane_routes"]["code"]["p/m"]
    assert (cell["rooms"], cell["merged_rooms"]) == (3, 1)           # the merged one, the old unmerged one, and the one with no call time on record
    assert out["settling_rooms"] == 1


def test_a_call_is_filed_under_the_deployment_its_address_proves_not_the_route_string(tmp_path):
    """C10 (core tests/store-keys-identity.py reads it): two providers serving one route string are two keys (`provider_map.store_key`), so the
    planner never credits one provider with the other one's rooms; a call no address proves keeps the route as written (never a guess)."""
    import provider_map
    module = conftest.load_model_outcomes(tmp_path)
    module.spend_deployment = lambda r: r["served"]
    module.spend_time = lambda r: 1.0
    route = provider_map.route_prefix("hetzner") + "Qwen/Qwen3.8-27B"
    keys = [provider_map.store_key({"model": route, "api_base": provider_map.base_of(name)}) for name in ("hetzner", "modelscope")]
    assert None not in keys and keys[0] != keys[1], keys
    rows = [{"served": route, "key": keys[0], "group": "code", "in": 1, "out": 1, "ok": True},      # room-failures' spend row carries the key
            {"served": route, "key": keys[1], "group": "code-fb1", "in": 1, "out": 1, "ok": True},
            {"served": "p/x", "key": "", "group": "code", "in": 1, "out": 1, "ok": True}]
    assert module.usage_entry_from_spend(rows)["routes"] == {"code": {keys[0]: 1, keys[1]: 1, "p/x": 1}}


def test_lane_starts_counts_a_room_for_the_route_it_started_on_and_counts_deleted_rooms(tmp_path):
    """rig-model-2026-11-05: `lane_routes` credits the route that did most of the lane's work and reads no deleted room, so a link whose rooms fell
    back or were deleted looked best. `lane_starts` counts each settled room for the route of its FIRST answered call on the lane, `.gone` rooms
    included, with the same `won` rule; `lane_routes` keeps its meaning."""
    module = conftest.load_model_outcomes(tmp_path)
    module.spend_deployment = lambda r: r["served"]
    times = {"t1": 1.0, "t2": 2.0, "t3": 3.0, "t4": 4.0}
    module.spend_time = lambda r: times.get(r.get("t"))
    # started on p/start (a failed first call served nothing), then fell back to p/fall for most of the lane's work
    fell = module.usage_entry_from_spend([
        {"served": "p/fall", "group": "code-fb1", "in": 1, "out": 1, "ok": True, "t": "t3"},
        {"served": "p/start", "group": "code", "in": 1, "out": 1, "ok": False, "t": "t1"},
        {"served": "p/start", "group": "code", "in": 1, "out": 1, "ok": True, "t": "t2"},
        {"served": "p/fall", "group": "code-fb1", "in": 1, "out": 1, "ok": True, "t": "t4"}])
    assert fell["first_routes"] == {"code": "p/start"} and fell["routes"]["code"] == {"p/start": 1, "p/fall": 2}
    gone = module.usage_entry_from_spend([{"served": "p/start", "group": "code", "in": 1, "out": 1, "ok": True, "t": "t1"}])
    usage = {"aaaaaaaa": fell, "bbbbbbbb": gone}
    out = module.build({"aaaaaaaa": _goal(merged=True)}, usage, 30, check_infra=False, gone={"bbbbbbbb": _goal(branch="")})
    assert out["lane_starts"] == {"code": {"p/start": {"rooms": 2, "merged_rooms": 1}}}
    assert out["lane_routes"]["code"]["p/fall"]["rooms"] == 1 and "bbbbbbbb" not in str(out["lane_routes"]), "lane_routes as before: no deleted room"


def test_a_rotated_off_or_settling_room_is_no_start_win_and_a_settling_one_no_start_at_all(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    rotated = _goal(merged=True, model_switches=[{"from": "code", "to": "strong"}])
    usage = {"cccccccc": dict(_routes_room({"code": {"p/a": 3}}), first_routes={"code": "p/a"}),
             "dddddddd": dict(_routes_room({"code": {"p/a": 3}}), first_routes={"code": "p/a"}, last_call=999.0)}
    out = module.build({"cccccccc": rotated}, usage, 30, check_infra=False, now=1000.0, gone={"dddddddd": _goal()})
    assert out["lane_starts"] == {"code": {"p/a": {"rooms": 1, "merged_rooms": 0}}}, "rotated off code: no win there; still working: not counted"
