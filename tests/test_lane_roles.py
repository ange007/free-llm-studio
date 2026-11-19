"""Stable lanes S3 (docs/research/2026-10-11-stable-lanes-and-wave-2.md, section 2.1): what each lane is FOR is one table keyed by
role (`lane_roles.py`), read by one function (`role_of`), and the `code` lane's head is the fastest measured route within the margin of
the best rating (owner, 2026-10-11).

  * the shipped table says what the deleted constants said (AGENT_LANES, AGENT_TIERS, STATIC_CHAT_TIERS, QUALITY_STRICT_TIERS,
    PAID_BY_DESIGN_LANES, FLOOR_QUANTILE, EVIDENCE_LANES, LONG_BOUND_LANES, RELAX_FIRST, DEFAULT_CATEGORY) and what the live policy's five
    lane lists say, so a plan on recorded inputs is the same before and after;
  * a legacy policy list still decides its field for every lane, exactly as it did; the policy's `roles:` block overrides a field and a
    typo in it is ignored;
  * the rank rule and its tie rule, and the head hold that goes with it (`clearly_faster`);
  * no provider or model name in a string literal of the code S3 touched.
"""
import ast
import importlib.machinery
import importlib.util
import json
import os
import sys

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR
LOOP = ("code", "plan", "review", "reasoning", "strong")


