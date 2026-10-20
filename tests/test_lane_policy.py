"""rig-model-2026-10-05-one-lane-setting-per-price-class, the gateway half: `lane_policy.py` (the one reader), its migration of the old
`paid:` / `lead:` / `last_chance:` blocks, the planner reading `lanes:`, the recommendation with its owner-set rule, and the writers.

The reader and the text tools run on plain dicts and text; the planner is the real `model-plan` (`main()` with `--apply --write`) on fixtures,
the way test_lane_membership.py drives it. The registry is the repo's own (conftest), so two names of one account are really one.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys

import pytest
import yaml

import conftest
from test_last_chance import _catalogue, _policy, _rows                              # noqa: F401
from test_lane_membership import copilot_rows, counted_row, pol, run                  # noqa: F401

LITELLM = conftest.GATEWAY_DIR


def _load(name, filename):
    if LITELLM not in sys.path:
        sys.path.insert(0, LITELLM)
    loader = importlib.machinery.SourceFileLoader(name, conftest.gateway_file(filename))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def lp():
    return _load("t_lane_policy", "lane_policy.py")


LEGACY = """# the owner's policy
enabled:
- nim
- openrouter
- groq
- github_copilot
paid:
  openrouter: true    # money, switched on by the owner
  opencode-go: true   # owner switch
  github_copilot: false   # via the panel
free_providers:
- nim
lead:
  github_copilot: 1
last_chance:
  github_copilot: 1
  openrouter: 3
  groq: 2
last_hope: {}
min_context: 25000
"""


# ------------------------------------------------------------------------------------------------ the reader

def test_a_class_is_read_from_lanes_by_either_name_of_the_account_and_an_unset_class_has_a_safe_default(lp):
    policy = {"lanes": {"openrouter": {"free": "all", "paid": "strong_last", "order": 2}, "nim": {"free": "last"}}}
    assert lp.setting(policy, "openrouter", "paid") == "strong_last"
    assert lp.setting(policy, "openrouter", "paid") == "strong_last", "the registry id is the same account"
    assert lp.setting(policy, "nim", "free") == "last" and lp.setting(policy, "nvidia_nim", "free") == "last"
    assert lp.setting(policy, "nim", "paid") == "off", "a class nobody set: an unpriced model is paid, so off"
    assert lp.explicit(policy, "groq") is None
    assert lp.setting({"lanes": {"x": {"free": "bogus"}}}, "x", "free") == "all", "an invalid value is no value"


def test_each_value_names_the_lanes_it_allows(lp):
    assert lp.LANES_OF["all"] == ("room", "lead", "last") and lp.LANES_OF["strong_last"] == ("lead", "last")
    assert lp.LANES_OF["last"] == ("last",) and lp.LANES_OF["off"] == ()
    policy = {"lanes": {"a": {"free": "strong_last", "paid": "last"}}}
    assert lp.allows(policy, "a", "free", "lead") and not lp.allows(policy, "a", "free", "room")
    assert lp.allows(policy, "a", "paid", "last") and not lp.allows(policy, "a", "paid", "lead")


def test_the_queue_and_the_strong_lane_ask_the_class_of_the_row(lp):
    policy = {"lanes": {"openrouter": {"free": "all", "paid": "last"}, "nim": {"free": "strong_last", "paid": "off"}}}
    assert lp.queued(policy, "openrouter", True) is False and lp.queued(policy, "openrouter", False) is True
    assert lp.queued(policy, "nim", True) is True and lp.lead_marked(policy, "nim", True) is True
    assert lp.lead_marked(policy, "openrouter", False) is False
    assert lp.queued(policy, "groq", True) is None and lp.lead_marked(policy, "groq", True) is None, "not named: the legacy rule decides"
    assert lp.is_off(policy, "nim", False) is True and lp.is_off(policy, "nim", True) is False and lp.is_off(policy, "groq", False) is False


def test_lanes_imply_the_three_old_views_and_win_over_the_old_blocks_for_the_baskets_they_name(lp):
    policy = yaml.safe_load("""
paid: {openrouter: false, deepinfra: false}
lead: {github_copilot: 4}
last_chance: {groq: 9, openrouter: 9}
last_hope: {x: 1}
lanes:
  github_copilot: {free: strong_last, paid: off, order: 1}
  openrouter: {free: all, paid: last, order: 3}
  opencode-go: {free: all, paid: all}
