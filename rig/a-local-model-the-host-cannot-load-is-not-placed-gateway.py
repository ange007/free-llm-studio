#!/usr/bin/env python3
"""A local model the host cannot load is no longer placed in any lane (LXC 104).

Measured 2026-10-05: `provider-state` said `ollama: working, calls 18, failed 18`; the proxy journal held 24 `Ollama_chatException`s in 12 h and the
spend log 30 failures and no answer in 2 days for both local models. Every body is the local runtime's memory guard (ollama-floor on LXC 110)
answering 503: "loading granite4:tiny-h at num_ctx 8192 needs about 4645 MB ... the host has 4857 MB available ... would leave 212 MB - below the
floor of 4096 MB". The machine under LXC 110 had 3.5-8.6 GB free and its swap full (8167 of 8191 MB), and a load at the window the gateway asks
needs 8.7 GB free: the refusal is correct and permanent until memory frees, not a cold load, a think parameter, a tool, the socket or a timeout. The
planner kept the model as the floor of every chain because nothing it reads said it never answered (model-health only halved its score).

What changes (data, no names in code):
  * plan_limits.py   `served()`: from the log's counts (answers, endpoint failures) a model with no answer and at least N failures gets the plan's
                     own verdict `usable` False, held for a time and then asked again; it is refused again only if it failed MORE since.
  * model-plan       `local_unserved()`: for a registry `access: local` provider, reads model-health's record, calls `served()` with the adapter's
                     `refusal_hold` / `refusal_min_calls`, never places a refused model and says so on a `[!!]` line (a look, `--check`, writes nothing).
  * provider-state   a local runtime that answers its port and none of its calls is `failing`, not `working`.
The registry's two copies (docs/ and devtools-stacks/litellm/) carry the two adapter knobs; the registry on 104 is overwritten from the mirror every
2 minutes, so this script does not touch it (the defaults in code are the same figures).

Patches only the files listed in FILES, each as a unified diff against origin/main at BASE applied by exact context. A file is touched only when its
live md5 is exactly the 'from' md5 (the live file, equal to origin/main at BASE - measured on the gateway on 2026-10-05); the 'to' md5 means
"already installed"; anything else is drift and NOTHING is written. The patched text must come out with the 'to' md5 (the repo's file) before it is
written. A first backup `.bak-local-refusal` is kept beside each file; --rollback restores them. Writes only with --apply, under the planner's lock
(/run/model-plan.lock). Nothing is restarted: model-plan and provider-state are run by their timers and read the files fresh.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import sys
import time

SLUG = "local-refusal"
BASE = "660f04e"
# repo path -> (live path, md5 'from' = the live file now, md5 'to' = the repo's file after this change, python?)
FILES = {
    'devtools-stacks/litellm/model-plan': ('/usr/local/bin/model-plan', 'd3b1643348bbcc6983193f5c714e7fab', '24e6590361e0faa296281be150901a3a', True),
    'devtools-stacks/litellm/plan_limits.py': ('/etc/litellm/plan_limits.py', 'c7cd54d2dd9f1b5114933e1d5d87341c', '74a22937874c4be55c89acf7ca822a35', True),
    'devtools-stacks/litellm/provider-state': ('/usr/local/bin/provider-state', '659442e0fe2e0c2be87d3b291732b2d0', '0d2429a585b7d16b3fd213cabb3e1505', True),
}
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("LOCAL_REFUSAL_LOCK_WAIT", "1700"))   # a model-plan run takes up to 1500 s
USE_LOCK = True

STEPS = """
Installed (under /run/model-plan.lock). Nothing is restarted. As root on the gateway:
  1. read-only, writes nothing:  model-plan --check --no-verify | grep -E "\\[!!\\]|Catalogue"
       want, while the local runtime keeps refusing:  a [!!] line per refused local model, "answered 0 of N calls in 24 h ... asked again after HH:MM UTC".
  2. the usual `model-plan --apply` (preview) and, when the diff is wanted, `model-plan --apply --write`: the refused model leaves every generated lane.
  3. python3 -c 'import json; d = json.load(open("/etc/litellm/model-limits.json")); print({k: v.get("refused_until") for k, v in d["models"].items() if "refused_until" in v})'
  4. provider-state --print | grep ollama      # failing, while every call of the day failed
