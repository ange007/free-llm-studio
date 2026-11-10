"""A model with no public rating is measured on our own tests (`core/litellm/measured_rating.py`, the reduced design of
docs/research/2026-10-18-measured-rating-design.md). Pure functions and fixtures only: no network, no model call, no /etc/litellm.

The test set's answers are known by construction: every defect item is a clean file with ONE line replaced, so the blocker is the replaced
line, and a clean item must be answered `ok`.
"""
import json
import os
import time

import conftest
from test_gateway_review_2026_10_06_planner import _pol as _lead_pol
from test_gateway_review_2026_10_06_planner import _row as _lead_row
from test_model_plan_auditions_and_observed_capacity import TIER, _load, _pol, _row

LITELLM = conftest.GATEWAY_DIR
NOW = 1_800_000_000.0


def _mr():
    return conftest._load_module_from_path(os.path.join(LITELLM, "measured_rating.py"), "measured_rating_t", {})


MR = _mr()
VERSION, CHECKS, ITEMS, INSTRUCTIONS = MR.load_set()


def _answer(item, **kw):
    """The answer a perfect reviewer gives for `item`."""
    if MR.blocker_line(item) is None:
        return json.dumps({"verdict": "ok", "findings": []})
    return json.dumps({"verdict": "changes", "findings": [{"file": item["file"], "line": MR.blocker_line(item) + kw.get("shift", 0), "claim": "x"}]})


# ------------------------------------------------------------------------------------------------ the set has known answers

def test_the_set_is_twelve_items_four_of_them_clean_with_unique_ids_and_several_kinds_of_defect():
    assert len(ITEMS) == 12 and len({i["id"] for i in ITEMS}) == 12
    assert sum(1 for i in ITEMS if i["mutation"] is None) == 4
    assert len({i["mutation"]["kind"] for i in ITEMS if i["mutation"]}) >= 6
    assert CHECKS == ["code", "algo", "fim", "patch", "bug", "json", "logic"]


def test_every_defect_is_the_one_replaced_line_and_the_clean_original_differs_from_it():
    for item in ITEMS:
        mutation = item["mutation"]
        if mutation is None:
            assert MR.blocker_line(item) is None and MR.expected_verdict(item) == "ok"
            continue
        shown = MR.render_item(item, "I").splitlines()
        line = mutation["line"]
        assert item["lines"][line - 1] != mutation["to"], item["id"]
        assert ("%d %s" % (line, mutation["to"])) in shown, item["id"]            # the numbered line carries the defect
        assert ("%d %s" % (line, item["lines"][line - 1])) not in shown, item["id"]   # and the original is gone
        assert MR.blocker_line(item) == line and MR.expected_verdict(item) == "changes"


def test_the_set_is_synthetic_nothing_of_a_private_project_is_in_it():
    base = os.path.join(LITELLM, "rating-set")
    text = " ".join(open(os.path.join(base, f), encoding="utf-8").read().lower() for f in ("set.json", "review.json"))
    for word in ("kontrl", "vicus", "pie-js", "free-llm", "/etc/litellm", "api_key", "token"):
        assert word not in text, word


def test_the_checks_are_model_scores_own_not_a_copy():
    score = MR.load_script("model_score_t", "model-score")
    assert set(CHECKS) <= set(score.CHECKS) and {n for n, _p in score.TASKS} == set(CHECKS)
    assert not [n for n in ("check_code", "check_algo") if n in open(os.path.join(LITELLM, "measured_rating.py"), encoding="utf-8").read()]


# ------------------------------------------------------------------------------------------------ scoring

def test_a_perfect_reviewer_scores_every_item_and_the_slack_is_five_lines():
    assert all(MR.score_review_item(i, MR.parse_review_answer(_answer(i))) for i in ITEMS)
    defect = next(i for i in ITEMS if i["mutation"])
    assert MR.score_review_item(defect, MR.parse_review_answer(_answer(defect, shift=5)))
    assert MR.score_review_item(defect, MR.parse_review_answer(_answer(defect, shift=-5)))
    assert not MR.score_review_item(defect, MR.parse_review_answer(_answer(defect, shift=6)))


def test_the_blockers_file_must_be_named_and_a_fenced_or_wordy_answer_is_still_read():
    defect = next(i for i in ITEMS if i["mutation"])
    wrong = json.dumps({"verdict": "changes", "findings": [{"file": "other.py", "line": MR.blocker_line(defect)}]})
    assert not MR.score_review_item(defect, MR.parse_review_answer(wrong))
    right = "Here is my review:\n```json\n" + _answer(defect) + "\n```\nDone."
    assert MR.score_review_item(defect, MR.parse_review_answer(right))
    pathy = json.dumps({"verdict": "changes", "findings": [{"file": "src/" + defect["file"], "line": str(MR.blocker_line(defect))}]})
    assert MR.score_review_item(defect, MR.parse_review_answer(pathy))