@pytest.fixture
def roles():
    if LITELLM not in sys.path:
        sys.path.insert(0, LITELLM)
    loader = importlib.machinery.SourceFileLoader("t_lane_roles", os.path.join(LITELLM, "lane_roles.py"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


# What the live policy on 104 held on 2026-10-11 for the five lane lists the table replaces.
LIVE_LISTS = {
    "paid_tiers": ["plan", "review", "plan-paid"],
    "paid_fallback_only": ["code", "reasoning", "review", "review-static", "arbiter"],
    "require_tool_calls": ["code", "review", "reasoning", "plan", "strong"],
    "smart_first_tiers": ["code", "plan", "strong", "review", "reasoning", "review-static", "arbiter"],
    "volume_reserve": {"tiers": ["code", "review", "reasoning"], "min_capacity": 5000},
}


def test_the_shipped_table_says_what_the_deleted_constants_said(roles):
    def where(field, value=True):           # the shipped lanes; the `-free` variants core fa781282 derives for external agents are checked apart
        return {lane for lane in roles.lanes_where({}, field, value) if not roles.is_variant(lane, {})}
    loop = roles.lanes_where({}, "shape", "loop")
    assert [lane for lane in loop if not roles.is_variant(lane, {})] == list(LOOP) + ["interactive", "vision"], \
        "AGENT_LANES, in its order (a config written per lane keeps its order), since 2026-10-25 the interactive lane and since core fa781282 the opt-in vision lane, which a room never runs on"
    assert {lane for lane in loop if roles.is_variant(lane, {})} == {lane + "-free" for lane in LOOP + ("vision",)}, "every external loop lane has its -free variant"
    assert where("shape", "decisive") == {"lead", "plan-paid", "review-static", "arbiter", "last-chance"}, "DECISIVE_LANES"
    assert where("steps") == {"code", "review", "reasoning", "plan", "plan-paid", "strong", "last-chance", "vision"}, "AGENT_TIERS (and the opt-in vision loop lane, core fa781282)"
    assert where("tools", False) == where("few_calls") == {"review-static", "arbiter"}, "STATIC_CHAT_TIERS / SINGLE_SHOT_LANES"
    assert where("strict_rating") == {"arbiter"} and where("paid_by_design") == {"plan-paid", "last-chance"}
    assert {lane: roles.role_of(lane)["floor_q"] for lane in roles.ROLES if roles.role_of(lane)["floor_q"] is not None} == \
        {"code": 0.25, "review": 0.5, "reasoning": 0.5, "interactive": 0.5}, "FLOOR_QUANTILE (and the interactive lane's own, 2026-10-25)"
    assert where("evidence") == {"code"} and where("relax_first", "quality") == {"code"}
    assert {lane for lane in roles.ROLES if roles.role_of(lane)["head_p95_max"] is not None} == \
        {"strong", "review", "reasoning", "plan", "lead", "arbiter", "review-static", "plan-paid"}, "LONG_BOUND_LANES (strong, review, reasoning) and, since 2026-10-22, the lanes of few calls"
    assert {lane: roles.role_of(lane)["category"] for lane in ("plan", "review", "code", "reasoning", "strong", "fast", "bulk",
                                                               "review-static", "arbiter", "unknown-lane")} == {
        "plan": "reasoning", "review": "overall", "code": "coding", "reasoning": "overall", "strong": "agentic", "fast": "overall",
        "bulk": "overall", "review-static": "coding", "arbiter": "reasoning", "unknown-lane": "overall"}, "DEFAULT_CATEGORY"


def test_the_shipped_table_and_the_live_lists_agree_so_the_lists_can_go(roles):
    for field in ("tools", "smart_first", "volume_reserve", "paid"):
        for lane in set(roles.ROLES) | {"vision"}:
            assert roles.role_of(lane, LIVE_LISTS)[field] == roles.role_of(lane, {})[field], (field, lane)


def test_a_legacy_list_decides_its_field_for_every_lane_exactly_as_it_did(roles):
    pol = {"require_tool_calls": ["code", "vision"], "smart_first_tiers": [], "paid_tiers": ["plan"], "paid_fallback_only": ["code"],
           "volume_reserve": {"tiers": ["plan"]}}
    assert roles.role_of("code", pol)["tools"] is True and roles.role_of("review", pol)["tools"] is None
    assert roles.role_of("arbiter", pol)["tools"] is False, "a lane where tools are optional stays so"
    assert roles.role_of("vision", pol)["tools"] is True and "vision" in roles.table(pol), "a lane the list names exists"
    assert not any(spec["smart_first"] for lane, spec in roles.table(pol).items() if not roles.is_variant(lane, pol) and lane not in roles.AFTER_LEGACY), \
        "a legacy list decides for the lanes it was written about; a derived variant and a lane added after the lists (vision, core fa781282) take no legacy key"
    assert roles.role_of("plan", pol)["volume_reserve"] and not roles.role_of("code", pol)["volume_reserve"]
    assert [roles.role_of(lane, pol)["paid"] for lane in ("code", "plan", "review", "fast", "last-chance")] == \
        ["tail", "any", "no", "no", "any"], "a paid-by-design lane is never closed to paid"
    open_all = {"paid_tiers": [], "paid_fallback_only": ["review"]}
    assert [roles.role_of(lane, open_all)["paid"] for lane in ("code", "review")] == ["any", "tail"], "an empty paid_tiers restricted no lane"


def test_the_policy_roles_block_overrides_a_field_and_a_typo_is_ignored(roles):
    pol = {"roles": {"code": {"floor_q": 0.3, "rank": ["quality", "speed"], "shape": "sometimes", "nonsense": 1},
                     "vision": {"shape": "loop", "tools": True}}, "require_tool_calls": ["code"]}
    code = roles.role_of("code", pol)
    assert code["floor_q"] == 0.3 and tuple(code["rank"]) == ("quality", "speed") and code["shape"] == "loop" and "nonsense" not in code
    assert roles.role_of("vision", pol)["shape"] == "loop" and "vision" in roles.lanes_where(pol, "shape", "loop")
    assert roles.role_of("vision", pol)["tools"] is True, "the roles block wins over the legacy list"


# ------------------------------------------------------------------ the rank rule

def _rated(mid, rating, p95=None):
    return {"provider": "acme", "id": mid, "quality": rating, "categories": {"coding": rating}, "_p95": p95}


@pytest.fixture
def plan(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    monkeypatch.setattr(module, "head_blocked", lambda *a, **k: False)
    monkeypatch.setattr(module, "lead_penalty", lambda *a, **k: 0)
    monkeypatch.setattr(sys.modules["modelplan.ordering"], "tail_of", lambda *a, **k: 0)
    monkeypatch.setattr(module, "latency_record", lambda r: {"n": 50, "p95": r["_p95"]} if r.get("_p95") is not None else None)
    return module


def test_code_is_led_by_the_fastest_measured_route_within_the_margin_of_the_best(plan):
    best, quick, quicker_out, unmeasured = _rated("a", 80, 50.0), _rated("b", 77, 20.0), _rated("c", 74, 5.0), _rated("d", 79)
    pol = {"tiers": {"code": {}, "review": {}}}
    order = [r["id"] for r in plan.head_order("code", [best, quick, quicker_out, unmeasured], pol)]
    assert order == ["b", "a", "d"], "within 5 points: fastest p95 first, the unmeasured after every measured one; 6 points under is out"
    tie = [r["id"] for r in plan.head_order("code", [_rated("x", 76, 30.0), _rated("y", 79, 30.0)], pol)]
    assert tie == ["y", "x"], "the same p95: the higher rating"
    review = [r["id"] for r in plan.head_order("review", [dict(best, categories={}), dict(quick, categories={}),
                                                          dict(unmeasured, categories={})], pol)]
    assert review == ["a", "d", "b"], "review ranks quality first: speed only through the latency bucket"


def test_a_live_code_head_gives_way_only_to_a_clearly_faster_one_rated_within_the_margin(plan):
    rules = plan.plan_gate.policy({})
    pol, tier = {"tiers": {"code": {}}}, {}
    head = _rated("head", 80, 50.0)
    assert "p95 20 s against 50 s" in plan.clearly_faster(_rated("new", 77, 20.0), head, "code", tier, pol, rules)
    assert plan.clearly_faster(_rated("new", 77, 45.0), head, "code", tier, pol, rules) == "", "10% faster is noise"
    assert plan.clearly_faster(_rated("new", 74, 5.0), head, "code", tier, pol, rules) == "", "6 points weaker is not within the margin"
    assert plan.clearly_faster(_rated("new", 79), head, "code", tier, pol, rules) == "", "an unmeasured tail is not faster"
    assert plan.clearly_faster(_rated("new", 79, 5.0), head, "review", tier, pol, rules) == "", "only a lane that ranks speed first"
    assert plan.plan_gate.policy({"stability": {"speed_margin": 0.5}})["speed_margin"] == 0.5


def test_the_planner_holds_no_lane_constant_of_its_own():
    source = conftest.model_plan_source()                                   # the launcher and every module of the package
    for name in ("AGENT_LANES", "AGENT_TIERS", "STATIC_CHAT_TIERS", "SINGLE_SHOT_LANES", "CAPABILITY_LANES", "DECISIVE_LANES",
                 "PAID_BY_DESIGN_LANES", "QUALITY_STRICT_TIERS", "FLOOR_QUANTILE", "EVIDENCE_LANES", "LONG_BOUND_LANES", "RELAX_FIRST",
                 "DEFAULT_CATEGORY"):
        assert name not in source, name
    for key in ("require_tool_calls", "smart_first_tiers", "paid_tiers", "paid_fallback_only"):
        assert 'pol.get("%s")' % key not in source and "(pol or {}).get(\"%s\")" % key not in source, key
    for script in ("chain-audit", "rig-health", "quota-watch", "policy-drift"):
        text = open(conftest.gateway_file(script), encoding="utf-8").read()
        assert "lane_roles.lanes_where(" in text, script


# ------------------------------------------------------------------ no names in the code S3 touched

TOUCHED = {
    "lane_roles.py": None, "plan_gate.py": None, "lane_policy.py": None,
    "model-plan": {"role", "is_loop", "needs_tools", "paid_tail", "head_order", "read_p95", "p95_rank", "clearly_faster", "hold_head",
                   "lane_pool", "resolve_lane_rules", "relax_first", "lane_head_bound", "head_blocked", "is_room_lane", "wrong_modality",
                   "no_free_head", "smart_first", "lead_penalty", "lead_reasons", "volume_reserve", "capability_barred",
                   "single_shot_order", "quality_order", "below_floor_head", "weighted_score", "rating_of", "published_rating"},
    "provider-state": {"policy_doc", "paid_map", "recommended"},
    "provider-apply": {"recommend_lanes"},
    "quota-watch": {"step_lanes"},
}


def _names():
    registry = json.load(open(os.path.join(LITELLM, "providers-registry.json"), encoding="utf-8"))
    providers = set()
    for entry in registry.get("providers") or []:
        providers |= {str(entry.get(k) or "") for k in ("id", "allowance")} | {str(entry.get("prefix") or "").rstrip("/")}
    catalogue = json.load(open(os.path.join(conftest.RIG_GATEWAY_DIR, "model-catalog.json"), encoding="utf-8"))
    models = {str(m.get("id")) for rows in (catalogue.get("models") or {}).values() for m in rows if isinstance(m, dict) and m.get("id")}
    return providers - {""}, models


def _literals(tree, only):
    """Every string constant in the file (`only` None) or in the named functions, docstrings left out."""
    roots = [tree] if only is None else [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in only]
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr)
            and isinstance(n.body[0].value, ast.Constant)}
    for root in roots:
        for node in ast.walk(root):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                yield node.value


def test_no_provider_or_model_name_is_written_into_the_code_s3_touched():
    providers, models = _names()
    offences = []
    for name, only in TOUCHED.items():
        path = conftest.gateway_file(name)
        tree = ast.parse(conftest.model_plan_source() if name == "model-plan" else open(path, encoding="utf-8").read(), path)   # the planner: launcher + package
        if only is not None:
            found = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
            assert only <= found, "%s lost %s - update TOUCHED" % (name, sorted(only - found))
        for value in _literals(tree, only):
            if value in providers or value in models or any(value.startswith(p + "/") for p in providers):
                offences.append("%s: %r" % (name, value))
    assert not offences, "a provider or model name in code S3 touched - derive it from data: " + "; ".join(sorted(set(offences)))
