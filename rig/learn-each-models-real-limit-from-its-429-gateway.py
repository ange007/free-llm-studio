#!/usr/bin/env python3
"""Each model's real limit, learned from its own 429 (LXC 104): quota_gate reads the figure a 429 body or header names (Gemini's
`quotaValue`, a `Limit N` sentence, `X-RateLimit-Limit`) and keeps it per (key env var NAME, model, unit, window) in ONE file,
/etc/litellm/model-limits.json (plan_limits.py, NEW), where a per-day limit of 0 means the model is not on this plan. model-plan plans each
model at its learned capacity (saying which declared guess it overrode), never places a model that is not on the plan, and gives the
single-shot lanes (review-static, arbiter) the smart low-capacity models. copilot_quota.py loses its Copilot-only verdict file: its verdicts
are rows of the same store (this script carries /var/lib/litellm/copilot-verdicts.json into it and keeps the old file as .bak-<slug>).
provider-state.py no longer writes the verdicts into the Copilot card (the panel reads the store).
ORDER: this script first; then the hypervisor script (carries the file to 109), then rigcore (`devtools-stacks/rig-core/install --ref <sha>`)
and the devtools script (the /providers page).

Patches only the files listed in FILES, each as a unified diff against origin/main at BASE applied by exact context. A file is touched
only when its live md5 is exactly the 'from' md5 (the live file, equal to origin/main at BASE - measured on the gateway (LXC 104) on 2026-10-04); the
'to' md5 means "already installed"; anything else is drift and NOTHING is written. The patched text must come out with the 'to' md5 (the
repo's file) before it is written. A first backup `.bak-learn-limits-gateway` is kept beside each file; --rollback restores them.
Writes only with --apply (the planner's lock, /run/model-plan.lock, is held for the whole run: quota_gate is loaded by the proxy and a planner run
ends with a reload). Nothing is restarted here: the steps are printed at the end.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import json
import os
import shutil
import sys
import time

SLUG = "learn-limits-gateway"
BASE = "002f1f1"
# repo path -> (live path, md5 'from' = the live file now, None for a NEW file, md5 'to' = the repo's file after this change, python?)
FILES = {
    'devtools-stacks/litellm/copilot_quota.py': ('/etc/litellm/copilot_quota.py', '216a1af73482cad8650a525d4dcac27a', '688cb7b43f6c6186846e71a6db57cd34', True),
    'devtools-stacks/litellm/model-plan': ('/usr/local/bin/model-plan', '486ef7836395749a64c07f00ba818ae9', '6caed83bb09d84c1a578f7ad40d09ae9', True),
    'devtools-stacks/litellm/plan_limits.py': ('/etc/litellm/plan_limits.py', None, 'b73357e269e89e54884dac542a5c3f2a', True),
    'devtools-stacks/litellm/provider-state': ('/usr/local/bin/provider-state', 'e4110a0dafc300690af77b700f0160cc', '3f80864e666d4f32cd36124a56a31328', True),
    'devtools-stacks/litellm/quota_gate.py': ('/etc/litellm/quota_gate.py', 'e5899f0623873f4d58fa5a1b09d01db1', '03435adb66cdf831401c998fbde2ce29', True),
}
# live path -> {md5 of a live file that is a known EARLIER state: the message that says what to install first}
PREREQ = {}
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("LEARN_LIMITS_LOCK_WAIT", "1700"))   # a model-plan run takes up to 1500 s
USE_LOCK = True
# The Copilot-only verdict store this change generalises: carried into the one store, then moved aside (None: this host has none).
MIGRATION = ("/var/lib/litellm/copilot-verdicts.json", "/etc/litellm/model-limits.json")

STEPS = """
Installed (under /run/model-plan.lock). Nothing is restarted yet. As root on the gateway:
  1. litellm-reload --why "quota_gate learns each model's real limit"          # waits for the drain, at most about 64 s
  2. journalctl -u litellm --since "-3min" --no-pager | grep -E "quota_gate|lane_wait: loaded|Traceback|ERROR" | tail
       want: no traceback; the proxy is up;   curl -s -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:4000/health/liveliness   # 200
  3. python3 -c 'import sys; sys.path.insert(0, "/etc/litellm"); import plan_limits as p; s = p.load(); print(len(s["models"]), "rows", s["plans"])'
       want: the Copilot verdicts carried (rows under the key "-" and the plan "-").
  4. within minutes of the first 429 that names a limit:  journalctl -u litellm --since "-10min" | grep "limit learned" | tail -3 ;  ls -l /etc/litellm/model-limits.json
  5. read-only, writes nothing:  model-plan --check | grep -E -A8 "Learned limits|Not on this plan"
       then the usual `model-plan --apply` (preview) and, when the diff is wanted, `model-plan --apply --write`.
  6. the card's own source refreshes with provider-state's next run (or `provider-state`).