def test_an_unparsable_or_foreign_answer_is_wrong_never_an_error():
    for text in ("", "no json at all", "{broken", '{"verdict": "maybe", "findings": []}', "[1, 2]", None):
        assert MR.parse_review_answer(text) is None
    assert not MR.score_review_item(ITEMS[0], None)


def test_only_the_first_three_findings_count_so_a_scattergun_cannot_find_the_line():
    defect = next(i for i in ITEMS if i["mutation"])
    spray = [{"file": defect["file"], "line": 1000 + n} for n in range(MR.REVIEW_FINDINGS)] + [{"file": defect["file"], "line": MR.blocker_line(defect)}]
    assert not MR.score_review_item(defect, MR.parse_review_answer(json.dumps({"verdict": "changes", "findings": spray})))


def test_a_clean_item_needs_ok_and_no_finding():
    clean = next(i for i in ITEMS if not i["mutation"])
    assert MR.score_review_item(clean, MR.parse_review_answer('{"verdict": "ok", "findings": []}'))
    assert not MR.score_review_item(clean, MR.parse_review_answer('{"verdict": "ok", "findings": [{"file": "x", "line": 1}]}'))
    assert not MR.score_review_item(clean, MR.parse_review_answer('{"verdict": "changes", "findings": [{"file": "x", "line": 1}]}'))


def _score_all(answer_for):
    return MR.review_summary({i["id"]: MR.score_review_item(i, MR.parse_review_answer(answer_for(i))) for i in ITEMS})


def test_a_model_that_always_says_ok_or_always_changes_cannot_pass():
    always_ok = _score_all(lambda i: '{"verdict": "ok", "findings": []}')
    assert always_ok["got"] == 4 and always_ok["got"] < MR.REVIEW_PASS * 12           # the four clean items only
    lucky = _score_all(lambda i: json.dumps({"verdict": "changes", "findings": [{"file": i["file"], "line": MR.blocker_line(i) or 1}]}))
    assert lucky["got"] == 8 and lucky["got"] < MR.REVIEW_PASS * 12                    # even a lucky guess of every line fails the four clean ones


def test_the_review_summary_counts_an_unanswered_item_as_wrong_and_the_check_summary_leaves_an_uncheckable_one_out():
    assert MR.review_summary({"a": True, "b": False}) == {"got": 1, "n": 2, "items": {"a": True, "b": False}}
    assert MR.checks_summary({"code": True, "algo": None, "fim": False}) == {"got": 1, "checked": 2, "marks": "+?-"}


def test_the_placement_rule_needs_tools_review_checks_and_a_complete_set():
    review_ok, checks_ok = {"got": 10, "n": 12}, {"got": 5, "checked": 7}
    assert MR.passes(True, review_ok, checks_ok, 12)
    assert not MR.passes(None, review_ok, checks_ok, 12) and not MR.passes(False, review_ok, checks_ok, 12)
    assert not MR.passes(True, {"got": 9, "n": 12}, checks_ok, 12)                      # 75% < 80%
    assert not MR.passes(True, review_ok, {"got": 4, "checked": 7}, 12)
    assert not MR.passes(True, review_ok, {"got": 4, "checked": 4}, 12)                 # too few could be checked to say
    assert not MR.passes(True, {"got": 10, "n": 11}, checks_ok, 12)                     # an item not asked is not a pass


def test_the_lanes_come_from_the_roles_categories_not_from_a_list_of_names():
    assert MR.lanes_for(None) == ["lead", "review", "plan"]
    assert "code" not in MR.lanes_for(None, ("code", "lead")) and "strong" not in MR.lanes_for(None, ("strong", "plan"))
    pol = {"roles": {"plan": {"category": "coding"}}}                                   # the owner re-points a lane's category: the answer follows
    assert "plan" not in MR.lanes_for(pol)


# ------------------------------------------------------------------------------------------------ who qualifies

def _row_of(**kw):
    row = {"provider": "p", "id": "m-1", "free": True, "quality": None, "categories": {}}
    row.update(kw)
    return row


def test_qualifies_wants_no_public_rating_free_and_not_measured_this_week():
    store = {"models": {}}
    assert MR.qualifies(_row_of(), store, NOW) == (True, "")
    assert MR.qualifies(_row_of(quality=61.0), store, NOW) == (False, "has a public rating")
    assert MR.qualifies(_row_of(categories={"coding": 50}), store, NOW)[0] is False
    assert MR.qualifies(_row_of(quality=61.0), store, NOW, ambiguous=True)[0] is True        # an ambiguous match is unrated
    assert MR.qualifies(_row_of(free=False), store, NOW) == (False, "not free")
    assert MR.qualifies(_row_of(free=None), store, NOW)[0] is False                          # an unknown price is not free
    assert MR.qualifies(_row_of(), store, NOW, denied=True)[0] is False
    assert MR.qualifies(_row_of(), store, NOW, local=True)[0] is False


