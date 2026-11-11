"""rig-bridge-2026-10-03-the-reviewer-is-the-authors-model and the bridge half of
rig-model-2026-10-03-a-room-talks-to-three-models.

The fixtures are the live gateway as read on 2026-10-03 (LXC 104): `code`, `review` and `reasoning` are headed by
`openrouter/free` (no rating), `strong` by kimi-k3 (agentic 80), `plan` by gemini-3.5-flash-lite (59.7),
`review-static` by laguna-xs-2.1 (not in the index; `lagunaxs2` is a different model). A room authored on `code`
was served nemotron-3-super (agentic 11.2).
"""
import contextlib
import importlib
import sys

import conftest
import pytest

BEFORE = "86a390d"          # origin/main before this change: rigcore as the reviewer rotation stood

INDEX = {
    "kimik3": {"agentic": 80.0, "overall": 75.0},
    "glm5.3": {"agentic": 77.5, "overall": 70.0},
    "qwen3.827b": {"agentic": 78.7, "overall": 68.3},
    "gemini3.5flash": {"agentic": 67.2, "overall": 66.5},
    "gemini3.5flashlite": {"agentic": 59.7, "overall": 59.6},
    "nemotron3super120ba12b": {"agentic": 11.2, "overall": 53.3},
    "gptoss20b": {"agentic": 7.9, "overall": 51.4},
    "lagunaxs2": {"agentic": 20.9, "overall": 32.0},
    "lagunas2.1": {"overall": 53.0},
}


def row(alias, model, weight=None, paid=False):
    return {"alias": alias, "model": model, "costs": paid, "weight": weight}


TIERS = [
    row("code", "openrouter/openrouter/free", 20), row("code", "nvidia_nim/nvidia/nemotron-3-super-120b-a12b", 0),
    row("review", "openrouter/openrouter/free", 20), row("reasoning", "openrouter/openrouter/free", 20),
    row("strong", "nvidia_nim/moonshotai/kimi-k3", 20), row("strong", "nvidia_nim/z-ai/glm-5.3", 0),
    row("plan", "gemini/gemini-3.5-flash-lite", 20),
    row("review-static", "nvidia_nim/poolside/laguna-xs-2.1", 1),
]


@contextlib.contextmanager
def old_rigcore(tmp_path):
    """rigcore as it stood at BEFORE, imported fresh; the path and the module cache are restored afterwards so
    no later test sees the old package."""
    saved = list(sys.path)
    try:
        conftest.load_rigcore_at(BEFORE, tmp_path)
    except AssertionError as error:                                  # the base commit is not in this checkout
        pytest.skip(str(error))
    try:
        yield importlib
    finally:
        sys.path[:] = saved
        conftest._purge_rigcore()


@pytest.fixture
def ind(bridge):
    import rigcore.review.independence as module
    return module


# ----------------------------------------------------------------------------- the reviewer lane rule

def test_a_nemotron_author_is_reviewed_by_kimi_on_strong(ind):
    pick = ind.choose_reviewer_lane("nvidia_nim/nvidia/nemotron-3-super-120b-a12b", TIERS, INDEX)
    assert (pick["lane"], pick["model"], pick["reason"], pick["same_model"]) == (
        "strong", "nvidia_nim/moonshotai/kimi-k3", "independent", False)
    assert pick["author_rating"] == 11.2 and pick["rating"] == 80.0


def test_the_short_served_name_still_finds_the_authors_rating(ind):
    """The spend log says `nemotron-3-super`; the index key carries the size tail."""
    assert ind.rating_of("nemotron-3-super", INDEX) == 11.2
    assert ind.rating_of("nvidia_nim/poolside/laguna-xs-2.1", INDEX) is None     # lagunaxs2 is another model


def test_the_lane_head_is_the_heaviest_deployment_not_the_first(ind):
    tiers = [row("strong", "standby/model", 0), row("strong", "nvidia_nim/moonshotai/kimi-k3", 20)]
    assert ind.lane_head(tiers, "strong") == "nvidia_nim/moonshotai/kimi-k3"


