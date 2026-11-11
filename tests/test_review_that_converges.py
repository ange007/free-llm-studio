"""rig-bridge-2026-09-28-review-that-converges (bridge.py): verdict by rule, reviewer rotation, the
static reviewer, the arbiter, and implementer escalation.

Each section tests one numbered item of the task in isolation, then `TestLandReviewRoundIntegration`
exercises the shared landing tail (`land_review_round`, the function both `collect_reviewer_verdicts`
and `start_reviewer`'s static path call) end to end, including the two named replay scenarios:
pie-js-12 (minor-only findings, model said `changes`, must land `ok`) and a kontrl-tariff-34-shaped
task (auto_fix_rounds spent, run red, must escalate).
"""
import conftest


# --------------------------------------------------------------------------------------------------
# 1. Verdict by rule
# --------------------------------------------------------------------------------------------------

def test_minor_only_findings_become_ok_pie_js_12(bridge):
    """pie-js-12: 446/446 green, two MINOR findings (a timestamp, partly ticked checkboxes), model
    verdict `changes`. The rule must say `ok`."""
    findings = [
        {"severity": "minor", "where": "PROJECT-MAP.md", "what": "timestamp not refreshed"},
        {"severity": "minor", "where": "docs/TASKS/x.md", "what": "a checkbox left unticked"},
    ]
    verdict = bridge.module.verdict_by_rule(bridge.module.VERDICT_CHANGES, findings)
    assert verdict == bridge.module.VERDICT_OK


def test_a_major_finding_keeps_changes_even_if_the_model_said_ok(bridge):
    findings = [{"severity": "major", "where": "app.py:10", "what": "breaks auth"}]
    verdict = bridge.module.verdict_by_rule(bridge.module.VERDICT_OK, findings)
    assert verdict == bridge.module.VERDICT_CHANGES


def test_a_blocker_finding_keeps_changes(bridge):
    findings = [{"severity": "blocker", "where": "app.py", "what": "drops the table"}]
    assert bridge.module.verdict_by_rule(bridge.module.VERDICT_CHANGES, findings) == bridge.module.VERDICT_CHANGES


def test_nit_severity_counts_as_minor(bridge):
    findings = [{"severity": "nit", "where": "x.py", "what": "style"}]
    assert bridge.module.verdict_by_rule(bridge.module.VERDICT_CHANGES, findings) == bridge.module.VERDICT_OK


def test_empty_findings_on_changes_pass_through_unchanged(bridge):
    """No structured findings at all - the rule has nothing to grade, so it must not invent an `ok`."""
    assert bridge.module.verdict_by_rule(bridge.module.VERDICT_CHANGES, []) == bridge.module.VERDICT_CHANGES
    assert bridge.module.verdict_by_rule(bridge.module.VERDICT_CHANGES, None) == bridge.module.VERDICT_CHANGES


def test_no_verdict_passes_through_unchanged(bridge):
    findings = [{"severity": "major", "where": "x", "what": "y"}]
    assert bridge.module.verdict_by_rule(bridge.module.VERDICT_NONE, findings) == bridge.module.VERDICT_NONE
    assert bridge.module.verdict_by_rule(bridge.module.VERDICT_NONE, []) == bridge.module.VERDICT_NONE


def test_a_diagnosis_without_a_blocker_passes_through_unchanged(bridge):
    findings = [{"severity": "minor", "where": "x", "what": "y"}]
    assert bridge.module.verdict_by_rule(bridge.module.VERDICT_DIAGNOSIS, findings) == bridge.module.VERDICT_DIAGNOSIS
    assert bridge.module.verdict_by_rule(bridge.module.VERDICT_DIAGNOSIS, []) == bridge.module.VERDICT_DIAGNOSIS


def test_a_diagnosis_with_a_blocker_or_major_finding_is_changes_and_goes_through_the_fix_loop(bridge):
    for severity in ("blocker", "major"):
        findings = [{"severity": severity, "where": "x", "what": "the diff describes another task"}]
        assert bridge.module.verdict_by_rule(bridge.module.VERDICT_DIAGNOSIS, findings) == bridge.module.VERDICT_CHANGES


# --------------------------------------------------------------------------------------------------
# 2. Rotation
# --------------------------------------------------------------------------------------------------