def test_a_measured_model_waits_seven_days_and_an_inconclusive_run_three_hours():
    done = {"models": {"p|m-1": {"when": NOW - 6 * 86400, "stage": "done"}}}
    assert MR.qualifies(_row_of(), done, NOW) == (False, "measured recently")
    assert MR.qualifies(_row_of(), {"models": {"p|m-1": {"when": NOW - 8 * 86400, "stage": "done"}}}, NOW)[0] is True
    busy = {"models": {"p|m-1": {"when": NOW - 2 * 3600, "stage": "inconclusive"}}}
    assert MR.qualifies(_row_of(), busy, NOW)[0] is False
    assert MR.qualifies(_row_of(), {"models": {"p|m-1": {"when": NOW - 4 * 3600, "stage": "inconclusive"}}}, NOW)[0] is True


def test_a_listed_model_is_free_by_its_price_class():
    """Since 2026-11-10 `identity.price_class` of the listed model (its catalogue row and the listing's price): a stated zero, the vendor's marker,
    an open free tier, a free account where nothing is stated; a stated price beats the account; a subscription's model is included."""
    assert MR.listing_class("nim", {"id": "a", "pricing": ("0", "0")}) == ("free", "price")
    assert MR.listing_class("nim", {"id": "a", "pricing": ("0.0000006", "0")}, free_accounts={"nim"}) == ("priced", "price")
    assert MR.listing_class("orcarouter", {"id": "a-free", "pricing": ("0.5", "1")})[0] == "free"
    assert MR.listing_class("nim", {"id": "a", "pricing": None}, free_accounts={"nim"})[0] == "free"
    assert MR.listing_class("nim", {"id": "a", "pricing": None})[0] == "unknown"
    assert MR.listing_class("github_copilot", {"id": "a", "pricing": None}, {"free": True}) == ("included", "zero_rated")
    assert MR.draws_on_the_purse(*MR.listing_class("github_copilot", {"id": "b", "pricing": None})) is True
    assert MR.draws_on_the_purse(*MR.listing_class("github_copilot", {"id": "a", "pricing": None}, {"free": True})) is False


def test_the_listing_url_and_the_listing_are_read_in_every_shape_the_providers_use():
    assert MR.models_url("https://x.test/v1/chat/completions") == "https://x.test/v1/models"
    assert MR.models_url("https://x.test/v1/other") == ""
    rows = MR.parse_listing({"data": [{"id": "a", "pricing": {"prompt": "0", "completion": "0"}}, {"id": "b"}, {"nope": 1}]})
    assert [(r["id"], r["pricing"]) for r in rows] == [("a", ("0", "0")), ("b", None)]
    assert [r["id"] for r in MR.parse_listing({"models": [{"name": "models/g-1"}]})] == ["g-1"]
    assert MR.parse_listing("junk") == [] and MR.parse_listing(None) == []
    sub = {"adapter": {"catalog": {"url": "https://x.test/go/v1/models", "free_marker": "-free"}}}
    assert MR.listing_url(sub, "https://x.test/go/openai/v1/chat/completions") == "https://x.test/go/v1/models"
    assert MR.listing_url({}, "https://x.test/v1/chat/completions") == "https://x.test/v1/models"


def test_only_enabled_unpaused_non_local_free_accounts_free_tiers_and_free_marked_subscriptions_are_listed():
    entries = [{"id": "a"}, {"id": "b"}, {"id": "c", "access": "local"}, {"id": "d"}, {"id": "e"},
               {"id": "t", "access": "free_tier_card", "free_tier": {"models": ["m"]}},
               {"id": "s", "adapter": {"catalog": {"free_marker": "-free"}}}, {"id": "u"}]
    got = MR.free_providers(entries, {"a", "b", "c", "d", "t", "s", "u"}, {"d"}, {"a", "b", "c", "d", "e"}, lambda name: name == "b")
    assert got == ["a", "t", "s"]                  # b metered, c local, d paused, e not enabled, u paid with no free marker


def test_what_the_listing_and_models_dev_say_decides_chat_never_the_name():
    assert MR.chat_verdict({"supportedGenerationMethods": ["generateContent", "countTokens"]}) is True
    assert MR.chat_verdict({"supportedGenerationMethods": ["generateAnswer"]}) is False
    assert MR.chat_verdict({"endpoints": ["chat", "classify"]}) is True and MR.chat_verdict({"endpoints": ["transcribe"]}) is False
    assert MR.chat_verdict({"type": "embedding"}) is False and MR.chat_verdict({"type": "chat"}) is True
    assert MR.chat_verdict({"architecture": {"modality": "text+image->text"}}) is True
    assert MR.chat_verdict({"architecture": {"modality": "text->image"}}) is False
    assert MR.chat_verdict({"modalities": {"output": ["audio"]}}) is False
    assert MR.chat_verdict({"id": "x-embed"}) is None                                    # a name says nothing
    assert MR.chat_verdict({"id": "x"}, ["text"]) is True and MR.chat_verdict({"id": "x"}, ["image"]) is False
    assert MR.chat_verdict({"supportedGenerationMethods": ["generateAnswer"]}, ["text"]) is False   # the listing outranks models.dev
    assert MR.chat_verdict({"supportedGenerationMethods": ["generateContent"]}, ["image"]) is False    # an image model serves generate too
    assert MR.chat_verdict({"supportedGenerationMethods": ["generateContent"]}, ["text", "image"]) is True
    assert MR.dev_outputs({"p": {"models": {"M-1": {"modalities": {"output": ["text"]}}, "bad": 1}}}) == {"p/M-1": ["text"], "m-1": ["text"]}


