# -*- coding: utf-8 -*-
"""A lane's head that answers but runs out its time on too many of the other calls stops leading the lane, and leads again once it answers in time.

Measured 2026-11-02 on one gateway (LiteLLM 1.99, 6 h of the journal and the spend log): 78 `stream_deadline` cuts ("no answer after 120 s against this
deployment's timeout of 120 s") on two routes, and one of them was the head of `review`: it answered 17 of 33, 18 of 29 and 11 of 15 calls in three
hours and ran out its 120 s on the other 31, so every room call on the lane waited two minutes on it about two times in five before the next link
answered. The failing mark of `model-plan --adapt` (`latency_plan.failing_verdict`, the one rule that steps a head that fails its calls off its lane)
asked only "did it answer under half", and the head stayed. The mark now has a timeout leg: with `min_calls` calls in the window, the Wilson lower
bound of the share that ran out their time over `timeout_max` (policy `head_failing.timeout_max`, default the time-box's own cut share). No provider
and no model is named anywhere. Plain assertions: `python3 tests/head-timing-out.py`.

  1. the number is data: `head_failing_rules` carries `timeout_max`, the time-box's cut share by default, the policy's when it says so, 0 turns it off
  2. the evidence: the review head of 17 answers in 33 (16 timeouts) is marked failing on its lane; the link that answered is not; with the leg off it is not
  3. a thin or healthy sample does not mark: 2 timeouts of 7, 5 of 37, and under `min_calls` calls the streak rule alone decides
  4. an empty answer is a failure of the share, never a timeout: 16 empty answers of 33 do not mark by the timeout leg
  5. it comes back when it answers in time: cleared after the dwell at the restore share with timeouts at or under `timeout_max`, kept between the bound
     and the share (no flap)
"""
import importlib
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "lib"), os.path.join(HERE, "..", "litellm")]
os.environ.setdefault("PROVIDER_REGISTRY", os.path.join(HERE, "..", "litellm", "providers-registry.json"))

failed = []


def check(claim, ok, detail=""):
    if ok:
        print("  ok    %s" % claim)
    else:
        failed.append(claim)
        print("  FAIL  %s%s" % (claim, "  " + str(detail) if detail else ""))


lp = importlib.import_module("latency_plan")
settings = importlib.import_module("modelplan.settings")
answering = importlib.import_module("modelplan.answering")

HEAD, LINK = "openai/vendor/timing-out-head", "nvidia_nim/vendor/answering-link"
NOW = 1_800_000_000.0
RULES = answering.head_failing_rules(None)


def config():
    """The evidence's lane: the head (120 s row) and the link that answered behind it."""
    return {"model_list": [{"model_name": "review", "litellm_params": {"model": HEAD, "timeout": 120}, "model_info": {}},
                           {"model_name": "review-fb1", "litellm_params": {"model": LINK, "timeout": 120}, "model_info": {}}]}


def spend(answered, timed_out, empty=0, at=NOW - 60, model=HEAD, lane="review"):
    """The spend log's rows [model, epoch, seconds or None, lane, kind] of one deployment on one lane, interleaved over the hour the way rooms ask:
    `answered` answers, `timed_out` calls that ran out their time (a stamped `rig_failed_links` timeout), `empty` empty answers to long questions."""
    kinds = ["ok"] * answered + ["timeout"] * timed_out + ["empty"] * empty
    random.Random(7).shuffle(kinds)                                          # mixed, the same every run
    out = []
    for i, kind in enumerate(kinds):
        out.append([model, at - i * 60, 30.0 if kind == "ok" else None, lane, kind])
    return out


def marks(rows, rules=RULES, cfg=None, now=NOW):
    cfg = cfg if cfg is not None else config()
    report = lp.adapt_cfg(cfg, lp.build_stats(rows, {}), now, fail_rules=rules)
    return lp.failing(cfg), report, cfg


def link_rows():
    return spend(31, 0, model=LINK)


# ---- 1. the number is data -------------------------------------------------------------------------------------------------------------------------
print("1. the rules")
check("`head_failing_rules` carries `timeout_max`, by default the share of a head's calls the time-box lets a lane cut (one number for both)",
      RULES.get("timeout_max") == getattr(settings, "HEAD_FAILING_TIMEOUT_MAX", None) == settings.TIMEBOX_MAX_CUT_SHARE, RULES.get("timeout_max"))