Rollback:  python3 this.py --rollback --apply   then the same litellm-reload.
"""
ROLLBACK_STEPS = """
Rolled back (the Copilot verdict file is back, and the store this script made is removed unless the proxy has added limits to it since).
Next, as root on the gateway:  litellm-reload --why "rollback quota_gate learned limits"
"""

DIFF = r'''diff --git a/devtools-stacks/litellm/quota_gate.py b/devtools-stacks/litellm/quota_gate.py
index 9d6ee69..2503ce1 100644
--- a/devtools-stacks/litellm/quota_gate.py
+++ b/devtools-stacks/litellm/quota_gate.py
@@ -42,6 +42,10 @@ A provider is spent when, and only until its own reset:
     to the dispatcher (usage.json `cooldowns.holds`). `lane_wait` reads it
     through `spent_now` / `provider_of` / `keep` like any other spent provider, so a lane whose every link is held waits
     for the earliest hold end. One journal line per hold change (`quota_gate: hold ...`, counted by `llm-stats --stall`).
+  * what the 429 says the limit IS: `limits_from_429` reads the figure a body or header names (Google's `quotaValue`, a
+    `Limit N` sentence, `X-RateLimit-Limit`) and `plan_limits` keeps it per (key env var NAME, model, unit, window) in ONE
+    file (model-limits.json, carried to the panel host by litellm-usage-push). `model-plan` plans by it; a per-day 0 means the
+    model is not on this plan. One journal line per change (`quota_gate: limit learned ...`).
 
 Fails open. A file that is missing, unreadable or not what it should be gives no verdict, and a hook that
 raises returns the list it was given: the gate may only ever remove a deployment on positive evidence.
@@ -64,6 +68,10 @@ for _base in (os.path.dirname(os.path.abspath(__file__)), "/etc/litellm"):
         sys.path.insert(0, _base)
         break
 import provider_map                                                # noqa: E402  (loud when the registry cannot be read)
+try:
+    import plan_limits                                            # noqa: E402  (the learned limits: no module, no learning)
+except ImportError:                                               # pragma: no cover - the proxy has it beside this file
+    plan_limits = None
 
 provider_map.load()      # at start-up: a wrong basket spends the wrong allowance, so no registry is an error, not a fallback
 
@@ -96,6 +104,11 @@ HOLD_DAY_MAX = 25 * 3600.0             # a per-day hold lasts until the reset, n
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
@@ -358,6 +371,36 @@ def hold_hint(provider, text, headers, now):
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
@@ -539,6 +582,7 @@ class QuotaGate(CustomLogger):
         self._said = {}                                      # provider -> True while it was last said spent
         self._learned = {}                                   # provider -> (until, why, free_only) from a 429 body
         self._published = 0.0                                # when the holds file was last written by `_verdict`
+        self._limits = {}                                    # pool -> (the limits its last 429 named, when): an unchanged one costs no file read
 
     async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
         """A 429 that says the OpenRouter day band is spent closes it at once, without waiting for the
@@ -586,7 +630,9 @@ class QuotaGate(CustomLogger):
             headers = {str(k).lower(): v for k, v in dict(getattr(error, "litellm_response_headers", None) or {}).items()}
         except Exception:                                   # noqa: BLE001 - no headers is no hint
             headers = {}
-        hint = hold_hint(provider, "%s %s" % (error, kwargs.get("traceback_exception") or ""), headers, now)
+        text = "%s %s" % (error, kwargs.get("traceback_exception") or "")
+        hint = hold_hint(provider, text, headers, now)
+        self._learn_limits(pool, provider, limits_from_429(text, headers), now)
         changed = hold_on_429(pool, now, hint)
         if changed:
             self._read_at = 0.0
@@ -595,6 +641,17 @@ class QuotaGate(CustomLogger):
                   % (pool[0], pool[1], changed[0], time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(changed[1])),
                      ", as the 429 said" if hint else ""))
 
