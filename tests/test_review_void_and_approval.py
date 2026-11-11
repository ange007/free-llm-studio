"""2026-10-10 review measurements: a round with no verdict is retried once on another model and is not a round; an
approval is withdrawn only by findings about what changed since it; one served model is one identity on every lane.
"""
import conftest  # noqa: F401
import pytest

from test_review_calibration_2026_10_06 import FULL, SINCE, _second_round_row, _stub_landing  # noqa: F401

INDEX = {"glm5.3flash": {"agentic": 60.0}, "glm53flash": {"agentic": 60.0}, "kimik3": {"agentic": 80.0},
         "qwen3.827b": {"agentic": 70.0}}


def row(alias, model, weight=20):
    return {"alias": alias, "model": model, "costs": False, "weight": weight}


@pytest.fixture
def ind(bridge):
    import rigcore.review.independence as module
    return module


# ------------------------------------------------------------------------------ 3. one model, one identity

@pytest.mark.parametrize("other", ["z-ai/glm-5.3-flash", "glm53flash", "GLM-5.3-Flash:free", "openrouter/z-ai/glm-5.3-flash-fp8",
                                   "glm-5.3-flash-latest"])
def test_the_same_served_model_has_one_identity_across_spellings_and_lanes(ind, other):
    assert ind.canonical(other, INDEX) == ind.canonical("nvidia_nim/z-ai/glm-5.3-flash", INDEX)


def test_a_different_version_is_still_a_different_model(ind):
    assert ind.canonical("glm-5.3", INDEX) != ind.canonical("glm-5.3-flash", INDEX)


def test_the_authors_model_on_a_sibling_lane_under_another_spelling_is_the_same_model(ind):
    tiers = [row("strong", "nvidia_nim/z-ai/glm53flash"), row("plan", "gemini/qwen3.8-27b")]
    pick = ind.choose_reviewer_lane("nvidia_nim/z-ai/glm-5.3-flash", tiers, INDEX)
    assert pick["lane"] == "plan" and pick["same_model"] is False


# ------------------------------------------------------------------------------ 1. a round with no verdict

def test_a_model_that_gave_no_verdict_is_excluded_from_the_retry_under_any_lane_name(ind):
    tiers = [row("strong", "nvidia_nim/moonshotai/kimi-k3"), row("reasoning", "openrouter/moonshotai/kimi-k3"),
             row("plan", "gemini/qwen3.8-27b")]
    pick = ind.choose_reviewer_lane("nvidia_nim/z-ai/glm-5.3-flash", tiers, INDEX, exclude=["nvidia_nim/moonshotai/kimi-k3"])
    assert pick["lane"] == "plan"
    nothing = ind.choose_reviewer_lane("x", tiers[:2], INDEX, exclude=["kimi-k3"])
    assert nothing["model"] == ""


def _void_findings():
    return [{"severity": "blocker", "where": "the whole module", "what": "wrong approach and it breaks"}]


def _stub_retry(monkeypatch, started):
    import rigcore.review.independence as ind
    import rigcore.review.start as start
    monkeypatch.setattr(ind, "pick_for_task",
                        lambda cid, row, **kw: {"lane": "plan", "model": "gemini/qwen3.8-27b", "reason": "independent"})
    monkeypatch.setattr(start, "start_reviewer", lambda *a, **k: started.append(a) or "newrev")


def test_a_no_verdict_round_is_not_counted_and_is_retried_once_on_another_model(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    started = []
    _stub_retry(monkeypatch, started)
    bridge.module.save_goal("v1", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2"})
    pick = {"model": "nvidia_nim/moonshotai/kimi-k3", "lane": "strong", "reason": "independent"}
    verdict = bridge.module.land_review_round("v1", "strong", bridge.module.VERDICT_CHANGES, _void_findings(), "t",
                                              pick=pick)
    saved = bridge.module.recall_goal("v1")
    assert verdict == bridge.module.VERDICT_NONE
    assert not saved.get("review_rounds"), "a round with no verdict must not count toward the cap"
    assert saved["review_void_models"] == ["nvidia_nim/moonshotai/kimi-k3"]
    assert len(started) == 1 and saved.get("review_cid") == "newrev"
    assert saved["review_rounds_history"][-1]["void"] is True


def test_a_second_no_verdict_round_stops_instead_of_retrying_again(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    started = []
    _stub_retry(monkeypatch, started)
    bridge.module.save_goal("v2", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2",
                                   "review_void": 1, "review_void_models": ["kimi-k3"]})
    bridge.module.land_review_round("v2", "plan", bridge.module.VERDICT_CHANGES, _void_findings(), "t",
                                    pick={"model": "gemini/qwen3.8-27b"})
    saved = bridge.module.recall_goal("v2")
    assert not started and saved["review_stop"] and not saved.get("review_rounds")


def test_a_landed_verdict_counts_and_clears_the_void_state(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("v3", {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2",
                                   "review_void": 1, "review_void_models": ["kimi-k3"]})
    bridge.module.land_review_round("v3", "plan", bridge.module.VERDICT_OK, [], "t")
    saved = bridge.module.recall_goal("v3")
    assert saved["review_rounds"] == 1 and "review_void_models" not in saved and saved["review_void"] == 0


# ------------------------------------------------------------------------------ 2. an approval stands

def test_after_an_ok_a_blocker_on_unchanged_code_is_a_minor_with_the_reason(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("a1", _second_round_row(review_verdict="ok", review_ok=True, review_ok_head="aaaaaaa1"))
    blocker = [{"severity": "blocker", "where": "app/a.py:2", "what": "the value is wrong and breaks the caller"}]
    verdict = bridge.module.land_review_round("a1", "strong", bridge.module.VERDICT_CHANGES, blocker, "t")
    saved = bridge.module.recall_goal("a1")
    assert verdict == bridge.module.VERDICT_OK and saved["review_ok"] is True
    finding = saved["review_findings"][0]
    assert finding["severity"] == "minor" and "aaaaaaa" in finding["demoted"]
    assert saved["review_rounds_history"][-1]["demoted"]


def test_after_an_ok_a_blocker_on_the_new_change_still_blocks(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("a2", _second_round_row(review_verdict="ok", review_ok=True, review_ok_head="aaaaaaa1"))
    blocker = [{"severity": "blocker", "where": "app/b.py:2", "what": "the new file crashes on import"}]
    assert bridge.module.land_review_round("a2", "strong", bridge.module.VERDICT_CHANGES, blocker, "t") \
        == bridge.module.VERDICT_CHANGES


def test_after_an_ok_a_file_named_by_its_minor_notes_does_not_widen_the_scope(bridge):
    import rigcore.review.recheck as R
    prior = [{"severity": "minor", "where": "docs/z.md:1", "what": "typo"}]
    item = [{"severity": "major", "where": "docs/z.md:9", "what": "still wrong"}]
    assert R.scope(item, {"app/b.py": {1}}, prior)[1] == 0
    assert R.scope(item, {"app/b.py": {1}}, prior, approved=True) == ([], 1)
    assert R.state(_second_round_row(review_verdict="ok"), "bbbbbbb2")["approved"] is True
    assert R.state(_second_round_row(), "bbbbbbb2")["approved"] is False