def test_the_newest_id_comes_first_then_the_providers_free_marked_ones():
    rows = [_row_of(id="old"), _row_of(id="new"), _row_of(id="newer"), _row_of(id="b-plain"), _row_of(id="z-free", _marked_free=True)]
    store = {"seen": {"p": {"old": NOW - 3 * 86400, "new": NOW - 100, "b-plain": NOW - 50, "z-free": NOW - 50}}}
    assert [r["id"] for r in MR.order_candidates(rows, store, NOW)] == ["newer", "z-free", "b-plain", "new", "old"]


def test_unknown_modality_has_its_own_small_cap_inside_the_run_cap():
    rows = [_row_of(id="u%d" % n, _chat=None) for n in range(3)] + [_row_of(id="k%d" % n, _chat=True) for n in range(3)]
    picks, skipped = MR.plan_run(rows, {"spend": {}}, NOW, lambda r: 1000, 22)
    assert [r["id"] for r, _b in picks] == ["u0", "u1", "k0"]
    assert dict(skipped)["p|u2"].startswith("modality unknown")
    assert [r["id"] for r, _b in MR.plan_run(rows, {"spend": {}}, NOW, lambda r: 1000, 22, unknown_per_run=0)[0]] == ["k0", "k1", "k2"]


def test_a_free_marked_model_of_a_subscription_is_given_the_accounts_free_daily_or_a_small_fixed_cap():
    sub = {"id": "s", "adapter": {"catalog": {"free_marker": "-free"}, "quota": {"billing": "flat", "free_daily": 500}}}
    assert MR.allowance_of(sub, "long-preview-free") == 500 and MR.allowance_of(sub, "paid-model") is None
    bare = {"id": "s", "adapter": {"catalog": {"free_marker": "-free"}}}
    assert MR.allowance_of(bare, "beam-free") == MR.MARKED_FREE_DAILY and MR.allowance_of(bare, "beam-free", 60) == 60
    picks, _skipped = MR.plan_run([_row_of(id="beam-free")], {"spend": {}}, NOW, lambda r: MR.allowance_of(sub, r["id"]), 22)
    assert len(picks) == 1 and picks[0][1] == 40                                          # 10% of 500 = 50, capped at 40 a model
    assert len(MR.plan_run([_row_of(id="beam-free")], {"spend": {}}, NOW, lambda r: MR.allowance_of(bare, r["id"]), 22)[0]) == 1
    assert MR.plan_run([_row_of(id="beam-free")], {"spend": {}}, NOW, lambda r: MR.allowance_of(bare, r["id"], 100), 22)[0] == []   # 10 < 22


# ------------------------------------------------------------------------------------------------ caps

def test_the_call_budget_is_forty_a_model_and_a_tenth_of_the_days_allowance_and_none_when_unknown():
    assert MR.call_budget(1000, 0.10, 0) == 40 and MR.call_budget(300, 0.10, 0) == 30
    assert MR.call_budget(300, 0.10, 25) == 5 and MR.call_budget(300, 0.10, 30) == 0
    assert MR.call_budget(None, 0.10, 0) == 0 and MR.call_budget(0, 0.10, 0) == 0
    assert MR.needed_calls(7, 12) == 22 and MR.needed_calls(7, 12) <= MR.MAX_CALLS_PER_MODEL


def test_a_run_takes_three_models_and_never_over_draws_a_providers_day():
    rows = [_row_of(id="m%d" % n) for n in range(5)]
    picks, skipped = MR.plan_run(rows, {"spend": {}}, NOW, lambda r: 1000, 22)
    assert [r["id"] for r, _b in picks] == ["m0", "m1", "m2"] and all(b == 40 for _r, b in picks)
    assert [why for _k, why in skipped] == ["run cap 3", "run cap 3"]
    # an allowance of 300 gives 30 calls a day: one measurement (22) fits, a second does not
    picks, skipped = MR.plan_run(rows, {"spend": {}}, NOW, lambda r: 300, 22)
    assert len(picks) == 1 and "spent" in skipped[0][1]
    # what was spent earlier today counts; yesterday's does not
    today = {"spend": {"p": {"day": MR.day_of(NOW), "calls": 22}}}
    assert MR.plan_run(rows, today, NOW, lambda r: 300, 22)[0] == []
    yesterday = {"spend": {"p": {"day": MR.day_of(NOW - 86400), "calls": 30}}}
    assert len(MR.plan_run(rows, yesterday, NOW, lambda r: 300, 22)[0]) == 1