def test_a_kimi_author_gets_a_different_model_and_it_is_labelled_lower_rated(ind):
    low = dict(INDEX, **{"glm5.3": {"agentic": 77.5, "overall": 60.0}})              # the `strong` chain's glm-5.3 link under the bar: no chain reads
    pick = ind.choose_reviewer_lane("moonshotai/kimi-k3", TIERS, low)
    assert pick["lane"] == "plan" and pick["same_model"] is False
    assert pick["reason"] == "lower-rated reviewer"
    # with that link at the bar the `strong` chain reads (the head is the author, the gateway walks past it): that lane is picked (chain readers)
    chain = ind.choose_reviewer_lane("moonshotai/kimi-k3", TIERS, INDEX)
    assert chain["lane"] == "strong" and chain["reason"] == ind.CHAIN_READER and chain["same_model"] is False and chain["chain_reader"] == "glm53"


def test_only_the_authors_own_lane_answering_is_recorded_as_same_model_review(ind):
    pick = ind.choose_reviewer_lane("moonshotai/kimi-k3", [row("strong", "nvidia_nim/moonshotai/kimi-k3", 20)], INDEX)
    assert (pick["lane"], pick["same_model"], pick["reason"]) == ("strong", True, "same-model review")


def test_an_unknown_author_model_is_never_independent(ind):
    pick = ind.choose_reviewer_lane("", TIERS, INDEX)
    assert pick["reason"] == "author model unknown" and pick["lane"] == "strong"


def test_an_unrated_head_is_not_eligible_even_when_it_differs(ind):
    tiers = [row("review-static", "nvidia_nim/poolside/laguna-xs-2.1", 1), row("review", "openrouter/openrouter/free", 20)]
    pick = ind.choose_reviewer_lane("nvidia_nim/nvidia/nemotron-3-super-120b-a12b", tiers, INDEX)
    assert pick["reason"] == "unrated reviewer"


def test_a_paid_lane_is_never_a_reviewer(ind):
    tiers = [row("strong", "openrouter/some/paid-model", 20, paid=True)]
    pick = ind.choose_reviewer_lane("nemotron-3-super", tiers, INDEX)
    assert pick["reason"] == "no lane answered"


def test_a_lane_the_gateway_marks_down_is_skipped(ind):
    tiers = [dict(row("strong", "nvidia_nim/moonshotai/kimi-k3", 20), state="down"), row("plan", "gemini/gemini-3.5-flash-lite", 20)]
    assert ind.choose_reviewer_lane("nemotron-3-super", tiers, INDEX)["lane"] == "plan"


def test_a_lane_not_used_by_this_task_wins_between_equal_ratings(ind):
    tiers = [row("strong", "nvidia_nim/moonshotai/kimi-k3", 20), row("review", "nvidia_nim/moonshotai/kimi-k3", 20)]
    assert ind.choose_reviewer_lane("nemotron-3-super", tiers, INDEX, used=["strong"])["lane"] == "review"


def test_the_old_rotation_would_have_sent_a_nemotron_author_to_the_unrated_static_lane(tmp_path):
    """Regression: the family-name rule (rigcore before this change) picked `review-static` (unrated) first."""
    with old_rigcore(tmp_path) as importlib:
        static = importlib.import_module("rigcore.review.static")
        static._gateway.litellm_tiers = lambda: TIERS
        assert static.next_review_lane({}, "nemotron") == "review-static"


# ------------------------------------------------------------------------------- the author's served model

def test_the_authors_model_is_the_dominant_served_model_of_its_spend_rows(ind):
    rows = [{"served": "nvidia/nemotron-3-super-120b-a12b", "ok": True}] * 5 + [{"served": "kimi-k3", "ok": True}] * 2 \
        + [{"served": "kimi-k3", "ok": False}] * 9
    model, source = ind.author_model("c1", {}, TIERS, rows_fn=lambda alias: rows)
    assert (model, source) == ("nvidia/nemotron-3-super-120b-a12b", "spend")