def test_model_family_strips_provider_and_version(bridge):
    fam = bridge.module.model_family
    assert fam("openrouter/deepseek/deepseek-chat-v3.1:free") == "deepseek"
    assert fam("nvidia_nim/deepseek-ai/deepseek-v4.1-flash") == "deepseek"
    assert fam("mistral/ministral-14b-latest") == "ministral"
    assert fam("gemini/gemini-2.5-flash") == "gemini"


_FAKE_TIERS = [
    {"alias": "review-static", "model": "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b", "costs": False},
    {"alias": "review", "model": "openrouter/z-ai/glm-4.6:free", "costs": False},
    {"alias": "reasoning", "model": "openrouter/deepseek/deepseek-r1:free", "costs": False},
    {"alias": "arbiter", "model": "nvidia_nim/deepseek-ai/deepseek-v4.1-flash", "costs": False},
    {"alias": "plan-paid", "model": "mistral/mistral-large-latest", "costs": True, "budget": 5.0},
    {"alias": "code", "model": "openrouter/z-ai/glm-4.6:free", "costs": False},
]


def test_round_one_picks_the_static_lane_first(bridge):
    bridge.module.litellm_tiers = lambda: _FAKE_TIERS
    lane = bridge.module.next_review_lane({}, implementer_family=None)
    assert lane == bridge.module.STATIC_REVIEW_LANE


def test_rotation_skips_lanes_already_used_this_task(bridge):
    bridge.module.litellm_tiers = lambda: _FAKE_TIERS
    prow = {"review_models": [bridge.module.STATIC_REVIEW_LANE]}
    lane = bridge.module.next_review_lane(prow, implementer_family=None)
    assert lane == "review"
    prow["review_models"].append("review")
    lane2 = bridge.module.next_review_lane(prow, implementer_family=None)
    assert lane2 == "reasoning"


def test_rotation_skips_the_implementers_own_family(bridge):
    bridge.module.litellm_tiers = lambda: _FAKE_TIERS
    # review's own model is glm-4.6:free - same family as the implementer below.
    prow = {"review_models": [bridge.module.STATIC_REVIEW_LANE]}
    lane = bridge.module.next_review_lane(prow, implementer_family="glm")
    assert lane == "reasoning"


def test_rotation_relaxes_the_family_rule_before_repeating_a_lane(bridge):
    bridge.module.litellm_tiers = lambda: _FAKE_TIERS
    pool = ("review",)
    prow = {"review_models": []}
    # "review" is the only lane in the pool, and it happens to match the implementer's family -
    # relaxing the family rule (not the "already used" rule) must still return it rather than "review".
    lane = bridge.module.next_review_lane(prow, implementer_family="glm", pool=pool)
    assert lane == "review"


def test_rotation_falls_back_to_a_repeat_lane_when_the_pool_is_exhausted(bridge):
    bridge.module.litellm_tiers = lambda: _FAKE_TIERS
    prow = {"review_models": list(bridge.module.REVIEW_CAPABLE_LANES)}
    lane = bridge.module.next_review_lane(prow, implementer_family=None)
    assert lane in bridge.module.REVIEW_CAPABLE_LANES


def test_lane_available(bridge):
    bridge.module.litellm_tiers = lambda: _FAKE_TIERS
    assert bridge.module.lane_available("review-static") is True
    assert bridge.module.lane_available("no-such-lane") is False


# --------------------------------------------------------------------------------------------------
# 3. Static reviewer
# --------------------------------------------------------------------------------------------------

def test_extract_json_object_plain(bridge):
    data = bridge.module._extract_json_object('{"verdict": "ok", "findings": []}')
    assert data == {"verdict": "ok", "findings": []}


def test_extract_json_object_fenced(bridge):
    text = 'Here you go:\n```json\n{"verdict": "changes", "findings": []}\n```\nthanks'
    data = bridge.module._extract_json_object(text)
    assert data == {"verdict": "changes", "findings": []}


def test_parse_static_review_valid(bridge):
    text = ('{"verdict": "changes", "findings": [{"severity": "major", "where": "a.py", '
            '"what": "bug"}], "need_more": ["b.py"]}')
    verdict, findings, need_more = bridge.module.parse_static_review(text)
    assert verdict == "changes"
    assert findings == [{"severity": "major", "where": "a.py", "what": "bug"}]
    assert need_more == ["b.py"]


def test_parse_static_review_nit_becomes_minor(bridge):
    text = '{"verdict": "changes", "findings": [{"severity": "nit", "where": "a.py", "what": "style"}]}'
    _verdict, findings, _more = bridge.module.parse_static_review(text)
    assert findings[0]["severity"] == "minor"