Rollback:  python3 this.py --rollback --apply   (then `model-plan --apply --write` places the model again; delete the refused_* rows by hand only if wanted).
Hand-written lanes (code-local, fast-local, agent, snippet-fb5) are not the planner's: they keep failing until the host has memory or they are edited.
"""
ROLLBACK_STEPS = """
Rolled back: the three files are the ones before this install. Run `model-plan --apply --write` to re-plan.
"""

DIFF = r'''diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index eb47d5e0..36adfef9 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -31,7 +31,6 @@ import sys
 import time
 import urllib.parse
 
-CATALOG = "/etc/litellm/model-catalog.json"
 POLICY = os.environ.get("LITELLM_POLICY", "/etc/litellm/providers.yaml")
 CONFIG = "/etc/litellm/config.yaml"
 
@@ -40,14 +39,30 @@ for _base in (os.path.dirname(os.path.abspath(__file__)), "/usr/local/lib/free-l
         sys.path.insert(0, _base)
         break
 import provider_map                                                # noqa: E402
+import gateway_store                                                    # noqa: E402  (the only writer of config.yaml and providers.yaml)
+from gateway_store import resolvable_names, chain_row_absent, prune_chain_links, lane_chain  # noqa: E402,F401
+CATALOG = gateway_store.store_path("model-catalog")
+import lane_policy                                                 # noqa: E402  (the one reader of where a provider's models may be used: `lanes:`)
 try:
-    import plan_limits                                            # noqa: E402  (what each model's own 429s said its plan gives)
+    import free_tier                                              # noqa: E402  (a free tier behind a card: which models are free once an account answers, and its limits)
+except ImportError:                                               # the models stay as the registry's `free` says
+    free_tier = None
+try:
+    import plan_limits                                         # noqa: E402  (what each model's own 429s said its plan gives)
 except ImportError:                                               # the planner then plans by its declared capacities, and says so
     plan_limits = None
 try:
     import capability_carry                                       # noqa: E402  (tool calling inherited from the same model elsewhere, and its one probe)
 except ImportError:                                               # an inherited model is then never confirmed, so no lane that needs tool calls takes it
     capability_carry = None
+try:
+    import quota_state                                            # noqa: E402  (the one quota state: used-up windows, scarce allowances, purses)
+except ImportError:                                               # then no window is known spent and only the registry says what is scarce
+    quota_state = None
+try:
+    import copilot_quota as plan_verdicts                         # noqa: E402  (the per-model verdict call of a provider whose quota says `verify: call`)
+except ImportError:                                               # then a tail is placed unverified, as before the verdicts existed
+    plan_verdicts = None
 
 # Which LiteLLM prefix, key variable and base URL a provider needs, which names one provider goes by and which providers
 # are the local floor are `provider_map`'s answers, read from the provider registry. A basket the registry does not know
@@ -152,17 +167,29 @@ def patience_for(tier_name, tier, want):
     return DEFAULT_PATIENCE.get(want, 30.0)
 
 
-def load_json(path):
-    with open(path, encoding="utf-8") as fh:
-        return json.load(fh)
-
-
 def load_yaml(path):
     import yaml
     with open(path, encoding="utf-8") as fh:
         return yaml.safe_load(fh) or {}
 
 
+def load_policy():
+    """The policy, with the old `paid:` / `lead:` / `last_chance:` views `lanes:` implies laid over it (`lane_policy.normalise`)."""
+    return lane_policy.normalise(load_yaml(POLICY))
+
+
+def step_tokens(pol):
+    """Tokens one room step carries, for the rules that SIZE a step (tokens per minute, a purse's steps): the p90 `quota-watch` measured
+    from the spend log, never above the policy's `step_context_tokens` (an upper bound, or the exact figure under `step_context_pin`);
+    55000 until a reading exists. Measured 2026-10-06: room calls p50 46k, p90 53k, against a policy figure of 100000 that demoted a
+    250000 tokens/minute provider for "3 steps need 300000". `max_step_cost` keeps the policy figure: it prices the worst step."""
+    path = gateway_store.store_path("step-size", CONFIG)
+    if quota_state is None:
+        bound = (pol or {}).get("step_context_tokens")
+        return int(min(55000, float(bound))) if bound else 55000
+    return quota_state.step_tokens(pol or {}, path)
+
+
 _USAGE_CACHE = {}
 
 
@@ -176,12 +203,7 @@ def load_usage():
     `reasoning: 1320 calls` and `reasoning-fb1: 3793`.
     """
     if "d" not in _USAGE_CACHE:
-        raw = {}
-        try:
-            with open(USAGE, encoding="utf-8") as fh:
-                raw = json.load(fh) or {}
-        except Exception:                                         # noqa: BLE001
-            raw = {}
+        raw = gateway_store.read_json(USAGE, {}) or {}
         flat = {}
         for row in ((raw.get("day") or {}).get("rows") or []):
             alias = str(row.get("alias") or "")
@@ -243,7 +265,7 @@ DEFAULT_WEIGHTS = {
     "speed":      {"rating": 0.3, "speed": 1.00, "capacity": 0.4, "price": 0.2, "reliability": 0.5},
     "throughput": {"rating": 0.3, "speed": 0.50, "capacity": 1.0, "price": 0.4, "reliability": 0.6},
 }
-USAGE = "/etc/litellm/usage.json"
+USAGE = gateway_store.store_path("usage")
 BEST_INDEX = 61.0          # the strongest model on the leaderboard we read; the scale, not a target
 
 
@@ -260,9 +282,12 @@ def _log_scale(value, lo, hi):
 # coding model are interchangeable, and they are not.
 DEFAULT_CATEGORY = {
     "plan": "reasoning",
-    "review": "coding",
+    # 2026-10-07 (docs/plans/PLAN-code-lane-by-coding-evidence.md): `code` is judged on the coding rating - the agentic scale rated a
+    # mediocre coder 11.2 and a lane head on it - while `review` and `reasoning` are judged on the general one. The policy no longer
+    # overrides these three; `resolve_lane_rules` writes the choice into the lane's tier once per run.
+    "review": "overall",
     "code": "coding",
-    "reasoning": "agentic",
+    "reasoning": "overall",
     # rig-bridge-2026-09-30 s3: the room lane a worker is rotated onto after failed rounds - judged on
     # the same capability the loop needs, but it has to beat the lanes it rotates away from.
     "strong": "agentic",
@@ -277,8 +302,8 @@ DEFAULT_CATEGORY = {
 BEST_SCORE = 100.0          # BenchLM scores run 0..100; the scale, not a target
 
 
-RELIABILITY = "/etc/litellm/reliability.json"
-TOKENS = "/etc/litellm/tokens.json"
+RELIABILITY = gateway_store.store_path("reliability")
+TOKENS = gateway_store.store_path("tokens")
 
 # rig-model-46 - what the reliability figure is an average of, stated once, here.
 #
@@ -308,11 +333,7 @@ _JSON_CACHE = {}
 
 def load_json_cached(path):
     if path not in _JSON_CACHE:
-        try:
-            with open(path, encoding="utf-8") as fh:
-                _JSON_CACHE[path] = json.load(fh) or {}
-        except Exception:
-            _JSON_CACHE[path] = {}
+        _JSON_CACHE[path] = gateway_store.read_json(path, {}) or {}
     return _JSON_CACHE[path]
 
 
@@ -515,12 +536,27 @@ def slow_tail(item, pol):
     A deployment the live config marks `slow` (`model-plan --adapt`, latency_plan.py: its last 30 minutes' p90 is
     over twice its own 24 h median, or it timed out) counts as 1 at least: the same tie-break, the same
     `fast_second`, nothing removed, and it returns to its quality position when the mark is cleared."""
-    return max(_slow_by_p95(item, pol), 1 if ADAPT_SLOW.get(provider_map.route_prefix(item.get("provider")) + str(item.get("id") or "")) else 0)
+    route = provider_map.route_prefix(item.get("provider")) + str(item.get("id") or "")
+    return max(_slow_by_p95(item, pol), 1 if (ADAPT_SLOW.get(route) or ADAPT_SLOW.get(str(item.get("id") or ""))) else 0)
 
 
 # litellm model -> True for each deployment latency_plan marks slow in the live config; loaded by main().
 ADAPT_SLOW = {}
 
+# rig-model-2026-10-06: a route whose calls mostly came back late (timeout, 408, 504 - `model-refusals` `failure_class`) is
+# slow, not refusing: it is written to slow-routes.json beside the config and read here as a slow tail, never as a deny.
+SLOW_ROUTES_FILE = os.environ.get("SLOW_ROUTES_FILE")
+SLOW_ROUTES_MAX_AGE = 6 * 3600
+
+
+def late_routes(now=None):
+    """{route or model id: True} for the routes the last `model-refusals` pass found late; stale entries are ignored."""
+    data = gateway_store.read_json(SLOW_ROUTES_FILE or gateway_store.store_path("slow-routes", CONFIG), {})
+    now = time.time() if now is None else now
+    routes = (data.get("routes") if isinstance(data, dict) else None) or {}
+    return {str(name): True for name, row in routes.items()
+            if isinstance(row, dict) and now - float(row.get("at") or 0) <= SLOW_ROUTES_MAX_AGE}
+
 
 def _slow_by_p95(item, pol):
     row = latency_record(item)
@@ -654,17 +690,13 @@ LANE_SUMMARY = {}                              # agent-lanes-survive-one-provide
 HEAD_COUNT = {}                                # agent-lanes-survive-one-provider: agent-lane heads per provider
 
 
-BIG_BENCH = "/etc/litellm/bench-big.json"
+BIG_BENCH = gateway_store.store_path("bench-big")
 
 
 def _big_bench():
     """Measurements at ~30k tokens, keyed provider|model. Empty when nothing has been measured yet."""
     if not hasattr(_big_bench, "cache"):
-        try:
-            with open(BIG_BENCH, encoding="utf-8") as fh:
-                _big_bench.cache = json.load(fh) or {}
-        except (OSError, ValueError):
-            _big_bench.cache = {}
+        _big_bench.cache = gateway_store.read_json(BIG_BENCH, {}) or {}
     return _big_bench.cache
 
 
@@ -804,70 +836,20 @@ def big_unusable(item):
 
 
 def purse_capacity(item, pol):
-    """How many steps a day the subscription's purse still affords, if they are made with this model.
+    """How many steps a day the subscription's purse still affords, if they are made with this model; None for a
+    model with no purse price or an account with no dollar window in the quota state.
 
-    The purse is shared, so splitting it evenly between models makes no sense: we compute the ceiling,
+    The purse is shared, so splitting it evenly between models makes no sense: every dollar window of the account
+    (`quota_state.purse_capacity`) gives what is left up to its `stop_percent`, spread over the days to its reset (a
+    window of a day or less refills: its whole budget times 24/hours), and the smallest wins. The windows, their dollar
+    sizes and their stop are the registry's (`adapter.quota`), read by `quota-watch`; nothing about them is written here.
     """
     price_in = float(item.get("purse_in") or 0)
-    if not price_in:
-        return None
-    caps = pol.get("opencode_purse") or {}
-    monthly = float(caps.get("monthly") or 0)
-    if not monthly:
-        return None
-    try:
-        with open("/etc/litellm/opencode-usage.json", encoding="utf-8") as fh:
-            snap = json.load(fh)
-    except Exception:                                        # noqa: BLE001
+    row = quota_row(item.get("provider"))
+    if not price_in or row is None or quota_state is None:
         return None
-    window = float(pol.get("step_context_tokens") or 100000)
-    per_step = price_in * window / 1e6 + float(item.get("purse_out") or 0) * 1500 / 1e6
-    if per_step <= 0:
-        return None
-
-    # All three windows of the plan, not just the month. A window that does not refill until its reset
-    # gives (what is left) / (days until then); the rolling one refills every five hours, so its
-    # sustainable daily share is the whole budget times 24/5 — which is why it practically never binds
-    # over a day. It binds over a burst, and that is a 429 the chain handles, not a capacity number.
-    WINDOW_HOURS = {"rolling": 5.0, "weekly": 168.0, "monthly": 720.0}
-    windows = snap.get("windows") or {}
-    budgets = []
-    # The ceiling each window is published with, so "what is left" is measured against the number we said
-    # we would stop at rather than against the whole window.
-    ceilings = {}
-    for _basket, published in (purse_windows(pol) or {}).items():
-        for window, (_percent, ceiling) in published.items():
-            ceilings[window] = max(ceilings.get(window, 0.0), ceiling)
-
-    for name in ("rolling", "weekly", "monthly"):
-        budget = float(caps.get(name) or 0)
-        if not budget:
-            continue
-        state = windows.get(name) or {}
-        # Against the ceiling we said we would stop at, not against the whole window. The snapshot
-        # publishes `ceiling_percent: 85` and this arithmetic was reading room in a window at 100.0%
-        # right up to the last percent - which is a purse counted as having a fortnight of steps left
-        # on the morning every call to it came back `Go usage limit exceeded`.
-        ceiling = float(ceilings.get(name) or caps.get("ceiling_percent") or 100.0)
-        left = budget * max(0.0, ceiling / 100.0 - float(state.get("percent") or 0) / 100.0)
-        hours = WINDOW_HOURS[name]
-        if hours <= 24.0:
-            budgets.append(budget * 24.0 / hours)
-            continue
-        days = 1.0
-        resets = str(state.get("resets_at") or "")[:10]
-        if resets:
-            try:
-                end = datetime.date.fromisoformat(resets)
-                days = max(1.0, float((end - datetime.date.today()).days))
-            except Exception:                                # noqa: BLE001
-                days = 1.0
-        budgets.append(left / days)
-
-    if not budgets:
-        return None
-
-    return int(min(budgets) / per_step)
+    return quota_state.purse_capacity(row, price_in, float(item.get("purse_out") or 0),
+                                      step_tokens(pol))
 
 
 # rig-model-2026-09-27-bulk-is-scored-on-a-benchmark-its-own-requests-never-reach >>
@@ -899,13 +881,12 @@ def measures(item, tier_name="", tier=None):
     # The subscription's free band: it does not spend the purse, and the service publishes no daily
     # allowance. Without a number the capacity was zero, and the plan's best models never became primaries.
     # Only a **known** zero counts: a model with no published price costs an unknown amount, and giving it
-    # a daily allowance would mean spending the purse through the most expensive of them.
-    if (not cap and item.get("provider") == "opencode-go"
-            and not float(item.get("purse_in") or 0) and not item.get("purse_unknown")):
-        free_daily = float(((POLICY_CACHE or {}).get("opencode_purse") or {}).get("free_daily") or 0)
-        if free_daily:
-            item["capacity"] = cap = int(free_daily)
-            item["_capacity_free_lane"] = int(free_daily)
+    # a daily allowance would mean spending the purse through the most expensive of them. The figure is the
+    # registry's (`adapter.quota.free_daily` of the account).
+    free_daily = float(quota_spec(item.get("provider")).get("free_daily") or 0) if not cap else 0
+    if free_daily and not float(item.get("purse_in") or 0) and not item.get("purse_unknown"):
+        item["capacity"] = cap = int(free_daily)
+        item["_capacity_free_lane"] = int(free_daily)
     # For a subscription the account is more accurate than a hand-written number: the purse knows what is left.
     derived = purse_capacity(item, POLICY_CACHE or {})
     if derived is not None and (not cap or derived < cap):
@@ -983,7 +964,7 @@ def normalize_pool(models, tier_name, tier):
         m["_pool_measures"] = row
     return models
 
-HEALTH_FILE = "/etc/litellm/health.json"
+HEALTH_FILE = gateway_store.store_path("health")
 
 
 def health_record(item):
@@ -1093,7 +1074,35 @@ AGENT_TIERS = ("code", "review", "reasoning", "plan", "plan-paid", "strong", "la
 # require_tool_calls gate below. Kept separate from AGENT_TIERS itself so nothing that reads that tuple
 # for tool-call behaviour (lead_penalty, calls_reliably, the local-floor placement) picks these up.
 STATIC_CHAT_TIERS = ("review-static", "arbiter")
-TOOLS_OPTIONAL_TIERS = STATIC_CHAT_TIERS
+TOOLS_OPTIONAL_TIERS = set(STATIC_CHAT_TIERS)      # + every lane whose policy says `tool_calls: false` (`note_lane_modes`)
+
+# rig-model-2026-10-06: lanes every install has unless the policy names one itself (data, merged under the policy's own `tiers:`;
+# `default_lanes: false` turns them off). `condense` is the lane for SMALL calls - the canvas condenser (1.5-3.5k tokens), scouts,
+# splits, commit messages - which no agent lane should carry: a fast model with allowance to spare, chosen by the planner's own rules
+# (latency, rating, daily allowance) from the catalogue, never named. `request_tokens` is the size of one call (a provider's own
+# cap of 7000 tokens passes, which is what makes the small, fast models eligible), `min_capacity` the requests a day its head must
+# afford, `step_tokens` the size the tokens-a-minute rule counts a step at here, `tool_calls: false` that no tool call is made.
+DEFAULT_TIERS = {
+    "condense": {"want": "speed", "request_tokens": 4000, "step_tokens": 3500, "min_steps_per_minute": 1, "min_quality": 45, "min_capacity": 800,
+                 "rating_category": "overall", "tool_calls": False, "weights": {"rating": 0.6}},
+}
+
+
+def default_lanes(pol, tiers):
+    """Add the lanes of DEFAULT_TIERS that `tiers` does not define; returns the names added."""
+    if (pol or {}).get("default_lanes") is False:
+        return []
+    added = [name for name in DEFAULT_TIERS if name not in tiers]
+    for name in added:
+        tiers[name] = dict(DEFAULT_TIERS[name])
+    return added
+
+
+def note_lane_modes(name, tier):
+    """A lane whose policy says `tool_calls: false` makes no tool call: it takes a model that cannot call tools, as the
+    one-completion lanes do."""
+    if isinstance(tier, dict) and tier.get("tool_calls") is False:
+        TOOLS_OPTIONAL_TIERS.add(name)
 # One completion per call, a few a day: a small learned daily limit is no reason to rank a smart model down there, so these lanes
 # do not weigh capacity and keep a model whose capacity is low. A room lane makes hundreds of calls and does both.
 SINGLE_SHOT_LANES = STATIC_CHAT_TIERS
@@ -1117,7 +1126,7 @@ def wrong_modality(item, tier_name):
     `gemini-3.1-flash-lite-image` inherits its text sibling's rating and led `reasoning` for one planning run. A tier where
     every step is a tool call has no use for an image variant, and the suffix says so before any request is spent on it.
     """
-    if tier_name not in AGENT_TIERS and tier_name not in STATIC_CHAT_TIERS:
+    if tier_name not in AGENT_TIERS and tier_name not in STATIC_CHAT_TIERS and tier_name not in TOOLS_OPTIONAL_TIERS:
         return False
     name = str(item.get("id") or "").lower()
     return any(name.endswith(mark) or (mark + ":") in name or (mark + "-") in name for mark in OTHER_MODALITY)
@@ -1142,7 +1151,7 @@ def is_fim_only(item):
 
 
 
-PROVIDER_STATE_FILE = "/etc/litellm/providers-state.json"
+PROVIDER_STATE_FILE = gateway_store.store_path("providers-state")
 
 # The refusals a provider cannot recover from without a person: a card, a plan, a key.
 PERMANENT_PROVIDER = (("402", "payment required"), ("401", "the key is refused"),
@@ -1213,6 +1222,15 @@ def quota_pauses(now=None):
     except Exception:                                         # noqa: BLE001
         return {}
     for basket, row in pending.items():
+        if row.get("kind") == "needs_owner":
+            # Not a clock: the owner has to act (a payment method, a billing page). Held until a probe or a call answers.
+            out[basket] = {
+                "reason": "the owner has to act (%s); %s" % (row["detail"], row["source"]),
+                "retry_after": _time.strftime("%Y-%m-%d", _time.gmtime(row["retry_at"])),
+                "retry_at": row["retry_at"], "next_check": row["next_check"], "derived": True, "needs_owner": True,
+                "owner_reason": row.get("reason") or "", "billing_url": row.get("billing_url") or "",
+                "back_at": None, "check_at": _time.strftime("%Y-%m-%d %H:%M", _time.gmtime(row["next_check"])) + " UTC"}
+            continue
         out[basket] = {
             "reason": "an allowance is spent (%s); %s" % (row["detail"], row["source"]),
             "retry_after": _time.strftime("%Y-%m-%d", _time.gmtime(row["retry_at"])),
@@ -1254,7 +1272,7 @@ def adapt_main(now=None):
     if lp is None:
         print("adapt: latency_plan.py is not installed - nothing to do")
         return 0
-    lock = hold_the_lock()
+    lock = gateway_store.hold_the_lock(PLAN_LOCK)
     if lock is None:
         print("adapt: another planner run holds the lock - nothing to do")
         return 0
@@ -1267,7 +1285,8 @@ def adapt_main(now=None):
         print("adapt: the spend log could not be read (%s) - the config is left as it is" % str(error)[:100])
         return 0
     cfg = load_yaml(CONFIG)
-    pol = load_yaml(POLICY)
+    before = copy.deepcopy(cfg)
+    pol = load_policy()
     tiers = {name: (rule or {}).get("timeout") for name, rule in (pol.get("tiers") or {}).items()
              if isinstance(rule, dict) and (rule or {}).get("timeout")}
     tiers[LEAD_LANE] = lead_tier(pol).get("timeout") or tiers.get(LEAD_LANE)
@@ -1283,9 +1302,11 @@ def adapt_main(now=None):
     if not report["changed"]:
         print("adapt: nothing moved materially (%d deployment(s) read)" % len(stats))
         return 0
-    text = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)
-    yaml.safe_load(text)
-    install_atomically(CONFIG, text)
+    try:
+        gateway_store.write_config(cfg, "adapt", path=CONFIG, before=before)       # timeouts and flags only: the order check holds
+    except gateway_store.Refused as refusal:
+        print("adapt: refused to write (%s) - the config is left as it is" % "; ".join(refusal.args[0]))
+        return 0
     print("adapt: wrote %s in one step (%d timeout(s), %d flag(s))" % (CONFIG, len(report["timeouts"]),
                                                                        len(report["flags"])))
     return ADAPT_REPLAN if report["flags"] else 0
@@ -1618,9 +1639,9 @@ def _load_last_chance():
 LAST_CHANCE = _load_last_chance()
 LAST_CHANCE_LANE = "last-chance"
 LAST_CHANCE_GATE_MODULE = "/etc/litellm/last_chance_gate.py"
-# The queue's own request size is a room lane's: 70000 tokens (the agent profile's condenser ceiling).
+# The queue's own request size is a room lane's: `room_window` (`last_chance_tier` sets it; the queue is a room lane).
 # `providers.yaml` may override any key under `last_chance_tier:`.
-LAST_CHANCE_TIER = {"want": "quality", "rating_category": "agentic", "request_tokens": 70000,
+LAST_CHANCE_TIER = {"want": "quality", "rating_category": "agentic",
                     "min_quality": 50, "max_step_seconds": 90}
 LAST_CHANCE_PER_PROVIDER = 3          # models taken from one provider before the next provider's turn
 # Lanes that are paid on purpose: no free model is expected there, so item 5's alert does not apply.
@@ -1656,7 +1677,7 @@ def last_chance_hooked(cfg):
 
 
 def last_chance_tier(pol):
-    tier = dict(LAST_CHANCE_TIER)
+    tier = dict(LAST_CHANCE_TIER, request_tokens=room_window(pol))
     tier.update(pol.get("last_chance_tier") or {})
     return tier
 
@@ -1670,9 +1691,9 @@ def split_by_last_chance(models, pol):
 
 def plan_last_chance(marked, pol, hope=()):
     """The `last-chance` lane: the marked providers' tool-capable models, provider by provider in the
-    configured order (the panel's number), best first within one provider. The `hope` rows (last-hope
-    providers, GitHub Copilot: they cost no money) stand after the free links of the queue and before the
-    first priced one - at its end when the queue holds no priced link.
+    configured order (the panel's number), best first within one provider. The `hope` rows (the scarce members
+    of the queue - see `scarce_baskets`: they cost no money) stand after the free links of the queue and before
+    the first priced one - at its end when the queue holds no priced link.
 
     The order is the owner's, so none of the reorder passes an ordinary lane goes through (adjacency, one
     head per provider, ...) is applied: a queue that a scoring pass could shuffle is not a queue. Each
@@ -1683,7 +1704,7 @@ def plan_last_chance(marked, pol, hope=()):
         return []
     tier = last_chance_tier(pol)
     registry = last_chance_registry()
-    # A priced model is bought only while the provider's `paid:` switch is on: `openrouter-watch` turns that
+    # A priced model is bought only while the provider's `paid:` switch is on: `quota-watch` turns that
     # switch off when the day's money cap is reached, and the queue must stop offering the priced band with
     # it (a provider with a free band as well keeps that band in the normal lanes, so the queue only ever
     # holds its priced rows). Both names of an account count as one.
@@ -1708,14 +1729,14 @@ def plan_last_chance(marked, pol, hope=()):
     for row in hopeful:
         for flag in LANE_FLAGS:
             row.pop(flag, None)
-    hope_tier = last_hope_tier(tier, pol)
+    hope_tier = tail_tier(tier, pol)
     hopeful = [row for row in hopeful if eligible(row, hope_tier, pol, LAST_CHANCE_LANE) and row.get("tool_call")]
     normalize_pool(hopeful, LAST_CHANCE_LANE, hope_tier)
     for row in hopeful:
         weighted_score(row, hope_tier.get("want") or "quality", hope_tier, LAST_CHANCE_LANE)
     hopeful = sorted(hopeful, key=lambda row: stable_key(row, LAST_CHANCE_LANE))
-    hopeful = last_hope_verified(hopeful, pol, LAST_CHANCE_LANE)
-    hopeful = hopeful[:int(pol.get("last_hope_per_lane") or LAST_HOPE_PER_LANE)]
+    hopeful = tail_verified(hopeful, LAST_CHANCE_LANE)
+    hopeful = hopeful[:int(pol.get("tail_per_lane") or TAIL_PER_LANE)]
     place = next((n for n, row in enumerate(picked) if not LAST_CHANCE.row_is_free(row)), len(picked))
     return picked[:place] + hopeful + picked[place:]
 
@@ -1812,8 +1833,8 @@ def lead_eligible(item, tier, pol):
     tool calls, a context or a provider request cap under the lane's request size, another modality.
 
     The room-oriented rules do not apply: a deny scoped to the room lanes (`tiers: [code, ...]`), the
-    resting pause, `agent_unfit` and the failure-rate floors all describe what a room with hundreds of calls
-    needs, not one 300 s answer. `denied()` is asked with the lane's own name, so a scoped deny that does not
+    resting pause and the failure-rate floors describe what a room with hundreds of calls needs, not one 300 s answer.
+    A measured capability failure does apply (`capability_barred`, asked inside `denied`): `agent_unfit`, a tool call measured failing, the local model. `denied()` is asked with the lane's own name, so a scoped deny that does not
     list `lead` stays silent and an unscoped one (a model that does not exist) still speaks.
     """
     why = denied(item, LEAD_LANE, pol)
@@ -1841,11 +1862,12 @@ def lead_eligible(item, tier, pol):
 def plan_lead(free_pool, marked_pool, pol, hope=()):
     """The `lead` lane: the lead providers' tool-capable models (the owner's order, best first inside one
     provider), then the strongest free models by rating, neighbours on different providers, then - last of
-    all - the best of the `hope` rows (the last-hope providers'; see below). Returns rows.
+    all - the best of the `hope` rows (the scarce lead members'; see `scarce_baskets`). Returns rows.
 
-    A marked provider's PRICED rows are offered only while its `paid:` switch is on (`openrouter-watch` and
-    `opencode-usage` turn it off at the money cap or the spent purse, and the lane stops spending with it); a
-    row of a spent subscription purse is never offered. Nothing here is probed with a live call.
+    A marked provider's PRICED rows are offered only while its `paid:` switch is on (`quota-watch` turns
+    it off at the money cap, and the lane stops spending with it); a row of an account whose quota window is
+    used up is never offered. Nothing here is probed with a live call but a scarce provider's verdict call
+    (`tail_verified`).
     """
     if LEAD is None:
         return []
@@ -1865,14 +1887,16 @@ def plan_lead(free_pool, marked_pool, pol, hope=()):
         return out
 
     def best_first(row):
-        return (-(row["_lead_rating"] if row["_lead_rating"] is not None else -1.0),
+        # Quality within latency (rig-model-2026-10-06): a route whose measured p95 is over the head bound is behind every one inside it,
+        # then the rating decides - the same measurement `single_shot_order` reads for the other single-shot lanes.
+        return (slow_tail(row, pol), -(row["_lead_rating"] if row["_lead_rating"] is not None else -1.0),
                 str(row.get("provider") or ""), str(row.get("id") or ""))
 
     marked = []
     for basket in lead_baskets(pol):
         names = LEAD.names_of({"lead": {basket: 1}}, registry)
         rows = [r for r in rated(marked_pool) if str(r.get("provider") or "") in names
-                and (r.get("free") or str(r.get("provider") or "") in paid_on) and not r.get("_purse_spent")]
+                and (r.get("free") or str(r.get("provider") or "") in paid_on)]
         good = []
         for row in rows:
             ok, why = lead_eligible(row, tier, pol)
@@ -1881,14 +1905,14 @@ def plan_lead(free_pool, marked_pool, pol, hope=()):
             else:
                 print("   lead: %s/%s skipped: %s" % (row.get("provider"), str(row.get("id"))[:40], why))
         if not good:
-            print("   lead: %s is marked lead but has no usable model (paid switch off, purse spent or "
+            print("   lead: %s is marked lead but has no usable model (paid switch off or "
                   "nothing tool-capable at %d tokens)" % (basket, int(tier["request_tokens"])))
         good.sort(key=best_first)
         marked.extend(good[:int(pol.get("lead_per_provider") or LEAD_PER_PROVIDER)])
     free = []
     for row in rated(free_pool):
         provider = str(row.get("provider") or "")
-        if not row.get("free") or provider in excluded or row.get("_purse_spent"):
+        if not row.get("free") or provider in excluded:
             continue
         if row["_lead_rating"] is None or row["_lead_rating"] < float(tier.get("min_quality") or 0):
             continue
@@ -1898,49 +1922,28 @@ def plan_lead(free_pool, marked_pool, pol, hope=()):
     chain = LEAD.chain(marked, free, per_provider=int(pol.get("lead_per_provider") or LEAD_PER_PROVIDER),
                        free_per_provider=int(pol.get("lead_free_per_provider") or LEAD_FREE_PER_PROVIDER),
                        max_len=int(pol.get("lead_chain_max") or LEAD_CHAIN_MAX))
-    # rig-model-2026-10-04-github-copilot-last-hope: the last-hope providers are the LAST links, after the cap,
-    # so a long free chain can never push them off the end.
+    # A route over the head bound sorts behind the ones inside it, and the per-provider cap could then leave it out altogether: while the chain
+    # has room it is kept as the LAST of the free links (the strongest model there is, answering slowly, still beats no answer).
+    chain_max = int(pol.get("lead_chain_max") or LEAD_CHAIN_MAX)
+    have = {(str(r.get("provider") or ""), str(r.get("id") or "")) for r in chain}
+    slow = [r for r in free if slow_tail(r, pol) and (str(r.get("provider") or ""), str(r.get("id") or "")) not in have]
+    chain = chain + slow[:max(0, chain_max - len(chain))]
+    # The scarce lead members are the LAST links, after the cap, so a long free chain can never push them off the end.
     seen = {(str(r.get("provider") or ""), str(r.get("id") or "")) for r in chain}
     tail = []
     for row in rated(hope):
         ok, why = lead_eligible(row, tier, pol)
         if not ok:
-            print("   lead: last hope %s/%s skipped: %s" % (row.get("provider"), str(row.get("id"))[:40], why))
+            print("   lead: scarce %s/%s skipped: %s" % (row.get("provider"), str(row.get("id"))[:40], why))
         elif row["_lead_rating"] is not None and row["_lead_rating"] >= float(tier.get("min_quality") or 0):
             tail.append(row)
     tail.sort(key=lambda row: (-row["_lead_rating"], -int(row.get("context") or 0), str(row.get("id") or "")))
-    tail = last_hope_verified(tail, pol, LEAD_LANE)
-    return chain + [row for row in tail[:int(pol.get("last_hope_per_lane") or LAST_HOPE_PER_LANE)]
+    tail = tail_verified(tail, LEAD_LANE)
+    return chain + [row for row in tail[:int(pol.get("tail_per_lane") or TAIL_PER_LANE)]
                     if (str(row.get("provider") or ""), str(row.get("id") or "")) not in seen]
 # << rig-model-2026-10-04-a-presiding-service-for-planning-and-review
 
 
-# rig-model-2026-10-04-github-copilot-last-hope >>
-# A last-hope provider (`last_hope:` in providers.yaml - GitHub Copilot: a small monthly allowance shared with
-# the owner's own editor) is never a head or a middle link of a room lane, which makes hundreds of calls. It is
-# the LAST link of the lane `lead` (single-shot: split, review, scout) and sits in the `last-chance` queue after
-# the free links and before any priced one. Its capacity is its own token's: `copilot_quota` derives requests
-# per day from what is left this month above the owner's reserve; nothing about it is written down in
-# providers.yaml. `quota_gate` skips it while that is spent, the way it skips any spent provider.
-def _load_copilot_quota():
-    import importlib.util
-    here = os.path.dirname(os.path.abspath(__file__))
-    for base in (here, "/etc/litellm"):
-        path = os.path.join(base, "copilot_quota.py")
-        if not os.path.isfile(path):
-            continue
-        spec = importlib.util.spec_from_file_location("copilot_quota", path)
-        module = importlib.util.module_from_spec(spec)
-        try:
-            spec.loader.exec_module(module)
-        except Exception as error:                                # noqa: BLE001
-            print("  [!!] %s: %s" % (path, str(error)[:90]))
-            continue
-        return module
-    return None
-
-
-COPILOT = _load_copilot_quota()
 LEARNED = {}                     # the learned-limits store of this run (plan_limits.load), filled by main()
 
 
@@ -1952,60 +1955,293 @@ def learned_row(prov, model_id):
     return plan_limits.row_for(LEARNED, provider_map.env_of(prov) or plan_limits.KEYLESS, model_id, time.time())
 
 
-LAST_HOPE_PER_LANE = 2           # models taken from the last-hope providers into one lane
+def local_unserved(prov, m, persist=False, now=None):
+    """Why a local runtime's model is not placed, else "". The evidence is the log's own (`model-health`): the model answered none of its
+    last 24 h of calls and the endpoint itself failed at least `refusal_min_calls` times - a runtime that cannot load it (no memory for it
+    at the window we ask), whatever the cause. The verdict is `plan_limits.served`'s (a held `usable` False under the key and model), kept for
+    the registry adapter's `refusal_hold` seconds (a local runtime's data, never a name here) and then asked again. `persist` writes the store."""
+    entry = provider_map.local_entry_of(prov) if plan_limits is not None else None
+    if entry is None:
+        return ""
+    record = health_record(m)
+    if not record:
+        return ""
+    adapter = entry.get("adapter") or {}
+    now = time.time() if now is None else now
+    key = provider_map.env_of(prov) or plan_limits.KEYLESS
+    ok, attempts = int(record.get("ok_24h") or 0), int(record.get("attempts_24h") or 0)
+    broken = int((record.get("kinds_24h") or {}).get("broken") or 0)
+    why = "answered %d of %d calls in 24 h, %d failed on the runtime itself - it cannot serve this model on this machine" % (ok, attempts, broken)
+    options = dict(hold=float(adapter.get("refusal_hold") or plan_limits.REFUSAL_HOLD),
+                   minimum=int(adapter.get("refusal_min_calls") or plan_limits.REFUSAL_MIN))
+
+    def decide(store):
+        return plan_limits.served(store, key, m["id"], prov, ok, broken, now, why, **options)
+    refused, changed = decide(LEARNED)
+    if changed and persist:
+        plan_limits.update(lambda fresh: decide(fresh)[1])
+    if not refused:
+        return ""
+    until = float((_find_row(key, m["id"]) or {}).get("refused_until") or 0)
+    return "%s; asked again after %s UTC" % (why, time.strftime("%H:%M", time.gmtime(until)))
+
+
+def _find_row(key, model_id):
+    return (LEARNED.get("models") or {}).get("%s|%s" % (key, model_id))
+
+
+# rig-model-2026-10-05-lane-membership-is-one-setting >>
+# The quota state (`quota_state`, written by `quota-watch` from each provider's registry `adapter.quota`) is the one
+# reading of every allowance: which account has a used-up window (`spent_quotas`), what a purse still affords
+# (`purse_capacity`), and which allowance is SCARCE - a small monthly count of requests, shared with the owner's own
+# use (GitHub Copilot today). A scarce provider is never a link of a room lane, which makes hundreds of calls; in the
+# lanes it is a MEMBER of (`lead:` / `last_chance:` in providers.yaml - the same blocks the /providers page edits) it
+# is the LAST link: after the cap of `lead`, after the free links of `last-chance` and before its first priced one.
+# Nothing in this file names the provider; the rule follows the reading.
+QUOTA_ROWS = {}                  # the quota state of this run ({basket: row}, quota_state.load), read once
+TAIL_PER_LANE = 2                # models of the scarce members taken into one lane (policy `tail_per_lane`)
+
+
+def quota_rows():
+    """`{basket: row}` of the quota state, read once per run; {} without the module or the file. The file is
+    `QUOTA_STATE_FILE`, else `quota-state.json` beside the config this run plans (/etc/litellm on the gateway; a
+    test that points CONFIG elsewhere reads its own)."""
+    if not QUOTA_ROWS and quota_state is not None:
+        QUOTA_ROWS.update(quota_state.load(gateway_store.store_path("quota-state", CONFIG)))
+    return QUOTA_ROWS
+
+
+def quota_row(name):
+    """The quota-state row of the account `name` names (a basket, registry id or prefix), else None."""
+    rows = quota_rows()
+    return rows.get(provider_map.basket_of(name) or str(name or "")) or rows.get(str(name or ""))
+
+
+def quota_spec(name):
+    """The registry's `adapter.quota` of the account `name` names; {} when it declares none."""
+    spec = provider_map.adapter(name).get("quota")
+    return spec if isinstance(spec, dict) else {}
+
+
+def registry_quota():
+    """`{basket: adapter.quota}` for every registry entry that declares a quota."""
+    out = {}
+    for entry in provider_map.load().entries:
+        spec = (entry.get("adapter") or {}).get("quota")
+        if isinstance(spec, dict):
+            out.setdefault(str(entry.get("allowance") or entry["id"]), spec)
+    return out
+
+
+def flat_rate_baskets():
+    """The accounts paid for in advance (`billing: flat` or `prepaid`): a call there costs nothing until a window is
+    used up, so the planner does not count them as paid while they are not spent."""
+    return {basket for basket, spec in registry_quota().items() if spec.get("billing") in ("flat", "prepaid")}
+
+
+def spent_quotas(now=None):
+    """`{basket: (until, why, free_only)}` for every account whose quota state has a used-up window now.
+
+    The consequence is the planner's: the account's models are in no lane until `until` (the gateway's quota gate drops
+    them at call time by the same record); the plan after the reset places them again. `free_only`: only the free band is used up (a priced model draws
+    on the credit)."""
+    if quota_state is None:
+        return {}
+    return quota_state.spent_all(now, quota_rows())
+
+
+QUOTA_KINDS = {}                 # {"rows": the allowance kinds quota_gate learned per (key, model)} (quota_state.load_kinds), read once per run
+
+
+def provider_state_row(prov):
+    """The `providers-state.json` row of the provider `prov` names (by basket or registry id), or {}."""
+    rows = (load_json_cached(PROVIDER_STATE_FILE) or {}).get("providers") or {}
+    entry = provider_map.entry_of(prov) or {}
+    names = provider_map.names_of(prov) | {str(entry.get("id") or "")}
+    return next((row for key, row in rows.items() if isinstance(row, dict) and (key in names or row.get("basket") in names)), {})
+
+
+def free_tier_of(prov, model_id):
+    """The registry's `free_tier` data when `prov` sells `model_id` free behind a payment method (`access: free_tier_card`) AND a call has
+    shown the account answers (`free_tier.account_open`); None otherwise - then the row is as priced as its entry says."""
+    if free_tier is None:
+        return None
+    spec = free_tier.spec_of(provider_map.entry_of(prov))
+    if spec is None or (provider_map.entry_of(prov) or {}).get("access") != "free_tier_card" or not free_tier.covers(spec, model_id):
+        return None
+    return spec if free_tier.account_open(provider_state_row(prov)) else None
+
+
+def settled_free(row, prov, free_accounts, now=None):
+    """Is this catalogue row free to use? A price the provider stated decides (`free` True / False). A row with no stated price
+    (`free` None) is free only while the ACCOUNT's allowance kind says so: the kind a refusal named for this key and model
+    (`quota_state` `kinds`: a quota metric of the free tier), else the owner's statement that the account is a free one
+    (`free_providers`), else a local runtime. Anything else is unknown, and unknown is paid - never free by default."""
+    if row.get("free") is not None:
+        return bool(row["free"])
+    if quota_state is not None:
+        if "rows" not in QUOTA_KINDS:
+            QUOTA_KINDS["rows"] = quota_state.load_kinds(gateway_store.store_path("quota-state", CONFIG))
+        kind = quota_state.kind_of(QUOTA_KINDS["rows"], provider_map.env_of(prov) or "-", row.get("id"), now)
+        if kind:
+            return kind == "free"
+    return free_account(prov, free_accounts) or provider_map.is_local(prov)
+
+
+def free_class(row):
+    """The price class of a settled row, for the `lanes:` setting: free only on the provider's own zero (or the account's free
+    allowance); a prepaid row (`_prepaid`: a subscription's model, planned as free to the lane) is of the priced class."""
+    return bool(row.get("free")) and not row.get("_prepaid")
+
+
+def free_account(prov, free_accounts):
+    """Is `prov`'s account a free one? The owner's list (`free_providers`) says so AND the registry does not call the account
+    metered (`lane_policy.is_metered`): a per-use account bills a model nobody priced, whatever the list holds - measured
+    2026-10-05, two metered accounts (a pay-per-use router with free models, a per-token inference service) were in the list."""
+    return prov in free_accounts and not lane_policy.is_metered(prov)
+
+
+def _counts_requests_now(row, now):
+    """True when the row holds a counted window (`unit: requests`, a limit) whose period has not ended."""
+    return any(w.get("unit") == "requests" and w.get("limit") and float(w.get("reset") or 0) > now
+               for w in quota_state.windows_of(row))
+
+
+WINDOW_ROOM_SHARE = 0.5
+
+
+def window_room_share(pol):
+    """The share of a paced premium window's daily budget the room lanes may plan on (policy `window_room_share`, 0..1); the rest is for the
+    lanes of one completion per call."""
+    try:
+        return min(1.0, max(0.0, float((pol or {}).get("window_room_share", WINDOW_ROOM_SHARE))))
+    except (TypeError, ValueError):
+        return WINDOW_ROOM_SHARE
+
+
+def paced_names(now=None):
+    """Every name of the prepaid or flat-rate accounts whose quota state carries a window with a daily budget: `quota-watch` paces every
+    window with days in it, and such an account's allowance is the premium one the room lanes must not spend alone."""
+    if quota_state is None:
+        return set()
+    names = set()
+    for basket, row in quota_rows().items():
+        if row.get("billing") in ("flat", "prepaid") and any(w.get("day_budget") is not None for w in quota_state.windows_of(row)):
+            names |= provider_map.names_of(basket)
+    return names
 
 
-def last_hope_names(pol):
-    """Every name the policy's `last_hope:` providers go by (basket, registry id, LiteLLM prefix)."""
-    baskets = [str(name) for name in (pol.get("last_hope") or []) if name]
-    if LAST_CHANCE is None or not baskets:
-        return set(baskets)
-    return LAST_CHANCE.names_of({"last_hope": {name: 1 for name in baskets}}, last_chance_registry(),
-                                "last_hope")
+def scarce_baskets(pol, now=None):
+    """The accounts whose allowance is scarce (`quota_state.is_scarce`): a monthly count of requests under the policy's
+    `scarce_monthly_requests`, else the registry's `adapter.quota.scarce_monthly`, else quota_state's default.
+
+    Without a current counted reading (no quota-watch run yet, a period that ended unread) an account whose registry
+    quota declares `scarce_monthly` is held scarce: an unread small allowance must not fall into the room lanes."""
+    now = time.time() if now is None else now
+    rows = quota_rows()
+    threshold = pol.get("scarce_monthly_requests")
+    found = set()
+    for basket in sorted(set(rows) | set(registry_quota())):
+        spec = quota_spec(basket)
+        row = rows.get(basket)
+        if quota_state is not None and row is not None and _counts_requests_now(row, now):
+            if quota_state.is_scarce(row, threshold if threshold is not None else spec.get("scarce_monthly"), now):
+                found.add(basket)
+        elif spec.get("scarce_monthly"):
+            found.add(basket)
+    return found
+
+
+def scarce_names(pol, now=None):
+    """Every name a scarce account goes by (basket, registry id, LiteLLM prefix): a catalogue row is matched by any."""
+    names = set()
+    for basket in scarce_baskets(pol, now):
+        names |= provider_map.names_of(basket)
+    return names
+
+
+def scarce_capacity(prov, row):
+    """Requests per day for a row of a scarce account: the quota state's daily spread of what is left above the owner's
+    reserve (`quota_state.per_day`), divided by what one call costs (`premium_multiplier`). None without a reading -
+    the policy's figure, or zero, then stands, and a provider whose allowance is unknown leads nothing."""
+    per_day = quota_state.per_day(quota_row(prov)) if quota_state is not None else None
+    if per_day is None:
+        return None
+    try:
+        cost = max(1, int(-(-float(row.get("premium_multiplier")) // 1))) if row.get("premium_multiplier") else 1
+    except (TypeError, ValueError):
+        cost = 1
+    return int(per_day) // cost
 
 
-def last_hope_capacity(prov, row, pol):
-    """Requests per day for a row of a last-hope provider, from its account's own token; None for any other
-    provider (the policy's `capacity` still decides there) or when the quota cannot be read (then the policy's
-    figure, or zero, stands - a provider whose allowance is unknown does not lead anything)."""
-    if COPILOT is None or str(prov) != "github_copilot" or str(prov) not in last_hope_names(pol):
+def credit_capacity(prov, row):
+    """Calls a day the account's credit allowance affords this model: the day's budget (credits, fixed when the day started by
+    `quota-watch`) over the model's cost class, from the registry's `adapter.quota.credits`. The allowance is per account, so a
+    dearer model gets fewer calls of the same budget and the plan places it lower. None for an account with no such allowance
+    or no reading."""
+    if quota_state is None:
         return None
-    answer = COPILOT.summary(pol)
-    if not answer:
+    conf = quota_state.credits_conf(quota_spec(prov))
+    if conf is None or quota_row(prov) is None:
         return None
-    return COPILOT.per_day_for(answer, row.get("premium_multiplier"))
+    return quota_state.credits_day_capacity(quota_row(prov), conf, row.get("id"))
 
 
-def last_hope_tier(tier, pol):
-    """The `last-chance` tier as the last-hope rows are judged by: the queue's request size, but the rating
-    and the floor of `lead` (`overall`, 40). The queue's own `agentic` rating suits the marked providers'
-    long agent loops; for a last hope it is imputed (gpt-4.1 21.2, gpt-4o 4.7, measured 2026-10-04 against a
-    floor of 50) and dropped every verified Copilot model, which `lead` at 40 on `overall` keeps."""
+def tail_tier(tier, pol):
+    """The `last-chance` tier as the tail rows are judged by: the queue's request size, but the rating and the floor
+    of `lead` (`overall`, 40). The queue's own `agentic` rating suits the marked providers' long agent loops; for a
+    tail model it is imputed (gpt-4.1 21.2, gpt-4o 4.7, measured 2026-10-04 against a floor of 50) and dropped every
+    verified model, which `lead` at 40 on `overall` keeps."""
     lead = lead_tier(pol)
     return dict(tier, rating_category=lead["rating_category"], min_quality=lead["min_quality"])
 
 
-def last_hope_verified(rows, pol, lane):
-    """`rows` (a lane's last-hope candidates, best first) without the Copilot models this plan refuses or has
-    not been shown to allow. `/models` cannot tell them apart (kimi-k3 and gpt-5-mini read like gpt-4.1 and the
-    free plan answers "The requested model is not supported."), so `copilot_quota.verified` asks - one tiny
-    call per model, best first, only until two are usable, kept for the sku and the month - and what it
-    refused or could not ask is said here. Rows of any other provider pass untouched."""
-    mine = [row for row in rows if str(row.get("provider") or "") == "github_copilot"]
-    if COPILOT is None or not mine:
+def verify_answer(row, now=None):
+    """What `plan_verdicts.verified` needs from a quota-state row: the plan's name (`sku`), the reset of its counted
+    window (the period the verdicts hold for), whether it is spent, and the requests left above the owner's reserve
+    (`usable`, the most the probes may spend). None without a row."""
+    if not row or quota_state is None:
+        return None
+    windows = quota_state.windows_of(row)
+    window = next((w for w in windows if w.get("unit") == "requests"), windows[0] if windows else {})
+    left, reserve = window.get("left"), window.get("reserve") or 0
+    try:
+        usable = max(0, int(float(left) - float(reserve))) if left is not None else 0
+    except (TypeError, ValueError):
+        usable = 0
+    reset = window.get("reset")
+    return {"sku": str(row.get("plan") or ""), "reset": int(float(reset)) if reset else None,
+            "spent": bool(quota_state.spent(row, now)), "usable": usable}
+
+
+def tail_verified(rows, lane):
+    """`rows` (a lane's tail candidates, best first) without the models a provider's plan refuses or has not been
+    shown to allow, for each provider whose registry quota says `verify: "call"`. Its `/models` cannot tell them
+    apart (on Copilot's free plan kimi-k3 and gpt-5-mini read like gpt-4.1 and answer "The requested model is not
+    supported."), so `plan_verdicts.verified` asks - one tiny call per model, best first, only until two are usable,
+    kept for the plan and its period - and what it refused or could not ask is said here. Rows of any other provider
+    pass untouched."""
+    if plan_verdicts is None:
         return rows
-    answer = COPILOT.summary(pol)
-    usable, refused, unknown = COPILOT.verified([str(row.get("id")) for row in mine], answer)
-    sku = (answer or {}).get("sku") or "no token"
-    if refused:
-        print("   %s: copilot refused on %s: %s" % (lane, sku, ", ".join(refused)))
-    if unknown and len(usable) < COPILOT.USABLE_WANTED:       # beyond that, the rest are simply not needed
-        print("   %s: copilot not verified (probe budget, quota or no answer): %s" % (lane, ", ".join(unknown)))
-    if not usable:
-        print("  [!!] %s: no Copilot model is usable on %s - Copilot is left out" % (lane, sku))
-    return [row for row in rows if str(row.get("provider") or "") != "github_copilot"
-            or str(row.get("id")) in usable]
-# << rig-model-2026-10-04-github-copilot-last-hope
+    dropped = set()
+    for prov in sorted({str(row.get("provider") or "") for row in rows}):
+        if quota_spec(prov).get("verify") != "call":
+            continue
+        ids = [str(row.get("id")) for row in rows if str(row.get("provider") or "") == prov]
+        answer = verify_answer(quota_row(prov))
+        usable, refused, unknown = plan_verdicts.verified(
+            ids, answer, provider=provider_map.basket_of(prov) or prov, prefix=provider_map.route_prefix(prov),
+            key=provider_map.env_of(prov))
+        sku = (answer or {}).get("sku") or "no quota reading"
+        if refused:
+            print("   %s: %s refused on %s: %s" % (lane, prov, sku, ", ".join(refused)))
+        if unknown and len(usable) < plan_verdicts.USABLE_WANTED:      # beyond that, the rest are simply not needed
+            print("   %s: %s not verified (probe budget, quota or no answer): %s" % (lane, prov, ", ".join(unknown)))
+        if not usable:
+            print("  [!!] %s: no %s model is usable on %s - %s is left out" % (lane, prov, sku, prov))
+        dropped |= {(prov, mid) for mid in ids if mid not in usable}
+    return [row for row in rows if (str(row.get("provider") or ""), str(row.get("id"))) not in dropped]
+# << rig-model-2026-10-05-lane-membership-is-one-setting
 
 
 def notify_warn(text, kind):
@@ -2067,7 +2303,7 @@ def deny_names(item):
     return (model, model.split("/")[-1], "%s/%s" % (prefix, model), "%s/%s" % (provider, model))
 
 
-PROBE_STORE_FILE = "/etc/litellm/probe.json"
+PROBE_STORE_FILE = gateway_store.store_path("probe")
 PROBE_TRUST_HOURS = 36          # after this a verdict is silence, and silence is not evidence
 
 # The refusals a route cannot recover from on its own. A 429 or a timeout is a busy minute; these are a
@@ -2175,6 +2411,9 @@ def denied(item, tier_name, pol):
     if is_fim_only(item):
         return ("a FIM-only completion model — no lane this file plans is a chat lane it can hold; "
                 "the snippet/FIM lane is hand-written in config.yaml, never generated here")
+    barred = capability_barred(item, tier_name, pol)
+    if barred:
+        return barred
     for pattern, rule in (pol.get("deny") or {}).items():
         # Every name a pattern could have been written with: the catalogue id, the bare model, and the
         # routed name the guards write. One name was why nine of these rules bound to nothing.
@@ -2195,6 +2434,45 @@ def denied(item, tier_name, pol):
 
 
 
+def unscoped_deny_spread(models, pol):
+    """`[(pattern, [providers])]` for the deny rules with no `providers:` (a bare string is one) that hold the copies of one model at more
+    than one provider. A pattern is matched by substring against every name a route goes by, so a rule written for one provider's
+    copy stops every provider's: measured 2026-10-06, `glm-5.3-flash: the free window closed ...` held the subscription's copy and nim's alike."""
+    found = []
+    for pattern, rule in (pol.get("deny") or {}).items():
+        if isinstance(rule, dict) and rule.get("providers"):
+            continue
+        spread = sorted({str(m.get("provider")) for m in models if any(str(pattern) in n for n in deny_names(m))})
+        if len(spread) > 1:
+            found.append((str(pattern), spread))
+    return found
+
+
+def catalogue_notes(missing, enabled, paid_providers, free_providers, models, pol):
+    """The lines `--check` prints about what the catalogue and the policy disagree on: an enabled account with no catalogue rows (a
+    per-use account with paid use off has none BY DESIGN - its listing holds priced models only - and says so instead of sending the reader
+    to `model-catalog`), an owner's free list that names an account the registry calls metered (the entry is ignored), and a deny rule
+    that holds one model at several providers."""
+    lines = []
+    unlisted = [b for b in missing if lane_policy.is_metered(b) and b not in paid_providers]
+    if unlisted:
+        lines.append("  [!] %s: the registry says it bills per use and paid use is off for it - its listing holds priced models only, so "
+                     "none of it is in the catalogue (`paid: {%s: true}` enrols them; the catalogue is not at fault)"
+                     % (", ".join(unlisted), unlisted[0]))
+    gap = [b for b in missing if b not in unlisted]
+    if gap:
+        lines.append("  [!!] not in the catalogue: %s — re-run `model-catalog` without --provider" % ", ".join(gap))
+    for basket in sorted(set(free_providers) & set(enabled)):
+        if (provider_map.entry_of(basket) or {}).get("free") is False:
+            lines.append("  [!] %s is in `free_providers` but the registry says it bills per use: the list entry is ignored (a metered "
+                         "account is never free by the owner's list) - take it out of `free_providers`, or correct the registry entry "
+                         "if the account is a free one" % basket)
+    for pattern, spread in unscoped_deny_spread(models, pol):
+        lines.append("  [!] deny `%s` has no `providers:` and holds every copy alike (%s) - if it was written for one provider, scope it"
+                     % (pattern, ", ".join(spread)))
+    return lines
+
+
 def request_tokens_for(tier, pol):
     """How many tokens a typical request of this tier carries: an agent step, unless the tier says otherwise."""
     if isinstance(tier, dict) and tier.get("request_tokens"):
@@ -2307,74 +2585,6 @@ def missing_key_for_provider(provider):
     return missing_key_name({"api_key": key_env(provider) or ""})
 
 
-def resolvable_names(cfg):
-    """Every name a chain link may legitimately hold: a real deployment group, or an alias onto one.
-
-    `model_group_alias` counts. `rig-model-14` learned that the expensive way - filtering chain links
-    against deployment names alone would have deleted 14 rows that resolve perfectly well, including
-    `{"plan": ["plan-fb1"]}`, the lane's own first hop.
-    """
-    settings = cfg.get("router_settings") or {}
-    names = {str(item.get("model_name")) for item in (cfg.get("model_list") or [])}
-    return names | {str(key) for key in (settings.get("model_group_alias") or {})}
-
-
-def chain_row_absent(rows, head, tail):
-    """True when `rows` gives `head` no chain yet - so `{head: tail}` is worth appending.
-
-    The planner writes a row for a lane and one for every link behind it, and it used to append whether
-    or not an equivalent row was already in the list: 222 rows for 61 unique pairs, 21 KB to 33.7 KB over
-    two days of ordinary runs. A repeated row is not load balancing - the router reads the first row that
-    names a group and the rest are dead weight - so a row already present for that head means there is
-    nothing to write.
-    """
-    head = str(head or "")
-    if not [str(link) for link in (tail or [])]:
-        return False
-    for row in rows or []:
-        if isinstance(row, dict) and head in row:
-            return False
-    return True
-
-
-def prune_chain_links(cfg, kinds=("fallbacks", "content_policy_fallbacks", "context_window_fallbacks")):
-    """Drop every chain row naming something this config does not have, and every duplicate row.
-
-    Returns `(rows_dropped, rows_deduped)`. All three chain lists, because one writer feeds them and the
-    same two habits reach them: a row whose head is gone (`plan-paid-fb1` survived five writes naming a
-    position the `midchain_unsafe` prune had already removed), and a row that is already there.
-
-    `model_group_alias` is left alone on purpose, the same choice `deployments_without_a_key()`
-    documents - a name it maps onto a live group still resolves, and that is what keeps an older caller
-    working.
-    """
-    settings = cfg.setdefault("router_settings", {})
-    known = resolvable_names(cfg)
-    lost = dups = 0
-    for kind in kinds:
-        rows = settings.get(kind)
-        if not rows:
-            continue
-        fresh = []
-        for row in rows:
-            if not isinstance(row, dict):
-                lost += 1
-                continue
-            for head, links in row.items():
-                if str(head) not in known:
-                    lost += 1
-                    continue
-                left = [link for link in (links or []) if str(link) in known]
-                if not left:
-                    lost += 1
-                elif chain_row_absent(fresh, head, left):
-                    fresh.append({head: left})
-                else:
-                    dups += 1
-        settings[kind] = fresh
-    return lost, dups
-
-
 def deployments_without_a_key(cfg, speak=print):
     """Drop every deployment whose key name is absent, and say which one and why. Returns their names.
 
@@ -2403,6 +2613,16 @@ def deployments_without_a_key(cfg, speak=print):
     return [alias for alias, _model, _name in gone]
 
 
+PROBE_REGIME = set()              # providers whose tool calling is settled model by model (see main): filled once per run
+
+
+def tools_shown(item):
+    """True when something shows the model calls tools: the provider's own claim (`tool_call` True), a confirming probe
+    (`_tools_confirmed`), or the bench's measurement through the gateway (`tools_ok` True)."""
+    return bool(item.get("tool_call") is True or item.get("_tools_confirmed") or item.get("tools_ok") is True
+                or big_for(item).get("tools_ok") is True)
+
+
 def eligible(item, tier, pol, tier_name=""):
     reason = denied(item, tier_name, pol)
     if reason:
@@ -2434,6 +2654,14 @@ def eligible(item, tier, pol, tier_name=""):
         # calling tools takes the model only after ONE probe has made it call one (`capability_carry.settle`).
         item["denied_reason"] = "tool calling is only inherited from %s, not yet confirmed here" % item["tools_inherited_from"]
         return False
+    if (tier_name not in TOOLS_OPTIONAL_TIERS and str(item.get("provider") or "") in PROBE_REGIME
+            and not provider_map.is_local(item.get("provider")) and not tools_shown(item)):
+        # A room lane works by calling tools. A model with no claim, no measurement and no confirming probe is not "unknown but
+        # fine": it is not shown. It used to get into a chain as the filler behind the proven links, which is how three
+        # ModelScope models entered `code`, `reasoning` and `review` the moment a spent free band took the links before them
+        # out of the pool (2026-10-05).
+        item["denied_reason"] = "tool calling is not shown for it here (no claim, no measurement, no confirming probe)"
+        return False
     # rig-bridge-2026-09-28-review-that-converges: review-static and arbiter are one completion each,
     # no tool call in the loop - a model with no measured tool call is not excluded here.
     # The floor is the tier's own request size, not one global number for every lane.
@@ -2482,11 +2710,15 @@ def eligible(item, tier, pol, tier_name=""):
     # never lead - `clears_strict_floor` still applies the floor - so they only deepen the chain.
     if any(str(pat) in str(item.get("id") or "") for pat in ((tier or {}).get("admit") or ())):
         return True
+    # The rig's own outcome: a route that served a merged room on this lane inside the window is a candidate below the floor (never the head -
+    # `head_order` puts a route under the floor behind every route over it). The same place `admit` sits: after every hard check.
+    if (EVIDENCE.get(tier_name) or {}).get(route_key(item)):
+        return True
     floor = (tier or {}).get("min_quality") or 0
     # A free model slightly below the threshold but with a daily allowance that fits the tier beats a paid
     # one: the relief applies only to free models and only by as many points as the policy allows.
     relief = float(pol.get("quality_relief") or 0)
-    if relief and item.get("free") and (item.get("capacity") or 0) >= (tier or {}).get("min_capacity", 0):
+    if relief and tier_name not in DERIVED_FLOOR and item.get("free") and (item.get("capacity") or 0) >= (tier or {}).get("min_capacity", 0):
         floor = max(0.0, floor - relief)
     # The floor must judge the same capability the tier ranks on. Against the overall score,
     # nemotron-3-ultra (reasoning 79.8, overall 54) fails a planning tier it is built for.
@@ -2588,6 +2820,94 @@ def absent_providers(names, rows, plan, tiers, pol):
     return out
 
 
+# rig-model-2026-10-05-lane-membership-is-one-setting: what the /providers page shows beside each provider's lane
+# switches - the lanes the written config really gives it, and for one with none, why, as a code from a fixed list
+# (the page words it). Written by a write only, from the FINAL model_list, in one step; a preview writes nothing.
+# The file is PLAN_MEMBERSHIP_FILE, else `plan-membership.json` beside the config (/etc/litellm/plan-membership.json).
+PLAN_MEMBERSHIP_FILE = os.environ.get("PLAN_MEMBERSHIP_FILE")
+WHY_NONE_CODES = ("paused", "needs_owner", "failing", "not_enabled", "quota_spent", "no_key", "scarce_not_member",
+                  "no_eligible_model", "refused_by_plan")
+
+
+def why_none(basket, facts):
+    """`{"code", "vars"}` for a provider the written config gives no lane: the first of WHY_NONE_CODES that holds.
+
+    `facts`: paused {name: rule}, failing {name: why}, enabled (names), spent {basket: (until, why, free_only)},
+    scarce and members (names: scarce accounts; lead and last-chance members), pooled (every row the run planned
+    from), plan ({lane: rows}), tiers ([(lane, tier)]), pol."""
+    names = provider_map.names_of(basket)
+
+    def first(table):
+        return next((table[name] for name in sorted(names) if name in table), None)
+    rule = first(facts["paused"])
+    if isinstance(rule, dict) and rule.get("needs_owner"):
+        return {"code": "needs_owner", "vars": {"reason": rule.get("owner_reason") or "", "billing_url": rule.get("billing_url") or "",
+                                                "next_check": rule.get("check_at")}}
+    if rule is not None:
+        return {"code": "paused", "vars": {"until": (rule.get("retry_after") or rule.get("back_at"))
+                                           if isinstance(rule, dict) else None}}
+    error = first(facts["failing"])
+    if error is not None:
+        return {"code": "failing", "vars": {"error": error}}
+    if not names & set(facts["enabled"]):
+        return {"code": "not_enabled", "vars": {}}
+    hit = first(facts["spent"])
+    if hit is not None:
+        return {"code": "quota_spent", "vars": {"until": int(hit[0]) if hit[0] else None, "why": hit[1]}}
+    env = missing_key_for_provider(basket)
+    if env:
+        return {"code": "no_key", "vars": {"env": env}}
+    if names & facts["scarce"] and not names & facts["members"]:
+        return {"code": "scarce_not_member", "vars": {}}
+    rows = [m for m in facts["pooled"] if str(m.get("provider") or "") in names]
+    if not rows:
+        return {"code": "no_eligible_model", "vars": {"n": 0, "reason": "the catalogue holds no model of it"}}
+    found = absent_providers({str(m.get("provider")) for m in rows}, rows, facts["plan"], facts["tiers"], facts["pol"])
+    if found:
+        _provider, count, reasons = found[0]
+        return {"code": "no_eligible_model", "vars": {"n": count, "reason": reasons[0][0] if reasons else ""}}
+    return {"code": "refused_by_plan", "vars": {}}
+
+
+def plan_membership(cfg, lanes, providers, facts, now=None):
+    """The membership file's content: `{"version": 1, "written", "providers": {basket: {"lanes": {lane: [links]},
+    "why_none": {...} | None}}}`. A lane is a deployment's `model_name` without its `-fb<n>`, counted only when it is
+    one of `lanes` (a by-name group or a hand-written alias is not a lane); the basket is the one the deployment
+    spends (`provider_map.deployment_basket`). `providers`: every provider the catalogue, `enabled` or a lane mark
+    names."""
+    placed = {}
+    for entry in (cfg or {}).get("model_list") or []:
+        name = str((entry or {}).get("model_name") or "")
+        lane = re.sub(r"-fb\d+$", "", name)
+        basket = provider_map.deployment_basket((entry or {}).get("litellm_params") or {})
+        if lane in lanes and basket:
+            links = placed.setdefault(basket, {}).setdefault(lane, [])
+            if name not in links:
+                links.append(name)
+    baskets = {provider_map.basket_of(name) or str(name) for name in providers} | set(placed)
+    out = {}
+    for basket in sorted(baskets):
+        mine = {lane: sorted(links, key=lambda n: (n != lane, int(n.rsplit("-fb", 1)[-1]) if n != lane else 0))
+                for lane, links in sorted((placed.get(basket) or {}).items())}
+        out[basket] = {"lanes": mine, "why_none": None if mine else why_none(basket, facts)}
+    return {"version": 1, "written": int(time.time() if now is None else now), "providers": out}
+
+
+def plan_membership_path():
+    return PLAN_MEMBERSHIP_FILE or gateway_store.store_path("plan-membership", CONFIG)
+
+
+def write_plan_membership(content):
+    """In one step (the panel reads it while it is written); a refusal to write is said, never fatal - the config is
+    already written, and the page then shows the previous membership."""
+    path = plan_membership_path()
+    try:
+        gateway_store.write_json(path, content)
+        print("Wrote %s (%d provider(s))" % (path, len(content.get("providers") or {})))
+    except Exception as error:                                    # noqa: BLE001
+        print("  [!] %s was not written: %s" % (path, str(error)[:120]))
+
+
 def clears_strict_floor(item, tier, pol, tier_name=""):
     """Does this model clear the tier's floor WITHOUT the free-model relief?
 
@@ -2617,7 +2937,7 @@ def clears_strict_floor(item, tier, pol, tier_name=""):
 # (more use, more evidence). The rule here: a published rating at or above the lane's floor comes before
 # a rating under it, which comes before no rating; evidence (`lead_penalty`) only separates models within
 # TIE_WINDOW points of the best rated one, so it can never lift a model across a wider gap.
-QUALITY_INDEX = "/etc/litellm/quality-index.json"
+QUALITY_INDEX = gateway_store.store_path("quality-index")
 TIE_WINDOW = 5.0
 INDEX_META = ("overall", "source", "updated", "evidence", "released", "family_key", "as_of", "stale",
               "sources", "names", "arena", "overall_raw", "scale")
@@ -2704,10 +3024,7 @@ def backfill_ratings(models, index=None, speak=print):
     """Rate a row the catalogue left with no score at all from the index, by `near_index_key`. Returns
     how many were rated. A row that already has a quality or a category score is never touched."""
     if index is None:
-        try:
-            index = load_json(QUALITY_INDEX)
-        except (OSError, ValueError):
-            return 0
+        index = gateway_store.read_json(QUALITY_INDEX, {})
     if not isinstance(index, dict) or not index:
         return 0
     done, unclear = 0, []
@@ -2747,6 +3064,63 @@ def lane_tier(name, pol):
     return ((pol or {}).get("tiers") or {}).get(name) or {}
 
 
+# rig-model-2026-10-06-a-room-lane-head-has-a-day-and-a-provider-has-headroom >>
+ROOM_LANE_MIN_DAILY = 300
+NO_HEADROOM = {}                  # lane -> (provider, why): the provider a lane's above-floor head would share had no room left
+
+
+def room_lane_min_daily(pol):
+    """Requests a day a model needs to head a ROOM lane (`AGENT_LANES`): policy `room_lane_min_daily`, else `ROOM_LANE_MIN_DAILY`.
+
+    A room is a loop of hundreds of calls (measured on LXC 104: 1,229 room calls in one day), so an allowance of tens a day is spent in
+    minutes. The lane's own measured demand cannot set this bar: it is what the head managed to serve, so a lane led by a 20-a-day
+    model measures 17 a day and the model looks like enough (`review`, 2026-10-06). Such a model may still sit in a single-shot lane
+    and deep in a chain."""
+    try:
+        return max(0, int((pol or {}).get("room_lane_min_daily", ROOM_LANE_MIN_DAILY)))
+    except (TypeError, ValueError):
+        return ROOM_LANE_MIN_DAILY
+
+
+def below_room_floor(item, pol):
+    """True when the model's own daily allowance (a paced window counts its room share) cannot carry a room lane. An unknown allowance
+    of a subscription's model is not a measurement and is left to the lane's own capacity rule."""
+    cap = item.get("capacity") or 0
+    if not cap and item.get("purse_unknown"):
+        return False
+    if item.get("_paced") and cap:
+        cap = int(cap * window_room_share(pol))
+    return cap < room_lane_min_daily(pol)
+
+
+def provider_headroom(row, name, pol):
+    """`""` when the provider of `row` can carry one more room-lane head, else the reason in words.
+
+    Daily: its allowance less what the lanes planned before this one booked on it (`BOOKED`) against the larger of the room bar and this
+    lane's measured demand. Per minute: the heads it already carries plus this one, each needing the lane's steps a minute, against the
+    provider's requests a minute. Nothing is known about a provider with no stated allowance, so it is not refused."""
+    prov = str(row.get("provider") or "")
+    tier = lane_tier(name, pol)
+    cap = int(row.get("capacity") or 0)
+    if not cap:
+        # Unknown counts as low (the rule for prices): a model with no stated or learned allowance is not room for another lane.
+        return "%s states no daily allowance for %s" % (prov, str(row.get("id") or "")[:30])
+    want = max(room_lane_min_daily(pol), int((load_usage() or {}).get(name) or 0))
+    left = cap - BOOKED.get(prov, 0)
+    if left < want:
+        return "%s has %d requests/day, %d already booked by the lanes planned before, and %s needs %d" % (prov, cap, BOOKED.get(prov, 0), name, want)
+    try:
+        _tpm, rpm = per_minute_limits(row, pol)
+    except Exception:                                             # noqa: BLE001 - no limit known is no refusal
+        rpm = None
+    steps = float(tier.get("min_steps_per_minute", (pol or {}).get("min_steps_per_minute")) or 0)
+    if rpm and steps and (HEAD_COUNT.get(prov, 0) + 1) * steps > float(rpm):
+        return "%s allows %s requests/minute, %d lane head(s) already on it, and each needs %g steps a minute" % (
+            prov, rpm, HEAD_COUNT.get(prov, 0), steps)
+    return ""
+# << rig-model-2026-10-06-a-room-lane-head-has-a-day-and-a-provider-has-headroom
+
+
 def published_rating(item, name, tier):
     """The index's number for what this lane is judged on, or None when the index has none for the row.
     Our own measurement (`measured_agentic`) is evidence, not a rating, and is never returned here."""
@@ -2769,11 +3143,285 @@ def quality_class(item, name, tier):
     return 0 if value >= float((tier or {}).get("min_quality") or 0) else 1
 
 
-def head_blocked(item, name, pol):
-    """A route that cannot lead whatever it is rated: fails at our size, local, paid on a lane where paid
-    only falls back, or named unfit for agent work by the policy."""
+# docs/plans/PLAN-code-lane-by-coding-evidence.md (first version) >>
+# What a lane is judged on, and by what bar, is decided ONCE per run, here, and written into the lane's tier (`lane_tier` returns it):
+# `rating_category`, `min_quality` and `request_tokens`. Every reader (`eligible`, `clears_strict_floor`, `quality_class`, `below_floor_head`,
+# `floor_reason`, `may_lead`, the chain cut, `rating_of`, `published_rating`) reads those keys and nothing else decides them.
+FLOOR_QUANTILE = {"code": 0.25, "review": 0.5, "reasoning": 0.5}    # share of the hard-checked pool a lane's floor sits above; the tier's `floor_quantile` overrides
+FLOOR_POOL_MIN = 3             # fewer rated routes than this are not a distribution: the lane gets no derived floor and nothing is refused
+EVIDENCE_LANES = ("code",)     # lanes whose merged rooms admit a route below the floor (the tier's `evidence: true|false` overrides)
+OUTCOMES_FRESH_HOURS = 24      # model-outcomes is rewritten every ~3 h; a file older than this is no evidence (policy `outcomes_fresh_hours`)
+CANVAS_MIN_WINDOW = 16384      # the canvas SDK refuses a model whose context is under this (LLMContextWindowTooSmallError); policy `canvas_min_window`
+OUTCOMES_FILE = gateway_store.store_path("model-outcomes")
+ROOM_WINDOW_FILE = gateway_store.store_path("room-window")
+EVIDENCE = {}                  # lane -> {route: merged rooms in the window}, this run
+DERIVED_FLOOR = set()          # lanes whose floor this run derived from the pool (no `quality_relief` on top of a derived floor)
+FLOORS = {}                    # lane -> a sentence saying where its floor came from, for the report
+
+
+def route_key(item):
+    """The route the planner writes for a row (`provider_map.route_prefix` + id), without `:free`: the key `model-outcomes` files a room's calls under."""
+    return re.sub(r":free$", "", provider_map.route_prefix(item.get("provider")) + str(item.get("id") or ""))
+
+
+def quantile(values, q):
+    """The `q` quantile of `values` by linear interpolation (None for none)."""
+    ordered = sorted(values)
+    if not ordered:
+        return None
+    pos = max(0.0, min(1.0, float(q))) * (len(ordered) - 1)
+    low = int(pos)
+    high = min(low + 1, len(ordered) - 1)
+    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)
+
+
+def outcomes_evidence(lane, pol, now=None):
+    """`{route: merged rooms}` for the routes that served a merged room on `lane` in the outcomes window, {} when the file is missing or
+    older than `outcomes_fresh_hours` (a stale file is no evidence: the lane plans as on a fresh install). A room that was rotated off
+    the lane is not counted for it (`model-outcomes` credits it as a failure)."""
+    now = time.time() if now is None else now
+    data = gateway_store.read_json(OUTCOMES_FILE, {})
+    data = data if isinstance(data, dict) else {}
+    try:
+        age = now - float(data.get("written"))
+        limit = float((pol or {}).get("outcomes_fresh_hours") or OUTCOMES_FRESH_HOURS) * 3600.0
+    except (TypeError, ValueError):
+        return {}
+    if age > limit:
+        return {}
+    found = {}
+    for route, row in ((((data.get("since") or {}).get("lane_routes") or {}).get(lane)) or {}).items():
+        merged = int((row or {}).get("merged_rooms") or 0)
+        if merged >= 1:
+            key = re.sub(r":free$", "", str(route))
+            found[key] = found.get(key, 0) + merged
+    return found
+
+
+def room_window(pol):
+    """Tokens a model must take in one request to serve a room: the larger of the canvas SDK's minimum and the condenser ceiling a room grows
+    to before it condenses (`canvas-agent-profiles` publishes it - the canvas setting plus the full-profile prefix - into `room-window.json`;
+    without that file, the measured step size). One number for every room lane."""
+    ceiling = 0
+    data = gateway_store.read_json(ROOM_WINDOW_FILE, {})
+    try:
+        ceiling = int(float((data if isinstance(data, dict) else {}).get("condenser_ceiling") or 0))
+    except (TypeError, ValueError):
+        ceiling = 0
+    if ceiling <= 0:
+        ceiling = step_tokens(pol)
+    return max(int((pol or {}).get("canvas_min_window") or CANVAS_MIN_WINDOW), ceiling)
+
+
+def is_room_lane(name, tier):
+    """A lane a room can run on: an agent lane that is not a one-completion lane."""
+    return name in AGENT_TIERS and name not in SINGLE_SHOT_LANES and (tier or {}).get("tool_calls") is not False
+
+
+def resolve_lane_rules(models, pol, tiers, now=None):
+    """Write the run's lane rules into `tiers` (the dicts `lane_tier` returns): a room lane's request size is at least `room_window`; a lane in
+    `FLOOR_QUANTILE` (or with a `floor_quantile`) gets its rating category and, unless the policy pins `min_quality`, a floor that is the
+    quantile of the ratings of the routes that pass the HARD checks only (deny, key, context and request cap at the room window, tools,
+    benchmark) - not of the routes that already clear a floor, which would be circular. Fewer than `FLOOR_POOL_MIN` rated routes: no floor.
+    Also loads the merged-room evidence that admits a route below the floor (`outcomes_evidence`)."""
+    for name in DERIVED_FLOOR:
+        tiers.get(name, {}).pop("min_quality", None)       # a floor this module derived earlier is not the policy's pin
+    EVIDENCE.clear()
+    DERIVED_FLOOR.clear()
+    FLOORS.clear()
+    window = room_window(pol)
+    for name, tier in tiers.items():
+        if is_room_lane(name, tier):
+            tier["request_tokens"] = max(int(tier.get("request_tokens") or 0), window)
+    for name, tier in tiers.items():
+        if name not in FLOOR_QUANTILE and "floor_quantile" not in tier:
+            continue
+        tier["rating_category"] = tier.get("rating_category") or DEFAULT_CATEGORY.get(name) or "overall"
+        if tier.get("evidence", name in EVIDENCE_LANES):
+            EVIDENCE[name] = outcomes_evidence(name, pol, now)
+        if tier.get("min_quality") is not None:
+            FLOORS[name] = "pinned by the policy: min_quality %g" % float(tier["min_quality"])
+            continue
+        q = float(tier.get("floor_quantile", FLOOR_QUANTILE.get(name, 0.5)))
+        hard = dict(tier, min_quality=0, admit=[""])
+        best = {}
+        for m in models:
+            if not eligible(dict(m), hard, pol, name):
+                continue
+            value = published_rating(m, name, tier)
+            if value is not None:
+                best[str(m.get("id"))] = max(value, best.get(str(m.get("id")), 0.0))
+        if len(best) < FLOOR_POOL_MIN:
+            FLOORS[name] = "no derived floor: %d rated route(s) pass the hard checks (%d needed) - nothing is refused on rating" % (
+                len(best), FLOOR_POOL_MIN)
+            continue
+        floor = min(round(quantile(best.values(), q), 1), max(best.values()))
+        tier["min_quality"] = floor
+        DERIVED_FLOOR.add(name)
+        FLOORS[name] = "derived %g: the %g quantile of %s on %d routes that pass the hard checks (window %d)" % (
+            floor, q, tier["rating_category"], len(best), tier["request_tokens"])
+
+
+def evidence_note(item, name):
+    """`  [merged rooms: 2]` for a route that served merged rooms on this lane in the window, else ''."""
+    merged = (EVIDENCE.get(name) or {}).get(route_key(item))
+    return "  [merged rooms on %s: %d]" % (name, merged) if merged else ""
+# << docs/plans/PLAN-code-lane-by-coding-evidence.md
+
+
+HEAD_EVIDENCE_HOURS = gateway_store.HEAD_EVIDENCE_HOURS   # one window for the planner and the guard
+
+
+def answer_share(pol):
+    try:
+        return min(1.0, max(0.0, float((pol or {}).get("head_answer_share", 0.6))))
+    except (TypeError, ValueError):
+        return 0.6
+
+
+def head_evidence_hours(pol):
+    return gateway_store.evidence_hours(pol)
+
+
+def answer_evidence(item, pol, now=None):
+    """Why this route is known to answer now, or "" when nothing says so, or None when the planner has no health record at all (a fresh
+    install or a fixture: nothing can be judged, so nothing is refused).
+
+    Fresh = inside `head_evidence_hours` (policy, default 6): a probe that answered (not slow, not a bare "unprobed"), or real traffic
+    that answered inside `model-health`'s fast window. A route `model-refusals` found mostly late is not answering inside any bound.
+    Unknown is not good: `nim|glm-5.3-flash` led four room lanes on 2026-10-06 with no answer in 90 s and no traffic at all."""
+    now = time.time() if now is None else now
+    data = load_json_cached(HEALTH_FILE) or {}
+    if not data.get("routes"):
+        return None
+    route = provider_map.route_prefix(item.get("provider")) + str(item.get("id") or "")
+    # "Late" (`model-refusals`, the spend log's p95) is a fact about latency, not about answering: it does not erase evidence. Whether a
+    # slow route may lead is the lane's own latency bound (`over_lane_bound`).
+    seen = answered_now(item, pol, now)
+    if seen:
+        return seen
+    # The windows the sources keep are short (a probe's verdict, 30 minutes of health, the last hour of the spend log) and a quiet
+    # half hour must not move four heads: a --write records when each route was last seen answering, and that stands for the horizon.
+    stamp = ((gateway_store.read_json(answer_seen_path(), {}).get("routes") or {}).get(route))
+    try:
+        if stamp and now - float(stamp) <= head_evidence_hours(pol) * 3600.0:
+            return "last seen answering %d min ago" % int((now - float(stamp)) / 60)
+    except (TypeError, ValueError):
+        pass
+    return ""
+
+
+def answered_now(item, pol, now=None):
+    """Words for what shows this route answering inside its source's window now, or "": a probe that answered within the horizon (not
+    slow, not a bare "unprobed"), a call that answered in `model-health`'s fast window, a call the last hour of the spend log served."""
+    now = time.time() if now is None else now
+    route = provider_map.route_prefix(item.get("provider")) + str(item.get("id") or "")
+    row = stored_probe(item)
+    if isinstance(row, dict) and row.get("ok") is True and not row.get("slow") and not row.get("unprobed"):
+        try:
+            if now - float(row.get("ts")) <= head_evidence_hours(pol) * 3600.0:
+                return "a probe answered %d min ago" % int((now - float(row.get("ts"))) / 60)
+        except (TypeError, ValueError):
+            pass
+    # A route that answers is one whose calls mostly come back: `head_answer_share` (policy, default 0.6) of the window's calls. Two
+    # answers in six is a route that fails (nim glm-5.3-flash, 2026-10-06: no answer in 90 s), not evidence that it answers.
+    share = answer_share(pol)
+    record = health_record(item)
+    if (record.get("ok_window") or 0) > 0 and (record.get("ok_window") or 0) >= share * (record.get("attempts_window") or 0):
+        return "%d call(s) answered in the last %s min" % (
+            record.get("ok_window"), ((load_json_cached(HEALTH_FILE) or {}).get("windows") or {}).get("fast_minutes", 30))
+    raw = (load_usage() or {}).get("_raw") or {}
+    # The spend log's windows: the last hour always, the last day only when the horizon covers a day. Any latency counts: a call that
+    # took 160 s answered. Summed over every alias the route served, because one lane's failures say nothing of another's answers.
+    for window, label, needs_hours in (("hour", "hour", 0), ("day", "24 h", 24)):
+        if head_evidence_hours(pol) < needs_hours:
+            continue
+        answered = total = 0
+        for served in ((raw.get(window) or {}).get("rows") or []):
+            try:
+                if served.get("served") == route:
+                    total += int(served.get("calls") or 0)
+                    answered += max(0, int(served.get("calls") or 0) - int(served.get("failed") or 0))
+            except (TypeError, ValueError, AttributeError):
+                continue
+        if answered and answered >= share * total:
+            return "%d call(s) answered in the last %s" % (answered, label)
+    return ""
+
+
+ANSWER_SEEN_FILE = os.environ.get("ANSWER_SEEN_FILE")
+
+
+def answer_seen_path():
+    return ANSWER_SEEN_FILE or gateway_store.store_path("answer-seen", plan_membership_path())
+
+
+def write_answer_seen(models, pol, now=None):
+    """Record, by a --write only, every route seen answering now; entries older than twice the horizon are dropped. Never fatal."""
+    now = time.time() if now is None else now
+    path = answer_seen_path()
+    routes = {r: t for r, t in (gateway_store.read_json(path, {}).get("routes") or {}).items()
+              if isinstance(t, (int, float)) and now - t <= 2 * head_evidence_hours(pol) * 3600.0}
+    for item in models:
+        if answered_now(item, pol, now):
+            routes[provider_map.route_prefix(item.get("provider")) + str(item.get("id") or "")] = int(now)
+    try:
+        gateway_store.write_json(path, {"version": 1, "written": int(now), "routes": routes})
+        print("Wrote %s (%d route(s) seen answering)" % (path, len(routes)))
+    except Exception as error:                                    # noqa: BLE001
+        print("  [!] %s was not written: %s" % (path, str(error)[:120]))
+
+
+LONG_BOUND_LANES = ("strong", "review", "reasoning")   # few calls that must be right, not a loop of steps: the bound below is longer, so the
+# strongest head that answers leads even when it is slow (owner, 2026-10-07: review/reasoning - smart first, slow is fine); policy
+# `tiers.<lane>.head_p95_seconds` overrides
+# What a lane gives up first when nothing clears both its quality floor and its latency bound (policy `tiers.<lane>.relax_first`
+# overrides): `code` runs many steps, so a somewhat weaker head beats a slow one there (owner, 2026-10-07); the others relax speed.
+RELAX_FIRST = {"code": "quality"}
+
+
+def relax_first(name, pol):
+    own = str(lane_tier(name, pol).get("relax_first") or "").strip()
+    return own if own in ("speed", "quality") else RELAX_FIRST.get(name, "speed")
+
+
+def lane_head_bound(name, pol):
+    """Seconds a route's real p95 may be and still LEAD lane `name`: the tier's `head_p95_seconds` (policy data), else the head bound
+    (`head_p95_seconds`, 60) for a room working lane and twice the link timeout for a lane of few calls that must be right (LONG_BOUND_LANES)."""
+    try:
+        own = float(lane_tier(name, pol).get("head_p95_seconds"))
+        if own > 0:
+            return own
+    except (TypeError, ValueError):
+        pass
+    return 2 * LINK_TIMEOUT_SECONDS if name in LONG_BOUND_LANES else head_p95_limit(pol)
+
+
+def over_lane_bound(item, name, pol, now=None):
+    """True when the route's real p95 (enough calls to know it) is over this lane's bound, or `model-refusals` found it mostly late and
+    the bound is no longer than the link timeout. A slow route that answers still sits in the chain; it only does not lead a lane
+    whose bound it cannot meet."""
+    bound = lane_head_bound(name, pol)
+    row = latency_record(item)
+    if row and int(row.get("n") or 0) >= LATENCY_MIN_CALLS and float(row.get("p95") or 0) > bound:
+        return True
+    late = late_routes(now)
+    route = provider_map.route_prefix(item.get("provider")) + str(item.get("id") or "")
+    return bool((late.get(route) or late.get(str(item.get("id") or ""))) and bound <= LINK_TIMEOUT_SECONDS)
+
+
+def head_blocked(item, name, pol, evidence=True):
+    """A route that cannot lead whatever it is rated: fails at our size, local, paid on a lane where paid only falls back, or named
+    unfit for agent work by the policy.
+
+    On a room lane also: a day's allowance a room spends in minutes, and no fresh evidence that it answers (`answer_evidence`). The
+    evidence leg is for who may START leading: `head_failed` passes `evidence=False`, so a live head is not dropped because its
+    window was quiet - a clearly better challenger that has evidence replaces it, nothing else does."""
     paid = {p for p, ok in ((pol or {}).get("paid") or {}).items() if ok}
     return bool(big_unusable(item) or provider_map.is_local(item.get("provider"))
+                or (name in AGENT_LANES and item.get("_below_room_floor"))    # a day's allowance a room spends in minutes
+                or (name in AGENT_LANES and evidence and answer_evidence(item, pol) == "")
+                or (name in AGENT_LANES and evidence and over_lane_bound(item, name, pol))
                 or (item.get("provider") in paid and name in set((pol or {}).get("paid_fallback_only") or ()))
                 or unfit_reason(item, pol or {})[0])
 
@@ -2842,6 +3490,94 @@ def quality_order(name, picked, pol):
     return ordered + rest
 
 
+def below_floor_head(name, tier, picked):
+    """`(floor, "rated 11.2" | "unrated")` when the head of an agent lane is rated under the lane's `min_quality` (or not rated at all), else
+    None. The planner lets such a model lead only when nothing that clears the floor can (`chain_for`, `head_order`); the caller says so."""
+    floor = float((tier or {}).get("min_quality") or 0)
+    if name not in AGENT_LANES or not picked or not floor or provider_map.is_local(picked[0].get("provider")):
+        return None
+    value = published_rating(picked[0], name, tier)
+    if value is not None and value >= floor:
+        return None
+    return "%g" % floor, ("rated %.1f" % value) if value is not None else "unrated"
+
+
+def slow_over_weak(name, tier, picked, rows, pol):
+    """When the head is below the lane's quality floor, the strongest candidate that clears the floor and is held back ONLY by the lane's
+    latency bound leads instead: speed is relaxed before quality. Owner, 2026-10-07: a slow strong model (z-ai/glm-5.3-flash, 74% answered,
+    p95 over 60 s) beats a fast weak one (rated 11.2) on `code`, `reasoning` and `review`. The candidate must still pass every other head
+    condition `floor_reason` names (a room's daily volume, fit for agent work, usable at our size, an answer seen lately);
+    nothing here knows a provider or a model."""
+    if not below_floor_head(name, tier, picked):
+        return picked
+    best = None
+    for row in rows:
+        if (provider_map.is_local(row.get("provider")) or quality_class(row, name, tier) != 0
+                or row.get("_below_room_floor") or unfit_reason(row, pol)[0] or big_unusable(row)
+                or not over_lane_bound(row, name, pol) or answer_evidence(row, pol) == ""):
+            continue
+        rating = published_rating(row, name, tier) or 0
+        if best is None or rating > (published_rating(best, name, tier) or 0):
+            best = row
+    if best is None:
+        return picked
+    print("   %s: no head clears the quality floor within the %g s bound - %s leads (rated %.1f, slower than the bound) "
+          "ahead of %s: speed is relaxed before quality"
+          % (name, lane_head_bound(name, pol), str(best.get("id"))[:40], published_rating(best, name, tier) or 0,
+             str(picked[0].get("id"))[:40]))
+    key = (best.get("provider"), best.get("id"))
+    return [best] + [m for m in picked if (m.get("provider"), m.get("id")) != key]
+
+
+def floor_reason(name, tier, rows, pol):
+    """Why no model that clears the lane's floor leads it, in words: what each such candidate in `rows` fails, grouped, and the shared
+    provider that had no headroom when that was the cause."""
+    reasons = {}
+    for row in rows:
+        if provider_map.is_local(row.get("provider")) or quality_class(row, name, tier) != 0:
+            continue
+        if row.get("_below_room_floor"):
+            why = "%s requests/day cannot carry a room lane (needs %d)" % (row.get("capacity") or 0, room_lane_min_daily(pol))
+        elif unfit_reason(row, pol)[0]:
+            why = "named unfit for agent work"
+        elif big_unusable(row):
+            why = "fails at our request size"
+        elif over_lane_bound(row, name, pol):
+            why = "answers, but slower than this lane's %g s bound" % lane_head_bound(name, pol)
+        elif answer_evidence(row, pol) == "":
+            why = "no answer seen in the last %g h (probe or traffic)" % head_evidence_hours(pol)
+        else:
+            why = "free to lead"
+        reasons.setdefault((str(row.get("provider") or ""), why), []).append(str(row.get("id") or "").split("/")[-1])
+    parts = ["%s %s: %s" % (prov, "%d model(s)" % len(ids) if len(ids) > 3 else ", ".join(ids), why)
+             for (prov, why), ids in sorted(reasons.items())]
+    shared = NO_HEADROOM.get(name)
+    if shared:
+        parts.append("the candidates that clear it share provider %s, which has no headroom (%s)" % shared)
+    return "; ".join(parts) if parts else "no candidate in the chain is rated at or above it"
+
+
+def single_shot_order(name, picked, pol):
+    """Quality within latency for a lane of ONE completion per call (`SINGLE_SHOT_LANES`): the links whose measured tail is inside the head
+    bound come first, in the order the planner gave them (its quality order); a link whose real p95 is over the bound goes behind them -
+    still in the chain, a fallback. The same measurement and bound the agent lanes' head rule reads (`slow_tail`, `head_p95_seconds`), so
+    nothing here knows a provider or a model: a slow one is whatever the spend log says is slow. Measured 2026-10-06: the strongest-rated
+    model led `lead` and `review-static` with a p50 of 98-178 s and 41 failures, mostly 408, while four models rated 67-73 answered in
+    seconds. The local floor and what sits behind it stay where `chain_for` put them."""
+    if name not in SINGLE_SHOT_LANES or len(picked) < 2:
+        return picked
+    cut = next((i for i, m in enumerate(picked) if provider_map.is_local(m.get("provider"))), len(picked))
+    movable, rest = picked[:cut], picked[cut:]
+    ordered = sorted(movable, key=lambda m: slow_tail(m, pol))
+    if any(a is not b for a, b in zip(ordered, movable)):
+        print("   %s: %s leads - %s answers slower than the %.0f s head bound (%s)" % (
+            name, str(ordered[0].get("id"))[:40], str(movable[0].get("id"))[:40], head_p95_limit(pol), latency_text(movable[0]))
+            if ordered[0] is not movable[0] else
+            "   %s: the links over the %.0f s head bound go behind the ones inside it" % (name, head_p95_limit(pol)))
+        ordered = spread_providers(name, ordered)
+    return ordered + rest
+
+
 BILLING_WORDS = re.compile(r"insufficient[ _]?(?:quota|funds|credit)|payment|billing|\b402\b|\b401\b", re.I)
 INCAPACITY_WORDS = re.compile(r"\b(?:404|410)\b|\bno tools?\b|tools? (?:are |is )?(?:not|un)supported|"
                               r"does not support (?:tool|function)|context (?:length|window)|maximum context|"
@@ -2909,7 +3645,7 @@ def volume_reserve(name, tier, models, pol, picked):
     for m in models:
         if (m.get("provider"), m.get("id")) in already:
             continue
-        if m.get("provider") not in free_providers or provider_map.is_local(m.get("provider")):
+        if not free_account(m.get("provider"), free_providers) or provider_map.is_local(m.get("provider")):
             continue
         if (m.get("capacity") or 0) < need:
             continue
@@ -2939,7 +3675,7 @@ def volume_reserve(name, tier, models, pol, picked):
 
 
 # agent-lanes-survive-one-provider >>
-LANE_FLAGS = ("_low_capacity", "_low_tpm", "_weak_tools", "_tools_unknown", "_unproven", "_reserve",
+LANE_FLAGS = ("_below_room_floor", "_low_capacity","_low_tpm", "_weak_tools", "_tools_unknown", "_unproven", "_reserve",
               "_reserve_strength", "_over_budget", "_busy")
 _PREVIOUS = {}
 
@@ -3010,7 +3746,7 @@ def lead_reasons(item, name, pol):
         out.append("tool rate %s < %s" % (item.get("_weak_tools"), pol.get("min_tool_rate")))
     if item.get("_low_tpm"):
         out.append("%s tokens/min < %d steps x %d" % (item.get("_low_tpm"), int(pol.get("min_steps_per_minute") or 0),
-                                                     int(pol.get("step_context_tokens") or 110000)))
+                                                     step_tokens(pol)))
     if item.get("_low_capacity"):
         out.append("daily allowance %s, %s booked on it by the lanes planned so far, this one included"
                    % (item.get("capacity"), BOOKED.get(item.get("provider"), 0)))
@@ -3071,10 +3807,9 @@ def smart_first(name, tier, pol, picked):
     # not about how it bills, and a spent purse answers `Go usage limit exceeded` whatever the rate is.
     # `purse_capacity()` cannot be the bound the comment relies on here: it returns `None` for the free
     # band, which is precisely the model that led the lane.
-    flat = set(pol.get("flat_rate_providers") or ())
+    flat = flat_rate_baskets()
     if name in set(pol.get("paid_fallback_only") or ()):
         flat = set()
-    flat -= set(spent_purses(pol))
     paid = {p for p, ok in (pol.get("paid") or {}).items() if ok and p not in flat}
     ceiling = patience_for(name, tier, (tier or {}).get("want") if isinstance(tier, dict) else None)
 
@@ -3105,6 +3840,9 @@ def smart_first(name, tier, pol, picked):
     for m in picked:
         if (m.get("provider") not in paid and not provider_map.is_local(m.get("provider"))
                 and not m.get("_low_tpm")
+                # "demoted on the daily allowance: do not lift it back" (`chain_for`): with the step measured, a 20-requests-a-day model of
+                # rating 67 passed the tokens-a-minute rule and this lifted it over the lane's own head, on a lane that needs thousands
+                and not m.get("_low_capacity")
                 and rating(m) >= float(threshold) and quick_enough(m) and calls_reliably(m)):
             smart.append(m)
         else:
@@ -3119,6 +3857,9 @@ def smart_first(name, tier, pol, picked):
 # The lanes an agent runs a loop on. `fast` and `bulk` are deliberately absent: a model that abandons a
 # hundred-step task is still the right one for a title or a bulk pass.
 AGENT_LANES = ("code", "plan", "review", "reasoning", "strong")
+# The lanes whose answer decides something (a plan, a review verdict, a dispute, a lead call, the last rung of a ladder).
+DECISIVE_LANES = (LEAD_LANE,) + PAID_BY_DESIGN_LANES + STATIC_CHAT_TIERS + (LAST_CHANCE_LANE,)
+CAPABILITY_LANES = AGENT_LANES + DECISIVE_LANES
 
 
 def unfit_reason(item, pol):
@@ -3130,6 +3871,24 @@ def unfit_reason(item, pol):
     return "", ""
 
 
+def capability_barred(item, name, pol):
+    """Why a measured capability failure keeps this model out of lane `name`, or "". A model the policy names unfit (`agent_unfit`) or
+    whose tool call was measured failing is in NO chain of a room lane or a decisive lane - it is excluded, not moved down: a link that
+    cannot do the lane's work is not a fallback of it. The local model is a fallback only of a lane its policy marks `local_capable`.
+    A lane with no candidate left is the empty-lane case: the write refuses it (`gateway_store.emptied_lanes`), a lane that may not
+    exist (`lead`, `last-chance`) vanishes and its callers take their next rung."""
+    if name not in CAPABILITY_LANES:
+        return ""
+    if provider_map.is_local(item.get("provider")) and not (((pol or {}).get("tiers") or {}).get(name) or {}).get("local_capable"):
+        return "the local model is not a fallback of a lane whose answer decides (the lane is not marked `local_capable`)"
+    pattern, reason = unfit_reason(item, pol or {})
+    if pattern:
+        return "agent_unfit `%s`: %s" % (pattern, reason[:80])
+    if name not in TOOLS_OPTIONAL_TIERS and big_for(item).get("tools_ok") is False:
+        return "its tool call was measured failing"
+    return ""
+
+
 def spread_providers(name, picked, pol=None):
     """Reorder a chain so no two adjacent links share a provider. Returns the chain.
 
@@ -3138,9 +3897,7 @@ def spread_providers(name, picked, pol=None):
 
     Given `pol`, the reorder also respects fitness: while any candidate outside `agent_unfit` is left in the
     pool, only those are considered for the next position, so this pass can reorder freely among links of
-    equal fitness but can never lift an unfit link above a fit one. Without `pol` fitness is not consulted,
-    which is right for the call that runs *before* `demote_unfit` - at that point there is no fit/unfit
-    order to preserve. Either way every row is emitted exactly once: this is a reorder, never a truncation.
+    equal fitness but can never lift an unfit link above a fit one. Without `pol` fitness is not consulted. Either way every row is emitted exactly once: this is a reorder, never a truncation.
     """
     if len(picked) < 3:
         return picked
@@ -3190,9 +3947,10 @@ def one_head_per_provider(name, picked, taken, pol=None, pool=None):
     # "Fitness decides who may lead, the head rule decides who does": so the head is the least constrained
     # fit link before the provider question is asked. Measured on `review`, 2026-09-23: chain_for returned
     # `UNFIT:ling-3.0-flash-sante | nemotron-3-super:free (passes) | ... | glm-5.3 (no gateway tool verdict)`;
-    # the fitness-blind adjacency pass lifted glm-5.3 to second place, `demote_unfit` then removed the
-    # unfit head, and glm-5.3 inherited the busiest lane. `min` keeps the chain's own order among equals.
+    # the fitness-blind adjacency pass lifted glm-5.3 to second place, the unfit head was then moved down
+    # (since 2026-10-07 it is excluded), and glm-5.3 inherited the busiest lane. `min` keeps the chain's own order among equals.
     contender_ids = set()          # rig-model-2026-10-01: rows the quality rule lets lead this lane
+    stalled = False
     if pol is not None:
         fit_rows = [row for row in picked if not unfit_reason(row, pol)[0]]
         if fit_rows:
@@ -3205,8 +3963,20 @@ def one_head_per_provider(name, picked, taken, pol=None, pool=None):
             in_chain = [row for row in contenders if any(row is p for p in fit_rows)]
             # the-planner-reads-a-heads-latency-tail: the slow tail is the second key, so it only decides
             # between routes whose lead_penalty is already equal - it never buys speed with a condition.
-            best = in_chain[0] if in_chain else min(
-                fit_rows, key=lambda row: (lead_penalty(row, name, pol), slow_tail(row, pol)))
+            # No contender in the chain: the rating class still comes first (a model under the floor does not take the head from one
+            # that clears it because it carries one point less of constraint - `code`, 2026-10-06), and a row that cannot lead is last.
+            leaders = [row for row in fit_rows if not head_blocked(row, name, pol)] or fit_rows
+            best = in_chain[0] if in_chain else contenders[0] if contenders else min(
+                leaders, key=lambda row: (quality_class(row, name, lane_tier(name, pol)),
+                                          lead_penalty(row, name, pol), slow_tail(row, pol)))
+            # Every candidate is withheld (a day too small for a room, or no fresh evidence that it answers): nothing here may be
+            # swapped in for the head - a swap would be a choice among rows none of which may lead, and it moves with the data.
+            # The lane keeps the order the quality rule gave it and the plan says so (`floor_reason`).
+            stalled = not contenders and any(row.get("_below_room_floor") or answer_evidence(row, pol) == ""
+                                             or over_lane_bound(row, name, pol) for row in universe)
+            if stalled:
+                best = picked[0]
+                print("   %s: no candidate may lead (no fresh answer, or a day too small for a room) - the order stands" % name)
             if best is not picked[0] and (unfit_reason(picked[0], pol)[0]
                                           or (contender_ids and id(picked[0]) not in contender_ids)
                                           or lead_penalty(best, name, pol) < lead_penalty(picked[0], name, pol)):
@@ -3226,9 +3996,9 @@ def one_head_per_provider(name, picked, taken, pol=None, pool=None):
                 picked = [best] + [row for row in picked if row is not best]
     # << agent-lanes-survive-one-provider
     head = str(picked[0].get("provider") or "")
-    if head and head in taken:
+    if head and head in taken and not stalled:
         # Fitness is part of the choice, not something to sequence around: whichever order this pass ran
-        # in, picking by provider alone could hand the head back to a model `demote_unfit` had just pushed
+        # in, picking by provider alone could hand the head back to a model that fitness had just pushed
         # down - which it did, twice.
         # agent-lanes-survive-one-provider >>
         # And no more constrained than the head it replaces. Measured 2026-09-23: `code` was handed
@@ -3276,8 +4046,29 @@ def one_head_per_provider(name, picked, taken, pol=None, pool=None):
                                          alternative.get("provider")))
                 picked = [alternative] + [row for row in picked if row is not alternative]
             else:
-                print("   %s: no candidate on a provider outside %s leads with the same evidence - left alone"
-                      % (name, ", ".join(sorted(taken))))
+                # rig-model-2026-10-06-a-room-lane-head-has-a-day-and-a-provider-has-headroom >>
+                # Sharing the head is the better of the two only while the provider has room for one more lane (its day after what the
+                # lanes before booked, its requests a minute against the heads already on it). Without it a below-floor head on another
+                # provider is the lesser harm: two lanes on a spent allowance both stop, one of them behind a floor it does not clear.
+                short = provider_headroom(picked[0], name, pol) if pol is not None else ""
+                # The other provider may already lead a lane (every one does, or the rule above had a different answer): what it needs is
+                # room of its own.
+                spare = [row for row in candidates
+                         if short and str(row.get("provider") or "") != head and not head_blocked(row, name, pol)
+                         and not (pol is not None and unfit_reason(row, pol)[0])
+                         and not provider_headroom(row, name, pol)
+                         # a provider with no room left is one more `_low_capacity` point (`chain_penalty`) on the head it carries
+                         and (lead_penalty(row, name, pol), slow_tail(row, pol)) <= (bar + 1, bar_tail)]
+                if short and spare:
+                    alternative = head_order(name, spare, pol)[0]            # the quality rule's own order: class, then the rating window
+                    NO_HEADROOM[name] = (head, short)
+                    print("   %s: %s has no headroom for another lane head (%s) - %s on %s leads here instead"
+                          % (name, head, short, str(alternative.get("id"))[:40], alternative.get("provider")))
+                    picked = [alternative] + [row for row in picked if row is not alternative]
+                else:
+                    print("   %s: no candidate on a provider outside %s leads with the same evidence - left alone"
+                          % (name, ", ".join(sorted(taken))))
+                # << rig-model-2026-10-06-a-room-lane-head-has-a-day-and-a-provider-has-headroom
         else:
             print("   %s: %s already leads another lane, so %s leads here instead"
                   % (name, head, alternative.get("provider")))
@@ -3289,33 +4080,6 @@ def one_head_per_provider(name, picked, taken, pol=None, pool=None):
     return picked
 
 
-def demote_unfit(name, picked, pol):
-    """Move `agent_unfit` models below the fit ones for an agent lane. Returns the reordered chain.
-
-    Only the order changes: an unfit model deep in a chain is a fallback of last resort, and that is worth
-    having when everything above it is rate-limited.
-    """
-    if name not in AGENT_LANES or not picked:
-        return picked
-    fit, unfit = [], []
-    for item in picked:
-        pattern, reason = unfit_reason(item, pol)
-        if pattern:
-            unfit.append((item, pattern, reason))
-        else:
-            fit.append(item)
-    if not unfit:
-        return picked
-    if not fit:
-        # Every candidate is unfit: a lane with a bad head still routes, a lane with no head does not.
-        print("   every candidate for `%s` is in agent_unfit - leaving the order alone" % name)
-        return picked
-    for item, pattern, reason in unfit:
-        print("   `%s` moved below the fit models: agent_unfit `%s` - %s"
-              % (str(item.get("id"))[:34], pattern, reason[:90]))
-    return fit + [item for item, _pattern, _reason in unfit]
-
-
 def chain_for(name, tier, models, pol, depth=None, prober=None, store=None, timeout=30, force=False):
     # Paid providers only on the tiers in `paid_tiers`: a subscription's shared budget must not be spent
     # on streaming work (see the comment in main).
@@ -3341,8 +4105,6 @@ def chain_for(name, tier, models, pol, depth=None, prober=None, store=None, time
     for m in models:
         for flag in LANE_FLAGS:
             m.pop(flag, None)
-        if m.get("_purse_spent"):
-            m["_low_capacity"] = True
     # << agent-lanes-survive-one-provider
     eligible_models = [m for m in models if eligible(m, tier, pol, name)]
     normalize_pool(eligible_models, name, tier)
@@ -3470,13 +4232,19 @@ def chain_for(name, tier, models, pol, depth=None, prober=None, store=None, time
             source = "the role's default (no measurements)"
     if name in SINGLE_SHOT_LANES:
         need, source = min(need, 1), "a single-shot lane: any learned or declared capacity serves"
+    elif name in AGENT_LANES and need < room_lane_min_daily(pol):
+        need, source = room_lane_min_daily(pol), "a room lane: a room is hundreds of calls, so the lane's measured demand (%s) is not the bar" % need
+    if name in AGENT_LANES:
+        for m in eligible_models:
+            if below_room_floor(m, pol):
+                m["_below_room_floor"] = True       # may sit in the chain, never leads a room lane (`head_blocked`)
     print("   the primary's capacity: from %d requests/day (%s)" % (need, source))
     # The per-minute token budget: the primary has to fit several of our steps into a minute, otherwise the
     # cycle stalls on it. Gemini gives 250k/min while a long conversation's step weighs 70-90k — two or three
     # steps, and the cycle hits the wall in seconds. Fallbacks do not save it here: Google returns its 429
     # inside a 400, which LiteLLM does not recognise as a limit.
-    need_steps = float(pol.get("min_steps_per_minute") or 0)
-    step_tokens = float(pol.get("step_context_tokens") or 110000)
+    need_steps = float((tier or {}).get("min_steps_per_minute", pol.get("min_steps_per_minute")) or 0)     # a lane of small calls states its own
+    step_size = float((tier or {}).get("step_tokens") or step_tokens(pol))      # a lane of small calls states its own size
     if need_steps:
         for prov in list(by_provider):
             queue = by_provider[prov]
@@ -3484,12 +4252,12 @@ def chain_for(name, tier, models, pol, depth=None, prober=None, store=None, time
             while tries and queue:
                 head = queue[0]
                 tpm, _rpm = per_minute_limits(head, pol)
-                if tpm and float(tpm) < need_steps * step_tokens:
+                if tpm and float(tpm) < need_steps * step_size:
                     weak = queue.pop(0)
                     weak["_low_tpm"] = int(tpm)
                     queue.append(weak)
                     print("   to the fallbacks %-38s %s tokens/min — %.0f of our steps need %d"
-                          % (weak["id"][:38], tpm, need_steps, int(need_steps * step_tokens)))
+                          % (weak["id"][:38], tpm, need_steps, int(need_steps * step_size)))
                 else:
                     break
                 tries -= 1
@@ -3511,6 +4279,10 @@ def chain_for(name, tier, models, pol, depth=None, prober=None, store=None, time
         if cap and booked:
             cap = max(0, cap - booked)
         # << agent-lanes-survive-one-provider
+        # A premium window is paced (quota-watch gives it a day's budget): a room lane's loop of hundreds of calls may plan on
+        # `window_room_share` of it, so the rest of the day's budget stays for the lanes of one completion per call.
+        if m.get("_paced") and name in AGENT_LANES and cap:
+            cap = int(cap * window_room_share(pol))
         if cap >= need:
             return False
         if unknown_ok and not m.get("capacity") and m.get("purse_unknown"):
@@ -3535,7 +4307,7 @@ def chain_for(name, tier, models, pol, depth=None, prober=None, store=None, time
     # left out was `openrouter/free`, its only head that passes every condition (2026-09-23). Such a link
     # stays in the list (it may still lead, and `one_head_per_provider` may promote it) but does not fill
     # a position.
-    unsafe_here = set(pol.get("midchain_unsafe") or ())
+    unsafe_here = set(pol.get("midchain_unsafe") or ()) if name not in TOOLS_OPTIONAL_TIERS else set()    # one completion per call: nothing to carry across a switch
 
     def filled():
         return len([m for index, m in enumerate(picked) if index == 0 or m["provider"] not in unsafe_here])
@@ -3684,8 +4456,11 @@ def chain_for(name, tier, models, pol, depth=None, prober=None, store=None, time
     # The local model could arrive both as an ordinary candidate and as the floor — in `reasoning` it took two
     # links and pushed a working NIM model below itself. We keep it once, and at the very bottom.
     picked = [m for m in picked if not provider_map.is_local(m.get("provider"))]
-    if floor and (floor_can_call or not needs_tools_here) and floor_fits:
+    barred_floor = capability_barred(floor, name, pol) if floor else ""
+    if floor and (floor_can_call or not needs_tools_here) and floor_fits and not barred_floor:
         picked = picked + [floor]
+    elif floor and barred_floor:
+        print("   the local model is absent from this tier: %s" % barred_floor)
     elif floor and needs_tools_here and not floor_can_call:
         print("   the local model cannot call tools (%s) — it is absent from this tier" % floor["id"])
     elif floor and not floor_fits:
@@ -3716,6 +4491,14 @@ def chain_for(name, tier, models, pol, depth=None, prober=None, store=None, time
                 # Ranked by which rule the model breaks: the per-minute limit hurts most (the third step of a
                 # minute is a refusal), the daily one less, and the volume reserve is our own bookkeeping.
                 needs = name in set((pol.get("require_tool_calls") or ()))
+                # The quality floor is a floor for a HEAD (rig-model-2026-10-06-the-floor-holds-for-a-lane-head): a model rated under it
+                # (the volume reserve is one by definition; so was every `leads (11.2)` line of the 2026-10-06 check, with `min_quality` 55)
+                # heads an agent lane only when no model that clears the floor is left to lead, and the plan says so. Below the floor a
+                # model stays behind the ones that fit, as the overflow it is. Measured: a reserve authored 5 reviewed rooms, none ok.
+                if name in AGENT_LANES:
+                    fitting = [m for m in spare if quality_class(m, name, tier) == 0]
+                    if fitting:
+                        spare = fitting
                 best = min(spare, key=lambda m: (chain_penalty(m, needs), stable_key(m, name)))
                 if chain_penalty(best, needs):
                     print("   the least constrained of what exists leads: %s (%s)" % (
@@ -4112,28 +4895,28 @@ def share_account_rates(cfg, pol, plan):
 
 # rig-model-2026-09-22: a subscription that stepped off paid used to leave six routes behind it. Where the
 # hand-written ones wait for the subscription to come back, and what their names resolve to meanwhile.
-STEPPED_OFF = "/etc/litellm/stepped-off.json"
+STEPPED_OFF = gateway_store.store_path("stepped-off")
 STEPPED_OFF_WRITE = {}
 
 
 def stepped_off(pol, enabled):
     """Flat-rate subscriptions the policy has switched off paid and that are not otherwise enabled.
 
-    `opencode-usage` steps off by writing `paid: opencode-go: false`; that is the rig's own decision that
-    the window is spent, with a reset it knows. Only `flat_rate_providers` count: a pay-per-token basket
-    with `paid: false` may still have hand-written rows someone keeps on purpose, and this pass is about a
-    purse, not about every paid switch.
+    The owner's `paid:` switch is the only thing that steps one off now: a used-up window no longer flips it
+    (the quota gate holds the account until the window resets, and the plan keeps its rows at zero capacity).
+    Only flat-rate accounts count (`flat_rate_baskets`, the registry's `billing`): a pay-per-token basket with
+    `paid: false` may still have hand-written rows someone keeps on purpose, and this pass is about a
+    subscription, not about every paid switch. A flat-rate account the policy lists in `free_providers` costs
+    nothing, so its `paid: false` is not a step off.
     """
     paid = pol.get("paid") or {}
-    return {basket for basket in (pol.get("flat_rate_providers") or ())
-            if basket in paid and paid[basket] is False and basket not in enabled}
+    free = set(pol.get("free_providers") or ())
+    return {basket for basket in flat_rate_baskets()
+            if basket in paid and paid[basket] is False and basket not in enabled and basket not in free}
 
 
 def load_stepped_off():
-    try:
-        data = json.load(io.open(STEPPED_OFF, encoding="utf-8"))
-    except (OSError, ValueError):
-        return {}
+    data = gateway_store.read_json(STEPPED_OFF, {})
     return data if isinstance(data, dict) else {}
 
 
@@ -4219,23 +5002,8 @@ def step_off_routes(cfg, fallbacks, off, ours, pol):
 
 
 def write_stepped_off(stash):
-    """In one step and private: the rows carry the same `os.environ/` key names the config does."""
-    import tempfile
-    handle, temporary = tempfile.mkstemp(dir=os.path.dirname(STEPPED_OFF), prefix="stepped-off.",
-                                         suffix=".new")
-    try:
-        with io.open(handle, "w", encoding="utf-8", newline="\n") as fh:
-            fh.write(json.dumps(stash, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
-            fh.flush()
-            os.fsync(fh.fileno())
-        os.chmod(temporary, 0o600)
-        os.replace(temporary, STEPPED_OFF)
-    except BaseException:
-        try:
-            os.unlink(temporary)
-        except OSError:
-            pass
-        raise
+    """In one step and private (the store writes it 0600): the rows carry the same `os.environ/` key names the config does."""
+    gateway_store.write_json(STEPPED_OFF, stash)
 
 
 def _twin_fits(item, tier, alias):
@@ -4276,11 +5044,7 @@ def twin_first(picked, models):
     if not models:
         # Read it here rather than trust a name at the call site: whatever `cat` is by then, the catalogue
         # on disk is the catalogue.
-        try:
-            import json as _json
-            models = (_json.load(open(CATALOG, encoding="utf-8")) or {}).get("models") or {}
-        except Exception:                                          # noqa: BLE001 - then there are no twins
-            models = {}
+        models = (gateway_store.read_json(CATALOG, {}) or {}).get("models") or {}      # no catalogue: no twins
 
     everything = []
     for group in (models or {}).values():
@@ -4335,27 +5099,6 @@ def basket_of_entry(params, pol):
 # paid deployment at 5% of a lane is still not a fallback, and that is how `review` passed clean.
 
 
-def lane_chain(cfg, lane):
-    """`(chain, mirrors)` for one lane: the order the router actually tries, and the standby copies.
-
-    A lane group holds its head at `HEAD_WEIGHT` and - since `add_standbys` - a copy of `<lane>-fb1` at
-    `STANDBY_WEIGHT`. The copy is a mirror of the next step, not a step of its own, so the chain is the
-    weighted head followed by `-fb1`, `-fb2`, ... and the mirrors come back separately because whatever
-    reorders the chain has to rewrite them too.
-    """
-    entries = cfg.get("model_list") or []
-    group = sorted((e for e in entries if str(e.get("model_name")) == lane),
-                   key=lambda e: -int((e.get("litellm_params") or {}).get("weight") or 0))
-    rows, step = [], 1
-    while True:
-        here = [e for e in entries if str(e.get("model_name")) == "%s-fb%d" % (lane, step)]
-        if not here:
-            break
-        rows.extend(here)
-        step += 1
-    return (group[:1] if group else []) + rows, group[1:]
-
-
 def chain_rank(entry, pol, paid):
     """0 a free deployment, 1 a paid one, 2 the local floor. A legal chain never decreases.
 
@@ -4369,7 +5112,43 @@ def chain_rank(entry, pol, paid):
     return 1 if service in paid else 0
 
 
-def paid_fallback_violations(cfg, pol):
+def deployment_key(entry):
+    """What identifies a written deployment: the route and the address it goes to (twenty-three providers share the
+    `openai/` prefix, so the route alone does not say which account)."""
+    params = entry.get("litellm_params") or {}
+    return (str(params.get("model") or ""), str(params.get("api_base") or ""))
+
+
+def may_lead(item, lane, pol):
+    """Can this candidate head `lane` at all: the same admission the ranking applies to a head.
+
+    Not blocked (`head_blocked`: fails at our size, spent window, no fresh answer, a day too small to carry a room), and
+    on the lane's floor - a room lane takes only a model rated at or above `min_quality` (`quality_class` 0), any other lane
+    one that clears the floor without the free relief (`clears_strict_floor`). Never decided by what stands behind it."""
+    tier = lane_tier(lane, pol)
+    if head_blocked(item, lane, pol):
+        return False
+    if lane in AGENT_LANES:
+        return quality_class(item, lane, tier) == 0
+    return clears_strict_floor(item, tier, pol, lane)
+
+
+def leading_deployments(picked, lane, pol):
+    """The `deployment_key`s of the planned candidates `picked` that `may_lead` `lane` - the only free rows the
+    paid-to-the-tail pass may put in front of a paid one. Asked right after the lane is planned: `head_blocked` reads flags
+    that `chain_for` sets for one lane at a time."""
+    return {(provider_map.route_prefix(m["provider"]) + m["id"], provider_map.base_of(m["provider"]) or "")
+            for m in picked if may_lead(m, lane, pol)}
+
+
+def lead_rank(entry, pol, paid, leaders):
+    """`chain_rank`, except that a free deployment which may not lead (`leaders`, a set of `deployment_key`; None = every
+    one may) is 3: it holds no place a paid deployment has to yield to."""
+    rank = chain_rank(entry, pol, paid)
+    return 3 if rank == 0 and leaders is not None and deployment_key(entry) not in leaders else rank
+
+
+def paid_fallback_violations(cfg, pol, leads=None):
     """Every deployment of a paid service sitting ahead of a free one on a `paid_fallback_only` lane.
 
     Returns `(lane, step, service, model, blocked_by_step, blocked_by_model)` per offence, one-based, so
@@ -4378,13 +5157,15 @@ def paid_fallback_violations(cfg, pol):
     A lane with no free deployment at all is deliberately **not** an offence. That is an empty free pool,
     which `chain_for` already says out loud ("A PAID MODEL BECAME PRIMARY ... no free candidate passed
     today"); refusing it would leave the lane un-replanned rather than free, which is a second outage and
-    not a fix.
+    not a fix. The same holds for a lane whose free deployments all fail `may_lead` (`leads`, from
+    `leading_deployments`): a free model under the lane's floor is not what the paid one is standing in front
+    of. Without `leads` (a file being checked, `--dry-run`) every free deployment counts.
     """
     paid = {name for name, allowed in (pol.get("paid") or {}).items() if allowed}
     offences = []
     for lane in (pol.get("paid_fallback_only") or ()):
         chain, _mirrors = lane_chain(cfg, lane)
-        ranks = [chain_rank(entry, pol, paid) for entry in chain]
+        ranks = [lead_rank(entry, pol, paid, None if leads is None else leads.get(lane, ())) for entry in chain]
         if not ranks or 0 not in ranks:
             continue
         last_free = max(index for index, rank in enumerate(ranks) if rank == 0)
@@ -4424,8 +5205,16 @@ def _put_payload(entry, payload):
         entry["model_info"] = copy.deepcopy(info)
 
 
-def paid_to_the_tail(cfg, pol):
-    """Reorder every `paid_fallback_only` lane so paid sits behind free. Returns `(lane, was, now)` rows.
+def paid_to_the_tail(cfg, pol, leads):
+    """Reorder every `paid_fallback_only` lane so paid sits behind the free deployments that may lead it. Returns
+    `(lane, steps, was, now)` rows.
+
+    Only a free deployment that passes the lane's own head admission (`may_lead`, collected per lane in `leads` by
+    `leading_deployments`) moves ahead of a paid one, and nothing else is reordered. A free model under the lane's floor
+    keeps the place the ranking gave it - behind the paid row that stood in front of it - and so does a paid row when no free one may lead: a free
+    candidate that lost on merit lets the subscription lead (`no_free_head`'s rule), and a weak model never leads because a
+    paid one stood in front of it (2026-10-06: `code`, `reasoning` and `review` were led by a lite model, `arbiter` by a
+    flash one in place of the strong paid head). A lane not in `leads` was not planned this run and is left alone.
 
     A lane that *can* be made legal is made legal rather than refused: the refusal below exists for a shape
     this cannot repair, and a config that is never written is an outage of its own. Only the payloads move
@@ -4436,11 +5225,16 @@ def paid_to_the_tail(cfg, pol):
     moved = []
     for lane in (pol.get("paid_fallback_only") or ()):
         chain, mirrors = lane_chain(cfg, lane)
-        if len(chain) < 2:
+        if len(chain) < 2 or lane not in leads:
             continue
-        order = sorted(range(len(chain)), key=lambda i: (chain_rank(chain[i], pol, paid), i))
-        if order == list(range(len(chain))):
+        # The least movement that makes the lane legal: from the first paid row on, the free rows that may lead
+        # step up in front of everything that stands there. No other row changes its place relative to another.
+        first_paid = next((i for i, entry in enumerate(chain) if chain_rank(entry, pol, paid) == 1), None)
+        pulled = [] if first_paid is None else [i for i in range(first_paid + 1, len(chain))
+                                                if lead_rank(chain[i], pol, paid, leads[lane]) == 0]
+        if not pulled:
             continue
+        order = list(range(first_paid)) + pulled + [i for i in range(first_paid, len(chain)) if i not in pulled]
         was = str(((chain[0].get("litellm_params")) or {}).get("model") or "?")
         steps = len([i for i, j in enumerate(order) if i != j and chain_rank(chain[j], pol, paid) == 1])
         payloads = [_payload_of(chain[i]) for i in order]
@@ -4454,84 +5248,6 @@ def paid_to_the_tail(cfg, pol):
     return moved
 
 
-def purse_windows(pol):
-    """`{basket: {window: (percent, ceiling)}}` for every paid subscription, as it is published.
-
-    Read from `usage.json`'s `limits.rows` rather than from the raw `opencode-usage.json`, for one reason:
-    the raw file carries the percentages and not the ceiling, and the ceiling is the whole point of the
-    reading. The published row carries both and names the account it is about
-    (`{"lane": "opencode-go", "kind": "purse: monthly", "percent": 100.0, "ceiling_percent": 85}`), which
-    is the same discipline as everything else here - ask which service, never which prefix. It is also the
-    row `rig-autodispatch`'s `budget_ok()` already reads, so the two cannot disagree about the number.
-    """
-    paid = {name for name, allowed in (pol.get("paid") or {}).items() if allowed}
-    fallback = float((pol.get("opencode_purse") or {}).get("ceiling_percent") or 100.0)
-    found = {}
-    raw = (load_usage() or {}).get("_raw") or {}
-    for row in (((raw.get("limits") or {}).get("rows")) or []):
-        kind = str(row.get("kind") or "")
-        if not kind.startswith("purse:") or row.get("known") is False or row.get("percent") is None:
-            continue
-        basket = str(row.get("lane") or "")
-        if basket not in paid:
-            continue
-        try:
-            percent = float(row["percent"])
-            ceiling = float(row.get("ceiling_percent") or fallback)
-        except (TypeError, ValueError):
-            continue
-        found.setdefault(basket, {})[kind.split(":", 1)[1].strip()] = (percent, ceiling)
-    return found
-
-
-def spent_purses(pol):
-    """`{basket: why}` for a subscription that has crossed its own ceiling. Empty when it has not.
-
-    The ceiling was a number nothing read. `usage.json` said `purse: monthly 100.0` against
-    `ceiling_percent 85` all morning, and the only consequence anywhere was a parenthetical in a
-    `rig-autodispatch` message - *"the paid purse is 100% through its monthly window (limit 95%), but free
-    capacity carries the work"* - true in aggregate and false for the lane that was 95% paid.
-
-    `purse_capacity()` does not catch this on its own for two reasons, both live today: it measured the
-    window against 100% rather than against the ceiling, and it returns `None` for a model on the
-    subscription's free band (no `purse_in` price) - which is exactly the model that led `reasoning`. The
-    service refuses the free band too once the window is spent, so the reading has to be per-account.
-    """
-    spent = {}
-    for basket, windows in sorted(purse_windows(pol).items()):
-        over = ["%s %.1f%% of a %.0f%% ceiling" % (window, percent, ceiling)
-                for window, (percent, ceiling) in sorted(windows.items()) if percent >= ceiling]
-        if over:
-            spent[basket] = ", ".join(over)
-    spent.update(spent_daily_allowances())
-    return spent
-
-
-def spent_daily_allowances():
-    """`{basket: why}` for a free daily allowance published as a `daily allowance` row that is nearly used up.
-
-    Cloudflare Workers AI gives 10,000 neurons a day and answers an error over it; `cloudflare-watch` writes
-    the meter and `model-usage-json` publishes it. Under a tenth left counts as spent, because the last
-    tenth is one or two requests on the dearest model. The same consequence as a spent purse: zero
-    capacity, never a head. A row the watcher could not fill (`left` is None) says nothing.
-    """
-    spent = {}
-    raw = (load_usage() or {}).get("_raw") or {}
-    for row in (((raw.get("limits") or {}).get("rows")) or []):
-        if row.get("kind") != "daily allowance" or row.get("known") is False or row.get("left") is None:
-            continue
-        try:
-            limit, left = float(row.get("limit") or 0), float(row["left"])
-        except (TypeError, ValueError):
-            continue
-        if limit and left <= limit * 0.1:
-            spent[str(row.get("lane") or "")] = ("%d of %d %s left%s"
-                                                % (left, limit, row.get("unit") or "units",
-                                                   " (estimated)" if row.get("estimated") else ""))
-    spent.pop("", None)
-    return spent
-
-
 def capacity_for(prov, mid, per_model, capacity):
     """The daily capacity this model plans at: `model_capacity`'s per-model override where a pattern
     names it, or the provider's own blanket number.
@@ -4637,6 +5353,30 @@ def resolve_pinned_candidate(pin, models):
     return None
 
 
+def pin_admitted(alias, pin, models, tier, pol):
+    """Whether a pin may lead `alias`: a pin may reorder, it may not admit.
+
+    It passes the same gates as any head of this lane - the lane's own tier, not whichever tier a loop
+    last bound - and a pin that names no candidate this run planned from is refused, not waved through.
+    Measured 2026-10-07: model-repair's pins `plan -> cloud-fast` (a 7,000-token request cap on a lane
+    that sends 70,000) and `review -> gemma26` (6,000) resolved to no candidate, skipped every check, led
+    their lanes and left the canvas unable to load any room on them ("context window of 7,000 tokens").
+    """
+    item = resolve_pinned_candidate(pin, models)
+    if item is None:
+        print("   pin %s refused: %s is not a candidate this run can check against the lane's gates"
+              % (alias, (pin.get("litellm_params") or {}).get("model") or pin.get("model_name")))
+        return False
+    if not eligible(item, tier, pol, alias):
+        print("   pin %s refused: it does not pass the tier's own gates (%s)"
+              % (alias, item.get("denied_reason") or "ineligible"))
+        return False
+    if over_request_cap(item, tier, pol):
+        print("   pin %s refused: %s does not accept requests of this size" % (alias, item.get("provider")))
+        return False
+    return True
+
+
 def route_missing(item):
     """A candidate whose provider has no route: say so, once per provider, instead of dropping it."""
     provider = item.get("provider")
@@ -4701,54 +5441,6 @@ def as_entry(alias, item):
 PLAN_LOCK = "/run/model-plan.lock"
 
 
-def hold_the_lock():
-    """One writer at a time. Returns the handle, or None when somebody else is writing.
-
-    `model-plan` is the only thing that writes `config.yaml` and restarts the proxy, and it had no lock,
-    while three guards held three different ones - which is no mutual exclusion at all. Measured: two
-    guards started in the same second three times in a day, each followed by six restarts in seven minutes.
-    """
-    import fcntl
-    try:
-        handle = io.open(PLAN_LOCK, "w")
-        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
-        return handle
-    except OSError:
-        return None
-
-
-def install_atomically(path, text):
-    """Put `text` at `path` in one filesystem step. The proxy re-reads this file while it is running.
-
-    Measured: `shutil.copy2` gave a window in which the proxy's scheduled `_update_llm_router` read a
-    half-written `config.yaml`, and its `_delete_deployment` pass then removed every deployment the read
-    had missed - the lanes, which are written last. `/v1/models` listed 45 models with no lane in them
-    while the file on disk held 64 and the service had not restarted.
-    """
-    import os
-    import stat
-    import tempfile
-    folder = os.path.dirname(path) or "."
-    try:
-        mode = stat.S_IMODE(os.stat(path).st_mode)
-    except OSError:
-        mode = 0o644
-    handle, temporary = tempfile.mkstemp(dir=folder, prefix=os.path.basename(path) + ".", suffix=".new")
-    try:
-        with io.open(handle, "w", encoding="utf-8", newline="\n") as fh:
-            fh.write(text)
-            fh.flush()
-            os.fsync(fh.fileno())
-        os.chmod(temporary, mode)
-        os.replace(temporary, path)
-    except BaseException:
-        try:
-            os.unlink(temporary)
-        except OSError:
-            pass
-        raise
-
-
 def add_standbys(cfg, plan):
     """Give every agent lane a second deployment, chosen from what survived the filters.
 
@@ -4900,19 +5592,13 @@ def widen_blocker(m, tier, pol, name):
     """Why a candidate may not enter this lane under ANY relaxation; empty when it may."""
     if provider_map.is_local(m.get("provider")):
         return "the local floor is placed by the chain itself"
-    if m.get("_purse_spent"):
-        return "its purse is spent"
     hard = dict(tier or {}, min_quality=0, admit=[""])    # `admit` "" is the shortcut that sits after every hard check
     if not eligible(m, hard, pol, name):
         return m.get("denied_reason") or (
             "it cannot call tools" if m.get("tool_call") is False
             else "its context is under the lane's %d tokens" % request_tokens_for(tier, pol)
             if (m.get("context") or 0) else "its context is unknown")
-    if unfit_reason(m, pol)[0]:
-        return "agent_unfit: " + str(unfit_reason(m, pol)[1])[:60]
     big = big_for(m)
-    if big.get("tools_ok") is False:
-        return "its tool call was measured failing"
     if big_unusable(m):
         return "it does not answer at 30k, or answers wrongly"
     learned = learned_row(m.get("provider"), m.get("id"))
@@ -5044,6 +5730,168 @@ def widen_notice(lane, row):
 # << rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment
 
 
+def settle_ties(name, tier, picked, pol):
+    """Links of one provider that the planner cannot tell apart keep the order the gateway already runs.
+
+    A re-plan with nothing new has to write the same file (`previous_position`), and one pass did not: the adjacency rebuild in
+    `chain_for` inserts a later link in front of an earlier one of the same provider, so two tied links came out in the reverse
+    of the order the tie-break had given them. A write then put them as (A, B), and the preview straight after - now reading
+    (A, B) as the live order - put them as (B, A): measured 2026-10-05 on `review-static-fb3` / `review-static-fb4`
+    (DeepSeek-V4-Pro / -0813, both 429 "insufficient balance", equal rating, score and penalty), the only lane diff, flipping on every run.
+    Tied links are the ones of one provider with the same score bucket, penalty, busy/unproven/low-capacity marks, slow tail and rating; they
+    exchange places among their own slots by live position, so the provider sequence (no two in a row) and every distinguishable
+    link stay where the passes put them.
+
+    "Same rating" means within `TIE_WINDOW`, the band inside which `quality_order` itself lets the planner's order stand. Equal to the
+    decimal it never held in practice: measured 2026-10-06 on `arbiter-fb3` / `-fb4` of LXC 104 (opencode-go `mimo-v2.6-pro` 79.6 and
+    `minimax-m3` 79.4, both spent to 2026-10-11, same score bucket and penalty), the 0.2 difference kept them out of one group, the
+    rebuild reversed them, and every write swapped them (and their max_input_tokens) again. Ratings are clustered from the best down,
+    a new cluster starting where a rating falls more than the window under the cluster's best, so no link ever trades places with
+    one that is a whole band away."""
+    groups = {}
+    for index, row in enumerate(picked):
+        key = (str(row.get("provider") or ""), stable_key(row, name)[0], lead_penalty(row, name, pol), bool(row.get("_busy")),
+               bool(row.get("_unproven")), bool(row.get("_low_capacity")), slow_tail(row, pol))
+        groups.setdefault(key, []).append(index)
+    out = list(picked)
+    for slots in groups.values():
+        if len(slots) < 2:
+            continue
+        rated = sorted(slots, key=lambda i: (-(published_rating(picked[i], name, tier) if published_rating(picked[i], name, tier)
+                                              is not None else -1.0), i))
+        clusters, best = [], None
+        for i in rated:
+            value = published_rating(picked[i], name, tier)
+            if not clusters or (value is None) != (best is None) or (value is not None and value < best - TIE_WINDOW):
+                clusters.append([])
+                best = value
+            clusters[-1].append(i)
+        for cluster in clusters:
+            if len(cluster) > 1:
+                slots_here = sorted(cluster)
+                ordered = sorted((picked[i] for i in slots_here),
+                                 key=lambda r: (previous_position(name, r), str(r.get("id") or "")))
+                for slot, row in zip(slots_here, ordered):
+                    out[slot] = row
+    return out
+
+
+# rig-model-2026-10-03-a-room-talks-to-three-models: head hysteresis >>
+# Measured 2026-10-06 (independent review): lane heads changed 48 times in 54 h, so a room meets several models mid-task.
+# A planning pass compared with the live head on every run, and a half-point swing in a score moved it. A current head is
+# now replaced only when (1) the challenger is better by a margin the planner itself calls a real difference, or (2) the head
+# failed (spent, unusable, resting, or a failure share over a threshold), or (3) the same challenger has beaten it for N
+# planning passes in a row. All three are policy data (`head_hold:` in providers.yaml), these are the defaults.
+HEAD_HOLD_DEFAULTS = {"margin": TIE_WINDOW, "failure_share": 0.4, "beaten_passes": 6}
+HEAD_HOLD_FILE = os.environ.get("HEAD_HOLD_FILE")
+HEAD_HOLD_NEXT = {}              # lane -> {"challenger", "beaten"}, collected by a pass and written by a --write only
+
+
+def head_hold_policy(pol):
+    cfg = dict(HEAD_HOLD_DEFAULTS)
+    for key, value in ((pol or {}).get("head_hold") or {}).items():
+        if key in cfg and isinstance(value, (int, float)) and not isinstance(value, bool):
+            cfg[key] = float(value)
+    return cfg
+
+
+def head_hold_path():
+    return HEAD_HOLD_FILE or gateway_store.store_path("head-hold", plan_membership_path())
+
+
+def head_hold_state():
+    data = gateway_store.read_json(head_hold_path(), {})
+    return (data.get("lanes") if isinstance(data, dict) else None) or {}
+
+
+def write_head_hold(lanes):
+    """Merge this pass's counters into the stored ones, in one step. A refusal to write is said, never fatal."""
+    path = head_hold_path()
+    merged = dict(head_hold_state())
+    merged.update(lanes)
+    try:
+        gateway_store.write_json(path, {"version": 1, "written": int(time.time()), "lanes": merged})
+        print("Wrote %s (%d lane(s))" % (path, len(merged)))
+    except Exception as error:                                    # noqa: BLE001
+        print("  [!] %s was not written: %s" % (path, str(error)[:120]))
+
+
+def _route_of(row):
+    return provider_map.route_prefix(row.get("provider")) + str(row.get("id") or "")
+
+
+def head_failed(item, name, pol, limit):
+    """Why this current head may no longer be kept, or "": unusable (`head_blocked`), resting under `model-health`,
+    or a recent failure share over `limit` backed by enough evidence to be believed."""
+    # the unfit / big-size rules are room-lane rules
+    if name in AGENT_LANES and head_blocked(item, name, pol, evidence=False):
+        return "it can no longer lead (spent, unusable or unfit)"
+    rest, why = resting(item)
+    if rest:
+        return "it is resting: %s" % why
+    record = reliability_record(item)
+    value = record.get("value")
+    if value is not None and record.get("evidence", 0) >= RELIABILITY_MIN_EVIDENCE and (1.0 - value) > limit:
+        return "its failure share is %.0f%% (limit %.0f%%)" % ((1.0 - value) * 100, limit * 100)
+    return ""
+
+
+def clearly_better(challenger, head, name, tier, pol, margin):
+    """Why the challenger is a real improvement on the head, or "": a better quality class, a rating `margin` points
+    higher, or a head that is more constrained (`lead_penalty`) than the challenger."""
+    qc, qh = quality_class(challenger, name, tier), quality_class(head, name, tier)
+    if qc < qh:
+        return "a better quality class"
+    rc, rh = published_rating(challenger, name, tier), published_rating(head, name, tier)
+    if rc is not None and (rh is None or rc - rh >= margin):
+        return "rated %.1f against %s" % (rc, "none" if rh is None else "%.1f" % rh)
+    if lead_penalty(challenger, name, pol) < lead_penalty(head, name, pol):
+        return "the head carries a heavier penalty"
+    return ""
+
+
+def hold_head(name, tier, picked, pol, heads_taken=None):
+    """The chain with the live head kept in front unless it is time to replace it (see HEAD_HOLD_DEFAULTS)."""
+    HEAD_HOLD_NEXT.pop(name, None)
+    if len(picked) < 2 or pol is None:
+        return picked
+    challenger = picked[0]
+    incumbent = next((r for r in picked[1:] if previous_position(name, r) == 0), None)
+    if incumbent is None:                                  # no live head, or it is gone from the chain: nothing to hold
+        return picked
+    cfg = head_hold_policy(pol)
+    why = head_failed(incumbent, name, pol, cfg["failure_share"]) or clearly_better(
+        challenger, incumbent, name, tier, pol, cfg["margin"])
+    old = head_hold_state().get(name) or {}
+    beaten = int(old.get("beaten") or 0) + 1 if old.get("challenger") == _route_of(challenger) else 1
+    if not why and beaten >= cfg["beaten_passes"]:
+        why = "it was beaten by the same challenger in %d planning passes in a row" % beaten
+    if why:
+        print("   %s: %s leads - replaces %s because %s" % (name, str(challenger.get("id"))[:40],
+                                                         str(incumbent.get("id"))[:40], why))
+        return picked
+    taken = heads_taken if heads_taken is not None else set()
+    inc_prov, ch_prov = str(incumbent.get("provider") or ""), str(challenger.get("provider") or "")
+    if inc_prov != ch_prov and inc_prov in taken:
+        return picked                                       # another lane's head already sits there: diversity wins
+    HEAD_HOLD_NEXT[name] = {"challenger": _route_of(challenger), "beaten": beaten}
+    print("   %s: %s stays - %s is ahead of it, but not by the %.1f points that replace a head (beaten %d of %d passes)"
+          % (name, str(incumbent.get("id"))[:40], str(challenger.get("id"))[:40], cfg["margin"], beaten,
+             int(cfg["beaten_passes"])))
+    rest = [r for r in picked if r is not incumbent]
+    if rest and str(rest[0].get("provider") or "") == inc_prov:     # adjacency: never two links of one provider in a row
+        other = next((r for r in rest[1:] if str(r.get("provider") or "") != inc_prov), None)
+        if other is not None:
+            rest = [other] + [r for r in rest if r is not other]
+    if inc_prov != ch_prov and heads_taken is not None:
+        heads_taken.discard(ch_prov)
+        heads_taken.add(inc_prov)
+        HEAD_COUNT[ch_prov] = max(0, HEAD_COUNT.get(ch_prov, 0) - 1)
+        HEAD_COUNT[inc_prov] = HEAD_COUNT.get(inc_prov, 0) + 1
+    return [incumbent] + rest
+# << rig-model-2026-10-03-a-room-talks-to-three-models
+
+
 # rig-model-2026-09-27-tests-on-model-plans-pure-selection-functions >>
 def plan_lane(name, tier, models, pol, prober=None, store=None, timeout=30, force=False,
               scorer=None, score_top=3, usage_now=None, heads_taken=None):
@@ -5062,6 +5910,8 @@ def plan_lane(name, tier, models, pol, prober=None, store=None, timeout=30, forc
     """
     usage_now = usage_now if usage_now is not None else {}
     heads_taken = heads_taken if heads_taken is not None else set()
+    note_lane_modes(name, tier)
+    NO_HEADROOM.pop(name, None)
     if prober is None:
         prober = StoredProbes()          # a run that makes no call still reads the verdicts a verifying run stored
     picked = chain_for(name, tier, models, pol, prober=prober, store=store, timeout=timeout, force=force)
@@ -5076,31 +5926,19 @@ def plan_lane(name, tier, models, pol, prober=None, store=None, timeout=30, forc
                 m["id"][:36], r["score"], r["checked"], r["latency"]))
     # The rule, where it means something: a provider that is unsafe mid-chain may lead a lane but
     # may not sit behind one - a chain exists so that one provider's bad hour is survivable.
-    unsafe = set(pol.get("midchain_unsafe") or ())
+    # A lane of one completion per call has no conversation to carry across a switch (the thing `midchain_unsafe` guards: tool-call
+    # identifiers), so it keeps every link: measured 2026-10-06, `review-static` lost its Gemini links to this cut while its head answered in
+    # 98-178 s.
+    unsafe = set(pol.get("midchain_unsafe") or ()) if name not in TOOLS_OPTIONAL_TIERS else set()
     if unsafe and len(picked) > 1:
         head, tail = picked[:1], [row for row in picked[1:] if row.get("provider") not in unsafe]
         if len(tail) != len(picked) - 1:
             print("   %s: %d fallback position(s) dropped - midchain_unsafe %s"
                   % (name, len(picked) - 1 - len(tail), ", ".join(sorted(unsafe))))
         picked = head + tail
-    # Fitness last, and adjacency once more after it: two passes I added above had just promoted an
-    # `agent_unfit` model into a head, which is the exact defect the audit found in the three passes
-    # that were here before.
-    # One direction only: fitness decides who *may* lead, the head rule decides who *does*, adjacency
-    # tidies the rest. Both other orders were tried and both were wrong - one promoted an unfit model,
-    # the other put three lanes on one provider.
-    # A fourth ordering is not the answer either, so do not go looking for one. "Adjacency tidies the
-    # rest" was true of the head and false of the tail: the last pass knew about providers and nothing
-    # about fitness, so where the only candidate on a different provider was an unfit one it took it,
-    # undoing part of `demote_unfit` two lines above. Measured on `review`, 2026-09-15 - after
-    # `demote_unfit`: `deepseek-v4.1-flash | gpt-5.6-luna | UNFIT:ling-3.0-flash`; after this pass:
-    # `deepseek-v4.1-flash | UNFIT:ling-3.0-flash | gpt-5.6-luna`. So the last pass now takes `pol` and
-    # will not cross the fit/unfit boundary, rather than the passes being resequenced again. The first
-    # call deliberately stays fitness-blind: it runs before `demote_unfit` has established any order to
-    # preserve, and these passes book providers globally through `HEADS_TAKEN`/`BOOKED`, so disturbing
-    # them moves heads on other lanes.
+    # No fitness pass: an `agent_unfit` model or one whose tool call was measured failing is not in this lane's candidates at all
+    # (`capability_barred`), so no reorder here can lift one. Adjacency first, the head rule, adjacency once more.
     picked = spread_providers(name, picked)
-    picked = demote_unfit(name, picked, pol)
     picked = quality_order(name, picked, pol)           # rig-model-2026-10-01
     picked = one_head_per_provider(name, picked, heads_taken, pol, pool=full)
     picked = spread_providers(name, picked, pol)
@@ -5117,6 +5955,16 @@ def plan_lane(name, tier, models, pol, prober=None, store=None, timeout=30, forc
             return bool(r.get("ok") or r.get("slow") or probe_failure_kind(r.get("error") or "") == "busy")
         picked, relaxed, dropped = widen_lane(name, tier, models, pol, picked, verify=_answers)
         widen_report(name, picked, relaxed, dropped)
+    picked = single_shot_order(name, picked, pol)       # rig-model-2026-10-06: quality within the latency bound
+    picked = settle_ties(name, tier, picked, pol)       # a re-plan on its own output must give it back
+    if name in AGENT_LANES and relax_first(name, pol) == "speed":
+        picked = slow_over_weak(name, tier, picked, full, pol)   # speed is relaxed before quality, where the lane says so
+    picked = hold_head(name, tier, picked, pol, heads_taken)   # last: the live head leaves for a reason, not a swing
+    below = below_floor_head(name, tier, picked)
+    if below:
+        print("   [!!] %s: NO model that clears the quality floor (%s) is free to lead - %s (%s) heads it instead; %s; it stays an "
+              "overflow whenever one does" % (name, below[0], str(picked[0].get("id"))[:40], below[1],
+                                              floor_reason(name, tier, full, pol)))
     if picked:
         prov0 = picked[0]["provider"]
         BOOKED[prov0] = BOOKED.get(prov0, 0) + int(usage_now.get(name) or 0)
@@ -5159,7 +6007,7 @@ def main():
 
     # Before anything that needs the catalogue, the probes or the lock: this reads two files and answers.
     if args.dry_run:
-        pol = load_yaml(POLICY)
+        pol = load_policy()
         POLICY_CACHE.update(pol)
         try:
             cfg = load_yaml(args.dry_run)
@@ -5204,8 +6052,8 @@ def main():
     if not os.path.exists(CATALOG):
         print("No %s — run `model-catalog` first." % CATALOG)
         return 1
-    cat = load_json(CATALOG)
-    pol = load_yaml(POLICY)
+    cat = gateway_store.read_json(CATALOG, strict=True)
+    pol = load_policy()
     POLICY_CACHE.update(pol)
     # rig-model-2026-10-04-gateway-p3: the slow marks `--adapt` left on the live rows reach `slow_tail`.
     lp = latency_plan_module()
@@ -5215,10 +6063,15 @@ def main():
             ADAPT_SLOW.update(lp.flags(load_yaml(CONFIG)))
         except Exception:                                     # noqa: BLE001 - no marks: the p95 reading stands
             pass
+    ADAPT_SLOW.update(late_routes())
     tiers = pol.get("tiers") or {}
     if not tiers:
         print("%s has no `tiers` section — there is nothing to plan." % POLICY)
         return 1
+    for lane in default_lanes(pol, tiers):
+        print("  lane %s: not in the policy - planned from the default (%s)" % (lane, json.dumps(DEFAULT_TIERS[lane], sort_keys=True)))
+    for lane, spec in tiers.items():
+        note_lane_modes(lane, spec)
 
     # Which providers already lead an agent lane this pass, so the next lane picks a different one.
     HEADS_TAKEN = set()
@@ -5232,7 +6085,11 @@ def main():
             if name in enabled:
                 print("  paused until %s: %s — %s"
                       % (rule.get("retry_after") or "?", name, rule.get("reason") or "the window is spent"))
-                if rule.get("derived"):
+                if rule.get("needs_owner"):
+                    print("    waits for the owner%s; next check %s"
+                          % ((": " + rule["owner_reason"]) if rule.get("owner_reason") else "", rule["check_at"])
+                          + ((" - " + rule["billing_url"]) if rule.get("billing_url") else ""))
+                elif rule.get("derived"):
                     print("    back at %s / next check %s" % (rule["back_at"], rule["check_at"]))
         enabled -= set(on_pause)
 
@@ -5274,17 +6131,24 @@ def main():
         print("Lead (presiding service, order): %s" % ", ".join(
             "%d %s" % (n + 1, b) for n, b in enumerate(lead_baskets(pol))))
     # << rig-model-2026-10-04-a-presiding-service-for-planning-and-review
-    # A spent purse is a consequence, not a footnote. Crossing the ceiling used to change nothing here:
-    # the planner re-planned three lanes onto a subscription window at 100% of 85 within the same hour,
-    # because the only reading of the purse was a per-model capacity that returns `None` for the free
-    # band. The service is not removed from `enabled` - a lane it is the last link of must keep that link,
-    # and an emptied lane is an outage where a demoted one is a degradation - but its models carry zero
-    # capacity from here, which is what keeps them out of a head and at the back of a chain.
-    purse_spent = spent_purses(pol)
-    for basket, why in sorted(purse_spent.items()):
+    # A used-up quota window removes the account's models from EVERY lane until its reset (`spent_quotas`: the same
+    # quota state the gateway's quota gate drops them by at call time). No lane keeps a dead link as its last one; a
+    # lane the removal empties is refused as any empty lane is. The reset passes, the state says nothing, and the next
+    # plan (`quota-replan` runs one at the reset) places the models again.
+    QUOTA_ROWS.clear()                                # this run's quota state, read once (quota-watch writes it)
+    quota_spent = spent_quotas()
+    for basket, (until, why, free_only) in sorted(quota_spent.items()):
         if basket in enabled:
-            print("  %s has spent its purse (%s) — its models plan at zero capacity and do not lead a lane"
-                  % (basket, why))
+            print("  %s has a used-up quota window (%s) until %s — its %smodels are in no lane until then"
+                  % (basket, why, time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(until)), "free-band " if free_only else ""))
+    # rig-model-2026-10-05-lane-membership-is-one-setting: a scarce allowance is in no room lane, and is the last link
+    # of the lanes it is a member of (`lead:` / `last_chance:`); see `scarce_baskets`.
+    scarce_set = scarce_baskets(pol)
+    scarce = {name for basket in scarce_set for name in provider_map.names_of(basket)}
+    for basket in sorted(scarce_set & enabled):
+        print("  %s is scarce (a small monthly count of requests): in no room lane; the last link of %s"
+              % (basket, ", ".join(lane for lane, names in ((LEAD_LANE, lead_names), (LAST_CHANCE_LANE, lc_names))
+                                   if provider_map.names_of(basket) & names) or "no lane - it is a member of none"))
     # The paid budget is shared across every model of the subscription, so a tier making a thousand steps
     # would spend it in half a day and take the strong model away exactly when it is needed. Hence the list
     # of tiers allowed to use paid at all; the rest stay free.
@@ -5304,18 +6168,40 @@ def main():
         print("  [!!] plan_limits.py not found: capacities are the declared ones, learned limits are not read")
     else:
         LEARNED.update(plan_limits.load())
-    not_on_plan, overridden = [], []
+    not_on_plan, overridden, unserved, priced_off, lanes_off, spent_out = [], [], [], {}, {}, {}
+    QUOTA_KINDS.clear()
+    paced = paced_names()
+    paid_names = set().union(*[provider_map.names_of(name) for name in paid_providers]) if paid_providers else set()   # both names of an account
     for prov, items in (cat.get("models") or {}).items():
         if prov not in enabled:
             continue
         for m in items:
             if provider_map.is_local(prov) and allowed_local and m["id"] not in allowed_local:
                 continue
-            # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: the queue's providers
-            # keep the catalogue's own verdict. "Free within the provider's credit" is exactly what they are
-            # not - a priced OpenRouter model is money, and the price ceiling in `eligible()` reads this flag.
-            if prov in free_providers and prov not in lc_names:
-                m["free"] = True          # free within the provider's credit or free tier
+            # rig-model-2026-10-05: a row is free only on a stated price of zero or the account's own allowance kind
+            # (`settled_free`); a row with no stated price on an account nobody called free is paid, never free by default.
+            # A row the provider PRICED stays priced whatever the account is.
+            # An `included` row is prepaid by a subscription (model-catalog): not free, so the plan's switch gates it like a priced
+            # row; while the switch is on it costs nothing per call and plans as it always has (free here means "costs the lane nothing").
+            tier_spec = free_tier_of(prov, m.get("id")) if not m.get("free") else None
+            if tier_spec is not None:
+                # A model the registry lists as free behind a payment method, on an account a call has shown to answer: free within the tier's limits.
+                m["free"], m["_free_tier"] = True, True
+            if m.get("included") and not m.get("free"):
+                if prov not in paid_names and not provider_map.is_local(prov):
+                    priced_off[prov] = priced_off.get(prov, 0) + 1
+                    continue
+                m["free"], m["_prepaid"] = True, True
+            elif m.get("free") is None:
+                m["free"] = settled_free(m, prov, free_providers)
+            # The paid switch gates PRICED models only: a provider with the switch off keeps its free models and loses the rest.
+            if not m["free"] and prov not in paid_names and not provider_map.is_local(prov):
+                priced_off[prov] = priced_off.get(prov, 0) + 1
+                continue
+            # `lanes:` can also switch a price class of a provider off (lane_policy); a prepaid row is of the priced class.
+            if lane_policy.is_off(pol, prov, free_class(m)):
+                lanes_off[prov] = lanes_off.get(prov, 0) + 1
+                continue
             # A provider that does not carry tool-call identifiers cannot be a link in a chain: a
             # conversation switched to it loses track of its own calls. The details are in the policy.
             # `midchain_unsafe` means "not a link in a chain", which is what the policy says - not "not
@@ -5325,6 +6211,10 @@ def main():
             midchain_ok_as_primary = True
             if not midchain_ok_as_primary and prov in set(pol.get("midchain_unsafe") or ()):
                 continue
+            refused_why = local_unserved(prov, m, persist=not args.check)
+            if refused_why:
+                unserved.append((prov, m["id"], refused_why))
+                continue                              # the local runtime has answered none of its calls: not placed until the hold ends
             learned = learned_row(prov, m["id"])
             if learned and plan_limits.unusable(learned):
                 not_on_plan.append("%s/%s" % (prov, m["id"]))
@@ -5335,9 +6225,17 @@ def main():
                 if real != m["capacity"]:
                     overridden.append((prov, m["id"], real, m["capacity"]))
                 m["capacity"], m["_capacity_learned"] = real, real
-            live = last_hope_capacity(prov, m, pol)     # rig-model-2026-10-04-github-copilot-last-hope
+            if m.get("_free_tier"):
+                # within the tier's limits: the smaller of its requests a day and its tokens a day over one step
+                tier_cap = free_tier.day_capacity(tier_spec, step_tokens(pol))
+                if tier_cap is not None and (not m["capacity"] or tier_cap < m["capacity"]):
+                    m["capacity"], m["_capacity_free_tier"] = tier_cap, tier_cap
+            live = scarce_capacity(prov, m) if prov in scarce else None     # the account's own daily spread
             if live is not None:
                 m["capacity"] = live
+            credits = credit_capacity(prov, m)                                  # an allowance paid per call, by cost class
+            if credits is not None and (not m["capacity"] or credits < m["capacity"]):
+                m["capacity"], m["_capacity_credits"] = credits, credits
             # For a subscription the account is more accurate than a hand-written number: the purse is
             # shared, and it says outright how many steps this particular model still affords.
             from_purse = purse_capacity(m, pol)
@@ -5345,17 +6243,28 @@ def main():
                 m["capacity"] = from_purse
                 m["_capacity_from_purse"] = from_purse
             # And per account, for the free band that has no purse price and so no purse capacity: the
-            # window is spent for every model of the subscription at once, which is what the 429s said.
-            if prov in purse_spent:
-                m["capacity"] = 0
-                m["_low_capacity"] = True         # deeper into the chain, and never the head of one
-                m["_purse_spent"] = purse_spent[prov]
+            # window is spent for every model of the subscription at once, which is what the 429s said. A window
+            # of the free band alone (`free_only`) holds only the free models; a priced one draws on the credit.
+            if prov in paced:
+                m["_paced"] = True
+            hit = quota_spent.get(provider_map.basket_of(prov) or prov)
+            if hit and (not hit[2] or m.get("free") or str(m.get("id") or "").endswith(":free")):
+                spent_out[prov] = spent_out.get(prov, 0) + 1      # out of every chain until the reset: the next plan after it brings it back
+                continue
             models.append(m)
     print("Catalogue: %d models from the enabled services (%s)" % (len(models), ", ".join(sorted(enabled))))
+    for prov, count in sorted(spent_out.items()):
+        print("  %s: %d model(s) left out of every lane - its quota window is used up until the reset" % (prov, count))
+    for prov, count in sorted(priced_off.items()):
+        print("  %s: %d model(s) with a price or none stated are left out - paid use is off for it (its free models stay)" % (prov, count))
+    for prov, count in sorted(lanes_off.items()):
+        print("  %s: %d model(s) left out - the lane setting of their price class is off" % (prov, count))
     if overridden:
         print("Learned limits (what each model's own 429s named) override the declared capacity of %d model(s):" % len(overridden))
         for prov, mid, real, declared in sorted(overridden):
             print("   %-14s %-36s %6d/day, declared %s" % (prov, mid[:36], real, declared or "none"))
+    for prov, mid, why in sorted(unserved):
+        print("  [!!] %s/%s is not placed in any lane: %s" % (prov, mid, why))
     if not_on_plan:
         print("Not on this plan (a learned per-day limit of 0, or a call the plan refused) - never placed in any lane: %s"
               % ", ".join(sorted(not_on_plan)))
@@ -5366,34 +6275,54 @@ def main():
         asking = (args.apply or args.verify) and not args.check and not args.no_verify
         capability_carry.settle(models, LEARNED, time.time(), ask=capability_carry.ask_live if asking else None,
                                 commit=capability_carry.committer(LEARNED))
+    # The providers whose tool calling is settled one model at a time (a model inherited its tools from the same model elsewhere,
+    # or a confirming probe has a verdict under the provider's key): a room lane takes only the models shown to call tools there.
+    PROBE_REGIME.clear()
+    PROBE_REGIME.update(str(m.get("provider") or "") for m in models if m.get("tools_inherited_from") or m.get("_tools_confirmed"))
+    PROBE_REGIME.update(str(row.get("provider") or "") for row in ((LEARNED.get("models") or {}).values())
+                        if isinstance(row, dict) and row.get("tools") is not None)
+    PROBE_REGIME.discard("")
+    # rig-model-2026-10-05-lane-membership-is-one-setting: a scarce provider's rows leave the pool every room lane
+    # plans from, member or not, and before the member pools are taken, so its rows reach a lane only as that lane's
+    # tail - never also through the marked path (`lead_pool`, `lc_models`), which would place them twice.
+    scarce_pool = [m for m in models if str(m.get("provider") or "") in scarce]
+    if scarce_pool:
+        models = [m for m in models if str(m.get("provider") or "") not in scarce]
+        print("  %d of them are scarce (%s): kept out of every room lane" % (len(scarce_pool), ", ".join(
+            sorted({str(m.get("provider")) for m in scarce_pool}))))
+    lead_tail = [dict(m) for m in scarce_pool if str(m.get("provider") or "") in lead_names]
+    queue_tail = [dict(m) for m in scarce_pool if str(m.get("provider") or "") in lc_names]
     # rig-model-2026-10-04-a-presiding-service-for-planning-and-review: the lead providers' rows are the
     # lane `lead`'s own (copies, so no ordinary lane's scoring touches them), taken before the last-chance
     # split so a provider marked both keeps its priced rows here as well; a lead-only provider's rows then
     # leave the pool every ordinary lane plans from.
-    lead_pool = [dict(m) for m in models if str(m.get("provider") or "") in lead_names]
+    # A provider `lanes:` names offers the strong lane only the price classes it set to `strong_last`; the others compete as any row.
+    lead_pool = [dict(m) for m in models if str(m.get("provider") or "") in lead_names
+                 and lane_policy.lead_marked(pol, str(m.get("provider") or ""), free_class(m)) is not False]
     if lead_only:
         models = [m for m in models if str(m.get("provider") or "") not in lead_only]
-    # rig-model-2026-10-04-github-copilot-last-hope: the last-hope providers' rows leave the pool every room
-    # lane plans from; only the lanes `lead` and `last-chance` read them.
-    hope_names = last_hope_names(pol)
-    hope_pool = [dict(m) for m in models if str(m.get("provider") or "") in hope_names]
-    if hope_pool:
-        models = [m for m in models if str(m.get("provider") or "") not in hope_names]
-        print("  %d of them are last hope (%s): kept out of every room lane" % (len(hope_pool), ", ".join(
-            sorted({str(m.get("provider")) for m in hope_pool}))))
     # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: from here on `models` is what
     # the ordinary lanes plan from; a marked provider's rows are in `lc_models` and nowhere else.
     models, lc_models = split_by_last_chance(models, pol)
     if lc_models:
         print("  %d of them belong to the last-chance queue and are kept out of every other lane"
               % len(lc_models))
+    # The lane rules of this run, decided once: the room window, the rating category and the floor of `code`/`review`/`reasoning`
+    # (a quantile of the hard-checked pool), and the merged-room evidence that admits a route below the floor.
+    resolve_lane_rules(models, pol, tiers)
+    for lane, sentence in sorted(FLOORS.items()):
+        print("  floor %s: %s" % (lane, sentence))
+    for lane, found in sorted(EVIDENCE.items()):
+        if found:
+            print("  evidence %s: %d route(s) served merged rooms in the outcomes window: %s" % (
+                lane, len(found), ", ".join("%s (%d)" % (r, n) for r, n in sorted(found.items(), key=lambda kv: -kv[1])[:8])))
     # rig-model-46: the `reliab` column below is a rate over a stated window, and says so here, because
     # the same figure without a window produced a wrong recommendation from a human reader in minutes.
     print("Reliability: %s" % reliability_legend())
     have = set((cat.get("models") or {}).keys())
     missing = sorted(enabled - have)
-    if missing:
-        print("  [!!] not in the catalogue: %s — re-run `model-catalog` without --provider" % ", ".join(missing))
+    for line in catalogue_notes(missing, enabled, paid_providers, free_providers, models, pol):
+        print(line)
     if not models:
         print("  The catalogue holds no model from the allowed services, so there is nothing to plan.")
         # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: an empty free catalogue is an
@@ -5411,7 +6340,7 @@ def main():
         if prober is None:
             print("  [!!] could not load model-probe — verification skipped")
         else:
-            store = prober.load(prober.OUT, {})
+            store = prober.tool_probe.load_probes(prober.OUT)   # each verdict is written by probe_cached itself, under the store lock
             print("Verification is on: every choice gets a real call (%d s, cached for a day)"
                   % args.probe_timeout)
     else:
@@ -5429,6 +6358,7 @@ def main():
     ordered_tiers = sorted(tiers.items(), key=lambda kv: -(usage_now.get(kv[0]) or 0))
 
     plan = {}
+    leads = {}                      # lane -> the deployments that may head it, for `paid_to_the_tail`
     for name, tier in ordered_tiers:
         if args.tier and name != args.tier:
             continue
@@ -5455,6 +6385,7 @@ def main():
             continue
         # << rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
         plan[name] = picked
+        leads[name] = leading_deployments(picked, name, pol)    # now, while this lane's own flags are on the rows
         # agent-lanes-survive-one-provider >>
         if name in AGENT_LANES and picked:
             LANE_SUMMARY[name] = {
@@ -5504,7 +6435,7 @@ def main():
             print("   %s %-36s %-14s score %4.2f | %-8s %s bench %s speed %s limit %s reliab %s %s | %s" % (
                 role, m["id"][:36], m["provider"], m.get("_score") or 0,
                 cat[:8], pct("rating"), pct("bench"), pct("speed"), pct("capacity"),
-                reliab(), money, latency_text(m)))    # the-planner-reads-a-heads-latency-tail
+                reliab(), money, latency_text(m)) + evidence_note(m, name))    # the-planner-reads-a-heads-latency-tail
         print()
 
     # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung >>
@@ -5520,7 +6451,7 @@ def main():
         print("== %s  (presiding service: %s; request %d tokens; %d s per call; not probed)"
               % (LEAD_LANE, ", ".join(lead_baskets(pol)) or "nothing marked - the strongest free models",
                  int(lead_t["request_tokens"]), int(lead_t["timeout"])))
-        lead_rows = plan_lead(models, lead_pool, pol, hope_pool)
+        lead_rows = plan_lead(models, lead_pool, pol, lead_tail)
         if lead_rows:
             plan[LEAD_LANE] = lead_rows
             for n, m in enumerate(lead_rows):
@@ -5528,27 +6459,28 @@ def main():
                 print("   %s %-40s %-16s rating %s  %s"
                       % ("first   " if n == 0 else "then %-3d" % n, m["id"][:40], m["provider"],
                          "%.1f" % m["_lead_rating"] if m.get("_lead_rating") is not None else " -",
-                         ("lead place %d" % (marked_here + 1)) if marked_here is not None
-                         else ("last hope" if str(m.get("provider") or "") in hope_names else "free")))
+                         "scarce: the last links" if str(m.get("provider") or "") in scarce
+                         else ("lead place %d" % (marked_here + 1)) if marked_here is not None else "free"))
         else:
             print("   [!!] no model passes the lane's conditions (tool calls, %d tokens of context): the lane "
                   "will not exist and its callers use `strong`" % int(lead_t["request_tokens"]))
         print()
     # << rig-model-2026-10-04-a-presiding-service-for-planning-and-review
     lc_note = ""
-    queue_names = ", ".join(last_chance_baskets(pol) + sorted({str(m.get("provider")) for m in hope_pool}))
-    if (LAST_CHANCE is not None and (last_chance_baskets(pol) or hope_pool)
+    queue_names = ", ".join(last_chance_baskets(pol))
+    if (LAST_CHANCE is not None and last_chance_baskets(pol)
             and (not args.tier or args.tier == LAST_CHANCE_LANE)):
         print("== %s  (queue: %s; request %d tokens; not probed - a probe would spend money)"
               % (LAST_CHANCE_LANE, queue_names, int(last_chance_tier(pol)["request_tokens"])))
-        queue_rows = plan_last_chance(lc_models, pol, hope_pool)
+        queue_rows = plan_last_chance(lc_models, pol, queue_tail)
         if queue_rows:
             plan[LAST_CHANCE_LANE] = queue_rows
             for n, m in enumerate(queue_rows):
                 place = LAST_CHANCE.rank_of(m["provider"], pol, last_chance_registry())
                 print("   %s %-40s %-16s (%s)"
                       % ("first   " if n == 0 else "then %-3d" % n, m["id"][:40], m["provider"],
-                         "place %d in the queue" % (place + 1) if place is not None else "last hope: no money"))
+                         "scarce: after the free links, no money" if str(m.get("provider") or "") in scarce
+                         else "place %d in the queue" % (place + 1) if place is not None else "in the queue"))
         else:
             lc_note = ("the last-chance queue (%s) has no tool-capable model that passes the lane's conditions "
                        "at %d tokens - the lane will not exist and the ladder ends at plan-paid"
@@ -5557,9 +6489,9 @@ def main():
         print()
     # << rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
     # An enabled provider whose models are in no lane is never silent: the commonest reasons, with the number of lane checks each decided.
+    pooled = models + lc_models + lead_pool + scarce_pool      # every row this run planned from
     if not args.tier:
-        for provider, count, reasons in absent_providers(enabled, models + lc_models + lead_pool + hope_pool, plan,
-                                                         list(ordered_tiers), pol):
+        for provider, count, reasons in absent_providers(enabled, pooled, plan, list(ordered_tiers), pol):
             print("  [!!] %s is enabled and none of its %d models is in any lane. Why, by lane checks:" % (provider, count))
             for why, n in reasons[:4]:
                 print("       %5d  %s" % (n, why))
@@ -5604,8 +6536,6 @@ def main():
                           % (provider, str(m.get("id"))[:36], penalty, "; ".join(why)[:100]))
         print()
     # << agent-lanes-survive-one-provider
-    if store is not None and prober is not None:
-        prober.save(store)
     if args.check:
         # Second question, and it is about the live file rather than the proposal: does any deployment
         # the proxy is serving read a key that is in no environment? Such a deployment answers only
@@ -5683,7 +6613,7 @@ def main():
 
     # One writer at a time, taken here because this is the only place that writes the config and restarts
     # the proxy. Three guards held three different lock files, which is no mutual exclusion at all.
-    lock = hold_the_lock()
+    lock = gateway_store.hold_the_lock(PLAN_LOCK)
     if lock is None:
         print("another plan is being written right now - stopping rather than racing it")
         return 0
@@ -5741,11 +6671,10 @@ def main():
         _tier = (((POLICY_CACHE or {}).get("tiers") or {}).get(alias) or {})
         # The lane `lead` is in the owner's order and the rating's, and a twin or a pin would only reorder it.
         is_lead = LEAD is not None and alias == LEAD_LANE
-        # The queue's order is the owner's too: a twin on another provider would be put ahead of the last-hope
-        # allowance, or behind it, against the order the lane states.
+        # The queue's order is the owner's too: a twin on another provider would be put ahead of the scarce
+        # tail, or behind it, against the order the lane states.
         if not is_lead and alias != LAST_CHANCE_LANE:
-            picked = twin_first(picked, {"planned": [m for m in models if not m.get("_purse_spent")
-                                                       and _twin_fits(m, _tier, alias)]})
+            picked = twin_first(picked, {"planned": [m for m in models if _twin_fits(m, _tier, alias)]})
         pin = None if is_lead else pinned_head(alias, entries)
         # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: a pin may reorder, and it
         # may not put a last-chance provider into a lane that is not the queue.
@@ -5758,17 +6687,8 @@ def main():
         # A pin may reorder; it may not admit. Measured: `code` and `reasoning` are headed by a route
         # whose own bench record says `tools_ok: false` and whose provider cap is a quarter of the lane's
         # request size, because the pin was checked against a date and `agent_unfit` and nothing else.
-        if pin:
-            pinned_item = resolve_pinned_candidate(pin, models)
-            if pinned_item is not None:
-                if not eligible(pinned_item, tier, pol, alias):
-                    print("   pin %s refused: it does not pass the tier's own gates (%s)"
-                          % (alias, pinned_item.get("denied_reason") or "ineligible"))
-                    pin = None
-                elif over_request_cap(pinned_item, tier, pol):
-                    print("   pin %s refused: %s does not accept requests of this size"
-                          % (alias, pinned_item.get("provider")))
-                    pin = None
+        if pin and not pin_admitted(alias, pin, models, dict(ordered_tiers).get(alias) or _tier, pol):
+            pin = None
         if pin and alias in AGENT_LANES:
             for pattern, reason in (pol.get("agent_unfit") or {}).items():
                 if str(pattern) in str(pin):
@@ -6018,8 +6938,10 @@ def main():
     lanes = set(plan) | set(pol.get("tiers") or {})
     served_before = {str(e.get("model_name")) for e in (before.get("model_list") or [])}
     served_after = {str(e.get("model_name")) for e in (cfg.get("model_list") or [])}
-    emptied = sorted(name for name in lanes if name in served_before and name not in served_after
-                     and name != LAST_CHANCE_LANE)
+    # The store's own guard (every lane `before` serves, not just this run's plan and tiers) so the message
+    # here and the refusal in `write_config` are one rule. The queue and the lead lane are this file's to retire.
+    emptied = gateway_store.emptied_lanes(
+        before, cfg, gateway_store.guarded_lanes(before, lanes, {LAST_CHANCE_LANE, LEAD_LANE}))
     if emptied:
         print("  [!!] refusing to write: %d lane(s) would be left with no deployment at all: %s"
               % (len(emptied), ", ".join(emptied)))
@@ -6046,10 +6968,10 @@ def main():
     # after every pass that can still move a deployment - the pruner, the standbys, the aliases - because
     # the position a lane is written with is the only position that matters. First repair, then refuse:
     # a lane that can be made legal is made legal, and what survives that is not written at all.
-    for lane, steps, was, now in paid_to_the_tail(cfg, pol):
-        print("   %s: %d paid deployment(s) moved behind free; the lane is led by %s%s"
+    for lane, steps, was, now in paid_to_the_tail(cfg, pol, leads):
+        print("   %s: %d paid deployment(s) moved behind free that may lead it; the lane is led by %s%s"
               % (lane, steps, now, "" if now == was else " (it was %s)" % was))
-    offences = paid_fallback_violations(cfg, pol)
+    offences = paid_fallback_violations(cfg, pol, leads)
     if offences:
         print("  [!!] refusing to write: %d paid deployment(s) stand ahead of a free one on a lane the "
               "policy says paid may only fall back onto" % len(offences))
@@ -6076,6 +6998,7 @@ def main():
     # model) or of a hand-written alias are taken out first, with a line saying so; anything still standing
     # in a lane THIS run planned means a pass above put it there, and that write is refused.
     stray = last_chance_violations(cfg, pol)
+    scrub_retired = set()           # hand-written aliases the scrub empties on purpose: the store's guard is told
     if stray:
         replanned = set(plan)
         mine = [row for row in stray if LAST_CHANCE.base_lane(row[0]) in replanned]
@@ -6089,6 +7012,7 @@ def main():
             # A lane whose every row was a marked provider's would vanish with them: that is an outage, so
             # it is a refusal too (the same rule as the emptied-lane guard above).
             served_now = {str(e.get("model_name")) for e in (cfg.get("model_list") or [])}
+            scrub_retired = {n for n in served_before if n not in served_now and n not in lanes}
             vanished_lanes = sorted(n for n in lanes if n in served_before and n not in served_now
                                     and n != LAST_CHANCE_LANE)
             if vanished_lanes:
@@ -6133,20 +7057,26 @@ def main():
         return 0
 
     backup = CONFIG + ".bak-plan"
-    with open(backup, "w", encoding="utf-8") as fh:
-        yaml.safe_dump(before, fh, allow_unicode=True, sort_keys=False)
-    # One step, not a truncate-and-stream: the proxy re-reads this file on a timer and deletes the
-    # deployments a partial read does not mention.
     if "stash" in STEPPED_OFF_WRITE:
         write_stepped_off(STEPPED_OFF_WRITE["stash"])
         print("Wrote %s (%d subscription(s) set aside)" % (STEPPED_OFF, len(STEPPED_OFF_WRITE["stash"])))
-    install_atomically(CONFIG, text)
+    # The planner decides lane order, so it is the one writer the order check does not apply to; the
+    # checks above are this run's own. Atomic install, backup and parse check are the store's.
+    gateway_store.write_config(cfg, "model-plan", path=CONFIG, before=before, lanes=lanes - {LAST_CHANCE_LANE},
+                       preserve_order=False, backup=".bak-plan", retire={LAST_CHANCE_LANE, LEAD_LANE} | scrub_retired)
     print("Wrote %s in one step (a copy of the previous one: %s)" % (CONFIG, backup))
+    write_head_hold({lane: HEAD_HOLD_NEXT.get(lane) or {"challenger": None, "beaten": 0} for lane in plan})
+    write_answer_seen(models, pol)
+    write_plan_membership(plan_membership(
+        cfg, lanes | {LEAD_LANE, LAST_CHANCE_LANE},
+        have | set(pol.get("enabled") or []) | paid_providers | set(lead_baskets(pol)) | set(last_chance_baskets(pol)),
+        {"paused": on_pause, "failing": broken_providers, "enabled": enabled, "spent": quota_spent,
+         "scarce": scarce, "members": lead_names | lc_names, "pooled": pooled, "plan": plan,
+         "tiers": list(ordered_tiers), "pol": pol}))
     # The planner writes the config, so it is the one caller that always has a change to apply -
     # but it also rewrites an identical file on every timer, and that restarted the proxy for
     # nothing. The hash in `litellm-reload` decides.
-    r = subprocess.run(["/usr/local/bin/litellm-reload", "--why", "model-plan"],
-                       capture_output=True, text=True, timeout=900)
+    r = gateway_store.reload_gateway("model-plan")
     print("Proxy restart:", "ok" if r.returncode == 0 else r.stderr[:200])
     return 0
 
diff --git a/devtools-stacks/litellm/plan_limits.py b/devtools-stacks/litellm/plan_limits.py
index bfa82376..283b326a 100644
--- a/devtools-stacks/litellm/plan_limits.py
+++ b/devtools-stacks/litellm/plan_limits.py
@@ -14,9 +14,17 @@ Pure rules over a dict (`load` / `save` are the only I/O); the key is only ever
 """
 import json
 import os
+import sys
 import time
 
-FILE = os.environ.get("QUOTA_GATE_LIMITS_FILE", "/etc/litellm/model-limits.json")
+for _base in (os.path.dirname(os.path.abspath(__file__)), "/etc/litellm"):
+    if os.path.isfile(os.path.join(_base, "gateway_store.py")):
+        if _base not in sys.path:
+            sys.path.insert(0, _base)
+        break
+import gateway_store as gs                                      # noqa: E402  (the one door to the file: read, lock, atomic write)
+
+FILE = gs.store_path("model-limits")
 RECHECK = 30 * 86400.0       # a monthly re-check: older rows are not believed
 REFRESH = 86400.0            # an unchanged limit is re-stamped at most this often (a 429 storm must not rewrite the file)
 KEYLESS = "-"                # the key name of a provider with no key variable (an account login)
@@ -24,32 +32,37 @@ PER_DAY_OF_PER_MINUTE = 1440
 
 
 def load(path=None):
-    """The store at `path`, or a fresh one when it is absent or not what it should be."""
-    try:
-        with open(path or FILE, encoding="utf-8") as handle:
-            data = json.load(handle)
-        if isinstance(data, dict) and isinstance(data.get("models"), dict):
-            data.setdefault("plans", {})
-            return data
-    except Exception:                                           # noqa: BLE001 - no file, nothing learned
-        pass
+    """The store at `path`, or a fresh one when it is absent (a corrupt file is kept aside and said by the gateway store) or not what it should be."""
+    data = gs.read_json(path or FILE, None)
+    if isinstance(data, dict) and isinstance(data.get("models"), dict):
+        data.setdefault("plans", {})
+        return data
     return {"version": 1, "plans": {}, "models": {}}
 
 
 def save(store, path=None):
-    """Atomic; True when written. A refusal to write (read-only host) loses nothing that a next 429 or probe cannot say again."""
-    path = path or FILE
+    """Atomic; True when written. A refusal to write (read-only host) loses nothing that a next 429 or probe cannot say again.
+    A caller that read first goes through `update`, which holds the file's lock across the read and this write."""
     try:
-        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
-        temporary = "%s.tmp.%d" % (path, os.getpid())
-        with open(temporary, "w", encoding="utf-8") as handle:
-            json.dump(store, handle, indent=1, sort_keys=True)
-        os.replace(temporary, path)
+        gs.write_json(path or FILE, store)
         return True
     except Exception:                                           # noqa: BLE001
         return False
 
 
+def update(mutate, path=None):
+    """Read the store, let `mutate(store)` change it (it returns true when it did), and write it - all under the file's lock, so the
+    proxy (a 429 teaches a limit), `model-plan` (a refusal verdict), the copilot probe and the tool probe never lose each other's
+    rows. True when written; False when nothing changed or the file could not be locked or written."""
+    path = path or FILE
+    try:
+        with gs.file_lock(path, 5.0):
+            data = load(path)
+            return bool(mutate(data)) and save(data, path)
+    except OSError:
+        return False
+
+
 def _tail(model):
     return str(model or "").rsplit("/", 1)[-1]
 
@@ -181,3 +194,42 @@ def plan(store, key, name, period=None):
         store["models"] = {k: row for k, row in store["models"].items() if row.get("key") != key}
         state = store["plans"][key] = {"plan": name, "period": period, "probes": 0}
     return state
+
+
+# A local runtime can refuse a model with nothing wrong in the model: the machine has not the memory to load it (or to load it at the window the
+# gateway asks). The runtime's own answer is an error the router counts as a broken endpoint, and the log shows a model that has not answered once.
+# `served` turns that evidence into the verdict the plan gives a model it will not serve (`usable` False), but a held one: memory comes back,
+# so the verdict lasts REFUSAL_HOLD, and after it the model is placed again until it has failed MORE than it had when it was refused.
+REFUSAL_HOLD = 3600.0        # a refused local model is not placed for this long, then asked again
+REFUSAL_MIN = 5              # failures with no answer at all that count as evidence
+
+
+def served(store, key, model, provider, ok, broken, now, why="", hold=REFUSAL_HOLD, minimum=REFUSAL_MIN):
+    """Decide from the log's own counts whether `model` is being served: `ok` answers and `broken` endpoint failures in the log's window.
+    Returns (refused, changed): `refused` True while the model must not be placed; `changed` True when the store was edited. A model
+    that has answered, or failed fewer than `minimum` times, is served (a verdict this function wrote is lifted). Pure over the dict."""
+    name = "%s|%s" % (key, model)
+    row = (store.get("models") or {}).get(name)
+
+    def lift(found):
+        if found.get("usable") is False and not found.get("limits"):
+            found.pop("usable")
+    if ok or broken < minimum:
+        if row is None or not any(k.startswith("refused_") for k in row):
+            return False, False
+        for k in [k for k in row if k.startswith("refused_")]:
+            row.pop(k)
+        lift(row)
+        return False, True
+    row = store["models"].setdefault(name, {"key": key, "model": model})
+    if now < float(row.get("refused_until") or 0):
+        return True, False
+    if "refused_broken" in row and broken <= int(row["refused_broken"]):
+        # the hold is over and nothing new has failed since: place it again, and let the next failures speak
+        changed = row.pop("refused_until", None) is not None or row.get("usable") is False
+        lift(row)
+        return False, changed
+    row.update(usable=False, at=round(now, 1), refused_until=round(now + hold, 1), refused_broken=int(broken), refused_why=str(why)[:200])
+    if provider:
+        row["provider"] = provider
+    return True, True
diff --git a/devtools-stacks/litellm/provider-state b/devtools-stacks/litellm/provider-state
index 23e35aa1..2959e6b8 100755
--- a/devtools-stacks/litellm/provider-state
+++ b/devtools-stacks/litellm/provider-state
@@ -37,6 +37,19 @@ for _base in (os.path.dirname(os.path.abspath(__file__)), "/usr/local/lib/free-l
         sys.path.insert(0, _base)
         break
 import provider_map                                                # noqa: E402
+import quota_state                                                 # noqa: E402
+import gateway_store                                               # noqa: E402  (the one door to the JSON stores)
+sys.path.append("/usr/local/lib/free-llm")
+import tool_probe                                                  # noqa: E402  (the probe-spend ledger and the bench store have one owner)
+import lane_policy                                                 # noqa: E402
+try:
+    import quota_gate                                              # noqa: E402  (the ONE derivation of "spent until a reset": quota-state, a 402, a pause)
+except Exception:                                                  # noqa: BLE001 - without it only the quota state's own windows say a provider is spent
+    quota_gate = None
+try:
+    import free_tier                                               # noqa: E402  (a free tier behind a card or a top-up: which models, which limits)
+except Exception:                                                  # noqa: BLE001 - without it a probe asks with the catalogue's first model
+    free_tier = None
 
 # One identity for every outbound request in this process. `urllib` otherwise announces
 # `Python-urllib/3.x`, which a CDN in front of a provider's API answers with 403 - Cerebras did, with a key
@@ -52,18 +65,11 @@ _install_user_agent()
 REGISTRY = os.environ.get("PROVIDER_REGISTRY", "/etc/litellm/providers-registry.json")
 POLICY = "/etc/litellm/providers.yaml"
 ENV_FILE = "/etc/litellm/.env"
-CATALOGUE = "/etc/litellm/model-catalog.json"
-OUT = "/etc/litellm/providers-state.json"
-# rig-model-90: this probe answers "is the provider itself reachable", direct - the same reason
-# `model-probe` gives for staying off LiteLLM (a chain would measure the chain, not the provider). But a
-# direct call still spends a real, account-level quota, and `model-daily-cap`'s cap check reads only
-# `LiteLLM_SpendLogs`, which a call that never touched the gateway cannot appear in. Measured 2026-09-14:
-# a `check-now` press probed llm7 with its catalogue's first model while `calls == 0` for the day, spent
-# real tokens against llm7's shared daily quota, and the next real request got the provider's own
-# "HTTP 429 - Daily token quota exceeded. Retry after 7715 seconds" with nothing in our own counters to
-# explain it. This ledger is the fix: record what a direct probe actually spent, so `model-daily-cap` can
-# add it to the SpendLogs total instead of staying blind to it.
-PROBE_LEDGER = "/etc/litellm/probe-spend.json"
+CATALOGUE = gateway_store.store_path("model-catalog")
+OUT = gateway_store.store_path("providers-state")
+# rig-model-90: this probe answers "is the provider itself reachable", direct - a direct call spends a real, account-level quota that
+# `model-daily-cap`'s cap check cannot see (measured 2026-09-14, llm7). What a direct probe spent goes to the ledger through
+# `tool_probe.record_probe_spend` - the one writer.
 
 
 def say(text):
@@ -71,41 +77,6 @@ def say(text):
     sys.stdout.flush()
 
 
-def record_probe_spend(provider, tokens):
-    """Add today's direct-probe tokens for `provider` to the shared ledger `model-daily-cap` reads.
-
-    Best-effort and silent on failure: a health-check probe must not fail its own job because a ledger
-    file could not be written. Keyed by UTC day, the same clock `model-daily-cap`'s own SpendLogs query
-    uses, so the two totals line up without either script needing to know the other's format.
-    """
-    if not tokens:
-        return
-    today = time.strftime("%Y-%m-%d", time.gmtime())
-    try:
-        with io.open(PROBE_LEDGER, "a+", encoding="utf-8") as handle:
-            try:
-                import fcntl
-                fcntl.flock(handle, fcntl.LOCK_EX)
-            except Exception:                                     # noqa: BLE001 - no flock, still best-effort
-                pass
-            handle.seek(0)
-            raw = handle.read()
-            try:
-                data = json.loads(raw) if raw.strip() else {}
-            except ValueError:
-                data = {}
-            if data.get("date") != today:
-                data = {"date": today, "providers": {}}
-            row = data.setdefault("providers", {}).setdefault(provider, {"tokens": 0, "requests": 0})
-            row["tokens"] += int(tokens)
-            row["requests"] += 1
-            handle.seek(0)
-            handle.truncate()
-            handle.write(json.dumps(data, ensure_ascii=False, indent=1))
-    except OSError:
-        pass
-
-
 def env_present():
     """Which variables have a non-empty value. Names only - a value never leaves this host."""
     out = set()
@@ -124,7 +95,7 @@ def env_present():
 def paid_map():
     try:
         import yaml
-        data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
+        data = lane_policy.normalise(yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {})
         return {name: bool(on) for name, on in (data.get("paid") or {}).items()}
     except Exception:                                             # noqa: BLE001
         return {}
@@ -140,8 +111,8 @@ def tools_by_basket():
                 sys.path.insert(0, base)
         import capability_carry
         import plan_limits
-        catalogue = json.load(io.open(CATALOGUE, encoding="utf-8"))
-        bench = capability_carry.bench_verdict(json.load(io.open("/etc/litellm/bench-big.json", encoding="utf-8")))
+        catalogue = gateway_store.read_json(CATALOGUE, {})
+        bench = capability_carry.bench_verdict(tool_probe.load_store())
     except Exception:                                             # noqa: BLE001
         return {}
     limits, now, out = plan_limits.load(), time.time(), {}
@@ -152,33 +123,38 @@ def tools_by_basket():
     return out
 
 
-def copilot_quota():
-    """The signed-in Copilot account's plan and what the rig may spend of it, for the card (`quota` on the
-    row): `copilot_quota.summary()` - the account's own token, never a figure written down here. None when the
-    reader is not installed or there is no token. Public fields only."""
+def spent_providers(now):
+    """`{provider: (until, why, free_only)}` - every provider the gateway holds out until a known reset, from the quota gate's own
+    derivation (a spent window in quota-state.json, an allowance a 402 says is spent, a pause in the policy). One reading for the card
+    and for the gate, so the card cannot call a provider failing for what the gate calls a spent allowance. `{}` without the module."""
     try:
-        import importlib
-        for base in ("/etc/litellm", os.path.dirname(os.path.abspath(__file__))):
-            if base not in sys.path:
-                sys.path.insert(0, base)
-        module = importlib.import_module("copilot_quota")
-        import yaml
-        policy = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
-        answer = module.summary(policy, persist=True)
-    except Exception:                                             # noqa: BLE001 - the card shows no quota
-        return None
-    if not answer:
+        return quota_gate.spent_now(now) if quota_gate is not None else {}
+    except Exception:                                             # noqa: BLE001 - no reading, no verdict
+        return {}
+
+
+def quota_of(item, rows, now, spent=None):
+    """The `quota` object of a provider's row, for the card: what `quota-watch` last read for its basket
+    (`quota-state.json`), the same shape for every provider; `spent` / `spent_until` / `spent_why` say whether the allowance is used
+    up until a known reset, from `spent_providers` (the quota gate's derivation: it covers a provider with no windows of its own, one a
+    402 says is spent). None when neither the state nor the gate knows the provider. Public fields only."""
+    basket = item.get("allowance") or item["id"]
+    row = (rows or {}).get(basket) or {}
+    gate = (spent or {}).get(quota_gate._name(basket)) if quota_gate is not None else None
+    if not row and not gate:
         return None
-    keep = ("sku", "source", "total", "left", "reserve", "usable", "per_day", "days_left", "reset", "spent",
-            "spent_until", "spent_why", "used_today", "day_budget")
-    return {key: answer.get(key) for key in keep}
+    threshold = (((item.get("adapter") or {}).get("quota") or {}).get("scarce_monthly"))
+    hit = quota_state.spent(row, now) if row else None
+    hit = gate or hit
+    keep = ("kind", "unit", "percent", "left", "limit", "reset", "status", "free_only", "estimated", "day_used", "day_budget", "used", "source", "source_why", "unpriced_calls")
+    return {"billing": row.get("billing"), "scarce": quota_state.is_scarce(row, threshold, now) if row else False,
+            "spent": bool(hit), "spent_until": hit[0] if hit else None, "spent_why": hit[1] if hit else "",
+            "per_day": quota_state.per_day(row) if row else None, "plan": row.get("plan"), "read_at": row.get("read_at"),
+            "windows": [{key: window.get(key) for key in keep} for window in quota_state.windows_of(row)]}
 
 
 def catalogue_counts():
-    try:
-        data = json.load(io.open(CATALOGUE, encoding="utf-8"))
-    except Exception:                                             # noqa: BLE001
-        return {}
+    data = gateway_store.read_json(CATALOGUE, {})
     return {basket: len(items) for basket, items in (data.get("models") or {}).items()
             if isinstance(items, list)}
 
@@ -230,9 +206,15 @@ def spend_today():
     if not match:
         return {}, "no spend log configured"
     user, password, host, port, database = match.groups()
-    query = ("select model, status, count(*), max(coalesce(cast(metadata as text), '')) "
+    # The fourth column is a window of text around a 402 (when the group has one), so the card can say WHAT the provider asked for;
+    # `|` separates the fields, so it is replaced inside that column. The last column (the whole text) is rejoined on read.
+    sample = "replace(cast(metadata as text), '|', ' ')"
+    query = ("select model, status, count(*), "
+             "max(case when cast(metadata as text) ~ '(^|[^0-9])402([^0-9]|$)' "
+             "then substr(%s, greatest(1, position('402' in %s) - 300), 900) end), "
+             "max(coalesce(cast(metadata as text), '')) "
              "from \"LiteLLM_SpendLogs\" where \"startTime\" >= date_trunc('day', (now() at time zone 'UTC')) "
-             "group by 1, 2;")
+             "group by 1, 2;" % (sample, sample))
     result = subprocess.run(["psql", "-h", host, "-p", port or "5432", "-U", user, "-d", database,
                              "-tAc", query], capture_output=True, text=True,
                             env={"PGPASSWORD": password, "PATH": "/usr/bin:/bin"}, timeout=180)
@@ -247,7 +229,8 @@ def spend_today():
         if len(parts) < 3:
             continue
         route, status, count = parts[0].strip(), parts[1].strip(), parts[2].strip()
-        detail = parts[3].strip() if len(parts) > 3 else ""
+        sample = parts[3].strip() if len(parts) > 4 else ""
+        detail = "|".join(parts[4:]).strip() if len(parts) > 4 else (parts[3].strip() if len(parts) > 3 else "")
         # The config first: it is the only place that says which endpoint a route points at. The head of
         # the model name is the fallback, and it is wrong for every OpenAI-compatible provider.
         bucket = by_route.get(route)
@@ -265,6 +248,8 @@ def spend_today():
         row["calls"] += number
         if status != "success":
             row["failed"] += number
+            if sample and not row.get("error_text"):
+                row["error_text"] = " ".join(sample.split())[:600]
             if detail and not row["last_error"]:
                 # The class, not the whole payload: `429`, `402`, `401` is what a reader needs.
                 for code in ("402", "401", "403", "404", "429", "500", "503"):
@@ -276,6 +261,26 @@ def spend_today():
     return out, ""
 
 
+def refusal_402(*texts):
+    """`{"kind", "billing_url", "reason"}` (`quota_gate.classify_402`) when any of the texts carries a 402, else None."""
+    text = " ".join(str(t or "") for t in texts)
+    if quota_gate is None or not re.search(r"(^|[^0-9])402([^0-9]|$)", text):
+        return None
+    return quota_gate.classify_402(text)
+
+
+def needs_owner_text(*texts):
+    found = refusal_402(*texts)
+    return bool(found and found["kind"] == "needs_owner")
+
+
+def tier_first(item, ids):
+    """The catalogue ids with the models a free tier behind a card covers first (see `free_tier.probe_first`)."""
+    if free_tier is None:
+        return ids
+    return free_tier.probe_first(ids, free_tier.spec_of(item))
+
+
 def probe(item, basket, catalogue_ids):
     """One ten-token completion, to turn "waiting" into an answer. Returns (ok, note).
 
@@ -320,15 +325,20 @@ def probe(item, basket, catalogue_ids):
         with urllib.request.urlopen(request, timeout=45) as response:
             answer = json.load(response)
         text = ((answer.get("choices") or [{}])[0].get("message") or {}).get("content")
-        record_probe_spend(basket, (answer.get("usage") or {}).get("total_tokens"))
+        tool_probe.record_probe_spend(basket, (answer.get("usage") or {}).get("total_tokens"))
         return True, ("answered: %s" % str(text)[:40]) if text else "answered with no text"
     except urllib.error.HTTPError as error:
-        detail = ""
+        detail, raw = "", b""
         try:
-            payload = json.load(error)
+            raw = error.read() or b""
+            payload = json.loads(raw.decode("utf-8", "replace"))
             detail = str((payload.get("error") or payload).get("message") or "")[:70]
         except Exception:                                         # noqa: BLE001
             detail = ""
+        if error.code == 402 and raw:
+            # The whole refusal, not 70 characters: what a 402 asks for (a payment method, a billing page) is in its words and its
+            # URL, and the card must say it (`quota_gate.classify_402`).
+            return False, "HTTP 402 - %s" % " ".join(raw.decode("utf-8", "replace").split())[:500]
         return False, ("HTTP %s%s" % (error.code, (" - " + detail) if detail else ""))
     except Exception as error:                                    # noqa: BLE001
         return False, str(error)[:70]
@@ -345,10 +355,7 @@ def env_value(name):
 
 
 def catalogue_ids_for(basket):
-    try:
-        data = json.load(io.open(CATALOGUE, encoding="utf-8"))
-    except Exception:                                             # noqa: BLE001
-        return []
+    data = gateway_store.read_json(CATALOGUE, {})
     items = (data.get("models") or {}).get(basket) or []
     return [str(item.get("id")) for item in items if isinstance(item, dict) and item.get("id")]
 
@@ -454,11 +461,13 @@ def main():
     paid = paid_map()
     counts = catalogue_counts()
     tools = tools_by_basket()
+    quota_rows = quota_state.load()
     spend, spend_note = spend_today()
     if spend_note:
         say("  spend log: %s" % spend_note)
 
     out = {"version": 1, "written": int(time.time()), "providers": {}}
+    spent_now = spent_providers(out["written"])
     for item in registry.get("providers") or []:
         basket = item.get("allowance") or item["id"]
         needs_key = item.get("secret") is not False
@@ -481,6 +490,7 @@ def main():
         calls, failed = int(row.get("calls") or 0), int(row.get("failed") or 0)
 
         note = ""
+        answers = False                    # a real call or a probe has been answered: what a free tier behind a card waits for
         local_state, local_note = local_endpoint_state(item)
         if signin_state:
             # Judged by what the device-code flow answered, the same way a local provider is judged by
@@ -504,22 +514,35 @@ def main():
             if state == "working" and not (row.get("calls") or 0):
                 state = "waiting"
                 note = note + "; nothing has routed here yet"
+            elif state == "working" and failed and failed >= calls:
+                # The port answers, the calls do not: a runtime that refuses every load (no memory for the model) is up and useless.
+                # Measured 2026-10-05: `working`, 18 calls, 18 failed, while the planner kept placing it.
+                state = "failing"
+                note = "%s; but all %d call(s) today failed - the runtime answers and refuses the model" % (note, calls)
         elif not key_present:
             state = "not_added"
         elif calls == 0:
             # Nothing has routed here, so ask once: `waiting` for ever is as unhelpful as `not added`.
-            ok, note = probe(item, basket, catalogue_ids_for(basket))
+            ok, note = probe(item, basket, tier_first(item, catalogue_ids_for(basket)))
             if ok is False:
                 state = "failing"
             elif ok is True:
                 state = "waiting"
+                answers = True
                 note = note or "answered a probe; nothing has routed here yet"
             else:
                 state = "waiting"
         elif failed and failed >= calls:
             state = "failing"
+            if needs_owner_text(row.get("last_error"), row.get("error_text")):
+                # Today's calls all failed with a 402 that asked for the owner (a payment method). The owner may have done it
+                # since: one probe says so, and a real call is not needed to find out.
+                ok, again = probe(item, basket, tier_first(item, catalogue_ids_for(basket)))
+                if ok:
+                    state, note, answers = "working", "answers a probe after today's 402 (%s)" % (again or "ok"), True
         else:
             state = "working"
+            answers = calls > failed
 
         out["providers"][item["id"]] = {
             "basket": basket,
@@ -532,7 +555,16 @@ def main():
             "last_error": row.get("last_error") or (note if state == "failing" else ""),
             "note": note,
             "state": state,
+            "answers": bool(answers),
         }
+        if state == "failing":
+            # What a 402 asks for, for the card: `error_kind` is `needs_owner` (a payment method, a card, an invoice, a billing page:
+            # only the owner can answer it) or `spent` (an allowance that comes back); the URL is the page to go to.
+            fault = refusal_402(row.get("last_error"), row.get("error_text"), note)
+            if fault:
+                out["providers"][item["id"]].update(
+                    error_kind=fault["kind"], billing_url=fault["billing_url"], owner_reason=fault["reason"],
+                    error_text=" ".join(str(row.get("error_text") or note).split())[:400])
         if signin_state:
             # pending|signed-in|no-plan|absent, account and age - never the token. The panel's card reads
             # this straight off `providers-state.json` rather than a new request/result round trip.
@@ -541,10 +573,9 @@ def main():
                 if key in ("state", "account", "age_s", "user_code", "verification_uri",
                           "expires_in", "elapsed_s", "detail")
             }
-        if item.get("discover") == "copilot":
-            quota = copilot_quota()
-            if quota:
-                out["providers"][item["id"]]["quota"] = quota
+        quota = quota_of(item, quota_rows, out["written"], spent_now)
+        if quota:
+            out["providers"][item["id"]]["quota"] = quota
         if tools.get(basket):
             out["providers"][item["id"]]["tools"] = tools[basket]
 
@@ -556,7 +587,7 @@ def main():
 
     if args.print:
         return 0
-    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=1))
+    gateway_store.write_json(OUT, out)
     say("  written: %s" % OUT)
     return 0
 
'''


def split_diff(text):
    """{repo path: [hunk, ...]} where a hunk is [(op, line), ...], from a `git diff`."""
    files, hunks, hunk = {}, None, None
    for line in text.strip("\n").split("\n"):
        if line.startswith("diff --git "):
            hunks, hunk = [], None
            files[line.split(" b/", 1)[1].strip()] = hunks
        elif hunks is None:
            continue
        elif line.startswith("@@"):
            hunk = []
            hunks.append(hunk)
        elif hunk is not None and line == "":
            hunk.append((" ", ""))
        elif hunk is not None and line[:1] in (" ", "-", "+"):
            hunk.append((line[0], line[1:]))
    return files


def find(lines, block):
    n = len(block)
    return [i for i in range(len(lines) - n + 1) if lines[i:i + n] == block]


def sides(hunk):
    return [t for op, t in hunk if op in " -"], [t for op, t in hunk if op in " +"]


def patch_text(src, hunks, path):
    """The patched text; exits on a context that is not found exactly once."""
    lines = src.split("\n")
    for hunk in hunks:
        old, new = sides(hunk)
        where = find(lines, old)
        if len(where) != 1:
            sys.exit("%s: a hunk's context was found %d times (the live file is not origin/main at %s): %r"
                     % (path, len(where), BASE, old[:2]))
        lines[where[0]:where[0] + len(old)] = new
    return "\n".join(lines)


def md5_text(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    return io.open(path, encoding="utf-8", newline="").read()


def write(real, text):
    """Write `text` at `real` in one step, after keeping the FIRST backup of what was there (a new file has none)."""
    os.makedirs(os.path.dirname(real), exist_ok=True)
    tmp = real + ".tmp-" + SLUG
    io.open(tmp, "w", encoding="utf-8", newline="").write(text)
    if os.path.exists(real):
        backup = real + ".bak-" + SLUG
        if not os.path.exists(backup):
            shutil.copy2(real, backup)
        shutil.copymode(real, tmp)
    else:
        os.chmod(tmp, 0o644)
    os.replace(tmp, real)


def hold_the_plan_lock(root):
    """The planner's own lock, held until this process ends: quota_gate is loaded by the proxy and a model-plan run ends with a gateway
    reload, so a reload between two writes of this script would start a half-installed gateway. Exits with nothing written after LOCK_WAIT."""
    import fcntl
    path = root + PLAN_LOCK
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = io.open(path, "w")
    waited = 0.0
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except OSError:
            if waited >= LOCK_WAIT:
                sys.exit("%s is held by a running model-plan (it takes up to 25 minutes): nothing was written; try again" % path)
            if not waited:
                print("waiting for %s (a model-plan run holds it) ..." % path)
            time.sleep(1.0)
            waited += 1.0


def rollback(root, apply):
    for _repo, (live, _before, _after, _py) in sorted(FILES.items()):
        real = root + live
        backup = real + ".bak-" + SLUG
        what = "restore the backup" if os.path.exists(backup) else "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if apply and os.path.exists(backup):
            shutil.copy2(backup, real)
    print(ROLLBACK_STEPS if apply else "\n(nothing was changed: add --apply)")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args()
    root = args.root
    lock = hold_the_plan_lock(root) if (USE_LOCK and args.apply) else None       # noqa: F841 - held until this process ends
    if args.rollback:
        return rollback(root, args.apply)
    hunks = split_diff(DIFF)
    plan, drift = [], []
    for repo, (live, before, after, is_python) in sorted(FILES.items()):
        real = root + live
        if not os.path.exists(real):
            drift.append("%s does not exist - this is not the host this change was written for" % real)
            continue
        text = read(real)
        have = md5_text(text)
        if have == after:
            print("%s: already installed (md5 %s)" % (real, have))
        elif have != before:
            drift.append("%s: md5 %s is neither origin/main at %s (%s) nor the installed file (%s)" % (real, have, BASE, before, after))
        else:
            new = patch_text(text, hunks[repo], real)
            if md5_text(new) != after:
                drift.append("%s: the patch gives md5 %s, not the repo's %s" % (real, md5_text(new), after))
            else:
                if is_python:
                    ast.parse(new)
                plan.append((real, new))
                print("%s: md5 %s = origin/main at %s" % (real, have, BASE))
    if drift:
        for line in drift:
            print("DRIFT " + line)
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    if not plan:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    for real, new in plan:
        if not args.apply:
            print("%s: would be patched" % real)
        else:
            write(real, new)
            print("%s: patched (first backup %s.bak-%s)" % (real, real, SLUG))
    print(STEPS if args.apply else "\n(nothing was written: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