def test_a_provider_that_states_no_allowance_is_not_measured_and_the_free_tier_states_it_per_model():
    picks, skipped = MR.plan_run([_row_of()], {"spend": {}}, NOW, lambda r: None, 22)
    assert picks == [] and "no daily allowance" in skipped[0][1]
    tier = {"id": "t", "access": "free_tier_card", "free_tier": {"models": ["m-1"], "limits": {"rpd": 400}}, "limits": {"day": 50}}
    assert MR.allowance_of(tier, "m-1") == 400 and MR.allowance_of(tier, "other") == 50
    assert MR.allowance_of({"limits": {"our_day": 200, "day": 900}}, "x") == 200 and MR.allowance_of({}, "x") is None


# ------------------------------------------------------------------------------------------------ one measurement, with fakes

def _run(asked, tools=(True, 3), answer=None, budget=40, errors=None, check=True):
    errors = errors or {}
    items_by_prompt = {MR.render_item(i, INSTRUCTIONS): i for i in ITEMS}

    def ask(provider, model, prompt, tokens):
        asked.append(prompt)
        if len(asked) in errors:
            return "", 5, errors[len(asked)]
        item = items_by_prompt.get(prompt)
        return (answer(item) if item is not None else "x"), 10, None

    tasks = [(n, "task " + n) for n in CHECKS]
    return MR.measure("p", "m-1", budget, ask, tasks, lambda name: (lambda text: check), ITEMS, INSTRUCTIONS, lambda p, m: tools, NOW)


def test_a_model_that_answers_everything_right_passes_with_twenty_two_calls_all_counted():
    asked = []
    result = _run(asked, answer=_answer)
    assert result["passed"] and result["stage"] == "done" and result["tools"] is True
    assert result["calls"] == 22 == len(asked) + 3 and result["n"] == 19
    assert result["review"]["got"] == 12 and result["checks"] == {"got": 7, "checked": 7, "marks": "+++++++"}
    assert result["rating_source"] == "measured-on-rig" and result["date"] == MR.day_of(NOW)


def test_a_model_that_cannot_call_a_tool_stops_at_the_gate_and_costs_nothing_more():
    asked = []
    result = _run(asked, tools=(False, 3), answer=_answer)
    assert result["stage"] == "tools" and not result["passed"] and asked == [] and result["calls"] == 3
    assert _run([], tools=(None, 3), answer=_answer)["stage"] == "inconclusive"


def test_a_busy_provider_makes_the_run_inconclusive_not_a_failure_and_a_bad_answer_is_a_failure():
    result = _run([], answer=_answer, errors={10: "HTTP 429"})                     # call 10 is the third review item (7 checks come first)
    assert result["stage"] == "inconclusive" and not result["passed"] and result["review"]["n"] == 2
    bad = _run([], answer=_answer, errors={10: "HTTP 400"})
    assert bad["stage"] == "done" and bad["review"]["items"][ITEMS[2]["id"]] is False and bad["review"]["n"] == 12
    assert bad["passed"]                                                            # one wrong item of twelve is still 11/12


def test_a_budget_that_runs_out_stops_the_run_and_a_wrong_reviewer_does_not_pass():
    short = _run([], answer=_answer, budget=15)
    assert short["stage"] == "inconclusive" and short["calls"] == 15 and not short["passed"]
    sycophant = _run([], answer=lambda i: '{"verdict": "ok", "findings": []}')
    assert sycophant["stage"] == "done" and not sycophant["passed"] and sycophant["review"]["got"] == 4
    unchecked = _run([], answer=_answer, check=None)                                # nothing could run the checks: not a pass
    assert unchecked["checks"]["checked"] == 0 and not unchecked["passed"]


# ------------------------------------------------------------------------------------------------ what the planner reads

def _entry(lanes, when=NOW - 3600, passed=True):
    return {"provider": "d", "id": "d-stealth", "when": when, "passed": passed, "stage": "done", "lanes": lanes, "n": 19, "date": "2026-10-18"}


def test_pass_routes_are_empty_in_shadow_for_a_stale_pass_for_a_failed_one_and_for_another_lane():
    store = {"models": {"d|d-stealth": _entry(["review"])}}
    assert MR.pass_routes(store, "review", NOW) == {("d", "d-stealth")}
    assert MR.pass_routes(store, "review", NOW, shadow=True) == set()
    assert MR.pass_routes(store, "plan", NOW) == set()
    assert MR.pass_routes({"models": {"d|d-stealth": _entry(["review"], when=NOW - 15 * 86400)}}, "review", NOW) == set()
    assert MR.pass_routes({"models": {"d|d-stealth": _entry(["review"], passed=False)}}, "review", NOW) == set()
    assert MR.pass_routes({}, "review", NOW) == set()


def test_shadow_is_on_unless_the_policy_turns_it_off_and_a_bad_value_does_not_change_a_cap():
    assert MR.shadow_on({}) is True and MR.shadow_on({"measured_rating_shadow": False}) is False
    assert MR.setting({"measured_rating_per_run": "2"}, "per_run", 3) == 2 and MR.setting({"measured_rating_per_run": "x"}, "per_run", 3) == 3