def test_parse_static_review_missing_verdict_fails(bridge):
    assert bridge.module.parse_static_review('{"findings": []}') is None


def test_parse_static_review_not_json_fails(bridge):
    assert bridge.module.parse_static_review("I cannot answer in JSON, sorry.") is None


def test_parse_static_review_findings_not_a_list_fails(bridge):
    assert bridge.module.parse_static_review('{"verdict": "ok", "findings": "none"}') is None


def test_run_static_review_falls_back_when_lane_missing(bridge):
    bridge.module.lane_available = lambda name, tiers=None: False
    result = bridge.module.run_static_review("cid1", ["demo"], "task/x", row={})
    assert result is None
    # logged once: the second call must not raise or re-log (best-effort - just must not crash twice).
    row = bridge.module.recall_goal("cid1")
    assert row.get("static_lane_missing_told") is True


def test_run_static_review_falls_back_when_bundle_over_cap(bridge):
    bridge.module.lane_available = lambda name, tiers=None: True
    bridge.module.build_review_bundle = lambda cid, row=None: ("way too much text", True)
    result = bridge.module.run_static_review("cid2", ["demo"], "task/x", row={})
    assert result is None


def test_run_static_review_retries_once_on_invalid_json_then_falls_back(bridge):
    bridge.module.lane_available = lambda name, tiers=None: True
    bridge.module.build_review_bundle = lambda cid, row=None: ("bundle text", False)
    calls = []

    def fake_completion(lane, system, user, room=None, task=None, **kw):
        calls.append(task)
        return "not json at all"

    bridge.module.gateway_chat_completion = fake_completion
    result = bridge.module.run_static_review("cid3", ["demo"], "task/x", row={})
    assert result is None
    assert calls == ["review-static", "review-static"]


def test_run_static_review_lands_a_verdict(bridge):
    bridge.module.lane_available = lambda name, tiers=None: True
    bridge.module.build_review_bundle = lambda cid, row=None: ("bundle text", False)
    bridge.module.gateway_chat_completion = (
        lambda lane, system, user, room=None, task=None, **kw:
        '{"verdict": "ok", "findings": []}')
    result = bridge.module.run_static_review("cid4", ["demo"], "task/x", row={})
    assert result is not None
    verdict, findings, spoken, model = result
    assert verdict == "ok"
    assert findings == []
    assert model == bridge.module.STATIC_REVIEW_LANE
    assert spoken


def test_run_static_review_need_more_gets_a_second_pass(bridge):
    bridge.module.lane_available = lambda name, tiers=None: True
    bridge.module.build_review_bundle = lambda cid, row=None: ("bundle text", False)
    bridge.module._bundle_touched_files = lambda cid, project, branch, paths, budget: (
        ["### extra.py\n```\nmore context\n```"], False)
    replies = iter([
        '{"verdict": "changes", "findings": [], "need_more": ["extra.py"]}',
        '{"verdict": "ok", "findings": []}',
    ])
    seen_tasks = []

    def fake_completion(lane, system, user, room=None, task=None, **kw):
        seen_tasks.append(task)
        return next(replies)

    bridge.module.gateway_chat_completion = fake_completion
    result = bridge.module.run_static_review("cid5", ["demo"], "task/x", row={})
    assert result is not None
    verdict, findings, _spoken, _model = result
    assert verdict == "ok"                       # the second, more-informed pass wins
    assert seen_tasks == ["review-static", "review-static-more"]


# --------------------------------------------------------------------------------------------------
# 4. Arbiter
# --------------------------------------------------------------------------------------------------

def test_repeated_disputed_findings_matches_by_where_and_normalised_what(bridge):
    prev = {"findings": [{"severity": "major", "where": "app.py:10", "what": "Missing null check!"}]}
    cur = {"findings": [{"severity": "major", "where": "app.py:10", "what": "missing null check"}]}
    disputed = bridge.module.repeated_disputed_findings(prev, cur)
    assert len(disputed) == 1


def test_repeated_disputed_findings_ignores_a_new_complaint(bridge):
    prev = {"findings": [{"severity": "major", "where": "a.py", "what": "x"}]}
    cur = {"findings": [{"severity": "major", "where": "b.py", "what": "y"}]}
    assert bridge.module.repeated_disputed_findings(prev, cur) == []