""")
    lp.normalise(policy)
    assert "last_hope" not in policy
    assert policy["paid"] == {"deepinfra": False, "github_copilot": False, "openrouter": True, "opencode-go": True}, \
        "the old `openrouter: false` is the same account as lanes' `openrouter`: lanes wins; an unnamed basket stays"
    assert policy["lead"] == {"github_copilot": 1}
    assert policy["last_chance"] == {"groq": 9, "github_copilot": 1, "openrouter": 3}
    assert lp.normalise({"paid": {"a": True}}) == {"paid": {"a": True}}, "no lanes: nothing is touched"


# ------------------------------------------------------------------------------------------------ the migration

def test_the_old_blocks_become_one_setting_per_class_and_what_the_owner_set_is_recorded_as_his(lp):
    got = lp.migrate(yaml.safe_load(LEGACY))
    assert got == {
        "github_copilot": {"free": "strong_last", "paid": "off", "order": 1, "owner_set": {"free": True, "paid": True}},
        "groq": {"free": "last", "paid": "off", "order": 2, "owner_set": {"free": True, "paid": False}},
        "opencode-go": {"free": "all", "paid": "all", "owner_set": {"free": False, "paid": True}},
        "openrouter": {"free": "all", "paid": "last", "order": 3, "owner_set": {"free": True, "paid": True}},
    }, got


def test_the_migrated_policy_asks_the_same_old_questions_and_gets_the_same_answers(lp):
    old = yaml.safe_load(LEGACY)
    new = {"lanes": lp.migrate(old)}
    lp.normalise(new)
    assert new["last_chance"] == {"github_copilot": 1, "groq": 2, "openrouter": 3}
    assert new["lead"] == {"github_copilot": 1}
    assert {b for b, on in new["paid"].items() if on} == {"opencode-go", "openrouter"}
    assert lp.queued(new, "openrouter", True) is False, "a provider with a free band keeps it in the room lanes"
    assert lp.queued(new, "openrouter", False) is True
    assert lp.queued(new, "groq", True) is True, "a provider with one band is wholly the queue's"


def test_the_text_migration_replaces_the_four_blocks_by_one_keeps_every_other_line_and_is_idempotent(lp):
    text, lanes = lp.migrate_text(LEGACY)
    for gone in ("\npaid:", "\nlead:", "\nlast_chance:", "last_hope"):
        assert gone not in text, gone
    parsed = yaml.safe_load(text)
    assert parsed["lanes"] == lanes == lp.migrate(yaml.safe_load(LEGACY))
    assert parsed["enabled"] == ["nim", "openrouter", "groq", "github_copilot"] and parsed["min_context"] == 25000
    assert parsed["free_providers"] == ["nim"] and "# the owner's policy" in text
    assert text.index("lanes:") < text.index("free_providers:"), "the block stands where `paid:` stood"
    again, _ = lp.migrate_text(text)
    assert again == text, "a second run changes nothing"


def test_a_half_migrated_policy_keeps_the_entries_it_has(lp):
    half = LEGACY + "lanes:\n  groq:\n    free: all\n    paid: off\n"
    text, lanes = lp.migrate_text(half)
    assert lanes["groq"] == {"free": "all", "paid": "off"}, "the baskets lanes already names are not rewritten"
    assert set(lanes) == {"github_copilot", "groq", "opencode-go", "openrouter"}
    assert yaml.safe_load(text)["lanes"] == lanes and text.count("lanes:") == 1 and "\nlead:" not in text


def test_one_entry_is_rewritten_alone(lp):
    text, _ = lp.migrate_text(LEGACY)
    changed = lp.set_entry_text(text, "groq", {"paid": "last", "owner_set": {"paid": True}})
    before, after = yaml.safe_load(text)["lanes"], yaml.safe_load(changed)["lanes"]
    assert after["groq"] == {"free": "last", "paid": "last", "order": 2, "owner_set": {"free": True, "paid": True}}
    assert {k: v for k, v in after.items() if k != "groq"} == {k: v for k, v in before.items() if k != "groq"}
    assert changed.count("\n") == text.count("\n") and "# owner: one lane setting" in changed
    fresh = lp.set_entry_text("enabled: [a]\n", "cohere", {"free": "all", "paid": "off"})
    assert yaml.safe_load(fresh)["lanes"] == {"cohere": {"free": "all", "paid": "off"}} and yaml.safe_load(fresh)["enabled"] == ["a"]


# ------------------------------------------------------------------------------------------------ the recommendation

def _cat_rows(*specs):
    return [{"id": "m%d" % i, "quality": q, "free": free} for i, (q, free) in enumerate(specs)]


def test_the_recommendation_follows_the_facts_the_owner_named(lp):
    scarce_strong = lp.recommend(lp.facts_of(_cat_rows((82, True), (60, True)), scarce=True))
    assert scarce_strong["free"] == "strong_last" and scarce_strong["free_reason"]["code"] == "scarce_strong"
    assert lp.recommend(lp.facts_of(_cat_rows((50, True), (40, True)), scarce=True))["free"] == "last", "a weak model never leads the strong lane"
    assert lp.recommend(lp.facts_of(_cat_rows((75, True)), per_day=5000))["free"] == "all"
    assert lp.recommend(lp.facts_of(_cat_rows((75, True))))["free"] == "all", "no allowance known: enough"
    assert lp.recommend(lp.facts_of(_cat_rows((75, True)), per_day=40))["free"] == "strong_last", "under the small-allowance line it is scarce"
    nothing = lp.recommend(lp.facts_of([]))
    assert nothing["free"] == "off" and nothing["paid"] == "off"
    strong_priced = lp.recommend(lp.facts_of(_cat_rows((70, True), (85, False))))
    assert strong_priced["paid"] == "last" and strong_priced["paid_reason"]["code"] == "priced_strong"
    assert lp.recommend(lp.facts_of(_cat_rows((70, True), (75, False))))["paid"] == "off", "not worth money"
    assert lp.recommend(lp.facts_of(_cat_rows((50, True), (65, False))))["paid"] == "last", "ten points above the best free one"
    assert lp.cutoffs({"recommend": {"strong_quality": 90}})["strong_quality"] == 90 and lp.cutoffs({"recommend": {"strong_quality": "x"}})["strong_quality"] == 70


def test_an_unknown_price_counts_as_priced_unless_the_account_is_free_and_a_refusing_model_is_not_counted(lp):
    rows = _cat_rows((80, None), (60, True)) + [{"id": "no-tools", "quality": 99, "free": True, "tool_call": False}]
    assert lp.facts_of(rows)["priced"] == {"n": 1, "best": 80} and lp.facts_of(rows)["free"]["n"] == 1
    assert lp.facts_of(rows, free_account=True)["priced"]["n"] == 0 and lp.facts_of(rows, free_account=True)["free"]["n"] == 2


def test_a_recommendation_never_overwrites_what_the_owner_chose(lp):
    recommended = {"free": "strong_last", "paid": "last"}
    values, changed = lp.settle(None, recommended)
    assert values["free"] == "strong_last" and values["paid"] == "last" and changed == ["free", "paid"]
    values, changed = lp.settle({"free": "off", "paid": "off", "owner_set": {"free": True, "paid": False}}, recommended)
    assert values["free"] == "off" and values["paid"] == "last" and changed == ["paid"], "the owner's free class is kept exactly"
    values, changed = lp.settle({"free": "off", "paid": "off", "owner_set": {"free": True, "paid": True}}, recommended)
    assert (values["free"], values["paid"], changed) == ("off", "off", [])
    values, changed = lp.settle({"free": "all", "paid": "last"}, {"free": "all", "paid": "last"})
    assert changed == [], "nothing new to write"


# ------------------------------------------------------------------------------------------------ the planner reads `lanes:`

def _plan(cfg):
    return sorted((e["model_name"], e["litellm_params"]["model"]) for e in cfg["model_list"]), cfg["router_settings"]["fallbacks"]


def test_a_policy_migrated_to_lanes_plans_the_same_lanes_for_a_scarce_member_of_the_strong_lane_and_the_queue(
        tmp_path, monkeypatch, capsys):
    old = pol()
    lanes = {"github_copilot": {"free": "strong_last", "paid": "off", "order": 1}}
    new = pol(lead={}, last_chance={}, lanes=lanes)
    assert old["lead"] == {"github_copilot": 1} and old["last_chance"] == {"github_copilot": 1}
    _m, before, _o = run(tmp_path, monkeypatch, capsys, "legacy", old, rows={"github_copilot": counted_row()})
    _m, after, out = run(tmp_path, monkeypatch, capsys, "lanes", new, rows={"github_copilot": counted_row()})
    assert _plan(after) == _plan(before) and _rows(after, "lead"), out


def test_a_policy_migrated_to_lanes_plans_the_same_queue_for_a_split_account_and_a_one_band_provider(tmp_path, monkeypatch, capsys, lp):
    base = dict(enabled=["nim", "openrouter", "groq"])
    old = _policy(paid={"openrouter": True}, last_chance={"openrouter": 2, "groq": 1}, **base)
    migrated = lp.migrate(old)
    assert migrated["groq"]["free"] == "last" and migrated["openrouter"] == {
        "free": "all", "paid": "last", "order": 2, "owner_set": {"free": True, "paid": True}}
    new = _policy(lanes=migrated, **base)
    _m, before, _o = run(tmp_path, monkeypatch, capsys, "legacy", old)
    _m, after, out = run(tmp_path, monkeypatch, capsys, "lanes", new)
    assert _plan(after) == _plan(before), out
    queue = [m.split("/")[0] for _n, m in _rows(after, "last-chance")]
    assert queue == ["groq", "groq", "openrouter", "openrouter"], queue


def test_a_price_class_can_be_the_strong_lanes_and_the_queues_alone_without_a_room_lane(tmp_path, monkeypatch, capsys):
    new = _policy(enabled=["nim", "openrouter"], paid={}, lanes={"openrouter": {"free": "all", "paid": "strong_last", "order": 1}})
    _m, cfg, out = run(tmp_path, monkeypatch, capsys, "strong", new)
    placed = {lane: [m for _n, m in _rows(cfg, lane)] for lane in ("code", "plan", "review", "lead", "last-chance")}
    paid_row = "openrouter/vendor/or-big"
    assert paid_row in placed["lead"] and paid_row in placed["last-chance"], placed
    assert not any(paid_row in rows for lane, rows in placed.items() if lane not in ("lead", "last-chance")), "no room lane"


def test_a_price_class_set_off_is_planned_nowhere_and_the_run_says_so(tmp_path, monkeypatch, capsys):
    new = _policy(enabled=["nim", "groq"], lanes={"groq": {"free": "off", "paid": "off"}})
    _m, cfg, out = run(tmp_path, monkeypatch, capsys, "off", new)
    assert "groq/" not in json.dumps(cfg) and "groq: 2 model(s) left out - the lane setting of their price class is off" in out


# ------------------------------------------------------------------------------------------------ the writers

POLICY_TEXT = """# the policy
enabled:
- nim