own = answering.head_failing_rules({"head_failing": {"timeout_max": 0.3}})
off = answering.head_failing_rules({"head_failing": {"timeout_max": 0}})
bad = answering.head_failing_rules({"head_failing": {"timeout_max": "often"}})
check("the policy's `head_failing.timeout_max` overrides it, 0 is a value (the leg off), a word is ignored",
      own.get("timeout_max") == 0.3 and off.get("timeout_max") == 0.0 and bad.get("timeout_max") == RULES.get("timeout_max"), (own.get("timeout_max"), off.get("timeout_max")))

# ---- 2. the evidence -----------------------------------------------------------------------------------------------------------------------------------
print("2. the evidence")
found, report, cfg = marks(spend(17, 16) + link_rows())
check("the review head that answered 17 of 33 calls and ran out its 120 s on 16 is marked failing on `review` (the share alone, 52% answered, never marked it)",
      found == {("review", HEAD): True} and report["failing"] == [("review", HEAD, True)], (found, report["failing"]))
check("the link that answered every call it got is not marked", ("review", LINK) not in found)
found, _r, _c = marks(spend(18, 11) + link_rows())
check("...and so is the hour it answered 18 of 29 and ran out its time on 11", found == {("review", HEAD): True}, found)
found, _r, _c = marks(spend(17, 16) + link_rows(), rules=off)
check("with the leg off (`timeout_max: 0`) the same calls mark nothing: the leg is what marks it", found == {}, found)
try:
    told = (lp.failing_verdict(False, 17, 16, RULES, timeouts=16), lp.failing_verdict(False, 17, 16, RULES))
except TypeError as error:                                                       # a verdict that takes no timeouts
    told = repr(error)
check("`failing_verdict` reads the timeouts when it is told them, and a caller that tells none keeps the share rule alone", told == (True, False), told)

# ---- 3. what does not mark -------------------------------------------------------------------------------------------------------------------------------
print("3. thin and healthy samples")
found, _r, _c = marks(spend(5, 2) + link_rows())
check("2 timeouts of 7 calls are too few to be clearly over the share: nothing is marked", found == {}, found)
found, _r, _c = marks(spend(32, 5) + link_rows())
check("5 timeouts of 37 (14%) mark nothing", found == {}, found)
found, _r, _c = marks([[HEAD, NOW - 300, 30.0, "review", "ok"], [HEAD, NOW - 240, None, "review", "timeout"], [HEAD, NOW - 180, 30.0, "review", "ok"],
                       [HEAD, NOW - 120, None, "review", "timeout"]] + link_rows())
check("under `min_calls` calls the timeout leg does not judge (2 of 4, the last two not both failed: the streak rule says no)", found == {}, found)

# ---- 4. an empty answer is not a timeout -------------------------------------------------------------------------------------------------------------------
print("4. empty answers")
found, _r, _c = marks(spend(17, 0, empty=16) + link_rows())
check("16 empty answers of 33 are failures of the share (52% answered: not marked) and none of them is a timeout", found == {}, found)
stats = lp.build_stats(spend(1, 1, empty=1), {})
check("`build_stats` keeps the lane's timeouts apart from its other failures", len(stats[HEAD]["lanes"]["review"]["fail"]) == 2
      and len(stats[HEAD]["lanes"]["review"].get("timeouts") or []) == 1, stats[HEAD]["lanes"]["review"])

# ---- 5. it comes back -----------------------------------------------------------------------------------------------------------------------------------------
print("5. back when it answers in time")
_f, _r, marked = marks(spend(17, 16) + link_rows())
after = NOW + 3 * 3600
found, report, _c = marks(spend(17, 3, at=after - 60), cfg=marked, now=after)
check("after the dwell, 17 answers of 20 with 3 timeouts (15%, at the share) clear the mark, and the planner is told",
      found == {} and report["failing"] == [("review", HEAD, False)], (found, report["failing"]))
_f, _r, marked = marks(spend(17, 16) + link_rows())
found, _r, _c = marks(spend(16, 4, at=after - 60), cfg=marked, now=after)
check("...while 4 timeouts of 20 (20%: over the share, not clearly over it) keep it as it was - between the two there is no flap", found == {("review", HEAD): True}, found)
soon = NOW + 1800
_f, _r, marked = marks(spend(17, 16) + link_rows())
found, _r, _c = marks(spend(20, 0, at=soon - 60), cfg=marked, now=soon)
check("...and no clear before the dwell, however well it answers", found == {("review", HEAD): True}, found)

print("")
if failed:
    print("FAILED: %d claim(s)" % len(failed))
    sys.exit(1)
print("all claims hold")
sys.exit(0)