+    def _learn_limits(self, pool, provider, limits, now):
+        """Write the limits a 429 named for `pool` to the one limits file (`plan_limits`); one journal line when they changed."""
+        last = self._limits.get(pool)
+        if not limits or plan_limits is None or (last and last[0] == limits and now - last[1] < plan_limits.REFRESH):
+            return
+        self._limits[pool] = (limits, now)
+        store = plan_limits.load()
+        if plan_limits.record(store, pool[0], pool[1], provider, limits, now) and plan_limits.save(store):
+            print("quota_gate: limit learned %s %s %s%s" % (pool[0], pool[1], json.dumps(limits, sort_keys=True),
+                  " - not on this plan" if plan_limits.unusable(store["models"].get("%s|%s" % pool)) else ""))
+
     def _verdict(self):
         now = time.time()
         if now - self._read_at >= READ_EVERY:
diff --git a/devtools-stacks/litellm/plan_limits.py b/devtools-stacks/litellm/plan_limits.py
new file mode 100644
index 0000000..f9b50ec
--- /dev/null
+++ b/devtools-stacks/litellm/plan_limits.py
@@ -0,0 +1,125 @@
+# -*- coding: utf-8 -*-
+"""What an account's plan lets each model do - ONE file, for every provider (rig-model-2026-10-04-learn-each-models-real-limit-from-its-429).
+
+A row per (key env var NAME, upstream model): `limits` {unit: {window: value}} (unit `requests` | `tokens`, window `minute` | `day`)
+as the provider's own 429 named them (`quota_gate.limits_from_429` writes them), and `usable` - False when the plan does not give the
+model at all (a learned per-day limit of 0, or a call the plan refused), True when a call was answered. `model-plan` plans a model at its
+learned capacity and never places an unusable one; `quota_gate` writes, the panel and the planner read. The file is carried to the panel
+host by `litellm-usage-push`.
+
+`plans[key]` names the plan a key's rows were learned under (a Copilot sku and its month): a different plan drops that key's rows, and a
+row nobody has confirmed for RECHECK seconds is no longer believed - a plan changes, and a model refused once is asked again.
+
+Pure rules over a dict (`load` / `save` are the only I/O); the key is only ever a NAME, never a secret.
+"""
+import json
+import os
+
+FILE = os.environ.get("QUOTA_GATE_LIMITS_FILE", "/etc/litellm/model-limits.json")
+RECHECK = 30 * 86400.0       # a monthly re-check: older rows are not believed
+REFRESH = 86400.0            # an unchanged limit is re-stamped at most this often (a 429 storm must not rewrite the file)
+KEYLESS = "-"                # the key name of a provider with no key variable (an account login)
+PER_DAY_OF_PER_MINUTE = 1440
+
+
+def load(path=None):
+    """The store at `path`, or a fresh one when it is absent or not what it should be."""
+    try:
+        with open(path or FILE, encoding="utf-8") as handle:
+            data = json.load(handle)
+        if isinstance(data, dict) and isinstance(data.get("models"), dict):
+            data.setdefault("plans", {})
+            return data
+    except Exception:                                           # noqa: BLE001 - no file, nothing learned
+        pass
+    return {"version": 1, "plans": {}, "models": {}}
+
+
+def save(store, path=None):
+    """Atomic; True when written. A refusal to write (read-only host) loses nothing that a next 429 or probe cannot say again."""
+    path = path or FILE
+    try:
+        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
+        temporary = "%s.tmp.%d" % (path, os.getpid())
+        with open(temporary, "w", encoding="utf-8") as handle:
+            json.dump(store, handle, indent=1, sort_keys=True)
+        os.replace(temporary, path)
+        return True
+    except Exception:                                           # noqa: BLE001
+        return False
+
+
+def _tail(model):
+    return str(model or "").rsplit("/", 1)[-1]
+
+
+def row_for(store, key, model, now):
+    """The row of `key` and `model` that is still believed, else None. A model is named with or without its vendor path
+    (`models/x`, `vendor/x`): the last part decides when the exact name is not there."""
+    rows = store.get("models") or {}
+    found = rows.get("%s|%s" % (key, model))
+    if found is None:
+        found = next((row for row in rows.values() if row.get("key") == key and _tail(row.get("model")) == _tail(model)), None)
+    if found is None or now - float(found.get("at") or 0) >= RECHECK:
+        return None
+    return found
+
+
+def capacity(row):
+    """Requests per day the row's limits allow: the per-day figure, else the per-minute one over a day; None when it names neither."""
+    requests = ((row or {}).get("limits") or {}).get("requests") or {}
+    if requests.get("day") is not None:
+        return int(requests["day"])
+    if requests.get("minute") is not None:
+        return int(requests["minute"]) * PER_DAY_OF_PER_MINUTE
+    return None
+
+
+def unusable(row):
+    return bool(row) and row.get("usable") is False
+
+
+def _zero_a_day(limits):
+    return any((window or {}).get("day") == 0 for window in (limits or {}).values())
+
+
+def record(store, key, model, provider, limits, now):
+    """Remember what a 429 named for (`key`, `model`); True when the store changed. A per-day limit of 0 makes the model unusable on
+    this plan; a positive one on a model that was unusable gives it back."""
+    name = "%s|%s" % (key, model)
+    row = store["models"].setdefault(name, {"key": key, "model": model})
+    if now - float(row.get("at") or now) >= RECHECK:        # not believed any more: a plan may have changed, so start again
+        row = store["models"][name] = {"key": key, "model": model}
+    before = json.dumps(row, sort_keys=True)
+    merged = row.setdefault("limits", {})
+    for unit, windows in limits.items():
+        merged.setdefault(unit, {}).update(windows)
+    if provider:
+        row["provider"] = provider
+    if _zero_a_day(merged):
+        row["usable"] = False
+    elif row.get("usable") is False:
+        row.pop("usable")
+    changed = json.dumps(row, sort_keys=True) != before
+    if changed or now - float(row.get("at") or 0) >= REFRESH:
+        row["at"] = round(now, 1)
+        changed = True
+    return changed
+
+
+def verdict(store, key, model, usable, now, provider=None):
+    """Remember that a call to `model` was answered (`usable` True) or refused by the plan (False)."""
+    row = store["models"].setdefault("%s|%s" % (key, model), {"key": key, "model": model})
+    row.update(usable=bool(usable), at=round(now, 1))
+    if provider:
+        row["provider"] = provider
+
+
+def plan(store, key, name, period=None):
+    """`store["plans"][key]` for the plan `name` in `period`; a different plan or period drops every row of `key` first (nothing learned
+    under the old one holds) and starts a fresh probe count."""
+    state = store["plans"].get(key)
+    if not state or state.get("plan") != name or state.get("period") != period:
+        store["models"] = {k: row for k, row in store["models"].items() if row.get("key") != key}
+        state = store["plans"][key] = {"plan": name, "period": period, "probes": 0}
+    return state
diff --git a/devtools-stacks/litellm/copilot_quota.py b/devtools-stacks/litellm/copilot_quota.py
index a15549c..f133c6a 100644
--- a/devtools-stacks/litellm/copilot_quota.py
+++ b/devtools-stacks/litellm/copilot_quota.py
@@ -27,8 +27,12 @@ import json
 import math
 import os
 import subprocess