free_providers:
- nim

lanes:
  opencode-go:
    free: all
    paid: all
    owner_set: {free: false, paid: true}
"""


@pytest.fixture
def apply_tool(tmp_path, monkeypatch):
    tool = _load("t_provider_apply_lanes", "provider-apply")
    policy = tmp_path / "providers.yaml"
    policy.write_text(POLICY_TEXT)
    monkeypatch.setattr(tool, "POLICY", str(policy))
    return tool, policy


def _item(provider_id):
    registry = json.load(open(os.path.join(LITELLM, "providers-registry.json"), encoding="utf-8"))
    return next(p for p in registry["providers"] if p["id"] == provider_id)


def test_the_owners_choice_is_written_as_the_owners_and_a_recommendation_is_not(apply_tool):
    tool, policy = apply_tool
    said = tool.set_lanes("openrouter", _item("openrouter"), {"free": "all", "paid": "strong_last"}, True, 2)
    assert "openrouter" in said and "paid strong_last" in said
    lanes = yaml.safe_load(policy.read_text())["lanes"]
    assert lanes["openrouter"] == {"free": "all", "paid": "strong_last", "order": 2, "owner_set": {"free": True, "paid": True}}
    assert lanes["opencode-go"]["paid"] == "all", "the other entry is untouched"
    tool.set_lanes("groq", _item("groq"), {"free": "last"}, False, None)
    assert "owner_set" not in yaml.safe_load(policy.read_text())["lanes"]["groq"], "an owner-less tap records no choice"
    assert (policy.parent / "providers.yaml.bak-lanes").exists() and "# the policy" in policy.read_text()


def test_activation_applies_the_recommendation_to_a_class_nobody_chose_and_never_to_one_the_owner_did(apply_tool, tmp_path, monkeypatch):
    tool, policy = apply_tool
    catalogue = tmp_path / "model-catalog.json"
    catalogue.write_text(json.dumps({"models": {"groq": [
        {"id": "g1", "quality": 80, "free": True}, {"id": "g2", "quality": 60, "free": True}, {"id": "g3", "quality": 90, "free": False}]}}))
    monkeypatch.setattr(tool, "CATALOG", str(catalogue))
    note = tool.recommend_lanes("groq", _item("groq"))
    assert note and "recommended lanes for groq" in note
    entry = yaml.safe_load(policy.read_text())["lanes"]["groq"]
    assert entry["free"] == "all" and entry["paid"] == "last" and "owner_set" not in entry
    tool.set_lanes("groq", _item("groq"), {"paid": "off"}, True, None)
    assert tool.recommend_lanes("groq", _item("groq")) is None, "the facts are the same and the owner's class stays off"
    catalogue.write_text(json.dumps({"models": {"groq": [{"id": "g1", "quality": 80, "free": True}]}}))
    assert tool.recommend_lanes("groq", _item("groq")) is None
    assert yaml.safe_load(policy.read_text())["lanes"]["groq"]["paid"] == "off"


def test_a_policy_still_on_the_old_blocks_is_left_alone_by_the_recommendation(apply_tool):
    tool, policy = apply_tool
    policy.write_text("enabled:\n- nim\npaid:\n  opencode-go: true\n")
    assert tool.recommend_lanes("groq", _item("groq")) is None and policy.read_text() == "enabled:\n- nim\npaid:\n  opencode-go: true\n"


def test_removing_a_provider_takes_its_lanes_entry_with_it(apply_tool):
    tool, policy = apply_tool
    did = tool.policy_forget("opencode-go")
    assert "dropped from lanes" in did
    assert yaml.safe_load(policy.read_text()).get("lanes") in (None, {}) and "# the policy" in policy.read_text()
