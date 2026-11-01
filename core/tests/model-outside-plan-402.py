# -*- coding: utf-8 -*-
"""A 402 for one model outside the plan refuses that model on its account; the account stays open.

Measured 2026-11-01: an account answered one model 200 and two others HTTP 402 "this model is not included in your free usage, add usage
credits ... Try <another model>, which is in the Free plan". The quota gate read the 402 as a spent allowance and took the WHOLE account out
of every lane for 6 h, the models its plan includes too. A 402 that says the balance or the budget is spent is the account's, and still
holds it. Plain assertions, no pytest, no litellm, no network: `python3 tests/model-outside-plan-402.py`. The provider and the models below
are fixtures; the code under test names none.

  1. the one reading (`plan_limits.model_refusal`): the model's 402 is a refusal of the model; a spent balance, a spent budget, a key or a
     429 is not
  2. a real call answered with that 402 (`QuotaGate._learn_from_failure`): the model is held out of the candidate lists and refused on its
     row of the learned-limits store; the account is not held - another model of it stays in the lists
  3. the provider-state row of such a 402 (`quota_402`, what turned it into a 6 h account hold): no account hold; a 402 "API budget
     exhausted" still holds the account
  4. the refusal ends with its hold (`plan_limits.unusable`), and a refusal on file is written once
"""
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path[:0] = [os.path.join(ROOT, "lib"), os.path.join(ROOT, "litellm")]
SCRATCH = tempfile.mkdtemp(prefix="model-outside-plan-")
os.environ["PROVIDER_REGISTRY"] = os.path.join(ROOT, "litellm", "providers-registry.json")
os.environ["FREE_LLM_LIB"] = os.path.join(ROOT, "lib")
os.environ["QUOTA_GATE_DIR"] = SCRATCH
os.environ["QUOTA_GATE_HOLDS_FILE"] = os.path.join(SCRATCH, "holds.json")
os.environ["QUOTA_GATE_LIMITS_FILE"] = os.path.join(SCRATCH, "model-limits.json")
os.environ["LITELLM_POLICY"] = os.path.join(SCRATCH, "providers.yaml")
os.environ["LITELLM_CONFIG"] = os.path.join(SCRATCH, "config.yaml")
BASKET, KEY, BASE = "modelscope", "MODELSCOPE_API_KEY", "https://api-inference.modelscope.ai/v1"      # any OpenAI-compatible registry entry
os.environ[KEY] = "fixture-secret-of-the-account"
sys.modules["litellm"] = None                                # `import litellm` fails: the pure parts only, whatever the host has
with open(os.environ["LITELLM_POLICY"], "w", encoding="utf-8") as handle:
    handle.write("enabled: [%s]\n" % BASKET)

import plan_limits                                           # noqa: E402
import quota_gate                                            # noqa: E402

OUTSIDE = ("HTTP 402: this model is not included in your free usage, add usage credits to use it. Try vendor/small-model, which is in "
           "the Free plan")
BUDGET = "HTTP 402: API budget exhausted"
REFUSED, SERVED = "vendor/big-model", "vendor/small-model"
failed = []


def check(claim, ok, detail=""):
    print("  %-112s %s%s" % (claim, "ok" if ok else "FAILED", "  " + str(detail) if detail and not ok else ""))
    if not ok:
        failed.append(claim)


def deployment(model, ident):
    return {"model_name": "review-static", "litellm_params": {"model": "openai/" + model, "api_base": BASE, "api_key": os.environ[KEY]},
            "model_info": {"id": ident}}


