#!/usr/bin/env python3
"""rig-autodispatch's budget gate asks the gateway's holds, not a declared day capacity (LXC 109). A tick on 2026-10-04 refused for twelve
hours: 'nim has 5.0% of its day left; google has -350.0%', both from a `capacity:` the owner had guessed. The rule is now: the lane
has at least one link not held or spent until later than a request waits (usage.json `cooldowns.holds`, from the gateway - install
the gateway script FIRST); a hold ending within 3 minutes counts as free (lane_wait waits it out); a paid link still needs its
lane on and the purse under 95%. MIN_HEADROOM is deleted. The Now page words the new refusal (`lane_held`) in Ukrainian; its
dictionary is rigcore (rigcore.panel.holds, now), which goes through `devtools-stacks/rig-core/install --ref <sha>` BEFORE this script.
It also carries provider_map.py (NEW, /usr/local/lib/free-llm/): the rig-autodispatch of origin/main at b525c8b imports it instead of
its own host and prefix tables, and reads providers-registry.json from the mirror beside the router config (the MEGA copy of the
repo's devtools-stacks/litellm/) - check that file is the repo's at the commit installed. The 'from' md5 of rig-autodispatch is the
live file, equal to origin/main at 3e52c4b.

Patches only the files listed in FILES, each as a unified diff against origin/main at BASE applied by exact context. A file is touched
only when its live md5 is exactly the 'from' md5 (the live file, equal to origin/main at BASE - measured on the devtools host (LXC 109) on 2026-10-04); the
'to' md5 means "already installed"; anything else is drift and NOTHING is written. The patched text must come out with the 'to' md5 (the
repo's file) before it is written. A first backup `.bak-dispatch-gate-holds-devtools` is kept beside each file; --rollback restores them.
Writes only with --apply. rig-autodispatch runs from a timer and picks the change up on the next tick; the Now page is read on every request. No restart.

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

SLUG = "dispatch-gate-holds-devtools"
BASE = "3e52c4b"
# repo path -> (live path, md5 'from' = the live file now, None for a NEW file, md5 'to' = the repo's file after this change, python?)
FILES = {
    'devtools-stacks/host-scripts/rig-autodispatch': ('/usr/local/bin/rig-autodispatch', '0fc5bf89efdd1e2968b4df0e22a94066', '54c11030f87b037c6875dc4a9a6360d8', True),
    'devtools-stacks/litellm/provider_map.py': ('/usr/local/lib/free-llm/provider_map.py', None, '5edd4ca5ae54728c492cda3a921ee44a', True),
    'devtools-stacks/review-panel/pages/now.html': ('/usr/local/share/review-panel/pages/now.html', 'e8de7f4d13d18bb687b72670c8368058', 'f5a60631e8527291bfa2b039a1afed08', False),
}
# live path -> {md5 of a live file that is a known EARLIER state: the message that says what to install first}
PREREQ = {}
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("DISPATCH_HOLDS_LOCK_WAIT", "1700"))   # a model-plan run takes up to 1500 s
USE_LOCK = False

STEPS = """
Installed. Nothing to restart: the timer runs rig-autodispatch every 3 minutes. Check:
  1. journalctl -u rig-autodispatch --since "-4min" --no-pager | grep -E "budget:|refusing:"
       want: `budget: lane <lane> reaches ...; N of M link(s) can take a room now`, or `refusing: lane <lane> has no link a room
       could start on: <model> (<service>) is held until ...` - never `of its day left`.
  2. curl -s http://127.0.0.1:<panel port>/api/now | python3 -c 'import json,sys; print(json.load(sys.stdin)["why"])'   # code lane_held + line, when refused
  0. before the first tick: md5sum /mnt/mega/free-llm-studio/devtools-stacks/litellm/providers-registry.json against the repo's file at the
     commit installed (`import provider_map` fails loudly on a registry it cannot read, and the tick then ends with a traceback)
  3. `refusing: the gateway has not said which links it holds` means the gateway script is not installed or usage.json is older than
     its push: install the gateway half first (see its own steps).
