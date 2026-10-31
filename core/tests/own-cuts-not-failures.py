# -*- coding: utf-8 -*-
"""A timeout the gateway made itself, and a 429, are no failure of the deployment: the failing mark, the slow flag and the rest read answers.

Measured 2026-10-25..31 on one gateway: the fastest strong head (one key at 10 requests a minute) was rested 8 times (10.5 h) and marked failing on its
strong lane twice (12 h), and each time the lane's head went to a route with a p50 of 62 s. The spend log held no 429 of it in the week - the key's own
counter (`call_meter`, tests/key-rpm-cap.py) kept it at its minute - and of its 964 timeouts, 459 were the planner's own time-box cutting it at 45-60 s
(every one stamped as a failed link too) and 352 a chain budget that had shortened its timeout. latency_plan already left a capped row out; it counted
the box cuts, and model-health counted both. Replayed over the week without the gateway's own cuts: 0 h failing on strong, one 30-minute rest.

Plain assertions, no database: `python3 tests/own-cuts-not-failures.py`. The SQL was run read-only against the measured gateway's spend log (strong
timeouts of that head 335 -> 19 in 7 days, its 24 h `broken` 148 -> 1).

  1. one rule: `latency_plan.OWN_CUT_ROW_SQL` / `OWN_CUT_LINK_SQL` (a chain-budget cap, or a box cut the request's `rig_box_cuts` names) is in the
     failing mark's and slow flag's query and in both of model-health's spend-log queries, applied to timeout classes only
  2. the rule is data of the request, never a provider or a model name
  3. a 429 is a rate signal: no failing mark (only timeout classes, empty and hung answers are failures there), no blame and no rest in model-health
     (`throttled` is not a blamed kind; a stamped 429 link is not counted at all)
"""
import importlib.machinery
import importlib.util
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
WORK = tempfile.mkdtemp(prefix="own-cuts-")
os.environ["LITELLM_CONFIG"] = os.path.join(WORK, "config.yaml")
os.environ["FREE_LLM_ETC"] = WORK
os.environ["FREE_LLM_LIB"] = os.path.join(ROOT, "lib")
os.environ.setdefault("PROVIDER_REGISTRY", os.path.join(ROOT, "litellm", "providers-registry.json"))
sys.path[:0] = [os.path.join(ROOT, "lib"), os.path.join(ROOT, "litellm")]

import latency_plan as lp                                     # noqa: E402

failed = []


def check(claim, ok, detail=""):
    if ok:
        print("  ok    %s" % claim)
    else:
        failed.append(claim)
        print("  FAIL  %s%s" % (claim, "  " + str(detail) if detail else ""))


path = os.path.join(ROOT, "litellm", "model-health")
loader = importlib.machinery.SourceFileLoader("model_health", path)
health = importlib.util.module_from_spec(importlib.util.spec_from_loader("model_health", loader))
loader.exec_module(health)

# 1. one rule, in every reader --------------------------------------------------------------------------------------------------------------------------
print("1. the gateway's own cuts are left out by one rule, in every reader")
recent = lp.RECENT_SQL % {"seconds": 5460, "classes": lp.TIMEOUT_CLASSES_SQL}
check("the failing mark's and slow flag's query leaves out a row the gateway cut (chain cap or box)", "not " + lp.OWN_CUT_ROW_SQL in recent)
check("and a stamped link the gateway cut", "not " + lp.OWN_CUT_LINK_SQL in recent)
check("a box cut is read from the request's own record (`rig_box_cuts`) and matched on the model", "rig_box_cuts" in lp.OWN_CUT_ROW_SQL
      and "cut->>'model' = model" in lp.OWN_CUT_ROW_SQL and "cut->>'model' = link->>'model'" in lp.OWN_CUT_LINK_SQL)
check("a chain-budget cap stays left out (`rig_capped` / `capped`)", "rig_capped" in lp.OWN_CUT_ROW_SQL and "link->>'capped'" in lp.OWN_CUT_LINK_SQL)
check("no placeholder is left in the query", not re.search(r"<[a-z_]+>", recent), re.findall(r"<[a-z_]+>", recent))

queries = []


class Done(object):
    returncode = 0
    stdout = ""
    stderr = ""


def fake_run(argv, **_kw):
    queries.append(argv[-1])
    return Done()


health.env_value = lambda name: "postgresql://user:secret@db.invalid:5432/spend" if name == "DATABASE_URL" else ""
real_run = health.subprocess.run
health.subprocess.run = fake_run
try:
    health.rows_from_log(30)
finally:
    health.subprocess.run = real_run
rows_q = [q for q in queries if "rig_failed_links" not in q]
links_q = [q for q in queries if "rig_failed_links" in q]
check("model-health read the log twice: the rows and the stamped links", len(rows_q) == 1 and len(links_q) == 1, len(queries))
check("its row query leaves out a timeout the gateway made itself, by the same rule",
      bool(rows_q) and ("and %s)" % lp.OWN_CUT_ROW_SQL) in rows_q[0] and lp.TIMEOUT_CLASSES_SQL in rows_q[0])
check("its stamped-link query too",
      bool(links_q) and ("and %s)" % lp.OWN_CUT_LINK_SQL) in links_q[0] and lp.TIMEOUT_CLASSES_SQL in links_q[0])
check("only a timeout class is left out: a 5xx under a capped timeout still counts",
      bool(rows_q) and "status <> 'success' and coalesce(metadata->'error_information'->>'error_class','') in (%s)" % lp.TIMEOUT_CLASSES_SQL in rows_q[0])

# 2. data, not names ----------------------------------------------------------------------------------------------------------------------------------
print("2. the rule names no provider and no model")
names = set()
try:
    import provider_map
    names = {str(e.get("id") or "").lower() for e in provider_map.load().entries if e.get("id")}
except Exception:                                             # noqa: BLE001 - the words below still apply
    pass
text = (lp.OWN_CUT_ROW_SQL + lp.OWN_CUT_LINK_SQL).lower()
named = sorted(name for name in names if len(name) > 3 and re.search(r"\b%s\b" % re.escape(name), text))
check("no provider id of the registry appears in the rule", bool(names) and not named, named)
check("no model name either (the model is compared with the request's own record)", not re.search(r"qwen|gemini|llama|step-|nemotron|gpt", text))

# 3. a 429 is a rate signal ------------------------------------------------------------------------------------------------------------------------------
print("3. a 429 is a rate signal, never a failing or a health mark")
check("the failing mark counts only timeout classes as a failure of an attempt", "RateLimitError" not in lp.TIMEOUT_CLASSES)
check("model-health classes a 429 `throttled`", health.classify("RateLimitError", "429", "https://api.example") == "throttled")
check("and `throttled` is not a kind the route is blamed for (no blame, no rest)", "throttled" not in health.BLAMED)
stamped = [{"base": "https://api.example/v1", "provider": "", "model": "prov/model-a", "group": "strong", "status": "failure", "class": "RateLimitError",
            "code": "429", "count": 7, "min_prompt": 0, "mean_completion": 0.0, "tiny": 0, "chat": 0, "size_fault": False, "nothing": 0, "held": 0,
            "stamped": True}]
real_rows = health.rows_from_log
health.rows_from_log = lambda minutes: (stamped, "")
try:
    routes, _client, _err = health.gather(30, {}, {})
finally:
    health.rows_from_log = real_rows
check("a stamped 429 link is not counted against the route at all", all(not entry.get("kinds") for entry in routes.values()), routes)

if failed:
    print("\n%d claim(s) FAILED" % len(failed))
    sys.exit(1)
print("\nall claims hold")