class Refusal(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status_code = status


def failure(model, ident, status, text):
    return {"model": model, "exception": Refusal(status, text),
            "litellm_params": {"api_base": BASE, "api_key": os.environ[KEY], "model_info": {"id": ident},
                               "metadata": {"deployment": "openai/" + model, "model_group": "review-static"}}}


def no_files():
    return quota_gate.spent_now(time.time(), quota={}, policy=os.environ["LITELLM_POLICY"], pstate={}, state={})


# 1 ---------------------------------------------------------------------------------------------------------------------------------
print("1. the one reading of a refusal of one model")
check("the 402 'this model is not included in your free usage' refuses the model", bool(plan_limits.model_refusal(402, OUTSIDE)))
check("... read from the text alone when the caller has no status", bool(plan_limits.model_refusal(None, OUTSIDE)))
check("a 402 'API budget exhausted' is the account's", not plan_limits.model_refusal(402, BUDGET))
check("a 402 'insufficient balance' is the account's", not plan_limits.model_refusal(402, '{"message": "insufficient balance"}'))
check("a 429 is a meter, whatever its words", not plan_limits.model_refusal(429, "this model is not available on your plan right now"))
check("a 401 is the key", not plan_limits.model_refusal(401, "model not supported for this key"))
check("classify_402 calls it a model refusal", quota_gate.classify_402(OUTSIDE)["kind"] == "model")
check("... and a spent budget still a spent allowance", quota_gate.classify_402(BUDGET)["kind"] == "spent")

# 2 ---------------------------------------------------------------------------------------------------------------------------------
print("2. a real call answered with the model's 402")
gate = quota_gate.QuotaGate()
gate._learn_from_failure(failure(REFUSED, "d-refused", 402, OUTSIDE))
store = plan_limits.load()
row = plan_limits.row_for(store, KEY, REFUSED, time.time())
check("the model is refused on its row of the learned-limits store, under the account's key name", plan_limits.unusable(row), row)
check("... with the answer's words and a hold that ends", bool(row and row.get("refused_why") and row.get("refused_until")), row)
check("the account is not learned as spent (no balance or allowance hold)", not gate._learned, gate._learned)
spent = no_files()
check("the refused model is out of the candidate lists now", not quota_gate.keep(deployment(REFUSED, "d-refused"), spent), spent)
check("another model of the same account stays in them", quota_gate.keep(deployment(SERVED, "d-served"), spent), spent)
check("no provider-wide record", not [k for k in spent if not k.startswith(quota_gate.HOLD_TAG)], spent)

# 3 ---------------------------------------------------------------------------------------------------------------------------------
print("3. the provider-state row of the 402")
now = time.time()


def pstate(text):
    return {"written": now, "providers": {BASKET: {"basket": BASKET, "state": "failing", "last_error": "HTTP 402", "note": "",
                                                   "error_text": text}}}


check("a failing row whose 402 says the model is outside the plan holds no account",
      BASKET not in quota_gate.quota_402(now, pstate(OUTSIDE), {}, {}))
check("... nor when provider-state already read it so (error_kind model)",
      BASKET not in quota_gate.quota_402(now, dict(pstate(OUTSIDE), providers={BASKET: dict(pstate(OUTSIDE)["providers"][BASKET],
                                                                                            error_kind="model")}), {}, {}))
check("... nor when an older reading filed the same words as a spent allowance (error_kind spent)",
      BASKET not in quota_gate.quota_402(now, dict(pstate(OUTSIDE), providers={BASKET: dict(pstate(OUTSIDE)["providers"][BASKET],
                                                                                            error_kind="spent")}), {}, {}))
held = quota_gate.quota_402(now, pstate(BUDGET), {}, {})
check("a failing row whose 402 says 'API budget exhausted' still holds the account", BASKET in held, held)
check("... and the gate keeps every model of it out", not quota_gate.keep(deployment(SERVED, "d-served-2"),
                                                                          quota_gate.spent_now(now, quota={}, policy=os.environ["LITELLM_POLICY"],
                                                                                               pstate=pstate(BUDGET), state={})))

# 4 ---------------------------------------------------------------------------------------------------------------------------------
print("4. the hold ends, and a refusal on file is written once")
fresh = {"version": 1, "plans": {}, "models": {}}
check("a first refusal is written", plan_limits.refuse(fresh, KEY, REFUSED, BASKET, "HTTP 402 ...", 1000.0))
check("a second inside the hold changes nothing", not plan_limits.refuse(fresh, KEY, REFUSED, BASKET, "HTTP 402 ...", 1001.0))
held_row = fresh["models"]["%s|%s" % (KEY, REFUSED)]
check("refused while the hold lasts", plan_limits.unusable(held_row, 1000.0 + plan_limits.REFUSED_HOLD - 1))
check("offered again once it ends", not plan_limits.unusable(held_row, 1000.0 + plan_limits.REFUSED_HOLD + 1))
check("a refusal after the hold holds it again", plan_limits.refuse(fresh, KEY, REFUSED, BASKET, "HTTP 402 ...", 1000.0 + plan_limits.REFUSED_HOLD + 2))
zero = {"version": 1, "plans": {}, "models": {}}
plan_limits.record(zero, KEY, REFUSED, BASKET, {"requests": {"day": 0}}, 1000.0)
check("a learned per-day 0 is not turned into a held refusal", not plan_limits.refuse(zero, KEY, REFUSED, BASKET, "x", 1001.0)
      and plan_limits.unusable(zero["models"]["%s|%s" % (KEY, REFUSED)], 1000.0 + 10 * plan_limits.REFUSED_HOLD))

print("")
if failed:
    print("%d check(s) failed" % len(failed))
    sys.exit(1)
print("a model outside the plan is refused on its account, and the account stays open")
sys.exit(0)