def test_without_spend_rows_the_lane_head_stands_in_and_says_so(ind, bridge):
    bridge.module.conversation_model = lambda cid: "strong"
    assert ind.author_model("c1", {}, TIERS, rows_fn=lambda alias: None) == ("nvidia_nim/moonshotai/kimi-k3", "lane head")


def test_pick_for_task_reads_the_spend_rows_and_the_index(ind):
    rows = [{"served": "nvidia/nemotron-3-super-120b-a12b", "ok": True}] * 3
    pick = ind.pick_for_task("c1", {}, tiers=TIERS, index=INDEX, rows_fn=lambda alias: rows)
    assert pick["lane"] == "strong" and pick["author_source"] == "spend"


# ----------------------------------------------------------------------------------------- findings rules

DIFF = """diff --git a/app/a.py b/app/a.py
--- a/app/a.py
+++ b/app/a.py
@@ -10,3 +10,4 @@ def f():
     x = 1
+    y = x / 0
     return x
diff --git a/docs/n.md b/docs/n.md
--- a/docs/n.md
+++ b/docs/n.md
@@ -1,1 +1,2 @@
 hello
+world
"""


def test_findings_outside_the_diff_or_without_a_line_are_dropped_and_counted():
    import rigcore.review.anchors as A
    findings = [
        {"severity": "major", "where": "app/a.py:11", "what": "divides by zero -> guard it"},
        {"severity": "major", "where": "app/a.py:300", "what": "bug far away"},
        {"severity": "blocker", "where": "app/other.py:3", "what": "a file the diff does not touch"},
        {"severity": "major", "where": "app/a.py", "what": "no line given"},
    ]
    kept, counts = A.filter_findings(findings, DIFF)
    assert [f["where"] for f in kept] == ["app/a.py:11"]
    assert counts["dropped_unanchored"] == 3 and counts["anchor_checked"] is True


def test_minor_and_style_only_findings_never_reach_the_author():
    import rigcore.review.anchors as A
    findings = [
        {"severity": "minor", "where": "app/a.py:11", "what": "could be a bit tidier"},
        {"severity": "major", "where": "app/a.py:11", "what": "naming: rename y to total for readability"},
        {"severity": "major", "where": "app/a.py:11", "what": "style: trailing whitespace"},
        {"severity": "major", "where": "app/a.py:11", "what": "naming is poor and it crashes on empty input"},
    ]
    kept, counts = A.filter_findings(findings, DIFF)
    assert len(kept) == 1 and "crashes" in kept[0]["what"]
    assert counts["dropped_minor"] == 1 and counts["dropped_style"] == 2


def test_at_most_five_findings_blockers_first():
    import rigcore.review.anchors as A
    findings = [{"severity": "major", "where": "app/a.py:%d" % (10 + i % 3), "what": "bug %d breaks" % i} for i in range(6)]
    findings.append({"severity": "blocker", "where": "docs/n.md:2", "what": "wrong data loss"})
    kept, counts = A.filter_findings(findings, DIFF)
    assert len(kept) == 5 and kept[0]["severity"] == "blocker" and counts["dropped_over_cap"] == 2


def test_a_range_and_a_column_and_a_ticked_path_still_anchor():
    import rigcore.review.anchors as A
    lines = A.diff_lines(DIFF)
    assert A.is_anchored("app/a.py:9-11", lines) and A.is_anchored("`app/a.py:11:5`", lines)
    assert A.is_anchored("a.py:11", lines)                      # a unique suffix of the diff's path
    assert not A.is_anchored("app/a.py:20-30", lines)


def test_with_no_readable_diff_only_the_shape_is_checked_and_the_count_says_so():
    import rigcore.review.anchors as A
    kept, counts = A.filter_findings([{"severity": "major", "where": "x.py:3", "what": "bug"},
                                      {"severity": "major", "where": "x.py", "what": "bug"}], None)
    assert len(kept) == 1 and counts["anchor_checked"] is False and counts["dropped_unanchored"] == 1


# --------------------------------------------------------------------------------------------- the brief