+import sys
 import time
 
+sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
+import plan_limits                                              # noqa: E402  (the one plan-availability store, every provider's)
+
 TOKEN_FILE = os.environ.get("COPILOT_TOKEN_FILE", "/root/.config/litellm/github_copilot/api-key.json")
 STATE_FILE = os.environ.get("COPILOT_QUOTA_STATE", "/etc/litellm/copilot-quota.json")
 LITELLM_PYTHON = "/root/.local/share/uv/tools/litellm/bin/python"
@@ -47,7 +51,6 @@ UNKNOWN_PLAN = 200
 DAY = 86400
 
 # Which models the plan lets the rig call: see "usability verdicts" below.
-VERDICT_FILE = os.environ.get("COPILOT_VERDICTS", "/var/lib/litellm/copilot-verdicts.json")
 PROBES_PER_MONTH = 5             # tiny calls the rig may spend on finding out, per sku and month
 USABLE_WANTED = 2                # usable models that end the search: `lead` takes two, `last-chance` needs one
 
@@ -257,22 +260,14 @@ def credentials():
 # gpt-5-mini and gpt-4.1 all read `policy.state: enabled`, `model_picker_enabled: false`, no `billing`, and
 # the first two answer "The requested model is not supported." while gpt-4.1 answers. Only a call tells, and a
 # call spends the month's 200 chat requests, shared with the owner's editor. So a verdict per model is kept in
