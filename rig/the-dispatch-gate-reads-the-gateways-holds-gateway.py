#!/usr/bin/env python3
"""The gateway publishes what it holds (LXC 104): quota_gate writes its holds to /run/litellm/holds.json on every change (a refresh each
minute while requests arrive), and `model-cooldowns --json` joins them and the spent providers to the router's config as
usage.json `cooldowns.holds` - per alias, one row per deployment: held / spent, until when. The dispatcher on 109 asks that instead of
a declared day capacity (rig-autodispatch, second script). Only key env var NAMES and model names are written, never a key.
ORDER ON 104: rig/provider-map-s01-s03.py FIRST. This script's quota_gate is origin/main at b525c8b plus the publishing, and it
imports provider_map; the live file must be the one that script installs (the pre-provider_map file is refused with that message).

Patches only the files listed in FILES, each as a unified diff against origin/main at BASE applied by exact context. A file is touched
only when its live md5 is exactly the 'from' md5 (the live file, equal to origin/main at BASE - measured on the gateway (LXC 104) on 2026-10-04); the
'to' md5 means "already installed"; anything else is drift and NOTHING is written. The patched text must come out with the 'to' md5 (the
repo's file) before it is written. A first backup `.bak-dispatch-gate-holds-gateway` is kept beside each file; --rollback restores them.
Writes only with --apply. quota_gate.py is loaded by the proxy, so the write is made under the planner's /run/model-plan.lock (the planner ends with a
gateway reload; a restart between this script's writes would load a half-written module). Nothing is restarted here: the steps are
printed at the end. model-cooldowns is read on every run and needs no reload.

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

SLUG = "dispatch-gate-holds-gateway"
BASE = "b525c8b"
# repo path -> (live path, md5 'from' = the live file now, None for a NEW file, md5 'to' = the repo's file after this change, python?)
FILES = {
    'devtools-stacks/litellm/quota_gate.py': ('/etc/litellm/quota_gate.py', '903ea8b8f3d0a1e34cbe0a53c54262aa', '644fd851b4ebf6af1432b1082e791f5e', True),
    'devtools-stacks/litellm/model-cooldowns': ('/usr/local/bin/model-cooldowns', 'd4f9783993fb407cbabec4619c4e6a93', '7efd803aee223f98e642eadca58e2b6a', True),
}
# live path -> {md5 of a live file that is a known EARLIER state: the message that says what to install first}
PREREQ = {'/etc/litellm/quota_gate.py': {'19314bb7c0da3e167c47a04971ce4db2': "this is the gateway's quota_gate from BEFORE provider_map: install rig/provider-map-s01-s03.py (LXC 104) first - the quota_gate this script installs imports provider_map"}}
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("DISPATCH_HOLDS_LOCK_WAIT", "1700"))   # a model-plan run takes up to 1500 s
USE_LOCK = True

STEPS = """
Installed (under /run/model-plan.lock). Nothing is restarted yet. As root on the gateway:
  1. litellm-reload --why "quota_gate publishes its holds"          # waits for the drain, at most about 64 s
  2. journalctl -u litellm --since "-3min" --no-pager | grep -E "quota_gate|lane_wait: loaded|Traceback|ERROR" | tail
       want: no traceback; the proxy is up;   curl -s -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:4000/health/liveliness   # 200
  3. within a minute of the first request:   cat /run/litellm/holds.json      # {"version": 1, "pid": <the proxy's>, "holds": [...]}
  4. model-cooldowns --json | python3 -c 'import json,sys; h=json.load(sys.stdin)["holds"]; print(h["known"], h["why"], len(h["aliases"]))'
       want: True, empty why, and one entry per alias. "unknown" with "restarted and has not published" = no request since the reload.
  5. python3 -c 'import json; print(json.load(open("/etc/litellm/usage.json"))["cooldowns"]["holds"]["known"])'
       usage.json is rewritten by model-usage-json (its own timer) and carried to the mirror by litellm-usage-push every 15 minutes:
       wait one cycle, or run model-usage-json by hand and `systemctl start litellm-usage-push` where that unit lives.