def test_the_brief_is_short_and_carries_the_acceptance_the_check_and_the_diff_command():
    import rigcore.review.brief as B
    text = B.build("main", "task/x-1", ["demo"], "the page lists three rows", "pytest: 12 passed")
    assert len(text.split()) <= 260, len(text.split())          # the old brief was about 885 words
    assert "the page lists three rows" in text and "pytest: 12 passed" in text
    assert "git diff main...task/x-1" in text and "at most 5" in text.lower()


def test_the_acceptance_comes_from_the_task_file_front_matter_even_when_it_spans_lines():
    import rigcore.review.brief as B
    task = ('---\nid: x\nacceptance: "Over the next 15 rooms: (1) no round equals the author;\n'
            '  (2) every finding names a line."\ngenerated_by: me\n---\n# t\n')
    assert B.acceptance_of(task, "objective") == "Over the next 15 rooms: (1) no round equals the author; (2) every finding names a line."
    assert B.acceptance_of("", "  the objective   text ") == "the objective text"


# --------------------------------------------------------------------- landing: rules, record and counters

def _stub_landing(bridge, diff=DIFF):
    import rigcore.review.static as S
    bridge.module.branch_head = lambda cid, project: "deadbeef"
    bridge.module.publish_merge_gate = lambda cid: None
    bridge.module.say_verdict = lambda *a, **k: None
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: True
    S._branch_diff_and_files = lambda cid, project, branch, cap_chars=0: (diff, [])


def test_an_unanchored_major_is_not_turned_into_an_approval(bridge):
    # 2026-10-04 design review: "you forgot the caller" points at an unchanged line; dropping it must not approve.
    _stub_landing(bridge)
    bridge.module.save_goal("r1", {"branch": "task/x", "projects": ["demo"], "task": "t1",
                                   "task_facts": {"task": "t1", "files": ["app/caller.py"]}})
    # 2026-10-06 review calibration: only a finding that names a `path:line` (the caller, at its own line) survives
    # the anchor rule this way; one with no line is unanchored and falls (test_review_calibration_2026_10_06). Since
    # 2026-10-14 that caller must be one of the task's `files`.
    findings = [{"severity": "major", "where": "app/caller.py:40", "what": "no line"},
                {"severity": "minor", "where": "app/a.py:11", "what": "tidy"}]
    verdict = bridge.module.land_review_round("r1", "strong", bridge.module.VERDICT_CHANGES, findings, "text")
    row = bridge.module.recall_goal("r1")
    assert verdict == bridge.module.VERDICT_CHANGES
    assert [f["what"] for f in row["review_findings"]] == ["no line"]


def test_a_rejection_left_with_only_minor_notes_lands_ok(bridge):
    _stub_landing(bridge)
    bridge.module.save_goal("r1b", {"branch": "task/x", "projects": ["demo"]})
    findings = [{"severity": "minor", "where": "app/a.py:11", "what": "tidy"}]
    verdict = bridge.module.land_review_round("r1b", "strong", bridge.module.VERDICT_CHANGES, findings, "text")
    row = bridge.module.recall_goal("r1b")
    assert verdict == bridge.module.VERDICT_OK and row["review_findings"] == []


def test_an_anchored_major_still_rejects_and_the_round_records_both_models(bridge):
    _stub_landing(bridge)
    bridge.module.save_goal("r2", {"branch": "task/x", "projects": ["demo"]})
    pick = {"lane": "strong", "model": "kimi-k3", "author_model": "nemotron-3-super", "same_model": False,
            "reason": "independent"}
    findings = [{"severity": "major", "where": "app/a.py:11", "what": "divides by zero"}]
    verdict = bridge.module.land_review_round("r2", "strong", bridge.module.VERDICT_CHANGES, findings, "t", pick=pick)
    row = bridge.module.recall_goal("r2")
    entry = row["review_rounds_history"][0]
    assert verdict == bridge.module.VERDICT_CHANGES
    assert (entry["author_model"], entry["reviewer_model"], entry["same_model"], entry["independence"]) == (
        "nemotron-3-super", "kimi-k3", False, "independent")
    assert row["review_round_log"] == [[1, "changes", False]] and not row.get("same_model_reviews")