-# ONE file (VERDICT_FILE) and asked for with ONE tiny call (max_tokens 8, through LiteLLM's own provider),
-# only for a model placement would use, best first, until USABLE_WANTED are known, at most PROBES_PER_MONTH
-# calls per sku and month, and only while the rig's share of the quota (above the owner's reserve) lasts.
-# "not supported" is a verdict (refused); an answer is a verdict (usable); anything else - 429, a timeout - is
-# no verdict, and the model is asked again on a later run. The record is dropped when the sku changes or the
-# month resets. `model-plan` is the caller: it places only the usable ones.
+# the plan-availability store (`plan_limits`, the same rows a 429's limit of 0 writes) and asked for with ONE tiny
+# call (max_tokens 8, through LiteLLM's own provider), only for a model placement would use, best first, until
+# USABLE_WANTED are known, at most PROBES_PER_MONTH calls per sku and month, and only while the rig's share of
+# the quota (above the owner's reserve) lasts. "not supported" is a verdict (refused); an answer is a verdict
+# (usable); anything else - 429, a timeout - is no verdict, and the model is asked again on a later run. The
+# rows are dropped when the sku changes or the month resets. `model-plan` places only the usable ones.
+KEY = plan_limits.KEYLESS        # the store's key name for a provider that signs in instead of holding a key variable
 NOT_SUPPORTED = ("requested model is not supported", "model_not_supported")
-WHY_FILE = """Which GitHub Copilot models this plan lets the rig call, one verdict per model (copilot_quota.py).
-
-Why it exists: Copilot's /models lists a model as enabled that the plan refuses with "The requested model is not
-supported." (measured 2026-10-04 on free_limited_copilot: kimi-k3 and gpt-5-mini refused, gpt-4.1 answers, and
-/models reads the same for all three). Only a call tells, and a call spends the month's few chat requests shared
-with the owner's editor - so each model is asked once (max_tokens 8), the answer is kept until the sku changes
-or the month resets, and at most 5 calls are spent per sku and month. model-plan places only usable models.
-Delete this file to ask again; nothing else needs to be told.
-"""
 
 
 def classify(ok, error=""):
@@ -283,44 +278,6 @@ def classify(ok, error=""):
     return False if any(mark in text for mark in NOT_SUPPORTED) else None
 
 
-def _fresh(sku, period):
-    return {"sku": sku, "period": period, "probes": 0, "models": {}}
-
-
-def read_verdicts(sku, period, path=None):
-    """The record for this sku and month; a fresh one when the file is absent, unreadable, or of another sku
-    or month (the plan changed or the allowance renewed, so nothing it said holds)."""
-    try:
-        with open(path or VERDICT_FILE, encoding="utf-8") as handle:
-            data = json.load(handle)
-    except Exception:                                           # noqa: BLE001
-        return _fresh(sku, period)
-    if (not isinstance(data, dict) or data.get("sku") != sku or data.get("period") != period
-            or not isinstance(data.get("models"), dict)):
-        return _fresh(sku, period)
-    data["probes"] = int(data.get("probes") or 0)
-    return data
-
-
-def write_verdicts(record, path=None):
-    """Atomic, with the note on why the file exists beside it. A refusal to write is not an error: the
-    verdicts are asked for again."""
-    path = path or VERDICT_FILE
-    try:
-        os.makedirs(os.path.dirname(path), exist_ok=True)
-        tmp = path + ".tmp"
-        with open(tmp, "w", encoding="utf-8") as handle:
-            json.dump(record, handle, indent=1, sort_keys=True)
-        os.replace(tmp, path)
-        why = os.path.splitext(path)[0] + ".why.txt"
-        if not os.path.exists(why):
-            with open(why, "w", encoding="utf-8") as handle:
-                handle.write(WHY_FILE)
-        return True
-    except Exception:                                           # noqa: BLE001
-        return False
-
-
 def probe_call(model, timeout=45):
     """`(ok, error)` of ONE call with max_tokens 8 to `github_copilot/<model>` through LiteLLM's own provider,
     in the LiteLLM venv's interpreter. The error is cut short and goes only to `classify`, never to a log."""
@@ -350,39 +307,29 @@ def verified(models, answer, path=None, now=None):
     if not answer or not answer.get("sku"):
         return [], [], models
     now = time.time() if now is None else now
-    record = read_verdicts(answer["sku"], answer.get("reset"), path)
+    store = plan_limits.load(path)
+    state = plan_limits.plan(store, KEY, answer["sku"], answer.get("reset"))
+
+    def known(model):
+        return (plan_limits.row_for(store, KEY, model, now) or {}).get("usable")
     made = 0
     for model in models:
-        if sum(1 for m in models if (record["models"].get(m) or {}).get("usable")) >= USABLE_WANTED:
+        if sum(1 for m in models if known(m)) >= USABLE_WANTED:
             break