Only then install the devtools half (109): until the snapshot carries `holds`, the new dispatcher refuses ("the gateway has not said").
Rollback:  python3 this.py --rollback --apply   then the same litellm-reload.
"""
ROLLBACK_STEPS = """
Rolled back. Next, as root on the gateway:  litellm-reload --why "rollback quota_gate holds publishing"
"""

DIFF = r'''diff --git a/devtools-stacks/litellm/model-cooldowns b/devtools-stacks/litellm/model-cooldowns
index 82d4e01a..4625145d 100644
--- a/devtools-stacks/litellm/model-cooldowns
+++ b/devtools-stacks/litellm/model-cooldowns
@@ -36,6 +36,12 @@ import subprocess
 import sys
 import time
 
+for _base in (os.path.dirname(os.path.abspath(__file__)), "/usr/local/lib/free-llm", "/etc/litellm"):
+    if os.path.isfile(os.path.join(_base, "gateway_store.py")):
+        sys.path.insert(0, _base)
+        break
+import gateway_store                                               # noqa: E402  (the one door to every JSON store)
+
 SNAPSHOT = os.environ.get("RIG_COOLDOWN_SNAPSHOT", "/run/litellm/cooldowns.json")
 CONFIG = "/etc/litellm/config.yaml"
 
@@ -88,16 +94,66 @@ def chains():
     return out, resolved
 
 
+def quota_gate_module():
+    """quota_gate.py beside the live config (/etc/litellm), else beside this script (a checkout); None when neither loads."""
+    import importlib.util
+    for base in ("/etc/litellm", os.path.dirname(os.path.abspath(__file__))):
+        path = os.path.join(base, "quota_gate.py")
+        if os.path.isfile(path):
+            try:
+                spec = importlib.util.spec_from_file_location("quota_gate_for_cooldowns", path)
+                module = importlib.util.module_from_spec(spec)
+                spec.loader.exec_module(module)
+                return module
+            except Exception:                                         # noqa: BLE001
+                return None
+    return None
+
+
+def read_holds(now=None):
+    """`{"known", "why", "checked", "aliases": {alias: [{model, provider, until, why, kind}]}}`: which deployment of which
+    alias the gateway holds (a 429 it was told to wait out) or has spent (a provider out until its reset), until when.
+
+    The holds live in the proxy's memory; `quota_gate.publish_holds` writes them to a file the proxy's pid stamps, and
+    `quota_gate.deployment_links` joins them to the router's config. Unknown (not "nothing held") when the file is missing,
+    was written by a pid that is no longer the proxy (it restarted and has not published yet), or the config cannot be read.
+    Spent providers come from the credits and quota files, which need no proxy."""
+    now = time.time() if now is None else now
+    result = {"known": False, "why": "", "checked": int(now), "aliases": {}}
+    gate = quota_gate_module()
+    if gate is None:
+        result["why"] = "quota_gate.py cannot be loaded, so the holds cannot be joined to the config"
+        return result
+    data = gateway_store.read_json(gate.HOLDS_FILE)
+    if not isinstance(data, dict):
+        result["why"] = "no holds file at %s - the loaded quota_gate does not publish yet, or the proxy has not run a request since it started" % gate.HOLDS_FILE
+        return result
+    alive = proxy_pids()
+    if data.get("pid") not in alive:
+        result["why"] = "the holds file was written by pid %s, the proxy is now %s - it restarted and has not published yet" % (
+            data.get("pid"), ",".join(str(p) for p in sorted(alive)) or "not running")
+        return result
+    try:
+        import yaml
+        model_list = (yaml.safe_load(io.open(CONFIG, encoding="utf-8")) or {}).get("model_list") or []
+        result["aliases"] = gate.deployment_links(model_list, now, data.get("holds") or [])
+    except Exception as error:                                        # noqa: BLE001
+        result["why"] = "the config %s could not be read (%s)" % (CONFIG, str(error)[:80])
+        return result
+    result["known"] = True
+    result["written"] = data.get("written")
+    return result
+
+
 def read():
     now = time.time()
     result = {"source": "the router's own cooldown list, published by cooldown_bound.py", "known": False,
               "why": "", "checked": int(now), "deployments": [], "lanes_out": {}, "chains_out": {},
               "clamped_recent": []}
-    try:
-        data = json.load(io.open(SNAPSHOT, encoding="utf-8"))
-    except (OSError, ValueError) as error:
-        result["why"] = ("no snapshot at %s (%s) - cooldown_bound is not loaded in the proxy, so a "
-                         "cooldown cannot be seen" % (SNAPSHOT, str(error)[:80]))
+    data = gateway_store.read_json(SNAPSHOT)
+    if not isinstance(data, dict):
+        result["why"] = ("no snapshot at %s - cooldown_bound is not loaded in the proxy, so a "
+                         "cooldown cannot be seen" % SNAPSHOT)
         return result
     result.update({"pid": data.get("pid"), "written": data.get("written"), "ceiling": data.get("ceiling")})
     alive = proxy_pids()
@@ -166,6 +222,7 @@ def main():
     parser.add_argument("--json", action="store_true", help="machine-readable, for usage.json and rig-health")
     args = parser.parse_args()
     result = read()
+    result["holds"] = read_holds()
     if args.json:
         print(json.dumps(result, ensure_ascii=False, indent=1))
         return 0 if result["known"] else 1
@@ -188,6 +245,14 @@ def main():
     for name, lane in sorted(result["lanes_out"].items()):
         print("  lane %s: every deployment is cooled (%d of %d), back in %s"
               % (name, lane["cooled"], lane["of"], seconds(lane["back_in"])))
+    holds = result["holds"]
+    if not holds["known"]:
+        print("  holds and spent providers: unknown - %s" % holds["why"])
+    for alias, rows in sorted(holds["aliases"].items()):
+        for row in rows:
+            if row["until"] > time.time():
+                print("  %-22s %-34s %s until %s (%s)" % (alias[:22], row["model"][:34], row["kind"],
+                      time.strftime("%m-%d %H:%M UTC", time.gmtime(row["until"])), row["why"][:60]))
     for alias, chain in sorted(result["chains_out"].items()):
         print("  CHAIN OUT %s: head and all %d links cooled or missing (cooled: %s), back in %s - a call on it "
               "answers `No deployments available`" % (alias, chain["links"] - 1, ", ".join(chain["cooled"]),
diff --git a/devtools-stacks/litellm/quota_gate.py b/devtools-stacks/litellm/quota_gate.py
index c51e5627..29c36327 100644
--- a/devtools-stacks/litellm/quota_gate.py
+++ b/devtools-stacks/litellm/quota_gate.py
@@ -2,31 +2,30 @@
 """A provider whose daily allowance is known to be spent is not asked until its clock resets
 (rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment, item 2).
 
-Measured on the gateway 2026-10-04: the OpenRouter `:free` band was spent (openrouter-credits.json
-`free_left` 0 of 1000, reset at 00:00 UTC) and the gateway still sent 2831 requests there in 30 minutes,
-each answered with a 429 - a round-trip per request for an answer the account's own file had already given.
+Measured on the gateway 2026-10-04: the OpenRouter `:free` band was spent (0 of 1000 left, reset at 00:00 UTC)
+and the gateway still sent 2831 requests there in 30 minutes, each answered with a 429 - a round-trip per
+request for an answer the account's own reading had already given.
 
 This is a `CustomLogger.async_filter_deployments` hook: the router asks it for the candidate list of the
 requested group and it returns the list without the deployments of every provider that is spent. A request
 therefore never opens a spent provider; the router moves to the next link at once.
 
 A provider is spent when, and only until its own reset:
