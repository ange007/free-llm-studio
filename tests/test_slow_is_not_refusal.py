"""Slow is not refusal (2026-10-06): glm-5.3 was auto-denied "refuses our requests" while its failures were timeouts (p50 195 s).
Timeouts / 408 / 504 are a latency class that feeds the planner's slow tail and never the deny block.

Fixtures only: spend-log style rows (model, prompt tokens, error text) and files under tmp_path.
"""
import re
import time

import conftest

REFUSALS = conftest.REPO_ROOT + "/core/litellm/model-refusals"
NAMES = ["MIN_CALLS", "MIN_RATIO", "SLOW_TEXT", "THROTTLE_TEXT", "failure_class", "tally", "slow_routes"]


def _refusals():
    return conftest.load_symbols_from_script(REFUSALS, NAMES, {"re": re, "time": time})


def test_a_timeout_a_408_and_a_504_are_slow_and_a_429_is_throttled():
    ns = _refusals()
    cls = ns["failure_class"]
    for text in ('{"error": "litellm.Timeout: APITimeoutError - Request timed out after 195s"}', "HTTP 408 Request Timeout",
                 "status_code: 504 Gateway Time-out", "deadline exceeded"):
        assert cls(text) == "slow", text
    assert cls("HTTP 429 rate limit") == "throttled"
    for text in ("HTTP 400 unsupported parameter: tools", "HTTP 401 invalid api key", "content filtered", "", None):
        assert cls(text) == "refusal", text
    assert cls('{"prompt_tokens": 14084, "latency": 40850}') == "refusal", "a number inside another number is not a status"


def test_a_route_that_only_timed_out_is_never_a_refusal_candidate():
    ns = _refusals()
    totals = [("z-ai/glm-5.3", 8, 52000), ("vendor/says-no", 8, 41000)]
    failed = [("z-ai/glm-5.3", 52000, "litellm.Timeout: Request timed out after 195s")] * 8
    failed += [("vendor/says-no", 41000, "HTTP 400 unsupported")] * 7
    rows = {r[0]: r for r in ns["tally"](totals, failed)}
    glm, no = rows["z-ai/glm-5.3"], rows["vendor/says-no"]
    assert glm[2] == 0 and glm[6] == 8, "no refusals, eight slow"
    assert glm[2] / float(glm[1]) < ns["MIN_RATIO"], "the deny condition (refused share) is not met"
    assert no[2] == 7 and no[2] / float(no[1]) >= ns["MIN_RATIO"], "a real refusal still denies"
    assert no[4] == 41000


def test_the_slow_routes_are_those_mostly_late():
    ns = _refusals()
    measured = [("a", 10, 0, 0, 0, 50000, 8), ("b", 10, 0, 0, 0, 50000, 2), ("c", 3, 0, 0, 0, 5000, 3)]
    assert set(ns["slow_routes"](measured)) == {"a"}