-        if model in record["models"]:
+        if known(model) is not None:
             continue
-        if (record["probes"] >= PROBES_PER_MONTH or answer.get("spent")
-                or int(answer.get("usable") or 0) - made < 1):
+        if state["probes"] >= PROBES_PER_MONTH or answer.get("spent") or int(answer.get("usable") or 0) - made < 1:
             continue
-        record["probes"] += 1
+        state["probes"] += 1
         made += 1
         verdict = classify(*probe_call(model))
         if verdict is not None:
-            record["models"][model] = {"usable": verdict, "at": int(now)}
-        write_verdicts(record, path)         # the spend is written down before the next call can be made
-    known = record["models"]
-    return ([m for m in models if (known.get(m) or {}).get("usable")],
-            [m for m in models if m in known and not known[m]["usable"]],
-            [m for m in models if m not in known])
-
-
-def verdict_summary(answer, path=None):
-    """`{"usable": [...], "refused": [...]}` of what has been asked on this plan this month, for the panel
-    card. Reads only - no call is ever made here."""
-    if not answer or not answer.get("sku"):
-        return {"usable": [], "refused": []}
-    known = read_verdicts(answer["sku"], answer.get("reset"), path)["models"]
-    return {"usable": sorted(m for m, v in known.items() if v.get("usable")),
-            "refused": sorted(m for m, v in known.items() if not v.get("usable"))}
+            plan_limits.verdict(store, KEY, model, verdict, now, "github_copilot")
+        plan_limits.save(store, path)         # the spend is written down before the next call can be made
+    return ([m for m in models if known(m)], [m for m in models if known(m) is False],
+            [m for m in models if known(m) is None])
 
 
 if __name__ == "__main__":
-    # Shows the plan and the verdicts; it never makes a call.
-    plan = summary()
-    print(json.dumps({"plan": plan, "verdicts": verdict_summary(plan)}, indent=1, sort_keys=True))
+    # Shows the plan; it never makes a call.
+    print(json.dumps({"plan": summary()}, indent=1, sort_keys=True))
diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index d07b405..494414d 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -28,6 +28,7 @@ import re
 import shutil
 import subprocess
 import sys
+import time
 import urllib.parse
 
 CATALOG = "/etc/litellm/model-catalog.json"