def test_a_same_model_review_is_counted_on_the_task(bridge):
    _stub_landing(bridge)
    bridge.module.save_goal("r3", {"branch": "task/x", "projects": ["demo"]})
    pick = {"lane": "strong", "model": "kimi-k3", "author_model": "kimi-k3", "same_model": True,
            "reason": "same-model review"}
    bridge.module.land_review_round("r3", "strong", bridge.module.VERDICT_OK, [], "t", pick=pick)
    row = bridge.module.recall_goal("r3")
    assert row["same_model_reviews"] == 1 and row["review_round_log"] == [[1, "ok", True]]


def test_a_diagnosis_is_not_filtered_and_a_major_one_is_recorded_as_changes(bridge):
    _stub_landing(bridge)
    bridge.module.save_goal("r4", {"branch": "task/x", "projects": ["demo"]})
    findings = [{"severity": "major", "where": "", "what": "the diff describes another task"}]
    bridge.module.land_review_round("r4", "review", bridge.module.VERDICT_DIAGNOSIS, findings, "t")
    row = bridge.module.recall_goal("r4")
    assert row["review_findings"] == findings and row["review_verdict"] == bridge.module.VERDICT_CHANGES


# ----------------------------------------------------------- a forced switch is recorded and starts a clean round

def _stub_switch(bridge, took=True, heir="heir-1"):
    import rigcore.common.hooks as H
    calls = []
    bridge.module.conversation_model = lambda cid: "code"
    bridge.module.switch_and_verify = lambda cid, name, **kw: took
    H.set_clean_round(lambda parent, note, switched, lane: calls.append((parent, switched, lane)) or heir)
    return calls


def test_an_outage_switch_is_recorded_in_model_switches_and_starts_a_clean_round(bridge):
    calls = _stub_switch(bridge)
    bridge.module.save_goal("o1", {"branch": "task/x", "projects": ["demo"], "objective": "do it"})
    took, heir = bridge.module.switch_for_outage("o1", "plan", "quota on code")
    row = bridge.module.recall_goal("o1")
    assert (took, heir) == (True, "heir-1") and calls == [("o1", True, "plan")]
    assert [(s["kind"], s["from"], s["to"], s["why"]) for s in row["model_switches"]] == [
        ("outage", "code", "plan", "quota on code")]


def test_a_switch_that_did_not_take_records_nothing_and_starts_no_round(bridge):
    calls = _stub_switch(bridge, took=False)
    bridge.module.save_goal("o2", {"branch": "task/x", "projects": ["demo"]})
    assert bridge.module.switch_for_outage("o2", "plan", "quota") == (False, None)
    assert not calls and not bridge.module.recall_goal("o2").get("model_switches")


def test_the_old_refusal_switch_recorded_nothing(tmp_path):
    """Regression: before this change `lanes` had no recording switch, so an outage move left no trace."""
    with old_rigcore(tmp_path) as importlib:
        assert not hasattr(importlib.import_module("rigcore.lanes"), "switch_for_outage")


@pytest.mark.parametrize("heir,resumed", [("heir-1", 0), (None, 1)])
def test_a_refusal_streak_switch_resumes_the_old_room_only_when_no_heir_took_over(bridge, heir, resumed):
    _stub_switch(bridge, heir=heir)
    resumes = []
    m = bridge.module
    m.refusal_streak = lambda cid: 99
    m._refusal_guard_state = lambda cid: {}
    m._save_refusal_guard = lambda cid, st: None
    m.next_tier_link = lambda cid: "plan"
    m.resume_or_push = lambda cid, restore=False: resumes.append(cid)
    m.say2 = lambda *a, **k: None
    m.room_notice = lambda *a, **k: None
    m.save_goal("f1", {"branch": "task/x", "projects": ["demo"]})
    assert m.refusal_streak_recover("k", "f1", 1, 1, []) is True
    assert len(resumes) == resumed
    assert m.recall_goal("f1")["model_switches"][-1]["to"] == "plan"