def test_the_chip_is_shown_for_a_finished_measurement_only():
    assert MR.chip(_entry(["lead"])) == {"source": "measured-on-rig", "date": "2026-10-18", "n": 19, "passed": True}
    assert MR.chip(dict(_entry([]), stage="tools")) is None and MR.chip(None) is None


def _store_file(tmp_path, monkeypatch, entries):
    path = tmp_path / "measured-rating.json"
    path.write_text(json.dumps({"models": {"%s|%s" % (e["provider"], e["id"]): e for e in entries}}))
    monkeypatch.setenv("MEASURED_RATING_FILE", str(path))


def test_a_measured_pass_takes_one_late_link_of_a_room_lane_never_the_head_and_only_with_shadow_off(tmp_path, monkeypatch):
    _store_file(tmp_path, monkeypatch, [_entry(["review"], when=time.time() - 60)])
    pool = [_row("a", "a-best", 80.0), _row("a", "a-next", 75.0), _row("b", "b-other", 70.0), _row("d", "d-stealth", 50.0, quality=None, categories={})]
    pool[-1].update(quality=None, categories={})

    def plan(**more):
        module = _load(tmp_path, {"a"})
        pol = _pol(["review"], enabled=["a", "b", "c", "d"], **more)
        picked, _full = module.plan_lane("review", TIER, [dict(r) for r in pool], pol, usage_now={})
        return [m["id"] for m in picked], [m["id"] for m in picked if m.get("_measured_pass")]

    ids, marked = plan()                                                            # shadow is the default: the store is ignored
    assert marked == [] and "d-stealth" not in ids
    ids, marked = plan(measured_rating_shadow=False)
    assert marked == ["d-stealth"] and ids.index("d-stealth") >= 1 and ids[0] == "a-best", ids
    _store_file(tmp_path, monkeypatch, [_entry(["plan"], when=time.time() - 60)])   # a pass for another lane places nothing here
    assert plan(measured_rating_shadow=False)[1] == []