@@ -39,6 +40,10 @@ for _base in (os.path.dirname(os.path.abspath(__file__)), "/usr/local/lib/free-l
         sys.path.insert(0, _base)
         break
 import provider_map                                                # noqa: E402
+try:
+    import plan_limits                                            # noqa: E402  (what each model's own 429s said its plan gives)
+except ImportError:                                               # the planner then plans by its declared capacities, and says so
+    plan_limits = None
 
 # Which LiteLLM prefix, key variable and base URL a provider needs, which names one provider goes by and which providers
 # are the local floor are `provider_map`'s answers, read from the provider registry. A basket the registry does not know
@@ -1021,6 +1026,8 @@ def weighted_score(item, want, tier, tier_name=""):
     """
     weights = dict(DEFAULT_WEIGHTS.get(want) or DEFAULT_WEIGHTS["quality"])
     weights.update((tier or {}).get("weights") or {})
+    if tier_name in SINGLE_SHOT_LANES:
+        weights["capacity"] = 0
     # Pool-normalised values when they were computed: without them a criterion's weight does not equal
     # its influence — a wider spread beats a bigger weight (capacity 0.00-0.93 against rating 0.64-0.86).
     vals = item.get("_pool_measures") or measures(item, tier_name, tier)
@@ -1075,6 +1082,9 @@ AGENT_TIERS = ("code", "review", "reasoning", "plan", "plan-paid", "strong", "la
 # for tool-call behaviour (lead_penalty, calls_reliably, the local-floor placement) picks these up.
 STATIC_CHAT_TIERS = ("review-static", "arbiter")
 TOOLS_OPTIONAL_TIERS = STATIC_CHAT_TIERS
+# One completion per call, a few a day: a small learned daily limit is no reason to rank a smart model down there, so these lanes
+# do not weigh capacity and keep a model whose capacity is low. A room lane makes hundreds of calls and does both.
+SINGLE_SHOT_LANES = STATIC_CHAT_TIERS
 # rig-bridge-2026-09-28-review-that-converges-arbiter-quality: arbiter alone, not review-static. Its
 # `min_quality: 55` already sits at (or under) the `floor <= 60` line the "proven but unrated" bypass
 # in `eligible()` reads unconditionally on every other tier this file plans - closing the bypass on
@@ -1919,6 +1929,17 @@ def _load_copilot_quota():
 
 
 COPILOT = _load_copilot_quota()
+LEARNED = {}                     # the learned-limits store of this run (plan_limits.load), filled by main()
+
+
+def learned_row(prov, model_id):
+    """The learned row (limits, usability) of a catalogue model under its provider's key variable name, or None. Nothing learned,
+    no module, or a row nobody has confirmed for a month is None - the declared capacity then stands."""
+    if plan_limits is None or not LEARNED:
+        return None
+    return plan_limits.row_for(LEARNED, provider_map.env_of(prov) or plan_limits.KEYLESS, model_id, time.time())
+
+
 LAST_HOPE_PER_LANE = 2           # models taken from the last-hope providers into one lane
 
 
@@ -3341,6 +3362,8 @@ def chain_for(name, tier, models, pol, depth=None, prober=None, store=None, time
         else:
             need = {"quality": 200, "balance": 1000, "speed": 1000, "throughput": 10000}.get(want, 200)
             source = "the role's default (no measurements)"
+    if name in SINGLE_SHOT_LANES:
+        need, source = min(need, 1), "a single-shot lane: any learned or declared capacity serves"
     print("   the primary's capacity: from %d requests/day (%s)" % (need, source))
     # The per-minute token budget: the primary has to fit several of our steps into a minute, otherwise the
     # cycle stalls on it. Gemini gives 250k/min while a long conversation's step weighs 70-90k — two or three
@@ -5113,6 +5136,12 @@ def main():
     # the wizard's local picks are a filter, not a hint: an unticked model must not appear in a chain
     allowed_local = set(pol.get("local_models") or [])
     models = []
+    LEARNED.clear()
+    if plan_limits is None:
+        print("  [!!] plan_limits.py not found: capacities are the declared ones, learned limits are not read")
+    else:
+        LEARNED.update(plan_limits.load())
+    not_on_plan, overridden = [], []
     for prov, items in (cat.get("models") or {}).items():
         if prov not in enabled:
             continue
@@ -5133,7 +5162,16 @@ def main():
             midchain_ok_as_primary = True
             if not midchain_ok_as_primary and prov in set(pol.get("midchain_unsafe") or ()):
                 continue
+            learned = learned_row(prov, m["id"])
+            if learned and plan_limits.unusable(learned):
+                not_on_plan.append("%s/%s" % (prov, m["id"]))
+                continue                                # a learned per-day limit of 0, or a refusal: not on this plan
             m["capacity"] = cap_for(prov, m["id"])
+            real = plan_limits.capacity(learned) if learned else None
+            if real is not None:
+                if real != m["capacity"]:
+                    overridden.append((prov, m["id"], real, m["capacity"]))
+                m["capacity"], m["_capacity_learned"] = real, real
             live = last_hope_capacity(prov, m, pol)     # rig-model-2026-10-04-github-copilot-last-hope
             if live is not None:
                 m["capacity"] = live
@@ -5151,6 +5189,13 @@ def main():
                 m["_purse_spent"] = purse_spent[prov]
             models.append(m)
     print("Catalogue: %d models from the enabled services (%s)" % (len(models), ", ".join(sorted(enabled))))
+    if overridden:
+        print("Learned limits (what each model's own 429s named) override the declared capacity of %d model(s):" % len(overridden))
+        for prov, mid, real, declared in sorted(overridden):
+            print("   %-14s %-36s %6d/day, declared %s" % (prov, mid[:36], real, declared or "none"))
+    if not_on_plan:
+        print("Not on this plan (a learned per-day limit of 0, or a call the plan refused) - never placed in any lane: %s"
+              % ", ".join(sorted(not_on_plan)))
     backfill_ratings(models)          # rig-model-2026-10-01: a near key in the index, never a guess
     # rig-model-2026-10-04-a-presiding-service-for-planning-and-review: the lead providers' rows are the
     # lane `lead`'s own (copies, so no ordinary lane's scoring touches them), taken before the last-chance
diff --git a/devtools-stacks/litellm/provider-state b/devtools-stacks/litellm/provider-state
index 28c9061..efa396a 100755
--- a/devtools-stacks/litellm/provider-state
+++ b/devtools-stacks/litellm/provider-state
@@ -143,14 +143,13 @@ def copilot_quota():
         import yaml
         policy = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
         answer = module.summary(policy, persist=True)
-        models = module.verdict_summary(answer)      # which models this plan allows: read from a file, no call
     except Exception:                                             # noqa: BLE001 - the card shows no quota
         return None
     if not answer:
         return None
     keep = ("sku", "source", "total", "left", "reserve", "usable", "per_day", "days_left", "reset", "spent",
             "spent_until", "spent_why", "used_today", "day_budget")
-    return dict({key: answer.get(key) for key in keep}, models=models)
+    return {key: answer.get(key) for key in keep}
 
 
 def catalogue_counts():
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


# ---- the Copilot verdict store, carried into the one plan-availability store ----------------------------------------------------

def migration_paths(root):
    old, new = MIGRATION
    return root + old, root + new


def migrated_store(old_text):
    """The one store's content for an old Copilot verdict file ({sku, period, probes, models: {name: {usable, at}}}): the plan under the
    keyless name `-`, each verdict a row with the time it was given. The old file was Copilot's alone, so the provider is named here."""
    old = json.loads(old_text)
    models = {}
    for name, verdict in sorted((old.get("models") or {}).items()):
        models["-|" + name] = {"key": "-", "model": name, "provider": "github_copilot",
                               "usable": bool(verdict.get("usable")), "at": float(verdict.get("at") or 0)}
    return {"version": 1, "migrated_from": os.path.basename(MIGRATION[0]),
            "plans": {"-": {"plan": old.get("sku"), "period": old.get("period"), "probes": int(old.get("probes") or 0)}}, "models": models}


def migration_state(root):
    """`pending` (the old file is still there to carry), `done` (the one store exists) or `none`."""
    if not MIGRATION:
        return "none"
    old, new = migration_paths(root)
    if os.path.exists(old):
        return "pending"
    return "done" if os.path.exists(new) else "none"


def migrate(root):
    """Carry the old file's verdicts into the one store (merged into it when the proxy has already started one), then move the old
    file aside. Returns the number of verdicts carried."""
    old, new = migration_paths(root)
    store = migrated_store(read(old))
    if os.path.exists(new):
        kept = json.loads(read(new))
        kept.setdefault("plans", {}).setdefault("-", store["plans"]["-"])
        for key, row in store["models"].items():
            kept.setdefault("models", {}).setdefault(key, row)
        kept["migrated_from"] = store["migrated_from"]
        store = kept
    os.makedirs(os.path.dirname(new), exist_ok=True)
    tmp = new + ".tmp-" + SLUG
    io.open(tmp, "w", encoding="utf-8").write(json.dumps(store, indent=1, sort_keys=True))
    os.replace(tmp, new)
    for path in (old, os.path.splitext(old)[0] + ".why.txt"):       # the Copilot-only store is gone: its file and its note are kept aside
        if os.path.exists(path):
            backup = path + ".bak-" + SLUG
            if not os.path.exists(backup):
                os.replace(path, backup)
    return len(store["models"])


def unmigrate(root, apply):
    old, new = migration_paths(root)
    data = json.loads(read(new)) if os.path.exists(new) else {}
    ours = data.get("migrated_from") == os.path.basename(old) and all(r.get("key") == "-" for r in data.get("models", {}).values())
    kept = [p for p in (old, os.path.splitext(old)[0] + ".why.txt") if os.path.exists(p + ".bak-" + SLUG)]
    what = ("restore the Copilot verdict file%s%s" % ("s" if len(kept) > 1 else "", ", remove the store this script made" if ours else
                                                      ", keep the store (it holds limits learned since)")) if kept else "no migration to undo"
    print("%s: %s" % (new, what if apply else "would " + what))
    if apply and kept:
        for path in kept:
            os.replace(path + ".bak-" + SLUG, path)
        if ours:
            os.remove(new)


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
    if MIGRATION:
        unmigrate(root, apply)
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
    pending = migration_state(root) == "pending"
    if not plan and not pending:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    for real, new in plan:
        if not args.apply:
            print("%s: would be %s" % (real, "added" if not os.path.exists(real) else "patched"))
        else:
            existed = os.path.exists(real)
            write(real, new)
            print("%s: %s" % (real, ("patched (first backup %s.bak-%s)" % (real, SLUG)) if existed else "added"))
    if pending:
        old, new = migration_paths(root)
        if args.apply:
            print("%s: %d verdict(s) carried into %s; the old file is kept as %s.bak-%s" % (old, migrate(root), new, old, SLUG))
        else:
            print("%s: would be carried into %s (the old file kept aside)" % (old, new))
    print(STEPS if args.apply else "\n(nothing was written: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