def test_apply_arbiter_rulings_drops_dismissed_findings(bridge):
    disputed = [{"severity": "major", "where": "a.py", "what": "missing null check"}]
    findings = disputed + [{"severity": "minor", "where": "b.py", "what": "typo"}]
    rulings = [{"id": "F1", "upheld": False, "why": "fixed in round 2"}]
    kept = bridge.module.apply_arbiter_rulings(findings, disputed, rulings)
    assert kept == [{"severity": "minor", "where": "b.py", "what": "typo"}]


def test_apply_arbiter_rulings_keeps_upheld_findings(bridge):
    disputed = [{"severity": "major", "where": "a.py", "what": "missing null check"}]
    rulings = [{"id": "F1", "upheld": True, "why": "still broken"}]
    kept = bridge.module.apply_arbiter_rulings(disputed, disputed, rulings)
    assert kept == disputed


def test_maybe_run_arbiter_respects_the_daily_cap(bridge):
    bridge.module.lane_available = lambda name, tiers=None: True
    bridge.module.arbiter_daily_count = lambda bump=False: bridge.module.ARBITER_DAILY_CAP
    disputed = [{"severity": "major", "where": "a.py", "what": "x"}]
    assert bridge.module.maybe_run_arbiter("cid", {}, disputed) is None


def test_maybe_run_arbiter_skips_when_lane_missing(bridge):
    bridge.module.lane_available = lambda name, tiers=None: False
    disputed = [{"severity": "major", "where": "a.py", "what": "x"}]
    assert bridge.module.maybe_run_arbiter("cid", {}, disputed) is None


def test_maybe_run_arbiter_returns_rulings_and_bumps_the_counter(bridge, tmp_path):
    bridge.module.lane_available = lambda name, tiers=None: True
    bridge.module.gateway_chat_completion = (
        lambda lane, system, user, room=None, task=None, **kw:
        '{"rulings": [{"id": "F1", "upheld": true, "why": "still there"}]}')
    disputed = [{"severity": "major", "where": "a.py", "what": "x"}]
    before = bridge.module.arbiter_daily_count()
    rulings = bridge.module.maybe_run_arbiter("cid", {"outcome_note": "fixed it"}, disputed, bundle="b")
    assert rulings == [{"id": "F1", "finding": "", "upheld": True, "why": "still there"}]
    assert bridge.module.arbiter_daily_count() == before + 1


# --------------------------------------------------------------------------------------------------
# 5. Implementer escalation
# --------------------------------------------------------------------------------------------------

def test_escalation_lane_prefers_reasoning(bridge):
    tiers = [{"alias": "reasoning", "model": "openrouter/x", "costs": False},
             {"alias": "plan-paid", "model": "mistral/y", "costs": True, "budget": 5.0}]
    assert bridge.module.escalation_lane(tiers) == "reasoning"


def test_escalation_lane_never_reaches_the_paid_last_rung_even_with_a_budget(bridge):
    # `plan-paid` / `last-chance` open only through `rotate_worker` once every free rung failed - a one-off escalation does not spend money.
    tiers = [{"alias": "plan-paid", "model": "mistral/y", "costs": True, "budget": 5.0}]
    assert bridge.module.escalation_lane(tiers) == "reasoning"
    tiers = [{"alias": "last-chance", "model": "openrouter/z", "costs": True, "budget": 5.0}]
    assert bridge.module.escalation_lane(tiers) == "reasoning"


def test_escalation_lane_with_a_zero_budget_plan_paid_is_still_the_free_rung(bridge):
    tiers = [{"alias": "plan-paid", "model": "mistral/y", "costs": True, "budget": 0}]
    assert bridge.module.escalation_lane(tiers) == "reasoning"


def test_escalate_implementer_no_op_before_rounds_are_spent(bridge):
    prow = {"branch": "task/x", "auto_fix_rounds": 0, "test_green": False}
    assert bridge.module.escalate_implementer("cid", prow) is False


def test_escalate_implementer_no_op_when_not_red(bridge):
    prow = {"branch": "task/x", "auto_fix_rounds": bridge.module.AUTO_FIX_ROUNDS_MAX, "rounds_split": 1, "test_green": True}
    bridge.module.preview_build_failed = lambda cid: False
    assert bridge.module.escalate_implementer("cid", prow) is False