-  * openrouter - `openrouter-credits.json` `free_left` <= 0 until `free_reset` (epoch seconds). Only the
-    `:free` deployments (`openrouter/free`, `...:free`): a priced model draws on the credit balance instead.
-  * cloudflare - `cloudflare-credits.json` `left` below 10% of `limit` until `reset`.
+  * any basket with a spent window in `quota-state.json` (the one file `quota-watch` writes from every provider's
+    `adapter.quota`; `quota_state.spent_all`): the provider's own status says so, the used share reached the
+    window's stop, what is left is down to its floor, or the watcher derived a hold. Out until the window's own
+    reset. A window marked `free_only` (OpenRouter's `:free` band) takes out the free deployments only: a priced
+    model draws on the credit balance instead.
   * a provider in `providers.yaml` `paused:` with a `retry_after` date (a Mistral quota 402, the OpenRouter
     band): out until 00:00 UTC of that date, the moment `model-plan` itself stops treating it as paused.
     A `-free` basket (`openrouter-free`) applies to the free deployments of its provider only.
 
-  * github_copilot - `copilot_quota.summary()`: the requests its token says are left this month are down to
-    the owner's reserve (out until the plan's reset date), or today's share of the rest is used (out until
-    00:00 UTC). The figure is read from the account's token, never written down.
   * a provider whose `providers-state.json` row is failing with HTTP 402 - a spent allowance (a Mistral
     month), not a ban (rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider): out until its
     return time (`quota_402`), unless `quota-replan` has since seen it answer. Only a 402 that is still there
     after the return time is permanent (`permanent` in quota-replan.json); `model-plan` reads the same facts.
   * openrouter, learned from the 429 itself: a body naming `free-models-per-day` says the band is spent now,
-    whatever the credits file (refreshed every 15 minutes) still claims; out until the reset header, or the next
+    whatever the quota state (refreshed every few minutes) still claims; out until the reset header, or the next
     00:00 UTC. Held in memory only - a restart forgets it, which fails open.
 
   * a MODEL after any 429 from it, whatever the provider (NIM: measured 2026-10-04, `glm-5.3` failed 43 of 48 attempts
@@ -35,10 +34,17 @@ A provider is spent when, and only until its own reset:
     NAME, upstream model), never the provider: a provider-wide limit is the paths above (a spent band, a 402). When the
     429 says when its limit lifts, that is the hold (`hold_hint`): Gemini's `retryDelay` (a per-minute quota, capped at
     15 min; a per-day one, `PerDay` in its quotaId, until the reset the body gives, else the next midnight Pacific),
-    OpenRouter's `X-RateLimit-Reset`, a `Retry-After` header. In memory only - a restart forgets it, which fails open.
-    `lane_wait` reads it
+    OpenRouter's `X-RateLimit-Reset`, a `Retry-After` header. In memory only - a restart forgets it, which fails open -
+    but every change (and a refresh each minute while requests arrive) is also written to /run/litellm/holds.json by
+    `publish_holds`, for the scripts outside the proxy: `model-cooldowns --json` joins it to the router's config
+    (`deployment_links`: which deployment of which lane is held or spent, until when), `model-usage-json` carries it
+    to the dispatcher (usage.json `cooldowns.holds`). `lane_wait` reads it
     through `spent_now` / `provider_of` / `keep` like any other spent provider, so a lane whose every link is held waits
     for the earliest hold end. One journal line per hold change (`quota_gate: hold ...`, counted by `llm-stats --stall`).
+  * what the 429 says the limit IS: `limits_from_429` reads the figure a body or header names (Google's `quotaValue`, a
+    `Limit N` sentence, `X-RateLimit-Limit`) and `plan_limits` keeps it per (key env var NAME, model, unit, window) in ONE
+    file (model-limits.json, carried to the panel host by litellm-usage-push). `model-plan` plans by it; a per-day 0 means the
+    model is not on this plan. One journal line per change (`quota_gate: limit learned ...`).
 
 Fails open. A file that is missing, unreadable or not what it should be gives no verdict, and a hook that
 raises returns the list it was given: the gate may only ever remove a deployment on positive evidence.
@@ -61,6 +67,15 @@ for _base in (os.path.dirname(os.path.abspath(__file__)), "/etc/litellm"):
         sys.path.insert(0, _base)
         break
 import provider_map                                                # noqa: E402  (loud when the registry cannot be read)
+import gateway_store                                               # noqa: E402  (the one door to every JSON store: read, lock, atomic write)
+try:
+    import plan_limits                                            # noqa: E402  (the learned limits: no module, no learning)
+except ImportError:                                               # pragma: no cover - the proxy has it beside this file
+    plan_limits = None
+try:
+    import quota_state                                            # noqa: E402  (the one quota state: no module, no verdict)
+except ImportError:                                               # pragma: no cover - the proxy has it beside this file
+    quota_state = None
 
 provider_map.load()      # at start-up: a wrong basket spends the wrong allowance, so no registry is an error, not a fallback
 
@@ -71,17 +86,16 @@ except Exception:                                           # noqa: BLE001 - tes
         pass
 
 ETC = os.environ.get("QUOTA_GATE_DIR", "/etc/litellm")
-OPENROUTER_FILE = os.path.join(ETC, "openrouter-credits.json")
-CLOUDFLARE_FILE = os.path.join(ETC, "cloudflare-credits.json")
+QUOTA_FILE = gateway_store.store_path("quota-state", directory=ETC)          # written by quota-watch: every provider's allowance
 POLICY_FILE = os.environ.get("LITELLM_POLICY", os.path.join(ETC, "providers.yaml"))
-PROVIDER_STATE_FILE = os.path.join(ETC, "providers-state.json")
-STATE_FILE = os.path.join(ETC, "quota-replan.json")       # written by quota-replan: permanent / cleared / checked
-CLOUDFLARE_FLOOR = 0.10
+PROVIDER_STATE_FILE = gateway_store.store_path("providers-state", directory=ETC)
+STATE_FILE = gateway_store.store_path("quota-replan", directory=ETC)       # written by quota-replan: permanent / cleared / checked
 RECHECK_HOURS = 6                      # a 402 whose reset nobody knows is asked again this often
 MONTHLY_RECHECK_HOURS = 24             # a monthly allowance: the billing date is not ours to know, ask daily
 SPENT_DAY_RE = re.compile(r"free-models-per-day", re.I)
 RESET_HEADER_RE = re.compile(r'X-RateLimit-Reset"\s*:\s*"?(\d{10,13})', re.I)
 HTTP_402_RE = re.compile(r"\b402\b")
+BALANCE_RE = re.compile(r"insufficient[ _](balance|credit|funds)|balance (is )?(too low|exhausted|insufficient)|out of credits", re.I)
 READ_EVERY = float(os.environ.get("QUOTA_GATE_READ_EVERY", "20"))   # seconds the answer is reused
 
 # A model is held after a 429 from it (a 429 on one model says nothing about its neighbours; a limit that is account-wide