Rollback:  python3 this.py --rollback --apply   (no restart needed).
"""
ROLLBACK_STEPS = """
Rolled back. Next tick runs the old rig-autodispatch again; rolling the rigcore half back is rig-core/install --ref <old sha>.
"""

DIFF = r'''diff --git a/devtools-stacks/host-scripts/rig-autodispatch b/devtools-stacks/host-scripts/rig-autodispatch
index 590bacc..bfd01e5 100644
--- a/devtools-stacks/host-scripts/rig-autodispatch
+++ b/devtools-stacks/host-scripts/rig-autodispatch
@@ -36,8 +36,10 @@ that host, and this host has no ssh to it on purpose (`rig-api` is the gateway's
 route, owner decision 2026-09-14). So this reads the same numbers from the copy that is already carried
 here: `litellm-usage-push` writes the gateway's own `model-usage-json` snapshot into the mirror every 15
 minutes, and the panel's `/api/dash/usage` serves it. `version` is checked and a wrong one refuses
-(docs/contract.md), the age is checked and a stale snapshot refuses, and the rule is stated in terms of
-the free providers' own day capacity - the same `allowances` rows the dashboard draws.
+(docs/contract.md), the age is checked and a stale snapshot refuses, and the rule is about the lane's own links: at least one
+that the gateway does not hold or call spent until later than a request waits (`cooldowns.holds`, from `quota_gate`: every 429
+held for as long as the provider said). A declared day capacity is not compared: it was a guess, and on 2026-10-04 it stopped
+the rig for twelve hours.
 
 One dispatch per run, at most. Not a loop that fills every free lane: if the endpoint refuses, the reason
 usually applies to the next candidate too, and three refusals in four minutes is precisely the shape of
@@ -191,6 +193,18 @@ ROUTER_CONFIG = os.environ.get("AUTODISPATCH_ROUTER_CONFIG",
 # for the snapshot itself. Absent in every real run.
 LANE_OVERRIDE = os.environ.get("AUTODISPATCH_LANE", "").strip()
 
+# Which provider an endpoint or a prefix is: `provider_map`, read from the registry the mirror carries (the repo's own,
+# beside the router config), installed in /usr/local/lib/free-llm next to this host's other shared modules.
+_MIRROR_REGISTRY = os.path.join(os.path.dirname(ROUTER_CONFIG), "providers-registry.json")
+if os.path.isfile(_MIRROR_REGISTRY):
+    os.environ.setdefault("LITELLM_REGISTRY", _MIRROR_REGISTRY)
+for _base in (os.path.dirname(os.path.abspath(__file__)), "/usr/local/lib/free-llm",
+              os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "litellm")):
+    if os.path.isfile(os.path.join(_base, "provider_map.py")):
+        sys.path.insert(0, _base)
+        break
+import provider_map  # noqa: E402
+
 STATE_DIR = os.environ.get("AUTODISPATCH_STATE", "/var/lib/rig-autodispatch")
 STATE = os.path.join(STATE_DIR, "state.json")
 # The last decision as JSON, for the panel's Now page (`/api/now`, rigcore.panel.now): what was decided, in the
@@ -269,11 +283,10 @@ TASK_COOLOFF_H = float(os.environ.get("AUTODISPATCH_TASK_COOLOFF_H", "24"))
 PROJECT_BACKOFF_STEPS_MIN = (30.0, 60.0, 120.0, 240.0)
 PROJECT_BACKOFF_CAP_H = float(os.environ.get("AUTODISPATCH_PROJECT_BACKOFF_CAP_H", "6"))
 
-# How much of some free provider's day must still be unspent. Deliberately not `budget_gate`'s 0.5: that
-# reserve exists to stop *background sweeps* eating what the rooms need, and a room is the work being
-# reserved for. This is the other question - is there enough day left for a room to finish - and 20% of a
-# free provider's daily capacity is a whole working room by every measurement in `actions.log`.
-MIN_HEADROOM = float(os.environ.get("AUTODISPATCH_MIN_HEADROOM", "0.2"))
+# How long a hold may still run for its link to count as free. `lane_wait` (the gateway) sleeps a request to the earliest
+# return of its chain when that is inside CHAIN_DEADLINE_SECONDS (240) minus a link's minimum (20): a hold shorter than that
+# is waited out inside the room's own call. A per-day hold or a provider spent until its reset is far past it.
+SHORT_HOLD_S = float(os.environ.get("AUTODISPATCH_SHORT_HOLD_S", "180"))
 
 # How old the carried usage snapshot may be. `litellm-usage-push.timer` runs every 15 minutes, so an hour
 # is four missed cycles: by then the number is not "today's spend", it is a guess.
@@ -346,6 +359,7 @@ REFUSAL_CODES = (("the switch is off", "switch_off"), ("the failure breaker", "b
                  ("already opened", "day_cap"), ("something was dispatched", "gap"),
                  ("this scheduler's last attempt failed", "cooloff"),
                  ("every lane this may use is taken", "lanes_full"),
+                 ("has no link a room could start on", "lane_held"),
                  ("the panel would not", "panel_error"), (" cannot be read", "audit_unreadable"))
 
 
@@ -1112,45 +1126,12 @@ def streak_all_bad(judged):
 #
 # The protocol is not the service. `openai/glm-5.3` at `https://opencode.ai/zen/go/v1` is opencode.ai,
 # and `api.groq.com/openai/v1` is groq: any substring test for "openai" misreads both, and this rig has
-# already shipped that mistake twice (fixed in 7de74d8 and a1917b0). `model-usage-json` on the gateway
-# is the resolver of record; these two tables are copied from it verbatim so the two agree by
-# inspection. They cannot be imported - the gateway has no inbound route but `rig-api` (owner decision
-# 2026-09-14) - but they do not have to be trusted on their own either: every name produced here is
-# looked up in `allowances[].provider`, which that same resolver wrote, and a name that is not there is
-# reported as unreadable rather than assumed idle.
-
-
-def endpoint_host(api_base):
-    """The bare host of an endpoint, or "" - the one field that names a service unambiguously."""
-    text = str(api_base or "").strip()
-    if not text:
-        return ""
-    if "//" in text:
-        text = text.split("//", 1)[1]
-    return text.split("/", 1)[0].strip().lower()
-
-
-AS_POLICY_BY_HOST = {
-    "opencode.ai": "opencode-go",
-    "api.llm7.io": "llm7",
-    "generativelanguage.googleapis.com": "google",
-    "integrate.api.nvidia.com": "nim",
-    "openrouter.ai": "openrouter-free",
-    "api.mistral.ai": "mistral",
-    "api.groq.com": "groq",
-    "localhost:11434": "ollama",
-    "127.0.0.1:11434": "ollama",
-}
-
-# The fallback, for a deployment that declares no endpoint of its own (nvidia_nim and ollama both do).
-AS_POLICY = {
-    "gemini": "google", "google": "google", "vertex_ai": "google",
-    "openai": "opencode-go",            # the subscription lane speaks the openai protocol
-    "nvidia_nim": "nim", "nim": "nim",
-    "ollama": "ollama", "ollama_chat": "ollama",
-    "openrouter": "openrouter-free",
-    "mistral": "mistral", "groq": "groq",
-}
+# already shipped that mistake twice (fixed in 7de74d8 and a1917b0). Which endpoint or prefix is which
+# service is `provider_map`'s answer, read from the registry the mirror carries (the gateway is not
+# importable from here - no inbound route but `rig-api`, owner decision 2026-09-14), the same table
+# `model-usage-json` names the usage snapshot's services with. Every name produced here is looked up in
+# `allowances[].provider`, which that resolver wrote, and a name that is not there is reported as
+# unreadable rather than assumed idle.
 
 
 def dispatch_lane():
@@ -1228,8 +1209,7 @@ def lane_chain(lane):
         params = entry.get("litellm_params") or {}
         model = str(params.get("model") or "")
         sdk = model.split("/", 1)[0].lower() if "/" in model else ""
-        host = endpoint_host(params.get("api_base"))
-        service = AS_POLICY_BY_HOST.get(host) or AS_POLICY.get(sdk) or sdk or "?"
+        service = provider_map.basket_of_params(params, bare=True) or sdk or "?"
         deployments.setdefault(str(entry.get("model_name") or ""), []).append(service)
 
     fallbacks = {}
@@ -1302,6 +1282,53 @@ def cooled_out(data, lane, links):
                                              for alias in aliases)))
 
 
+def when(epoch):
+    """`MM-DD HH:MM UTC` of an epoch, for a refusal line."""
+    return time.strftime("%m-%d %H:%M UTC", time.gmtime(float(epoch)))
+
+
+def lane_links_free(data, lane, links, spent_purse, now):
+    """(free, blocked, unknown): which of `links` a room started now could use, from what the gateway says it holds.
+
+    The question is not "how much of a provider's day is left" - nothing here can know that: a provider with no daily quota
+    has none to count, and a declared figure is a guess (2026-10-04 a guessed `day_capacity` stopped the rig for 12 hours
+    while the lane's links answered). It is "does this lane have a link that is not held or spent until later than a request
+    would wait": `usage.json` `cooldowns.holds` is the gateway's own answer (`quota_gate`: every 429 held for as long as the
+    provider said, a provider out until its reset), one row per deployment of each alias in the router's order. A link whose
+    hold ends within SHORT_HOLD_S counts as free: `lane_wait` waits that out inside the room's call.
+
+    A paid link also needs its lane switched on and the purse under PURSE_MAX_PCT - the purse logic is unchanged and is the
+    only place a declared figure still matters (the owner's limits of the paid band, `limits`)."""
+    holds = (data.get("cooldowns") or {}).get("holds") or {}
+    listed = holds.get("aliases") or {}
+    rows = {str(row.get("provider") or ""): row for row in (data.get("allowances") or [])}
+    seen, free, blocked, unknown = {}, [], [], []
+    for alias, service in links:
+        index = seen[alias] = seen.get(alias, -1) + 1
+        deployments = listed.get(alias) or []
+        if index >= len(deployments):
+            unknown.append("%s (behind %s: the gateway lists %d deployment(s) for it)" % (service, alias, len(deployments)))
+            continue
+        row = deployments[index]
+        label = "%s (%s)" % (row.get("model"), service)
+        wait = float(row.get("until") or 0) - now
+        row_paid = service in rows and not rows[service].get("free")
+        if row_paid and not paid_lane_on(data, service):
+            blocked.append({"alias": alias, "model": row.get("model"), "kind": "paid_off", "until": 0,
+                            "line": "%s: the paid link is not switched on in the policy" % label})
+        elif row_paid and spent_purse:
+            blocked.append({"alias": alias, "model": row.get("model"), "kind": "purse", "until": 0,
+                            "line": "%s: %s" % (label, spent_purse)})
+        elif wait > SHORT_HOLD_S:
+            blocked.append({"alias": alias, "model": row.get("model"), "kind": row.get("kind") or "held",
+                            "until": float(row.get("until")),
+                            "line": "%s is %s until %s (%s)" % (label, row.get("kind") or "held", when(row["until"]),
+                                                               row.get("why") or "the gateway holds it")})
+        else:
+            free.append(label)
+    return free, blocked, unknown
+
+
 def budget_ok(lane, links):
     """(True, line) when a room may be started **on this lane**, else (False, why). Every unknown is a
     refusal.
@@ -1311,8 +1338,10 @@ def budget_ok(lane, links):
 
     `lane` is what `dispatch_lane()` read from the canvas and `links` is what `lane_chain()` resolved
     from the router config: the ordered deployments that lane may reach, each named by the policy
-    service that serves it. Everything before the reduction - the version check, the age check, the
-    unreadable-file refusal, the purse - is unchanged and is about the snapshot, not about the lane."""
+    service that serves it. The version check, the age check, the unreadable-file refusal, the router's
+    cooldowns and the purse are about the snapshot and the rig; the lane's own verdict is `lane_links_free`:
+    at least one link that is not held or spent until later than a request waits. There is no day-capacity
+    comparison any more (docs/TASKS/rig-autodispatch-2026-10-04-the-dispatch-gate-is-a-guess)."""
     try:
         with io.open(USAGE_MIRROR, encoding="utf-8") as fh:
             data = json.load(fh)
@@ -1341,90 +1370,27 @@ def budget_ok(lane, links):
                 float(pct), window, PURSE_MAX_PCT)
             break
 
-    rows = {}
-    for row in (data.get("allowances") or []):
-        name = str(row.get("provider") or "")
-        if name and name not in rows:
-            rows[name] = row
-    if not any(row.get("free") and row.get("day_capacity") for row in rows.values()):
-        return False, ("the usage snapshot names no free provider with a day capacity at all - that is "
-                       "not an empty day, it is an unreadable one")
-
-    # Per lane, over this lane's own chain - not the best of all free providers anywhere on the rig.
-    # `ollama` declares a day capacity of 1,000,000 and spends almost none of it, so a maximum taken
-    # across every free row is pinned near 1.0 and the comparison below could never be false: the gate
-    # was a constant True (rig-autodispatch-2026-09-22-the-budget-gate-cannot-refuse-and-never-learns-
-    # which-lane). A local model with unlimited capacity does not make `review`'s quota less spent, and
-    # `review` cannot reach `ollama` at all - its seven deployments are opencode-go, nim and
-    # openrouter-free, and nothing else.
-    #
-    # Still a maximum, deliberately, but over the links of this chain: the question a dispatch asks is
-    # "has this lane anywhere left to go", not "is every link healthy". Requiring all six links of a
-    # fallback chain to have headroom would stop the rig the moment one of them ran out - the milder
-    # shape of the outage 7fc99d3 fixed.
-    services, order = {}, []
-    for alias, service in links:
-        if service not in services:
-            services[service] = alias
+    holds = (data.get("cooldowns") or {}).get("holds") or {}
+    if not holds.get("known"):
+        return False, ("the gateway has not said which links it holds (%s) - a held link is not a free one, so no room "
+                       "starts on a guess" % (str(holds.get("why") or "usage.json carries no cooldowns.holds")[:140]))
+    free, blocked, unknown = lane_links_free(data, lane, links, spent_purse, time.time())
+    order = []
+    for _alias, service in links:
+        if service not in order:
             order.append(service)
-
-    best, best_name, said, paid, unknown = -1.0, "", [], [], []
-    for service in order:
-        row = rows.get(service)
-        if row is None:
-            unknown.append("%s (behind %s, and the snapshot has no row for it)"
-                           % (service, services[service]))
-            continue
-        if not row.get("free"):
-            paid.append(service)
-            continue
-        if not row.get("day_capacity"):
-            unknown.append("%s (free, but the policy declares no day capacity for it)" % service)
-            continue
-        # An unknown percent is not the same as an unused one - treating it as 0% would let a
-        # provider this rig cannot read masquerade as the safest lane in the snapshot, exactly
-        # backwards for a function whose docstring promises "every unknown is a refusal".
-        pct = row.get("percent")
-        headroom = 1.0 - (float(pct) / 100.0) if pct is not None else 0.0
-        # One decimal, not none: `nim` at 0.4% used rounds to "100% of its day left", which reads as a
-        # provider nothing has touched today and is the kind of small dishonesty this gate exists
-        # against.
-        said.append("%s has %s" % (service, "an unreadable share of its day left" if pct is None
-                                   else "%.1f%% of its day left" % (headroom * 100)))
-        if headroom > best:
-            best, best_name = headroom, service
-
     where = "lane %s reaches %s" % (lane, ", ".join(order) if order else "nothing")
-    if best >= MIN_HEADROOM:
-        note = (" (%s, but this lane still has a free link)" % spent_purse) if spent_purse else ""
-        return True, ("budget: %s; %s has %.1f%% of its day left, over the %.0f%% a room needs "
-                      "(snapshot %.0f min old)%s"
-                      % (where, best_name, best * 100, MIN_HEADROOM * 100, age_min, note))
-
-    # No free link left on this lane. A live paid link is still somewhere to go, and saying otherwise
-    # would be the over-blocking 7fc99d3 undid from the other side: `review`'s own first deployment is
-    # the paid subscription, so a lane is not dead merely because its free fallbacks are spent.
-    live_paid = [name for name in paid if paid_lane_on(data, name)]
-    if live_paid and not spent_purse:
-        return True, ("budget: %s; no free provider behind it has %.0f%% of its day left (%s), but its "
-                      "paid link %s is switched on and the purse is under %.0f%% - the work can still "
-                      "go somewhere (snapshot %.0f min old)"
-                      % (where, MIN_HEADROOM * 100,
-                         "; ".join(said) or "it has no free link at all", ", ".join(live_paid),
-                         PURSE_MAX_PCT, age_min))
-
-    why = ["no provider behind lane %s has %.0f%% of its day left" % (lane, MIN_HEADROOM * 100)]
-    if said:
-        why.append("; ".join(said))
-    if paid and spent_purse:
-        why.append("its paid link %s: %s" % (", ".join(paid), spent_purse))
-    elif paid:
-        why.append("its paid link %s is not switched on in the policy" % ", ".join(paid))
+    if free:
+        return True, ("budget: %s; %d of %d link(s) can take a room now (%s; a hold shorter than %.0f min is waited out "
+                      "by the gateway), snapshot %.0f min old%s"
+                      % (where, len(free), len(links), free[0], SHORT_HOLD_S / 60.0, age_min,
+                         (" (%s, but this lane still has a free link)" % spent_purse) if spent_purse else ""))
+    _LAST.update(lane=lane, links=blocked)
+    why = ["lane %s has no link a room could start on: every one is held or spent for longer than the %.0f min a "
+           "request waits" % (lane, SHORT_HOLD_S / 60.0)]
+    why.extend(row["line"] for row in blocked)
     if unknown:
         why.append("unreadable: %s" % "; ".join(unknown))
-    if not said and not paid:
-        why.append("the snapshot says nothing about any of its links (%s)" % ", ".join(order))
-    why.append("headroom at a provider this lane cannot reach is not headroom for this room")
     return False, " - ".join(why)
 
 
diff --git a/devtools-stacks/litellm/provider_map.py b/devtools-stacks/litellm/provider_map.py
new file mode 100644
--- /dev/null
+++ b/devtools-stacks/litellm/provider_map.py
@@ -0,0 +1,316 @@
+# -*- coding: utf-8 -*-
+"""The one answer to "which provider is this" (rig-model-2026-10-04-provider-map-s01/s02/s03).
+
+A route string (`nvidia_nim/x`), a host (`integrate.api.nvidia.com`), an `api_base`, a basket name (`nim`) and a
+registry id (`nvidia_nim`) all name a provider; the gateway's tools each used to carry their own table of those
+names. Every table is derived here from `providers-registry.json` - the file that already says, per provider, its
+`id`, `allowance` (the basket), `prefix`, `api_base`, `env` and `access` - so a provider added to the registry is
+known everywhere at once and nothing in code tests a provider's name.
+
+Registry fields read (all optional but `id`):
+  allowance      the basket the policy, the usage snapshot and the catalogue know it by (default: the id)
+  prefix         the LiteLLM prefix, `nvidia_nim/`
+  route_prefix   the prefix the planner WRITES where it is not `prefix` (the generate API of a local runtime has no
+                 tool calls, so a deployment is written under its chat prefix); a `prefix` row is rewritten to it
+  api_base       its endpoint; the host is a key. `env_derived` values (a base built from an account id) count too
+  hosts          more hosts that serve it, where `api_base` does not say (a native SDK has no base)
+  access         `local` marks the local floor (see `is_local`)
+  owns_bare_prefix  the entry a generic-prefix route with no endpoint is filed under (the subscription lane)
+  store_basket   the name the bench and probe stores file a route under, where it is not the basket
+  adapter        what a local runtime needs: `num_ctx`, `output_reserve`, `params`, `env_alias`
+
+A prefix word (`openai`) shared by several entries names none of them: only a host can. A host two entries share
+names neither. A registry that cannot be read is a loud error (`RegistryError`) the first time a name is asked:
+a wrong basket spends the wrong allowance, so there is no silent fallback. Once read, the last good copy is kept if
+the file later becomes unreadable. Stdlib only: the gateway's callbacks and every tool import this one file.
+"""
+import json
+import os
+import time
+
+# The OpenAI-compatible SDK name: the prefix of every provider with no SDK of its own. It names no provider.
+GENERIC_PREFIX = "openai"
+HERE = os.path.dirname(os.path.abspath(__file__))
+
+
+class RegistryError(RuntimeError):
+    """The provider registry is missing or unreadable."""
+
+
+def registry_path():
+    """`PROVIDER_REGISTRY` or `LITELLM_REGISTRY`, else the live file, else the one beside this module (a checkout)."""
+    explicit = os.environ.get("PROVIDER_REGISTRY") or os.environ.get("LITELLM_REGISTRY")   # the former is the provider-* tools' name
+    if explicit:
+        return explicit
+    for base in ("/etc/litellm", HERE):
+        path = os.path.join(base, "providers-registry.json")
+        if os.path.isfile(path):
+            return path
+    return "/etc/litellm/providers-registry.json"
+
+
+def host_of(url):
+    """The bare lower-case host (and port) of an endpoint, a bare host, or ''. `os.environ/X` is no host."""
+    text = str(url or "").strip().lower()
+    if not text or text.startswith("os.environ/"):
+        return ""
+    if "//" in text:
+        text = text.split("//", 1)[1]
+    text = text.split("/", 1)[0].split("?", 1)[0]
+    return text.rsplit("@", 1)[-1]
+
+
+def _allowance(entry):
+    return str(entry.get("allowance") or entry.get("id") or "")
+
+
+def _word(value):
+    return str(value or "").strip().rstrip("/")
+
+
+class View(object):
+    """Every lookup table, built once from the parsed registry."""
+
+    def __init__(self, data):
+        self.entries = [e for e in ((data or {}).get("providers") or []) if isinstance(e, dict) and e.get("id")]
+        if not self.entries:
+            raise RegistryError("the provider registry lists no providers")
+        self.by_name = {}
+        for entry in self.entries:                     # an allowance wins over another entry's id
+            self.by_name.setdefault(_allowance(entry), entry)
+        for entry in self.entries:
+            self.by_name.setdefault(str(entry["id"]), entry)
+        words, hosts, bases = {}, {}, {}
+        for entry in self.entries:
+            base = str(entry.get("api_base") or "").rstrip("/")
+            if base:
+                bases.setdefault(base, []).append(entry)
+            for key in ("prefix", "route_prefix"):
+                word = _word(entry.get(key))
+                if word and entry not in words.setdefault(word, []):
+                    words[word].append(entry)
+            found = {host_of(entry.get("api_base"))}
+            found |= {host_of(value) for value in (entry.get("env_derived") or {}).values()}
+            found |= {host_of(value) for value in (entry.get("hosts") or [])}
+            for host in found - {""}:
+                hosts.setdefault(host, []).append(entry)
+        self.generic = {GENERIC_PREFIX} | {word for word, rows in words.items() if len(rows) > 1}
+        self.by_word = {word: rows[0] for word, rows in words.items() if word not in self.generic}
+        self.by_host = {host: rows[0] for host, rows in hosts.items() if len(rows) == 1}
+        self.by_base = {base: rows[0] for base, rows in bases.items() if len(rows) == 1}   # exact, `os.environ/X` included
+        self.bare_owner = next((e for e in self.entries if e.get("owns_bare_prefix")), None)
+
+    def at(self, base):
+        """The entry serving this endpoint: its exact `api_base` (two providers can share a host), else its host."""
+        text = str(base or "").strip()
+        return self.by_base.get(text.rstrip("/")) or self.by_host.get(host_of(text))
+
+
+_STATE = {"path": None, "stamp": None, "view": None, "at": 0.0}
+RECHECK_SECONDS = 1.0     # the file is stat()ed at most this often: a planner run asks for a name 10^5 times
+
+
+def reset():
+    """Forget the cached view (a test that rewrites the registry in place)."""
+    _STATE.update(path=None, stamp=None, view=None, at=0.0)
+
+
+def load(path=None):
+    """The `View` of the registry, re-read when the file changes. Raises `RegistryError` when it never was readable."""
+    path = path or registry_path()
+    now = time.monotonic()
+    if _STATE["view"] is not None and _STATE["path"] == path and now - _STATE["at"] < RECHECK_SECONDS:
+        return _STATE["view"]
+    _STATE["at"] = now
+    try:
+        info = os.stat(path)
+        stamp = (info.st_mtime_ns, info.st_size)
+    except OSError as error:
+        if _STATE["view"] is not None and _STATE["path"] == path:
+            return _STATE["view"]
+        raise RegistryError("the provider registry %s cannot be read: %s" % (path, error))
+    if _STATE["view"] is not None and _STATE["path"] == path and _STATE["stamp"] == stamp:
+        return _STATE["view"]
+    try:
+        with open(path, encoding="utf-8") as handle:
+            view = View(json.load(handle))
+    except (OSError, ValueError) as error:
+        if _STATE["view"] is not None and _STATE["path"] == path:
+            return _STATE["view"]
+        raise RegistryError("the provider registry %s cannot be read: %s" % (path, error))
+    _STATE.update(path=path, stamp=stamp, view=view)
+    return view
+
+
+def entry_of(name, bare=False):
+    """The registry entry a basket, id, host, api_base or route names, else None.
+
+    Tried in order: an exact allowance or id; the host of an endpoint; the route's prefix word when only one entry
+    carries it, or when it is itself a basket name; and, with `bare`, a generic prefix goes to the entry that owns it.
+    """
+    text = str(name or "").strip()
+    if not text:
+        return None
+    view = load()
+    entry = view.by_name.get(text) or view.at(text)
+    if entry is not None:
+        return entry
+    word = text.split("/", 1)[0]
+    entry = view.by_word.get(word) or view.by_name.get(word)
+    if entry is None and bare and word in view.generic:
+        return view.bare_owner if word == GENERIC_PREFIX else None
+    return entry
+
+
+def entry_of_params(params, bare=False, exact=False):
+    """The entry a deployment's `litellm_params` spend: its endpoint first (twenty providers share `openai/`), then
+    its route. `exact` matches the `api_base` as the registry writes it, not by host: the reading of a written
+    config or a spend-log row, where a request URL (`.../chat/completions`) is not the endpoint."""
+    params = params or {}
+    base = params.get("api_base")
+    view = load()
+    entry = (view.by_base.get(str(base).strip().rstrip("/")) if exact else view.at(base)) if base else None
+    return entry if entry is not None else entry_of(params.get("model"), bare)
+
+
+def basket_of(name, bare=False):
+    """The basket (allowance) a route, host, id or basket names, or None."""
+    entry = entry_of(name, bare)
+    return _allowance(entry) if entry else None
+
+
+def basket_of_params(params, bare=False, exact=False):
+    entry = entry_of_params(params, bare, exact)
+    return _allowance(entry) if entry else None
+
+
+def deployment_basket(params):
+    """The allowance a written deployment spends: its exact `api_base`'s, else its route prefix's. A generic prefix with
+    no endpoint gives ''; a prefix the registry does not know stays as written."""
+    found = basket_of_params(params, exact=True)
+    if found:
+        return found
+    head = str((params or {}).get("model") or "").split("/", 1)[0]
+    return "" if is_generic(head) else head
+
+
+def store_basket_of(name, bare=False):
+    """The name the bench and probe stores file this route under: its basket, unless the entry says otherwise."""
+    entry = entry_of(name, bare)
+    return str(entry.get("store_basket") or _allowance(entry)) if entry else None
+
+
+def is_generic(word):
+    """True for a prefix that names no provider (`openai`, or any shared by several registry entries)."""
+    return str(word or "").split("/", 1)[0] in load().generic
+
+
+def prefix_of(name):
+    """The LiteLLM prefix WORD a basket's deployments carry (`nvidia_nim` for `nim`), or None when it has none of its
+    own (it is served through the generic prefix, or the name is unknown)."""
+    entry = entry_of(name)
+    word = _word(entry.get("route_prefix") or entry.get("prefix")) if entry else ""
+    return word if word and word not in load().generic else None
+
+
+def route_prefix(name):
+    """The prefix, with its slash, the planner writes in front of a model id for this basket; '' when unknown."""
+    entry = entry_of(name)
+    return str(entry.get("route_prefix") or entry.get("prefix") or "") if entry else ""
+
+
+def route_prefixes():
+    """Every prefix the planner writes, in registry order, without repeats."""
+    seen = []
+    for entry in load().entries:
+        value = str(entry.get("route_prefix") or entry.get("prefix") or "")
+        if value and value not in seen:
+            seen.append(value)
+    return seen
+
+
+def env_of(name):
+    """The first environment variable holding the key of this provider, or None (a local runtime has no key)."""
+    entry = entry_of(name)
+    if not entry or entry.get("secret") is False:
+        return None
+    return (entry.get("env") or [None])[0]
+
+
+def base_of(name):
+    """The `api_base` a deployment of this basket must carry: the endpoint, where the prefix is a generic one that
+    names no endpoint of its own; else None (the SDK brings its own)."""
+    entry = entry_of(name)
+    if not entry or not entry.get("api_base"):
+        return None
+    word = _word(entry.get("route_prefix") or entry.get("prefix"))
+    return str(entry["api_base"]) if word in load().generic else None
+
+
+def names_of(name):
+    """Every spelling of one provider: the name given, its basket, its id and its prefix words."""
+    text = str(name or "")
+    entry = entry_of(text)
+    found = {text}
+    if entry:
+        found |= {_allowance(entry), str(entry["id"])}
+        found |= {_word(entry.get(key)) for key in ("prefix", "route_prefix")} - load().generic
+    return {n for n in found if n}
+
+
+def account_names(name):
+    """The two names one account is filed under, its basket and its registry id (`nim`, `nvidia_nim`); {name} when unknown."""
+    entry = entry_of(name)
+    return {_allowance(entry), str(entry["id"])} if entry else {str(name)}
+
+
+def names_of_params(params):
+    """Every name a deployment can be filed under: its exact `api_base`'s basket and id, and its route prefix's
+    spellings (a generic prefix such as `openai` names none)."""
+    params = params or {}
+    entry = load().by_base.get(str(params.get("api_base") or "").strip().rstrip("/"))
+    found = account_names(_allowance(entry)) if entry else set()
+    head = str(params.get("model") or "").split("/", 1)[0]
+    if head and not is_generic(head):
+        found |= names_of(head)
+    return {name for name in found if name}
+
+
+def same_account(first, second):
+    """True when two names are one account: the basket and the registry id of one entry, or the same name."""
+    one, two = entry_of(first), entry_of(second)
+    return str(first) == str(second) or (one is not None and one is two)
+
+
+def is_local(name, api_base=None):
+    """True when the route, basket or endpoint is served by this machine (registry `access: local`)."""
+    entry = load().at(api_base) if api_base else None
+    entry = entry if entry is not None else entry_of(name)
+    return bool(entry) and entry.get("access") == "local"
+
+
+def local_entries():
+    return [e for e in load().entries if e.get("access") == "local"]
+
+
+def local_entry_of(name):
+    """The local registry entry a route or basket names, else None."""
+    entry = entry_of(name)
+    return entry if entry is not None and entry.get("access") == "local" else None
+
+
+def adapter(name):
+    """The `adapter` object of an entry; {} when it has none."""
+    entry = entry_of(name)
+    found = entry.get("adapter") if entry else None
+    return found if isinstance(found, dict) else {}
+
+
+def written_route(model):
+    """`model` under the prefix the planner writes for its provider (`ollama/x` -> `ollama_chat/x`), else unchanged."""
+    text = str(model or "")
+    for entry in load().entries:
+        old, new = str(entry.get("prefix") or ""), str(entry.get("route_prefix") or "")
+        if old and new and old != new and text.startswith(old):
+            return new + text[len(old):]
+    return text
diff --git a/devtools-stacks/review-panel/pages/now.html b/devtools-stacks/review-panel/pages/now.html
index d406d12..8a00151 100644
--- a/devtools-stacks/review-panel/pages/now.html
+++ b/devtools-stacks/review-panel/pages/now.html
@@ -67,6 +67,7 @@ addDict({
     n_weatherDown: "Автозапуск не відповідає.", n_weatherRooms: "Живих кімнат: {n}", n_weatherAsks: "{n} чекають на тебе",
     n_weatherQuiet: "{n} мовчать", n_weatherStuck: "{n} застрягли", n_weatherService: "службових: {n}",
     w_lanes_full: "Нові кімнати не відкриваються", d_lanes_full: "Усі місця для кімнат зайняті: {active} з {max_active}.",
+    w_lane_held: "Нові кімнати не відкриваються: lane без вільної ланки", d_lane_held: "{line}",
     w_breaker: "Автозапуск зупинив запобіжник", d_breaker: "Три останні кімнати завершилися погано. Потрібно скинути вручну.",
     w_day_cap: "Ліміт кімнат на добу вичерпано", d_day_cap: "Нові кімнати відкриються завтра.",
     w_gap: "Автозапуск чекає паузи між кімнатами", d_gap: "",
@@ -114,6 +115,7 @@ addDict({
     n_weatherDown: "The dispatcher is not answering.", n_weatherRooms: "Live rooms: {n}", n_weatherAsks: "{n} wait for you",
     n_weatherQuiet: "{n} are quiet", n_weatherStuck: "{n} are stuck", n_weatherService: "service: {n}",
     w_lanes_full: "New rooms are not being opened", d_lanes_full: "Every room slot is taken: {active} of {max_active}.",
+    w_lane_held: "New rooms are not being opened: the lane has no free link", d_lane_held: "{line}",
     w_breaker: "The breaker stopped autodispatch", d_breaker: "The last three rooms ended badly. Someone has to reset it.",
     w_day_cap: "Today's room cap is spent", d_day_cap: "New rooms open tomorrow.",
     w_gap: "Autodispatch waits between rooms", d_gap: "",
@@ -192,7 +194,7 @@ function whyOf(d){
   const w = d.why || {code: "unknown"};
   const known = k => DICT.uk[k] !== undefined;
   const code = known("w_" + w.code) ? w.code : "refused";
-  return {code, held: !!w.held, vars: {active: w.active, max_active: w.max_active, at: w.until ? utc(w.until) : ""},
+  return {code, held: !!w.held, vars: {active: w.active, max_active: w.max_active, at: w.until ? utc(w.until) : "", line: w.line || w.detail || ""},
           detail: known("w_" + w.code) ? "" : (w.detail || ""), stale: w.stale};
 }
 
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
