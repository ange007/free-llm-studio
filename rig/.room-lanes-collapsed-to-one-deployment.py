#!/usr/bin/env python3
"""Room lanes keep a chain, and a spent provider is not asked - on the gateway (LXC 104).

rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment. Measured 2026-10-04 on the gateway: `code`, `review`
and `reasoning` each had ONE deployment (nvidia_nim nemotron-3-super) and no fallbacks, on a provider that answers
429 above ~40 requests a minute for the whole account (926 in 30 minutes, rooms in error/retrying). Rules that
are each reasonable left nothing behind the head, and a provider whose daily allowance was already known to be
spent (OpenRouter `:free`, 0 of 1000) was still asked 2831 times in 30 minutes.

  gateway (104)   /usr/local/bin/model-plan   + `widen_lane`: a room lane (code, review, reasoning, plan, strong)
                                                short of 3 links on 2 providers is widened one rule at a time -
                                                an unrated model behind the rated ones, then a midchain_unsafe
                                                provider as the LAST link, then a floor 10 and 20 points lower -
                                                each relaxation printed; never a deny, an exclusion, a missing
                                                key, a request cap under the lane's request_tokens, a measured
                                                failure, or a paid provider. A lane left under 2 links raises one
                                                warn notice through rig-notify naming what it dropped and why
                                                (on `--apply --write` only). `quota_gate.handler` is added to
                                                the callbacks when the module is installed.
                  /etc/litellm/quota_gate.py  new: `async_filter_deployments` - takes the deployments of a spent
                                                provider out of the candidate list until its reset: OpenRouter
                                                `:free` while free_left == 0 until free_reset, Cloudflare under
                                                10% of its limit until reset, a provider paused in providers.yaml
                                                with a retry_after (from 00:00 UTC of that date). Fails open on
                                                any unreadable file. One journal line per provider per change.

/etc/litellm/config.yaml is NOT touched here: the live config changes only when you run `model-plan --apply
--write` (the steps are printed at the end).

The change is carried as unified diffs against the repo files at the commit before it (`BASE`, origin/main),
applied by exact context: a hunk whose context is not in the live file exits non-zero and writes nothing (the
live file has drifted - look before going on). The live md5 of every patched file is printed against the md5 of
origin/main. Files that do not exist yet are created and never overwritten. Nothing is restarted or enabled here.

Usage:  python3 this.py [--root DIR] [--check]      (--root prefixes every path, for a rehearsal;
                                                     --check only says what would happen)
Idempotent; every touched file gets a .bak-<slug> copy beside it; Python is `ast`-checked before writing.
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import sys

SLUG = "room-lanes-collapsed-to-one-deployment"
BASE = "3da4c7b"
# repo path -> (live path, mode for a NEW file or None to keep the existing file's)
TARGETS = {
    "devtools-stacks/litellm/model-plan": ("/usr/local/bin/model-plan", None),
    "devtools-stacks/litellm/quota_gate.py": ("/etc/litellm/quota_gate.py", 0o644),
}
# md5 of each patched file at BASE (origin/main when this was written): what the live file should be before.
BASE_MD5 = {
    "devtools-stacks/litellm/model-plan": "8191585c09c7e1ba5019520f7519f09e",
}
STEPS = """
Installed on the gateway. Next, as root on the gateway, in this order:

  1. model-plan --apply                           # preview only: writes config.yaml.proposed and prints the diff;
                                                  # read `code`/`review`/`reasoning` (3 links, 3 providers, the
                                                  # relaxations named) - the live config does not change
  2. model-plan --apply --write                   # installs; adds quota_gate.handler to the callbacks, writes the
                                                  # chains, reloads litellm (the callback is loaded with it)
  3. journalctl -u litellm --since -2min | grep -E "quota_gate|Traceback"   # the module loaded, no traceback;
                                                  # while openrouter-credits.json says free_left 0 there is ONE
                                                  # line "quota_gate: openrouter is out of the candidate lists"
  4. python3 -c "import yaml;c=yaml.safe_load(open('/etc/litellm/config.yaml'));print(c['router_settings']['fallbacks'][:3])"