@@ -93,10 +107,17 @@ HOLD_DAY_MAX = 25 * 3600.0             # a per-day hold lasts until the reset, n
 PACIFIC_FALLBACK = -7 * 3600           # no tz database here: PDT, which ends the hold early, never late
 RETRY_DELAY_RE = re.compile(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"')    # Google's RetryInfo, in seconds
 PER_DAY_RE = re.compile(r"PerDay|per-day", re.I)                         # a Google quotaId, OpenRouter's band
+GOOGLE_QUOTA_RE = re.compile(r'"quotaId"\s*:\s*"([^"]+)"\s*,?\s*(?:"quotaDimensions"\s*:\s*\{[^{}]*\}\s*,?\s*)?(?:"quotaValue"\s*:\s*"?(\d+)"?\s*)?\}')
+ZERO_LIMIT_RE = re.compile(r"metric:\s*\S*?(request|token)\S*,\s*limit:\s*0\b", re.I)   # "... free_tier_requests, limit: 0, model: x"
+WORDS_LIMIT_RE = re.compile(r"(request|token)s?\s+per\s+(day|minute)\b[^:\n]{0,24}:\s*limit\s+(\d+)", re.I)   # "requests per day (RPD): Limit 1000"
+HEADER_LIMIT_RE = re.compile(r'x-ratelimit-limit(?:-(request|token)s?)?"?\s*[:=]\s*"?(\d+)', re.I)   # a header, or one a body carries
+WINDOW_RE = re.compile(r"per[ _-]?(day|minute|min)\b|\b(daily)\b", re.I)
 # litellm loads a callback by file path WITHOUT registering the module, so the gateway has two copies of this file (the
 # callback's, and the one `lane_wait` imports): the holds live in a module both find in sys.modules.
 HOLDS = sys.modules.setdefault("rig_quota_holds", types.ModuleType("rig_quota_holds")).__dict__.setdefault("rows", {})
 HOLD_TAG = "hold "                     # the key of a hold in `spent_now`'s answer starts with this
+PUBLISH_EVERY = 60.0                   # seconds between two refreshes of the holds file while requests arrive (a restart is seen within this)
+HOLDS_FILE = os.environ.get("QUOTA_GATE_HOLDS_FILE", "/run/litellm/holds.json")   # the holds, published for scripts outside the proxy
 _KEY_NAMES = {}                        # key value -> env var name (the value is only a dict key, never printed)
 
 
@@ -113,12 +134,8 @@ def _name(word, default=None):
 
 
 def _json(path):
-    try:
-        with open(path, encoding="utf-8") as handle:
-            data = json.load(handle)
-        return data if isinstance(data, dict) else None
-    except Exception:                                       # noqa: BLE001 - no file, no verdict
-        return None
+    data = gateway_store.read_json(path)                    # no file, no verdict
+    return data if isinstance(data, dict) else None
 
 
 def _number(value):
@@ -171,26 +188,37 @@ def _next_midnight(epoch, zone=None):
     return float((int(epoch) // 86400 + 1) * 86400)
 
 
-def return_time(basket, anchor, now, state=None, openrouter=None, cloudflare=None):
+def quota_rows(quota=None):
+    """{basket: row} of the quota state: the rows given (a test's), else the file; {} without the module or the file."""
+    if quota is not None:
+        return quota
+    return quota_state.load(QUOTA_FILE) if quota_state is not None else {}
+
+
+def quota_row(rows, basket):
+    """The quota-state row that describes `basket` (the basket itself, or its `-free` / base twin), else None."""
+    basket = str(basket)
+    for name in (basket, basket + "-free", basket[:-5] if basket.endswith("-free") else None):
+        if name and name in rows:
+            return rows[name]
+    return None
+
+
+def return_time(basket, anchor, now, state=None, quota=None):
     """`(retry_at, next_check, source)` of a quota 402 first seen at `anchor` (epoch).
 
-    retry_at is when the allowance comes back by the provider's own clock: OpenRouter's `free_reset` and
-    Cloudflare's `reset` from the credits files, a calendar month for a basket whose registry `adapter.reset` says so, else `anchor` plus
+    retry_at is when the allowance comes back by the provider's own clock: the soonest window reset after `anchor` in the
+    basket's quota-state row, a calendar month for a basket whose registry `adapter.reset` says so, else `anchor` plus
     `RECHECK_HOURS` (nobody knows). next_check is when `quota-replan` asks one cheap question: the return
     time, or for a monthly allowance (whose billing date we do not know) at most a day after the last ask.
     """
     state = state or {}
     retry_at, source = None, ""
-    if str(basket).startswith("openrouter"):
-        row = _json(openrouter or OPENROUTER_FILE) or {}
-        reset = _number(row.get("free_reset"))
-        if reset and reset > anchor:
-            retry_at, source = reset, "the :free band resets (openrouter-credits.json)"
-    elif basket == "cloudflare":
-        row = _json(cloudflare or CLOUDFLARE_FILE) or {}
-        reset = _number(row.get("reset"))
-        if reset and reset > anchor:
-            retry_at, source = reset, "the day's allowance resets (cloudflare-credits.json)"
+    row = quota_row(quota_rows(quota), basket)
+    if row and quota_state is not None:
+        resets = [r for r in (_number(w.get("reset")) for w in quota_state.windows_of(row)) if r and r > anchor]
+        if resets:
+            retry_at, source = min(resets), "the allowance resets (quota-state.json)"
     if retry_at is None and _monthly(basket):
         retry_at, source = _month_start_after(anchor), "the monthly allowance renews on the 1st (UTC)"
     if retry_at is None:
@@ -202,13 +230,48 @@ def return_time(basket, anchor, now, state=None, openrouter=None, cloudflare=Non
     return retry_at, next_check, source
 
 
+# rig-model-2026-10-06-a-402-that-asks-for-a-payment-method-is-the-owners-step: a 402 is two different things. "Spent" comes back by
+# the provider's own clock (a month of tokens, a daily budget). "Needs the owner" asks for a payment method, a card, an invoice or
+# a billing page: no clock brings it back, a person does - so it is held until a probe or a real call answers, never read as a
+# ban (`permanent`) and never as an allowance that resets. Classified by the words of the refusal, no provider named.
+OWNER_WORDS_RE = re.compile(
+    r"payment[ _-]?method|(add|attach|enter|provide|link)\s+(a\s+|one\s+|your\s+)?(credit\s+|debit\s+|payment\s+)?(card|payment)|"
+    r"\b(credit|debit)[ _-]?cards?\b|\bcard (is )?(required|needed|on file)|\binvoices?\b|"
+    r"billing[ _-]?(portal|url|page|details|address|information|account|setup)|set up billing|PAYMENT_METHOD", re.I)
+RESET_WORDS_RE = re.compile(r"\bresets?\b|try again|retry after|per[ -](day|month|minute)|monthly|daily|quota (exceeded|reached)|budget (is )?exhausted", re.I)
+BILLING_KEY_URL_RE = re.compile(r'"[A-Za-z_]*(?:billing|portal|payment|invoice|checkout)[A-Za-z_]*"\s*:\s*"(https?://[^"\s]+)"', re.I)
+ANY_URL_RE = re.compile(r"https?://[^\s\"'<>)\]\\,]+")
+BILLING_URL_WORDS = ("billing", "payment", "invoice", "checkout", "portal", "/plans", "subscribe")
+OWNER_RECHECK_HOURS = 1                 # a provider that needs the owner is asked again this often: the owner may have done it
+
+
+def classify_402(text):
+    """`{"kind": "needs_owner" | "spent", "billing_url": str, "reason": str}` for the words of one 402.
+
+    needs_owner: the refusal names a payment method, a card, an invoice or a billing page (or carries a billing URL and says nothing
+    about a reset). Anything else is a spent allowance, as before."""
+    text = str(text or "")
+    found = BILLING_KEY_URL_RE.search(text)
+    url = found.group(1) if found else next(
+        (u.rstrip(".") for u in ANY_URL_RE.findall(text) if any(w in u.lower() for w in BILLING_URL_WORDS)), "")
+    words = OWNER_WORDS_RE.search(text)
+    owner = bool(words) or bool(url and not RESET_WORDS_RE.search(text))
+    reason = ""
+    if owner:
+        flat = text.lower().replace("_", " ")
+        reason = next((label for label, pattern in (("a payment method", r"payment method"), ("a card", r"\bcards?\b"),
+                                                    ("an invoice", r"\binvoices?\b"), ("a billing page", r"billing"))
+                       if re.search(pattern, flat)), "a billing step")
+    return {"kind": "needs_owner" if owner else "spent", "billing_url": url, "reason": reason}
+
+
 def is_permanent(basket, state=None):
     """True once `quota-replan` has seen a 402 stay after the return time: only that one is a ban."""
     state = state if state is not None else (_json(STATE_FILE) or {})
     return bool((state.get("permanent") or {}).get(str(basket)))
 
 
-def quota_402(now=None, pstate=None, state=None, openrouter=None, cloudflare=None):
+def quota_402(now=None, pstate=None, state=None, quota=None):
     """{basket: {"retry_at", "next_check", "source", "anchor", "detail", "provider"}} for each provider that
     `providers-state.json` reports failing with HTTP 402 and whose return time is still ahead.
 
@@ -233,10 +296,27 @@ def quota_402(now=None, pstate=None, state=None, openrouter=None, cloudflare=Non
             continue
         if (_number((state.get("cleared") or {}).get(basket)) or 0) >= anchor:
             continue
-        retry_at, next_check, source = return_time(basket, anchor, now, state, openrouter, cloudflare)
+        info = classify_402("%s %s" % (detail, row.get("error_text") or ""))
+        if row.get("error_kind") in ("needs_owner", "spent"):
+            info["kind"] = row["error_kind"]                # provider-state read the whole body: its reading stands
+        info["billing_url"] = row.get("billing_url") or info["billing_url"]
+        if info["kind"] == "needs_owner":
+            # No clock brings it back: held until a probe answers (`quota-replan` asks every OWNER_RECHECK_HOURS, and a
+            # failing probe moves the next question on), never permanent and never an allowance that resets.
+            asked = _number((state.get("checked") or {}).get(basket)) or anchor
+            next_check = max(asked, anchor) + OWNER_RECHECK_HOURS * 3600
+            if now >= next_check:
+                continue                                     # due: the timer's question, as for a spent allowance
+            out[basket] = {"retry_at": next_check, "next_check": next_check, "anchor": anchor, "kind": "needs_owner",
+                           "source": "the owner has to act: %s" % (info["reason"] or "billing"),
+                           "reason": info["reason"], "billing_url": info["billing_url"],
+                           "detail": " ".join(detail.split())[:120], "provider": _name(basket, str(name))}
+            continue
+        retry_at, next_check, source = return_time(basket, anchor, now, state, quota)
         if now >= retry_at:
             continue
         out[basket] = {"retry_at": retry_at, "next_check": next_check, "source": source, "anchor": anchor,
+                       "kind": "spent", "billing_url": info["billing_url"],
                        "detail": " ".join(detail.split())[:120], "provider": _name(basket, str(name))}
     return out
 
@@ -257,45 +337,41 @@ def learn_429(model, api_base, text, now):
     return "openrouter", until
 
 
-_COPILOT = []
+def learn_balance(params, text, now):
+    """`(provider, until)` when a refusal says the ACCOUNT's balance is spent, else None - any provider, named by its endpoint.
 
+    Measured 2026-10-06: ModelScope answered every model `429 {"message": "insufficient balance"}`. Read as an ordinary 429 it
+    held one model at a time for 4-8 minutes, so after each hold the provider headed five lanes again and every request
+    met it first. A balance is the whole account: the provider leaves the candidate lists, and is asked again after
+    RECHECK_HOURS (nobody says when it refills) - unless the registry describes the allowance's refill clock
+    (`adapter.quota.credits.refill`): then the provider is out until the next refill. Either way it is back earlier on the first
+    reading of its balance that affords a call (`balance_back`)."""
+    if not BALANCE_RE.search(text or ""):
+        return None
+    basket = provider_map.basket_of_params(params or {})
+    if not basket:
+        return None
+    return _name(basket), balance_return(basket, now)
 
-def _copilot():
-    """`copilot_quota` (the one reader of Copilot's quota), loaded once from beside this file or /etc/litellm;
-    None when it is not installed, which leaves Copilot unfiltered (fail open)."""
-    if not _COPILOT:
-        module = None
-        try:
-            import importlib.util
-            for base in (os.path.dirname(os.path.abspath(__file__)), ETC):
-                path = os.path.join(base, "copilot_quota.py")
-                if os.path.isfile(path):
-                    spec = importlib.util.spec_from_file_location("copilot_quota_for_gate", path)
-                    module = importlib.util.module_from_spec(spec)
-                    spec.loader.exec_module(module)
-                    break
-        except Exception:                                   # noqa: BLE001
-            module = None
-        _COPILOT.append(module)
-    return _COPILOT[0]
 
+def balance_return(basket, now):
+    """When a balance refusal's hold ends by the provider's own refill clock, else RECHECK_HOURS from `now`."""
+    if quota_state is not None:
+        quota = provider_map.adapter(basket).get("quota")
+        following = quota_state.refill_bounds(quota_state.credits_conf(quota), now)[1] if isinstance(quota, dict) else None
+        if following and following > now:
+            return following
+    return now + RECHECK_HOURS * 3600
 
-def _copilot_spent(now, policy_path):
-    """`(until epoch, why)` while Copilot's own allowance - what its token says is left, above the owner's
-    reserve, or today's share of it - is used up, else None (rig-model-2026-10-04-github-copilot-last-hope)."""
-    module = _copilot()
-    if module is None:
-        return None
+
+def balance_back(basket, since, quota=None):
+    """True when the provider's balance was read after `since` and affords a call - the first reading above the cheapest call
+    ends a hold that a refusal began (the measured balance outranks the guess)."""
     try:
-        import yaml
-        with open(policy_path, encoding="utf-8") as handle:
-            policy = yaml.safe_load(handle) or {}
-    except Exception:                                       # noqa: BLE001 - no policy: the default reserve
-        policy = {}
-    answer = module.summary(policy, now=now, persist=True)
-    if answer and answer.get("spent"):
-        return answer["spent_until"], "GitHub Copilot: " + answer["spent_why"]
-    return None
+        row = quota_row(quota_rows(quota), basket)
+        return bool(row) and quota_state is not None and quota_state.credits_back(row, since)
+    except Exception:                                       # noqa: BLE001 - no verdict, the hold stands
+        return False
 
 
 def _key_name(value):
@@ -353,6 +429,36 @@ def hold_hint(provider, text, headers, now):
     return None if until is None else min(until, now + HOLD_MAX)
 
 
+def _window_of(text):
+    """`day` or `minute` for the first window a text names (`per-day`, `PerMinute`, `daily`), else None."""
+    found = WINDOW_RE.search(text or "")
+    return None if not found else ("day" if (found.group(2) or found.group(1)).lower() in ("day", "daily") else "minute")
+
+
+def limits_from_429(text, headers=None):
+    """{unit: {window: value}} for every limit a 429 names, else {} - unit `requests` | `tokens`, window `minute` | `day`, value what
+    the provider says the limit IS (0 included: the plan does not give the model). Three shapes, any provider: a QuotaFailure
+    (`quotaId` + `quotaValue`; no value is 0), "<requests|tokens> per <day|minute> ...: Limit N", and an `X-RateLimit-Limit[-requests|-tokens]` header
+    (or one a body carries) whose window the text names. The first figure for a unit and window stands. Headers: lower-case names."""
+    text, headers, out = text or "", headers or {}, {}
+
+    def put(unit, window, value):
+        if window:
+            out.setdefault(unit, {}).setdefault(window, int(value))
+    for quota_id, value in GOOGLE_QUOTA_RE.findall(text):       # a violation closed by `}`; protobuf leaves a value of 0 out
+        put("tokens" if "token" in quota_id.lower() else "requests", "day" if "PerDay" in quota_id else "minute" if "PerMinute" in quota_id else None, value or 0)
+    for unit in ZERO_LIMIT_RE.findall(text):                    # a body cut short loses its details but not its message: a zero is a zero in any window
+        put(unit.lower() + "s", "day", 0)
+    for unit, window, value in WORDS_LIMIT_RE.findall(text):
+        put(unit.lower() + "s", window.lower(), value)
+    named = list(HEADER_LIMIT_RE.findall(text))
+    named += [(name[len("x-ratelimit-limit-"):].rstrip("s"), str(value)) for name, value in headers.items()
+              if name.startswith("x-ratelimit-limit") and str(value).isdigit()]
+    for unit, value in named:
+        put((unit or "request") + "s", _window_of(text), value)
+    return out
+
+
 def hold_on_429(pool, now, until=None):
     """Hold `pool` after a 429 from it; `(length, until)` when the hold changed, None for a 429 that was already in flight
     when the hold began. `until` is what the 429 itself said (`hold_hint`); a hold already as long is left alone. Without
@@ -387,32 +493,68 @@ def holds_now(now):
             for p, row in list(HOLDS.items()) if now < row[0]}
 
 
-def spent_now(now=None, openrouter=None, cloudflare=None, policy=None, pstate=None, state=None):
+def publish_holds(now=None, path=None):
+    """Write the holds still running to HOLDS_FILE (atomically; pid and time inside), so a script outside the proxy -
+    `model-cooldowns --json`, which `model-usage-json` carries to the dispatcher - sees what the router's memory holds.
+    Called when a hold changes and once when the proxy loads (an empty list is an answer: nothing held). Never raises.
+    Only key env var NAMES and upstream model names are written, never a key."""
+    now = time.time() if now is None else now
+    path = path or HOLDS_FILE
+    try:
+        rows = [{"key": pool[0], "model": pool[1], "until": round(row[0], 1), "step": row[1]}
+                for pool, row in sorted(HOLDS.items()) if now < row[0]]
+        gateway_store.write_json(path, {"version": 1, "pid": os.getpid(), "written": round(now, 1), "holds": rows})
+    except Exception:                                       # noqa: BLE001 - publishing is a bonus, the hold itself stands
+        pass
+
+
+def deployment_links(model_list, now=None, holds=None, spent=None):
+    """{alias: [row per deployment, in config order]} - what keeps each deployment of every alias out, from the
+    router's own config (`model_list`: the parsed config.yaml list) and the two things that keep one out: a hold
+    published by the proxy (`holds`: the rows of HOLDS_FILE) and a provider that is spent (`spent`: `spent_now()`).
+    A row is `{"model", "provider", "until", "why", "kind"}`; `until` is 0 and `kind` "" for a deployment nothing
+    holds. Nothing here names a provider: the provider, the pool (key env var NAME, upstream model) and the free route
+    come from the helpers the router's own gate uses."""
+    now = time.time() if now is None else now
+    held = {(row.get("key"), row.get("model")): row for row in (holds or []) if now < (_number(row.get("until")) or 0)}
+    spent = spent if spent is not None else spent_now(now)
+    out = {}
+    for entry in model_list or []:
+        params = (entry or {}).get("litellm_params") or {}
+        provider, free = provider_of({"litellm_params": {"model": params.get("model"), "api_base": params.get("api_base")}})
+        key = str(params.get("api_key") or "")
+        key = key.split("os.environ/", 1)[1] if key.startswith("os.environ/") else "-"
+        pool = pool_of(provider, params.get("model"), key)
+        model = pool[1] if pool else str(params.get("model") or "")
+        row = {"model": model, "provider": provider, "until": 0, "why": "", "kind": ""}
+        hit = spent.get(provider)
+        if hit and (free or not hit[2]):
+            row.update(until=hit[0], why=hit[1], kind="spent")
+        pooled = held.get((key, model))
+        if pooled and pooled["until"] > row["until"]:
+            row.update(until=pooled["until"], why="a 429 held it", kind="held")
+        out.setdefault(str((entry or {}).get("model_name") or ""), []).append(row)
+    return out
+
+
+def spent_now(now=None, quota=None, policy=None, pstate=None, state=None):
     """{provider: (until epoch, why, free_only)} for every provider known to be out until its reset.
 
-    The paths are parameters so a test can point them at a fixture. A reading that cannot be made
-    leaves its provider out of the answer - which is what "fail open" means here.
+    `quota` is `{basket: row}` of the quota state (the file when None); the paths are parameters so a test can point
+    them at a fixture. A reading that cannot be made leaves its provider out of the answer - which is what "fail open" means here.
     """
     now = time.time() if now is None else now
     out = {}
-    row = _json(openrouter or OPENROUTER_FILE)
-    if row:
-        left, reset = _number(row.get("free_left")), _number(row.get("free_reset"))
-        if left is not None and reset is not None and left <= 0 and now < reset:
-            out["openrouter"] = (reset, "the :free band is spent (free_left %d)" % int(left), True)
-    row = _json(cloudflare or CLOUDFLARE_FILE)
-    if row:
-        left, limit, reset = _number(row.get("left")), _number(row.get("limit")), _number(row.get("reset"))
-        if (left is not None and limit and reset is not None and left < CLOUDFLARE_FLOOR * limit
-                and now < reset):
-            out["cloudflare"] = (reset, "under %d%% of the day's allowance is left (%d of %d)"
-                                 % (int(CLOUDFLARE_FLOOR * 100), int(left), int(limit)), False)
     try:
-        hit = _copilot_spent(now, policy or POLICY_FILE)
+        rows = quota_rows(quota)
+        hits = quota_state.spent_all(now, rows) if quota_state is not None else {}
     except Exception:                                       # noqa: BLE001 - no verdict, nothing removed
-        hit = None
-    if hit:
-        out["github_copilot"] = (hit[0], hit[1], False)
+        rows, hits = {}, {}
+    for basket, (until, why, free_only) in hits.items():
+        free_only = bool(free_only) or basket.endswith("-free")
+        provider = _name(basket, basket[:-5] if basket.endswith("-free") else basket)
+        if provider not in out or not free_only:
+            out[provider] = (until, "%s (%s)" % (why, basket), free_only)
     for basket, until in _paused(policy or POLICY_FILE).items():
         if now >= until:
             continue
@@ -421,13 +563,14 @@ def spent_now(now=None, openrouter=None, cloudflare=None, policy=None, pstate=No
         if provider not in out:
             out[provider] = (until, "paused in providers.yaml (%s)" % basket, free_only)
     try:
-        pending = quota_402(now, pstate, state, openrouter, cloudflare)
+        pending = quota_402(now, pstate, state, rows)
     except Exception:                                       # noqa: BLE001 - no verdict, nothing removed
         pending = {}
     for basket, row in pending.items():
         provider = _name(basket, row["provider"])
         if provider not in out:
-            out[provider] = (row["retry_at"], "HTTP 402, an allowance spent (%s)" % row["source"], False)
+            out[provider] = (row["retry_at"], ("HTTP 402, %s (%s)" % (
+                "the owner has to act" if row.get("kind") == "needs_owner" else "an allowance spent", row["source"])), False)
     out.update(holds_now(now))
     return out
 
@@ -485,6 +628,19 @@ class QuotaGate(CustomLogger):
         self._spent = {}
         self._said = {}                                      # provider -> True while it was last said spent
         self._learned = {}                                   # provider -> (until, why, free_only) from a 429 body
+        self._balance = {}                                   # provider -> (basket, when) of a learned balance refusal
+        self._published = 0.0                           # when the holds file was last written by `_verdict`
+        self._limits = {}                                    # pool -> (the limits its last 429 named, when): an unchanged one costs no file read
+        self._kinds = {}                                     # pool -> the allowance kind its last refusal named: an unchanged one costs no file read
+        # A fresh proxy publishes at once: until it does, the holds file names the dead pid and the dispatcher
+        # refuses every tick ("the gateway has not said"), for as long as no hold changes - hours on a quiet night.
+        # Only the proxy itself: model-cooldowns, model-plan, llm-stats and model-daily-cap import this module too,
+        # and their pid in the file would read as "the proxy restarted and has not published".
+        if os.path.basename(sys.argv[0] if sys.argv else "") == "litellm":
+            try:
+                publish_holds()
+            except Exception:
+                pass
 
     async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
         """A 429 that says the OpenRouter day band is spent closes it at once, without waiting for the
@@ -498,6 +654,12 @@ class QuotaGate(CustomLogger):
             if found:
                 self._learned[found[0]] = (found[1], "a 429 said the day's band is spent", True)
                 self._read_at = 0.0                          # the next request re-reads and says so once
+            spent = learn_balance(params, text, time.time())
+            if spent and spent[0] not in self._learned:
+                self._learned[spent[0]] = (spent[1], "a refusal said the account's balance is spent (until %s)"
+                                           % time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(spent[1])), False)
+                self._balance[spent[0]] = (provider_map.basket_of_params(params) or spent[0], time.time())
+                self._read_at = 0.0
             self._hold_from(kwargs, params, failed=True)
         except Exception:                                   # noqa: BLE001 - learning is a bonus
             pass
@@ -520,6 +682,7 @@ class QuotaGate(CustomLogger):
         if not failed:
             if hold_released(pool):
                 self._read_at = 0.0
+                publish_holds()
                 print("quota_gate: hold released %s %s after a success" % pool)
             return
         error = kwargs.get("exception")
@@ -531,24 +694,63 @@ class QuotaGate(CustomLogger):
             headers = {str(k).lower(): v for k, v in dict(getattr(error, "litellm_response_headers", None) or {}).items()}
         except Exception:                                   # noqa: BLE001 - no headers is no hint
             headers = {}
-        hint = hold_hint(provider, "%s %s" % (error, kwargs.get("traceback_exception") or ""), headers, now)
+        text = "%s %s" % (error, kwargs.get("traceback_exception") or "")
+        hint = hold_hint(provider, text, headers, now)
+        self._learn_limits(pool, provider, limits_from_429(text, headers), now)
+        self._learn_kind(pool, provider, text, now)
         changed = hold_on_429(pool, now, hint)
         if changed:
             self._read_at = 0.0
+            publish_holds()
             print("quota_gate: hold %s %s for %d s until %s (429%s)"
                   % (pool[0], pool[1], changed[0], time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(changed[1])),
                      ", as the 429 said" if hint else ""))
 
+    def _learn_limits(self, pool, provider, limits, now):
+        """Write the limits a 429 named for `pool` to the one limits file (`plan_limits`); one journal line when they changed."""
+        last = self._limits.get(pool)
+        if not limits or plan_limits is None or (last and last[0] == limits and now - last[1] < plan_limits.REFRESH):
+            return
+        self._limits[pool] = (limits, now)
+        seen = {}
+
+        def learn(store):
+            seen["store"] = store
+            return plan_limits.record(store, pool[0], pool[1], provider, limits, now)
+        if plan_limits.update(learn):
+            store = seen["store"]
+            print("quota_gate: limit learned %s %s %s%s" % (pool[0], pool[1], json.dumps(limits, sort_keys=True),
+                  " - not on this plan" if plan_limits.unusable(store["models"].get("%s|%s" % pool)) else ""))
+
+    def _learn_kind(self, pool, provider, text, now):
+        """Record in the quota state which allowance kind a refusal names for `pool` (the registry's `adapter.kinds`: the text that
+        means `free`, the text that means `paid`); a provider whose entry has none teaches nothing. One journal line per change."""
+        patterns = provider_map.adapter(provider).get("kinds")
+        kind = quota_state.kind_from_text(text, patterns) if quota_state is not None and patterns else None
+        if kind is None or self._kinds.get(pool) == kind:
+            return
+        self._kinds[pool] = kind
+        if quota_state.record_kind(pool[0], pool[1], kind, "refusal text", now, QUOTA_FILE):
+            print("quota_gate: allowance kind learned %s %s: %s" % (pool[0], pool[1], kind))
+
     def _verdict(self):
         now = time.time()
         if now - self._read_at >= READ_EVERY:
             self._read_at = now
+            if now - self._published >= PUBLISH_EVERY:       # only the proxy filters, so only the proxy writes the file
+                self._published = now                        # (model-plan, probes import this module too: no write on import)
+                publish_holds(now)
             try:
                 self._spent = spent_now(now)
             except Exception:                               # noqa: BLE001 - no verdict, nothing filtered
                 self._spent = {}
             for provider in [p for p, row in self._learned.items() if row[0] <= now]:
                 del self._learned[provider]
+            for provider, (basket, since) in list(self._balance.items()):
+                if provider not in self._learned:
+                    del self._balance[provider]
+                elif balance_back(basket, since):            # the balance, read after the refusal, affords a call again
+                    del self._learned[provider], self._balance[provider]
             for provider, row in self._learned.items():
                 self._spent.setdefault(provider, row)
             for provider, (until, why, _free) in self._spent.items():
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
    """The planner's own lock, held until this process ends: a model-plan run ends with a gateway reload, and a reload between
    two writes of this script would start a half-installed gateway. Exits with nothing written after LOCK_WAIT."""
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
    for _repo, (live, before, after, _py) in sorted(FILES.items()):
        real = root + live
        backup = real + ".bak-" + SLUG
        if before is None:
            ours = os.path.exists(real) and md5_text(read(real)) == after
            what = "remove the file this script added" if ours else "not ours or absent: nothing to undo"
            print("%s: %s" % (real, what if apply else "would " + what))
            if apply and ours:
                os.remove(real)
            continue
        what = "restore the backup" if os.path.exists(backup) else "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if apply and os.path.exists(backup):
            shutil.copy2(backup, real)
    print(ROLLBACK_STEPS if apply else "\n(nothing was changed: add --apply)")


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
        if not os.path.exists(real) and before is None:
            new = "\n".join(t for op, t in hunks[repo][0] if op == "+") + "\n"
            if md5_text(new) != after:
                drift.append("%s: the patch gives md5 %s, not the repo's %s" % (real, md5_text(new), after))
            else:
                if is_python:
                    ast.parse(new)
                plan.append((real, new))
                print("%s: absent, will be added" % real)
            continue
        if not os.path.exists(real):
            drift.append("%s does not exist - this is not the host this change was written for" % real)
            continue
        text = read(real)
        have = md5_text(text)
        if have == after:
            print("%s: already installed (md5 %s)" % (real, have))
        elif have in PREREQ.get(live, {}):
            drift.append("%s: %s" % (real, PREREQ[live][have]))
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
            print("%s: would be %s" % (real, "added" if not os.path.exists(real) else "patched"))
        else:
            existed = os.path.exists(real)
            write(real, new)
            print("%s: %s" % (real, ("patched (first backup %s.bak-%s)" % (real, SLUG)) if existed else "added"))
    print(STEPS if args.apply else "\n(nothing was written: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
