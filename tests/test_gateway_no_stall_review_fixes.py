"""The fixes from the independent pre-install review of the gateway no-stall change
(docs/research/2026-10-04-gateway-no-stall-preinstall-review.md, GO-with-fixes). Tier 1, fixtures only."""
import time

import test_chain_deadline_overrun as chain
import test_latency_plan as plan


def test_an_attempt_whose_timeout_the_chain_budget_shortened_is_tagged_for_the_spend_log(monkeypatch):
    """Should-fix 5: `model-plan --adapt` must not charge such a timeout to the deployment."""
    _module, Router, _Handler = chain._load(monkeypatch)
    router = Router()
    now = time.time()
    meta = {"rig_chain": {"id": "x", "start": now, "deadline": now + 10.0, "attempts": 1}}
    value = router._get_timeout({"metadata": meta, "row_timeout": 120}, {})
    assert value <= 10.0 and meta["spend_logs_metadata"]["rig_capped"] is True
    meta["spend_logs_metadata"]["room"] = "r1"
    meta["rig_chain"]["deadline"] = now + 1000.0
    assert router._get_timeout({"metadata": meta, "row_timeout": 120}, {}) == 120
    assert "rig_capped" not in meta["spend_logs_metadata"] and meta["spend_logs_metadata"]["room"] == "r1"


def test_a_heavy_tailed_model_can_lose_its_mark_when_it_is_back_to_its_usual_tail():
    """Should-fix 4: clearing respects the deployment's own 24 h p90, as entering does."""
    lp = plan._lp()
    assert lp.slow_verdict(True, 100.0, 12, 32.0, 0, usual=106.0) is False      # 3.1 x median, but its usual tail
    assert lp.slow_verdict(True, 120.0, 12, 32.0, 0, usual=106.0) is True
    assert lp.slow_verdict(True, 100.0, 12, 32.0, 1, usual=106.0) is True       # a timeout in the quiet window