def test_a_measured_pass_clears_the_lead_lanes_floor_as_its_second_link_not_its_head(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    top, fast = _lead_row("nim", "top-80", quality=80.0, context=200000), _lead_row("groq", "fast-72", quality=72.0, context=200000)
    stealth = _lead_row("zz", "stealth-x", quality=None, context=200000)
    _store_file(tmp_path, monkeypatch, [dict(_entry(["lead"], when=time.time() - 60), provider="zz", id="stealth-x")])

    def lead(**more):
        pol = _lead_pol(enabled=["nim", "groq", "zz"], tiers={}, **more)
        return [m["id"] for m in module.plan_lead([dict(top), dict(fast), dict(stealth)], [], pol)]

    assert lead() == ["top-80", "fast-72"]                                          # shadow: unrated stays under the floor
    assert lead(measured_rating_shadow=False) == ["top-80", "stealth-x", "fast-72"]


# ------------------------------------------------------------------------------------------------ a model a subscription includes

def _included(**kw):
    """An unrated model of a subscription account: priced outside the plan (not free), prepaid by it (`_included`)."""
    return _row_of(**dict({"free": False, "_included": True}, **kw))


def test_an_included_unrated_model_qualifies_unless_its_account_is_spent_or_paced_out():
    store = {"models": {}}
    assert MR.qualifies(_included(), store, NOW) == (True, "")
    assert MR.qualifies(_included(), store, NOW, purse_spent=True) == (False, "its account's quota is spent or paced out for now")
    assert MR.qualifies(_included(free=None), store, NOW)[0] is True                        # no stated price: the plan pays it, it is not "unknown"
    assert MR.qualifies(_included(quality=61.0), store, NOW) == (False, "has a public rating")
    assert MR.qualifies(_included(), store, NOW, denied=True)[0] is False and MR.qualifies(_included(), store, NOW, local=True)[0] is False
    assert MR.qualifies(_included(), {"models": {"p|m-1": {"when": NOW - 3600, "stage": "done"}}}, NOW) == (False, "measured recently")
    assert MR.qualifies(_row_of(free=False), store, NOW) == (False, "not free")             # a priced model nobody prepays stays out
    assert MR.qualifies(_row_of(_included=True, free=True), store, NOW, purse_spent=True)[0] is True   # free outright: the purse is not asked


def test_the_catalogue_and_the_registry_say_what_a_subscription_includes():
    catalogue = {"models": {"s": [{"id": "stealth", "included": True}, {"id": "plain"}, {"id": "off", "included": False}], "o": [{"id": "x", "included": True}]}}
    assert set(MR.purse_rows(catalogue, {"s", "s-alias"})) == {"stealth", "plain", "off"} and MR.purse_rows({}, {"s"}) == {} and MR.purse_rows(None, {"s"}) == {}
    assert MR.draws_on_the_purse("included", "row") and not MR.draws_on_the_purse("included", "zero_rated") and not MR.draws_on_the_purse("free", "price")
    assert MR.purse_account({"id": "s", "class": "subscription"}) is True and MR.purse_account({"id": "n", "class": "native"}) is False
    entries = [{"id": "s", "class": "subscription"}, {"id": "n", "class": "native"}]
    assert MR.free_providers(entries, {"s", "n"}, set(), set(), lambda name: False) == ["s"]       # a subscription is read for its included models
    assert MR.free_providers(entries, {"n"}, set(), set(), lambda name: False) == []                   # ... only while its paid switch is on


def test_an_included_model_has_a_budget_of_its_own_counted_apart_from_the_accounts_free_calls():
    row = _included()
    assert MR.INCLUDED_DAILY == 30 and MR.spend_key(row) == "p|included" and MR.spend_key(_row_of()) == "p"
    assert MR.allowance_of({"id": "s"}, "m-1", included_daily=30) == 30 and MR.allowance_of({"id": "s"}, "m-1", included_daily=0) is None
    allowance = lambda r: MR.allowance_of({"id": "s"}, r["id"], included_daily=30)                       # noqa: E731
    picks, skipped = MR.plan_run([row], {"spend": {}}, NOW, allowance, 22)
    assert len(picks) == 1 and picks[0][1] == 30 and skipped == []                                       # all of the 30, not a tenth of it
    second = MR.plan_run([row, _included(id="m-2")], {"spend": {}}, NOW, allowance, 22)
    assert len(second[0]) == 1 and "8 calls left, 22 needed" in second[1][0][1]                         # the second measurement of the day does not fit
    free_spent = {"spend": {"p": {"day": MR.day_of(NOW), "calls": 300}}}
    assert len(MR.plan_run([row], free_spent, NOW, allowance, 22)[0]) == 1                               # free calls do not move the purse
    purse_spent = {"spend": {"p|included": {"day": MR.day_of(NOW), "calls": 10}}}
    assert MR.plan_run([row], purse_spent, NOW, allowance, 22)[0] == []                                  # 20 left
    assert MR.plan_run([row], {"spend": {}}, NOW, lambda r: MR.allowance_of({"id": "s"}, r["id"], included_daily=0), 22)[0] == []
    mixed, _ = MR.plan_run([_row_of(id="free-1"), row], {"spend": {}}, NOW, lambda r: 1000 if r["id"] == "free-1" else 30, 22)
    assert [r["id"] for r, _b in mixed] == ["free-1", "m-1"] and [b for _r, b in mixed] == [40, 30]    # the two counters do not meet


def test_an_included_model_auditions_only_on_the_lanes_a_purse_serves():
    assert MR.lanes_for(None, included=True) == ["lead", "review", "plan"]
    pol = {"roles": {"code": {"category": "overall"}, "strong": {"category": "reasoning"}}}              # the owner re-points two room lanes at what the test measures
    wide = ("lead", "code", "review", "strong", "plan")
    assert MR.lanes_for(pol, wide) == list(wide)                                                          # a free pass may stand on them ...
    assert MR.lanes_for(pol, wide, included=True) == ["lead", "review", "plan"]                           # ... an included model's never does
    store = {"models": {"p|m-1": dict(_entry(["review", "code"]), provider="p", id="m-1", included=True)}}
    assert MR.pass_routes(store, "review", NOW) == {("p", "m-1")} and MR.pass_routes(store, "code", NOW) == set()
    free = {"models": {"p|m-1": dict(_entry(["review", "code"]), provider="p", id="m-1")}}
    assert MR.pass_routes(free, "code", NOW) == {("p", "m-1")}


def test_an_included_pass_takes_a_late_link_of_a_purse_lane_while_its_account_is_not_spent(tmp_path, monkeypatch):
    _store_file(tmp_path, monkeypatch, [dict(_entry(["review"], when=time.time() - 60), included=True)])
    pool = [_row("a", "a-best", 80.0), _row("a", "a-next", 75.0), _row("b", "b-other", 70.0),
            dict(_row("d", "d-stealth", 50.0, quality=None, categories={}), free=True, _prepaid=True)]

    def plan(**row_more):
        module = _load(tmp_path, {"a"})
        rows = [dict(r) for r in pool]
        rows[-1].update(row_more)
        pol = _pol(["review"], enabled=["a", "b", "c", "d"], paid={"d": True}, measured_rating_shadow=False)
        picked, _full = module.plan_lane("review", TIER, rows, pol, usage_now={})
        return [m["id"] for m in picked], [m["id"] for m in picked if m.get("_measured_pass")]

    ids, marked = plan()
    assert marked == ["d-stealth"] and ids[0] == "a-best" and ids.index("d-stealth") >= 1, ids          # late, never the head, though its account is a paid one
    assert plan(_spent=1_900_000_000)[1] == []                                                            # the account is paced out: no link, as for its other paid models
    assert plan(_prepaid=False)[1] == []                                                                  # a priced model of a paid account is not made free by passing


def test_an_included_pass_does_not_take_the_leads_second_link_while_its_account_is_paced_out(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    top, fast = _lead_row("nim", "top-80", quality=80.0, context=200000), _lead_row("groq", "fast-72", quality=72.0, context=200000)
    stealth = _lead_row("zz", "stealth-x", quality=None, context=200000)
    _store_file(tmp_path, monkeypatch, [dict(_entry(["lead"], when=time.time() - 60), provider="zz", id="stealth-x", included=True)])

    def lead(**row_more):
        pol = _lead_pol(enabled=["nim", "groq", "zz"], tiers={}, measured_rating_shadow=False)
        return [m["id"] for m in module.plan_lead([dict(top), dict(fast), dict(stealth, **row_more)], [], pol)]

    assert lead() == ["top-80", "stealth-x", "fast-72"]
    assert lead(_spent=1_900_000_000) == ["top-80", "fast-72"]


# ------------------------------------------------------------------------------------------------ a model of a provider the owner marked

def test_a_pass_of_a_last_chance_marked_provider_reaches_a_purse_lane_though_its_rows_are_not_in_the_pool(tmp_path, monkeypatch):
    """The live case (2026-10-18): the account is marked last-chance, so every model of it is set aside from the ordinary pool and a measured pass
    found no row to place. `queued` is that set-aside: a pass is drawn from it, nothing else of it is."""
    _store_file(tmp_path, monkeypatch, [dict(_entry(["review"], when=time.time() - 60), included=True)])
    pool = [_row("a", "a-best", 80.0), _row("a", "a-next", 75.0), _row("b", "b-other", 70.0)]
    queued = [dict(_row("d", "d-stealth", 50.0, quality=None, categories={}), free=True, _prepaid=True),
              dict(_row("d", "d-other", 90.0), free=True, _prepaid=True)]

    def plan(shadow=False):
        module = _load(tmp_path, {"a"})
        pol = _pol(["review"], enabled=["a", "b", "c", "d"], paid={"d": True}, measured_rating_shadow=shadow)
        picked, _full = module.plan_lane("review", TIER, [dict(r) for r in pool], pol, usage_now={}, queued=[dict(r) for r in queued])
        return picked

    picked = plan()
    ids = [m["id"] for m in picked]
    assert [m["id"] for m in picked if m.get("_measured_pass")] == ["d-stealth"] and ids[0] == "a-best" and "d-other" not in ids, ids
    stamped = next(m for m in picked if m.get("_measured_pass"))
    assert stamped["_measured_until"] > time.time() + 13 * 86400                    # the pass's own moment: when + 14 days
    assert [m["id"] for m in plan(shadow=True) if m.get("_measured_pass")] == []
    module = _load(tmp_path, {"a"})
    only_pool, _full = module.plan_lane("review", TIER, [dict(r) for r in pool], _pol(["review"], enabled=["a", "b", "c", "d"], paid={"d": True},
                                                                                     measured_rating_shadow=False), usage_now={})
    assert not [m for m in only_pool if m.get("provider") == "d"]                   # without the set-aside there is nothing to place (the bug)


def test_the_deployment_of_a_measured_pass_is_stamped_with_its_lane_and_expiry(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    plain = module.as_entry("review-fb1", _lead_row("nim", "some-model", quality=60.0, context=200000))
    assert "measured_pass" not in (plain.get("model_info") or {})
    entry = module.as_entry("review-fb1", dict(_lead_row("nim", "some-model", quality=None, context=200000), _measured_pass=True, _measured_until=1_900_000_000.7))
    assert entry["model_info"]["measured_pass"] == {"lane": "review", "until": 1_900_000_000} and entry["model_info"]["max_input_tokens"] == 200000


def test_a_pass_of_a_marked_provider_is_the_leads_second_link_though_the_lead_tier_excludes_it_from_the_free_fill(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    marked = [_lead_row("zz", "zz-%d" % n, quality=90.0 - n, context=200000) for n in range(3)] + [_lead_row("zz", "stealth-x", quality=None, context=200000)]
    free = [_lead_row("nim", "top-80", quality=80.0, context=200000), _lead_row("groq", "fast-72", quality=72.0, context=200000)]
    _store_file(tmp_path, monkeypatch, [dict(_entry(["lead"], when=time.time() - 60), provider="zz", id="stealth-x", included=True)])

    def lead(**more):
        pol = _lead_pol(enabled=["nim", "groq", "zz"], tiers={}, lead={"zz": 1}, lead_tier={"exclude_providers": ["zz"]}, **more)
        rows = module.plan_lead([dict(r) for r in free], [dict(r) for r in marked], pol)
        return [m["id"] for m in rows], rows

    ids, _rows = lead()
    assert "stealth-x" not in ids                                                   # shadow: the marked provider's best three stand, the unrated one is cut
    ids, rows = lead(measured_rating_shadow=False)
    assert ids[0] == "zz-0" and ids[1] == "stealth-x", ids
    assert rows[1]["_measured_pass"] and rows[1]["_measured_until"] > time.time()