A lane that still cannot reach two links raises one warn notice (kind lane-short-<lane>) in the rig's notices.
"""

DIFF = r'''
diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index 1ead932..5aa0ba3 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -1429,6 +1429,30 @@ def chain_deadline_hooked(cfg):
 # << a-chain-has-no-wall-clock
 
 
+# rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment >>
+QUOTA_GATE_MODULE = "/etc/litellm/quota_gate.py"
+QUOTA_GATE_CALLBACK = "quota_gate.handler"
+
+
+def quota_gate_hooked(cfg):
+    """List `quota_gate.handler` in litellm_settings.callbacks when the module is installed. Returns True when
+    it had to be added. Why: a provider whose daily allowance is spent answered every request with a 429
+    (2831 in 30 minutes, 2026-10-04); the gate takes it out of the candidate list until its reset.
+    """
+    if not os.path.exists(QUOTA_GATE_MODULE):
+        return False
+    settings = cfg.setdefault("litellm_settings", {}) or {}
+    cfg["litellm_settings"] = settings
+    callbacks = settings.get("callbacks") or []
+    if isinstance(callbacks, str):
+        callbacks = [callbacks]
+    if QUOTA_GATE_CALLBACK in callbacks:
+        return False
+    settings["callbacks"] = list(callbacks) + [QUOTA_GATE_CALLBACK]
+    return True
+# << rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment
+
+
 # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung >>
 # Pay-as-you-go money is spent by one explicit last rung. The pure rules (the queue, the invariant, the
 # gate's decision) live in `last_chance.py` beside this file (installed to /etc/litellm): this section is
@@ -4429,6 +4453,164 @@ def alias_stale_links(cfg, plan):
     return added, removed
 
 
+# rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment >>
+# Every room lane keeps a chain. Each rule the planner applies is reasonable alone (quality-first heads, twins
+# obey lane rules, no google mid-chain, request caps, a paused band) and together they left `code`, `review`
+# and `reasoning` ONE deployment each - nvidia_nim nemotron-3-super - with no fallbacks, on a provider that
+# answers 429 above ~40 requests a minute for the whole account (926 in 30 minutes, 2026-10-04). A lane that is
+# short is widened here, one rule at a time and in this order, and every rule relaxed is said in the output:
+#   1. an unrated model may sit behind the rated ones;
+#   2. a `midchain_unsafe` provider may be the LAST link;
+#   3. a lower quality floor (10, then 20 points under the lane's).
+# What is never relaxed: a deny, the lane's own exclusions, a missing key, a measured failure, a context or a
+# request cap under the lane's `request_tokens`, the price ceiling, and money (paid providers stay out).
+WIDEN_LINKS = 3
+WIDEN_PROVIDERS = 2
+WIDEN_FLOOR_STEPS = (10, 20)
+WIDEN_NOTES = {}              # lane -> {"relaxed": [...], "short": bool, "dropped": [(id, provider, reason)]}
+
+
+def _widen_ok(rows):
+    return len(rows) >= WIDEN_LINKS and len({r.get("provider") for r in rows}) >= WIDEN_PROVIDERS
+
+
+def widen_blocker(m, tier, pol, name):
+    """Why a candidate may not enter this lane under ANY relaxation; empty when it may."""
+    if m.get("provider") in LOCAL_SERVICES:
+        return "the local floor is placed by the chain itself"
+    if m.get("_purse_spent"):
+        return "its purse is spent"
+    hard = dict(tier or {}, min_quality=0, admit=[""])    # `admit` "" is the shortcut that sits after every hard check
+    if not eligible(m, hard, pol, name):
+        return m.get("denied_reason") or (
+            "it cannot call tools" if m.get("tool_call") is False
+            else "its context is under the lane's %d tokens" % request_tokens_for(tier, pol)
+            if (m.get("context") or 0) else "its context is unknown")
+    if unfit_reason(m, pol)[0]:
+        return "agent_unfit: " + str(unfit_reason(m, pol)[1])[:60]
+    big = big_for(m)
+    if big.get("tools_ok") is False:
+        return "its tool call was measured failing"
+    if big_unusable(m):
+        return "it does not answer at 30k, or answers wrongly"
+    return ""
+
+
+def widen_lane(name, tier, models, pol, picked, verify=None):
+    """`(picked, relaxed, dropped)`: the lane's chain, brought to `WIDEN_LINKS` links on `WIDEN_PROVIDERS`
+    providers when candidates exist at all, with the relaxations it took and the candidates it left out.
+    """
+    if name not in AGENT_LANES or not picked or _widen_ok(picked):
+        return picked, [], []
+    unsafe = set(pol.get("midchain_unsafe") or ())
+    floor = float((tier or {}).get("min_quality") or 0)
+    inside = {(m.get("provider"), str(m.get("id"))) for m in picked}
+    paid = {p for p, ok in (pol.get("paid") or {}).items() if ok}
+    pool, dropped = [], []
+    for m in models:
+        if (m.get("provider"), str(m.get("id"))) in inside:
+            continue
+        why = "its provider is paid" if m.get("provider") in paid else widen_blocker(m, tier, pol, name)
+        if why:
+            dropped.append((str(m.get("id")), str(m.get("provider")), why))
+            continue
+        have, _cat = rating_of(m, name, tier)
+        if have is None:
+            have = m.get("quality")
+        pool.append((m, have))
+    local = [m for m in picked if m.get("provider") in LOCAL_SERVICES]
+    chain = [m for m in picked if m.get("provider") not in LOCAL_SERVICES]
+    last = None                                              # the one midchain_unsafe link, kept at the end
+    relaxed = []
+    steps = [("rated at the lane's floor, left out by the chain's own ordering", floor, False, False),
+             ("an unrated model behind the rated ones", floor, True, False),
+             ("a midchain_unsafe provider as the last link", floor, True, True)]
+    for points in WIDEN_FLOOR_STEPS:
+        steps.append(("a floor %d points lower (%g)" % (points, floor - points), floor - points, True, True))
+    taken = set(inside)
+
+    def rows():
+        return chain + ([last] if last is not None else []) + local
+
+    # Two passes over the same steps: first with no two links of one provider in a row (what a fallback is
+    # for), then, only if the lane is still short, allowing it - the same service twice beats one deployment.
+    steps = [step + (False,) for step in steps] + [step + (True,) for step in steps]
+    for label, lowest, allow_unrated, allow_unsafe, adjacent_ok in steps:
+        if _widen_ok(rows()):
+            break
+        cands = [(m, have) for m, have in pool
+                 if (m.get("provider"), str(m.get("id"))) not in taken
+                 and (have is None and allow_unrated or have is not None and have >= lowest)]
+        # rated before unrated, a measured tool call before an unmeasured one, then the better rating, then
+        # the larger allowance
+        cands.sort(key=lambda mh: (mh[1] is None, big_for(mh[0]).get("tools_ok") is not True,
+                                   -(mh[1] or 0), -(mh[0].get("capacity") or 0)))
+        added = []
+        safe = [c for c in cands if c[0].get("provider") not in unsafe]
+        while safe and not _widen_ok(rows()):
+            used = {r.get("provider") for r in chain}
+            tail = chain[-1].get("provider") if chain else None
+            ordered = ([c for c in safe if c[0].get("provider") not in used]
+                       + [c for c in safe if c[0].get("provider") != tail] + (safe if adjacent_ok else []))
+            if not ordered:
+                break
+            m = ordered[0][0]
+            safe = [c for c in safe if c[0] is not m]
+            taken.add((m.get("provider"), str(m.get("id"))))
+            if verify is not None and not verify(m):
+                dropped.append((str(m.get("id")), str(m.get("provider")), "it did not answer the live probe"))
+                continue
+            m["_relaxed"] = label
+            chain.append(m)
+            added.append(m)
+        if allow_unsafe and last is None and not _widen_ok(rows()):
+            for m, _have in [c for c in cands if c[0].get("provider") in unsafe]:
+                taken.add((m.get("provider"), str(m.get("id"))))
+                if verify is not None and not verify(m):
+                    dropped.append((str(m.get("id")), str(m.get("provider")), "it did not answer the live probe"))
+                    continue
+                m["_relaxed"] = label
+                last = m
+                added.append(m)
+                break
+        if added:
+            relaxed.append((label, [str(m.get("id")) for m in added]))
+    for m, have in pool:
+        if (m.get("provider"), str(m.get("id"))) not in taken:
+            dropped.append((str(m.get("id")), str(m.get("provider")),
+                            "rated %s, under the lowest floor tried (%g)" % (have, floor - WIDEN_FLOOR_STEPS[-1])
+                            if have is not None else "no rating and nothing admits it"))
+    return rows(), relaxed, dropped
+
+
+def widen_report(name, picked, relaxed, dropped):
+    """The lines for the plan output, and the record the notice at the end of the run reads."""
+    for label, ids in relaxed:
+        print("   %s: widened - %s: %s" % (name, label, ", ".join(i[:40] for i in ids)))
+    providers = len({m.get("provider") for m in picked})
+    WIDEN_NOTES[name] = {"relaxed": relaxed, "short": len(picked) < 2, "dropped": dropped,
+                         "links": len(picked), "providers": providers}
+    if not _widen_ok(picked):
+        print("   %s: [!!] only %d link(s) on %d provider(s) after every relaxation"
+              % (name, len(picked), providers))
+    if relaxed or not _widen_ok(picked):
+        by_reason = {}
+        for i, p, w in dropped:
+            by_reason.setdefault((p, w[:70]), []).append(i)
+        for (p, w), ids in sorted(by_reason.items(), key=lambda kv: -len(kv[1]))[:8]:
+            print("   %s: left out %-12s %2d model(s): %s  (%s)" % (name, p, len(ids), ", ".join(x[:26] for x in ids[:3]), w))
+
+
+def widen_notice(lane, row):
+    """The one warn notice for a lane left with fewer than two links: names the dropped candidates."""
+    drops = "; ".join("%s on %s: %s" % (i[:36], p, w[:70]) for i, p, w in row["dropped"][:10]) or "none were left"
+    notify_warn("model-plan: lane %s was planned with %d link(s) on %d provider(s) even after relaxing the "
+                "rules (unrated allowed, a midchain_unsafe provider last, a lower floor). A lane with one "
+                "deployment has nowhere to go when its provider answers 429. Candidates left out: %s"
+                % (lane, row["links"], row["providers"], drops), "lane-short-%s" % lane)
+# << rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment
+
+
 # rig-model-2026-09-27-tests-on-model-plans-pure-selection-functions >>
 def plan_lane(name, tier, models, pol, prober=None, store=None, timeout=30, force=False,
               scorer=None, score_top=3, usage_now=None, heads_taken=None):
@@ -4492,6 +4674,16 @@ def plan_lane(name, tier, models, pol, prober=None, store=None, timeout=30, forc
     if second is not picked:
         picked = second[:1] + spread_providers(name, second[1:], pol)
     picked = busy_fallback(name, picked, full, pol)     # rig-model-2026-10-01
+    # rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment: a room lane is never left on one deployment
+    # while a candidate exists. Probed like every other link when a prober is given (a refused one stays out).
+    if name in AGENT_LANES and picked:
+        def _answers(m):
+            if prober is None:
+                return True
+            r = prober.probe_cached(m["provider"], m["id"], timeout=timeout, force=force, store=store)
+            return bool(r.get("ok") or r.get("slow") or probe_failure_kind(r.get("error") or "") == "busy")
+        picked, relaxed, dropped = widen_lane(name, tier, models, pol, picked, verify=_answers)
+        widen_report(name, picked, relaxed, dropped)
     if picked:
         prov0 = picked[0]["provider"]
         BOOKED[prov0] = BOOKED.get(prov0, 0) + int(usage_now.get(name) or 0)
@@ -4869,6 +5061,10 @@ def main():
             print("   [!!] %s" % lc_note)
         print()
     # << rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
+    if args.write:                                # rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment
+        for lane, row in sorted(WIDEN_NOTES.items()):
+            if row["short"]:
+                widen_notice(lane, row)
     # agent-lanes-survive-one-provider >>
     if LANE_SUMMARY:
         print("Agent lane heads (lead penalty 0 = passes every condition to lead; real latency from the "
@@ -5272,6 +5468,9 @@ def main():
     if lead_hooked(cfg):                          # rig-model-2026-10-04-a-presiding-service-for-planning-and-review
         print("   lead_gate.handler added FIRST in litellm_settings.callbacks: only the rig's own single-shot "
               "callers may call the lead lane")
+    if quota_gate_hooked(cfg):                    # rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment
+        print("   %s added to litellm_settings.callbacks: a provider whose daily allowance is spent leaves the "
+              "candidate lists until its reset" % QUOTA_GATE_CALLBACK)
     mirrored = local_context_fallbacks(cfg)
     if mirrored:
         print("   ollama: context_window_fallbacks mirror the ordinary chain for %s - an oversize prompt "
diff --git a/devtools-stacks/litellm/quota_gate.py b/devtools-stacks/litellm/quota_gate.py
new file mode 100644
index 0000000..01aaf0c
--- /dev/null
+++ b/devtools-stacks/litellm/quota_gate.py
@@ -0,0 +1,173 @@
+# -*- coding: utf-8 -*-
+"""A provider whose daily allowance is known to be spent is not asked until its clock resets
+(rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment, item 2).
+
+Measured on the gateway 2026-10-04: the OpenRouter `:free` band was spent (openrouter-credits.json
+`free_left` 0 of 1000, reset at 00:00 UTC) and the gateway still sent 2831 requests there in 30 minutes,
+each answered with a 429 - a round-trip per request for an answer the account's own file had already given.
+
+This is a `CustomLogger.async_filter_deployments` hook: the router asks it for the candidate list of the
+requested group and it returns the list without the deployments of every provider that is spent. A request
+therefore never opens a spent provider; the router moves to the next link at once.
+
+A provider is spent when, and only until its own reset:
+  * openrouter - `openrouter-credits.json` `free_left` <= 0 until `free_reset` (epoch seconds). Only the
+    `:free` deployments (`openrouter/free`, `...:free`): a priced model draws on the credit balance instead.
+  * cloudflare - `cloudflare-credits.json` `left` below 10% of `limit` until `reset`.
+  * a provider in `providers.yaml` `paused:` with a `retry_after` date (a Mistral quota 402, the OpenRouter
+    band): out until 00:00 UTC of that date, the moment `model-plan` itself stops treating it as paused.
+    A `-free` basket (`openrouter-free`) applies to the free deployments of its provider only.
+
+Fails open. A file that is missing, unreadable or not what it should be gives no verdict, and a hook that
+raises returns the list it was given: the gate may only ever remove a deployment on positive evidence.
+
+One journal line per provider per state change (spent / back), never per request.
+"""
+import json
+import os
+import time
+
+try:
+    from litellm.integrations.custom_logger import CustomLogger
+except Exception:                                           # noqa: BLE001 - tests import this without litellm
+    class CustomLogger(object):                             # type: ignore[no-redef]
+        pass
+
+ETC = os.environ.get("QUOTA_GATE_DIR", "/etc/litellm")
+OPENROUTER_FILE = os.path.join(ETC, "openrouter-credits.json")
+CLOUDFLARE_FILE = os.path.join(ETC, "cloudflare-credits.json")
+POLICY_FILE = os.environ.get("LITELLM_POLICY", os.path.join(ETC, "providers.yaml"))
+CLOUDFLARE_FLOOR = 0.10
+READ_EVERY = float(os.environ.get("QUOTA_GATE_READ_EVERY", "20"))   # seconds the answer is reused
+
+# LiteLLM prefix of a deployment -> the provider name this file uses (the basket names the policy pauses).
+PREFIX_OF = {"nim": "nvidia_nim", "google": "gemini", "openrouter-free": "openrouter",
+             "openrouter": "openrouter", "mistral": "mistral", "groq": "groq", "cloudflare": "cloudflare"}
+
+
+def _json(path):
+    try:
+        with open(path, encoding="utf-8") as handle:
+            data = json.load(handle)
+        return data if isinstance(data, dict) else None
+    except Exception:                                       # noqa: BLE001 - no file, no verdict
+        return None
+
+
+def _number(value):
+    try:
+        return float(value)
+    except (TypeError, ValueError):
+        return None
+
+
+def _paused(path):
+    """{basket: epoch of the return} from `providers.yaml` `paused:`, only rows with a return date."""
+    try:
+        import datetime
+        import yaml
+        with open(path, encoding="utf-8") as handle:
+            data = yaml.safe_load(handle) or {}
+        rows = data.get("paused") or {}
+        out = {}
+        for name, rule in rows.items():
+            until = str((rule or {}).get("retry_after") or "") if isinstance(rule, dict) else ""
+            if not until:
+                continue
+            day = datetime.datetime.strptime(until[:10], "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
+            out[str(name)] = day.timestamp()
+        return out
+    except Exception:                                       # noqa: BLE001
+        return {}
+
+
+def spent_now(now=None, openrouter=None, cloudflare=None, policy=None):
+    """{provider: (until epoch, why, free_only)} for every provider known to be out until its reset.
+
+    The three paths are parameters so a test can point them at a fixture. A reading that cannot be made
+    leaves its provider out of the answer - which is what "fail open" means here.
+    """
+    now = time.time() if now is None else now
+    out = {}
+    row = _json(openrouter or OPENROUTER_FILE)
+    if row:
+        left, reset = _number(row.get("free_left")), _number(row.get("free_reset"))
+        if left is not None and reset is not None and left <= 0 and now < reset:
+            out["openrouter"] = (reset, "the :free band is spent (free_left %d)" % int(left), True)
+    row = _json(cloudflare or CLOUDFLARE_FILE)
+    if row:
+        left, limit, reset = _number(row.get("left")), _number(row.get("limit")), _number(row.get("reset"))
+        if (left is not None and limit and reset is not None and left < CLOUDFLARE_FLOOR * limit
+                and now < reset):
+            out["cloudflare"] = (reset, "under %d%% of the day's allowance is left (%d of %d)"
+                                 % (int(CLOUDFLARE_FLOOR * 100), int(left), int(limit)), False)
+    for basket, until in _paused(policy or POLICY_FILE).items():
+        if now >= until:
+            continue
+        free_only = basket.endswith("-free")
+        provider = PREFIX_OF.get(basket, basket[:-5] if free_only else basket)
+        if provider not in out:
+            out[provider] = (until, "paused in providers.yaml (%s)" % basket, free_only)
+    return out
+
+
+def provider_of(deployment):
+    """(provider, is_free_route) of one router deployment, from its LiteLLM params."""
+    params = (deployment or {}).get("litellm_params") or {}
+    model = str(params.get("model") or "")
+    base = str(params.get("api_base") or "")
+    head = model.split("/", 1)[0]
+    if "cloudflare" in base or head == "cloudflare":
+        provider = "cloudflare"
+    else:
+        provider = PREFIX_OF.get(head, head)
+    free = model.endswith(":free") or model.rsplit("/", 1)[-1] == "free"
+    return provider, free
+
+
+def keep(deployment, spent):
+    """False when this deployment belongs to a provider that is spent."""
+    provider, free = provider_of(deployment)
+    hit = spent.get(provider)
+    if not hit:
+        return True
+    return not (free or not hit[2])
+
+
+class QuotaGate(CustomLogger):
+    def __init__(self):
+        super().__init__()
+        self._read_at = 0.0
+        self._spent = {}
+        self._said = {}                                      # provider -> True while it was last said spent
+
+    def _verdict(self):
+        now = time.time()
+        if now - self._read_at >= READ_EVERY:
+            self._read_at = now
+            try:
+                self._spent = spent_now(now)
+            except Exception:                               # noqa: BLE001 - no verdict, nothing filtered
+                self._spent = {}
+            for provider, (until, why, _free) in self._spent.items():
+                if not self._said.get(provider):
+                    self._said[provider] = True
+                    print("quota_gate: %s is out of the candidate lists until %s - %s"
+                          % (provider, time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(until)), why))
+            for provider in [p for p, said in self._said.items() if said and p not in self._spent]:
+                self._said[provider] = False
+                print("quota_gate: %s is back in the candidate lists" % provider)
+        return self._spent
+
+    async def async_filter_deployments(self, model, healthy_deployments, messages,
+                                       request_kwargs=None, parent_otel_span=None):
+        try:
+            spent = self._verdict()
+            if not spent:
+                return healthy_deployments
+            return [d for d in healthy_deployments if keep(d, spent)]
+        except Exception:                                   # noqa: BLE001 - never remove on an error
+            return healthy_deployments
+
+
+handler = QuotaGate()
'''


def split_diff(text):
    """{repo path: {"new": bool, "hunks": [[(op, line), ...]]}} from a `git diff` (no binary files)."""
    files, current, hunk = {}, None, None
    for line in text.split("\n"):
        if line.startswith("diff --git "):
            current, hunk = {"new": False, "hunks": []}, None
            files[line.split(" b/", 1)[1].strip()] = current
        elif current is None:
            continue
        elif line.startswith("new file mode"):
            current["new"] = True
        elif line.startswith("@@"):
            hunk = []
            current["hunks"].append(hunk)
        elif hunk is not None and line[:1] in (" ", "-", "+"):
            hunk.append((line[0], line[1:]))
        elif line.startswith("\\"):
            sys.exit("a diff line without a trailing newline is not supported: " + line)
    return files


def find(lines, block):
    n = len(block)
    return [i for i in range(len(lines) - n + 1) if lines[i:i + n] == block]


def patch_text(src, hunks, path):
    """(new text, state): "done" when every hunk is already in, else "applied". Exits on a miss."""
    lines = src.split("\n")
    todo, done = [], 0
    for hunk in hunks:
        old = [t for op, t in hunk if op in " -"]
        new = [t for op, t in hunk if op in " +"]
        if find(lines, new):
            done += 1
        else:
            todo.append((old, new))
    if not todo:
        return src, "done"
    if done:
        sys.exit("%s: some hunks are already in and some are not - a partial install, look before going on" % path)
    for old, new in todo:
        where = find(lines, old)
        if len(where) != 1:
            sys.exit("%s: a hunk's context was found %d times (the live file has drifted from %s): %r"
                     % (path, len(where), BASE, old[:2]))
        lines[where[0]:where[0] + len(old)] = new
    return "\n".join(lines), "applied"


def check(text, real):
    first = text.split("\n", 1)[0]
    if real.endswith(".py") or first.startswith("#!") and "python" in first:
        ast.parse(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    files = split_diff(DIFF)
    missing = sorted(set(TARGETS) - set(files))
    if missing:
        sys.exit("the diff does not carry: %s" % ", ".join(missing))
    plan = []
    for repo, (live, mode) in sorted(TARGETS.items()):
        real = args.root + live
        spec = files[repo]
        if spec["new"]:
            text = "\n".join(t for op, t in spec["hunks"][0] if op == "+") + "\n"
            if os.path.exists(real):
                have = io.open(real, encoding="utf-8").read()
                if have != text:
                    sys.exit("%s exists and is not what this change installs - refusing to overwrite it" % real)
                plan.append((real, have, "done", mode, True))
            else:
                plan.append((real, text, "applied", mode, True))
        else:
            src = io.open(real, encoding="utf-8").read()
            live_md5 = hashlib.md5(io.open(real, "rb").read()).hexdigest()
            print("%s: md5 %s %s" % (real, live_md5, "= origin/main at %s" % BASE if live_md5 == BASE_MD5.get(repo)
                                     else "differs from origin/main at %s (the hunks are matched by context "
                                          "below; a miss stops the install)" % BASE))
            text, state = patch_text(src, spec["hunks"], real)
            plan.append((real, text, state, mode, False))
        check(plan[-1][1], real)
    for real, text, state, mode, new in plan:
        if state == "done":
            print("%s: already installed" % real)
            continue
        if args.check:
            print("%s: would be %s" % (real, "created" if new else "patched"))
            continue
        if os.path.exists(real):
            shutil.copy2(real, real + ".bak-" + SLUG)
        os.makedirs(os.path.dirname(real), exist_ok=True)
        tmp = real + ".tmp-" + SLUG
        io.open(tmp, "w", encoding="utf-8", newline="\n").write(text)
        if os.path.exists(real):
            shutil.copymode(real, tmp)
        else:
            os.chmod(tmp, mode or 0o644)
        os.replace(tmp, real)
        assert io.open(real, encoding="utf-8").read() == text
        print("%s: %s" % (real, "created" if new else "patched (backup %s.bak-%s)" % (real, SLUG)))
    if not args.check:
        print(STEPS)


if __name__ == "__main__":
    main()