# ------------------------------------------------------------------------------------- reading the effect

def test_model_outcomes_reports_approval_per_round_and_same_model_reviews(tmp_path):
    """`review` in model-outcomes.json: the old records (five-round history) are the baseline, records with the
    full `review_round_log` are the after-group, split by whether the reviewer was the author's own model."""
    mo = conftest.load_model_outcomes(tmp_path)
    rows = {
        "old1": {"review_rounds_history": [{"verdict": "changes"}, {"verdict": "changes"}, {"verdict": "ok"}]},
        "old2": {"review_rounds_history": [{"verdict": "changes"}]},
        "new1": {"review_round_log": [[1, "changes", True], [2, "ok", False]],
                 "review_dropped": {"dropped_unanchored": 2}},
        "new2": {"review_round_log": [[1, "ok", False]],
                 "review_dropped": {"dropped_unanchored": 1, "dropped_style": 1}},
        "none": {"merged": True},
    }
    table = mo.review_table(rows)
    before, after = table["before"], table["after"]
    assert (before["rooms"], before["rounds"], before["ok_rounds"], before["rejections"],
            before["rejection_then_ok"]) == (2, 4, 1, 3, 1)
    assert before["approval_per_round"] == 0.25 and before["same_model_share"] == 0.0
    assert (after["rooms"], after["rounds"], after["approval_per_round"]) == (2, 3, 0.6667)
    assert after["rejection_then_ok_rate"] == 1.0 and after["same_model_rounds"] == 1
    assert after["by_independence"] == {"same_model": {"rounds": 1, "ok": 0},
                                        "other_model": {"rounds": 2, "ok": 2}}
    assert after["dropped"] == {"dropped_unanchored": 3, "dropped_style": 1}


# ------------------------------------------- rig-review-2026-10-10-the-reviewer-is-still-the-authors-model
# Replay of b2316f73 r1, a3e0ad89 r2, a1f3492c r1 (goal records on 109): author and reviewer were both
# nvidia_nim/z-ai/glm-5.3-flash on lane `strong`. Fixture: every pool lane headed by that model, `fast` by another.
FLASH = "nvidia_nim/z-ai/glm-5.3-flash"
FLASH_TIERS = [row(lane, FLASH, 20) for lane in ("strong", "reasoning", "review", "plan", "code")] + [
    row("strong-fb1", "nvidia_nim/moonshotai/kimi-k3", 1), row("fast", "gemini/gemini-3.5-flash-lite", 20),
    row("fast-fb1", "gemini/gemini-3.5-flash-lite", 1)]       # a lane has its chain (`_other_lanes` takes no one-deployment group)


@pytest.mark.parametrize("cid", ["b2316f73", "a3e0ad89", "a1f3492c"])
def test_replay_a_flash_author_is_not_reviewed_by_flash_when_another_lane_is_served(ind, cid):
    pick = ind.pick_for_task(cid, {}, tiers=FLASH_TIERS, index=INDEX, rows_fn=lambda alias: [{"served": FLASH, "ok": True}])
    assert pick["lane"] == "fast" and pick["same_model"] is False and pick["model"] != FLASH


def test_with_no_other_lane_the_round_says_same_model(ind):
    pick = ind.choose_reviewer_lane(FLASH, FLASH_TIERS[:5], INDEX)
    assert pick["same_model"] is True and pick["reason"] == "same-model review"


def test_a_fallback_link_is_not_a_widened_reviewer_lane(ind):
    pick = ind.choose_reviewer_lane(FLASH, FLASH_TIERS[:6], INDEX)
    assert pick["same_model"] is True


def test_a_lane_with_a_paid_rung_but_a_free_head_is_still_a_reviewer(ind):
    tiers = [row("strong", "nvidia_nim/moonshotai/kimi-k3", 20), row("strong", "openrouter/some/paid-model", 0, paid=True)]
    assert ind.choose_reviewer_lane("nemotron-3-super", tiers, INDEX)["lane"] == "strong"