def test_escalate_implementer_fires_once_when_spent_and_red(bridge):
    switched = []
    delivered = []
    bridge.module.switch_and_verify = lambda cid, name, tries=2: switched.append((cid, name)) or True
    bridge.module.deliver_review = lambda cid, branch, note, projects=None: delivered.append(note) or True
    bridge.module.card_note = lambda cid, text: None
    bridge.module.preview_build_failed = lambda cid: False
    cid = "kontrl-like"
    bridge.module.save_goal(cid, {"branch": "task/x", "projects": ["kontrl"],
                                  "auto_fix_rounds": bridge.module.AUTO_FIX_ROUNDS_MAX, "rounds_split": 1,
                                  "test_green": False, "test_line": "2 failed of 434"})
    ran = bridge.module.escalate_implementer(cid)
    assert ran is True
    assert switched and switched[0][1] == "reasoning"
    assert delivered
    row = bridge.module.recall_goal(cid)
    assert row["escalated"] is True
    assert row["escalated_lane"] == "reasoning"
    assert row["auto_fix_rounds"] == bridge.module.AUTO_FIX_ROUNDS_MAX + 1
    # a second call must not escalate again.
    switched.clear()
    ran2 = bridge.module.escalate_implementer(cid)
    assert ran2 is False
    assert not switched


def test_escalate_implementer_fires_on_a_failed_preview_even_if_green(bridge):
    bridge.module.switch_and_verify = lambda cid, name, tries=2: True
    bridge.module.deliver_review = lambda cid, branch, note, projects=None: True
    bridge.module.card_note = lambda cid, text: None
    bridge.module.preview_build_failed = lambda cid: True
    prow = {"branch": "task/x", "projects": ["demo"],
           "auto_fix_rounds": bridge.module.AUTO_FIX_ROUNDS_MAX, "rounds_split": 1, "test_green": True}
    assert bridge.module.escalate_implementer("cid-preview", prow) is True


def test_escalate_implementer_refuses_without_a_branch(bridge):
    prow = {"auto_fix_rounds": bridge.module.AUTO_FIX_ROUNDS_MAX, "rounds_split": 1, "test_green": False}
    bridge.module.preview_build_failed = lambda cid: False
    assert bridge.module.escalate_implementer("cid-no-branch", prow) is False


# --------------------------------------------------------------------------------------------------
# Integration: land_review_round (the shared tail collect_reviewer_verdicts and start_reviewer's
# static path both call)
# --------------------------------------------------------------------------------------------------

def _stub_landing_deps(bridge_module):
    bridge_module.branch_head = lambda cid, project: "deadbeef"
    bridge_module.publish_merge_gate = lambda cid: None
    said = []
    bridge_module.say_verdict = lambda cid, branch, verdict, text: said.append((cid, verdict, text))
    return said


def test_land_review_round_pie_js_12_becomes_ok(bridge):
    """The full replay shape: a `changes` verdict, two minor findings - must land `review_ok=True`,
    `review_verdict="ok"`, and never enter the auto-fix loop."""
    said = _stub_landing_deps(bridge.module)
    auto_fix_calls = []
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: auto_fix_calls.append(parent) or True
    cid = "pie-js-12-like"
    bridge.module.save_goal(cid, {"branch": "task/pie-js-12", "projects": ["components/pie-js"]})
    findings = [
        {"severity": "minor", "where": "PROJECT-MAP.md", "what": "timestamp not refreshed"},
        {"severity": "minor", "where": "docs/TASKS/x.md", "what": "checkbox left unticked"},
    ]
    # a real round always carries its reviewer pick (`start_reviewer`); a strong one, so the verdict card is the round's own (a round with no pick is
    # weak, and a weak ok with its second review on the way is no card, `landing`)
    verdict = bridge.module.land_review_round(cid, "review", bridge.module.VERDICT_CHANGES,
                                              findings, "changes requested",
                                              pick={"model": "m", "overall": 90.0, "floor": 60.0, "author_overall": None})
    assert verdict == bridge.module.VERDICT_OK
    row = bridge.module.recall_goal(cid)
    assert row["review_ok"] is True
    assert row["review_verdict"] == bridge.module.VERDICT_OK
    assert row["review_verdict_model"] == bridge.module.VERDICT_CHANGES
    assert row["review_models"] == ["review"]
    assert not auto_fix_calls, "a rule-derived ok must not enter the auto-fix loop"
    assert said and said[0][1] == bridge.module.VERDICT_OK


def test_land_review_round_kontrl_tariff_34_escalates(bridge):
    """auto_fix_rounds already spent, run red - the round must escalate instead of asking a person."""
    _stub_landing_deps(bridge.module)
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: False   # policy caps it
    escalated = []
    bridge.module.escalate_implementer = lambda cid, prow=None: escalated.append(cid) or True
    cid = "kontrl-tariff-34-like"
    bridge.module.save_goal(cid, {"branch": "task/kontrl-tariff-34", "projects": ["kontrl"],
                                  "auto_fix_rounds": bridge.module.AUTO_FIX_ROUNDS_MAX, "rounds_split": 1,
                                  "test_green": False, "test_line": "2 failed of 434"})
    findings = [{"severity": "major", "where": "TariffBenefitsTest.php:40",
                "what": "makeAdmin() does not assign the API-guard role"}]
    bridge.module.land_review_round(cid, "review", bridge.module.VERDICT_CHANGES, findings, "fix your test")
    assert escalated == [cid]


def test_land_review_round_records_rotation_across_two_rounds(bridge):
    _stub_landing_deps(bridge.module)
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: True
    cid = "rotation-room"
    bridge.module.save_goal(cid, {"branch": "task/x", "projects": ["demo"]})
    findings = [{"severity": "major", "where": "a.py", "what": "bug"}]
    bridge.module.land_review_round(cid, "review-static", bridge.module.VERDICT_CHANGES, findings, "text")
    bridge.module.land_review_round(cid, "review", bridge.module.VERDICT_OK, [], "text2")
    row = bridge.module.recall_goal(cid)
    assert row["review_models"] == ["review-static", "review"]
    assert row["review_rounds"] == 1    # round 1 named no usable line: no verdict, so not a round (2026-10-10)
    assert len(row["review_rounds_history"]) == 2


def test_land_review_round_arbiter_drops_a_dismissed_repeat(bridge):
    """A finding repeated across two rounds, with the room's own claim in between that it fixed it,
    goes to the arbiter - a dismissal must drop it from the second round's recorded findings and let
    the round land `ok` if nothing else is above minor."""
    _stub_landing_deps(bridge.module)
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: True
    bridge.module.build_review_bundle = lambda cid, row=None: ("bundle", False)
    bridge.module.lane_available = lambda name, tiers=None: True
    bridge.module.gateway_chat_completion = (
        lambda lane, system, user, room=None, task=None, **kw:
        '{"rulings": [{"id": "F1", "upheld": false, "why": "actually removed"}]}')
    cid = "arbiter-room"
    bridge.module.save_goal(cid, {"branch": "task/x", "projects": ["demo"],
                                  "outcome_note": "removed the stale import as asked"})
    finding = {"severity": "major", "where": "a.py:3", "what": "stale import"}
    bridge.module.land_review_round(cid, "review-static", bridge.module.VERDICT_CHANGES, [finding], "round 1")
    verdict2 = bridge.module.land_review_round(cid, "review", bridge.module.VERDICT_CHANGES, [dict(finding)],
                                               "round 2, still there")
    row = bridge.module.recall_goal(cid)
    assert row["arbiter_rulings"][0]["upheld"] is False
    assert row["review_findings"] == []
    assert verdict2 == bridge.module.VERDICT_OK


def test_land_review_round_arbiter_upholds_a_real_repeat(bridge):
    _stub_landing_deps(bridge.module)
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: True
    bridge.module.build_review_bundle = lambda cid, row=None: ("bundle", False)
    bridge.module.lane_available = lambda name, tiers=None: True
    bridge.module.gateway_chat_completion = (
        lambda lane, system, user, room=None, task=None, **kw:
        '{"rulings": [{"finding": "a.py — stale import", "upheld": true, "why": "still there"}]}')
    cid = "arbiter-room-2"
    bridge.module.save_goal(cid, {"branch": "task/x", "projects": ["demo"],
                                  "outcome_note": "I removed it"})
    finding = {"severity": "major", "where": "a.py:3", "what": "stale import"}
    bridge.module.land_review_round(cid, "review-static", bridge.module.VERDICT_CHANGES, [finding], "r1")
    verdict2 = bridge.module.land_review_round(cid, "review", bridge.module.VERDICT_CHANGES, [dict(finding)], "r2")
    row = bridge.module.recall_goal(cid)
    assert row["review_findings"] == [finding]
    assert verdict2 == bridge.module.VERDICT_CHANGES
