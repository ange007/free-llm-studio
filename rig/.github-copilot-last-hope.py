#!/usr/bin/env python3
"""GitHub Copilot as the rig's last hope: the gateway (LXC 104) half and the panel page (LXC 109) half.

rig-model-2026-10-04-github-copilot-last-hope. Owner decision 2026-10-04: connect Copilot fully, as the last-chance
fallback and as the last link of the single-shot lane `lead`. What changes:

  gateway (104)   /etc/litellm/copilot_quota.py        NEW: the one reader of Copilot's quota - the account's own
                                                        token (sku, requests left this month, reset date), the
                                                        owner's 30% reserve, requests per day
                  /usr/local/bin/provider-discover      + the Copilot path: lists the signed-in account's models
                                                        through LiteLLM's own Authenticator, records the plan
                  /usr/local/bin/model-plan             + `last_hope:` - the last link of `lead`, a link of
                                                        `last-chance` after the free links, never a room lane; its
                                                        capacity comes from the token
                  /etc/litellm/quota_gate.py            + Copilot is skipped while its allowance above the reserve
                                                        (or today's share of it) is spent, until the reset
                  /usr/local/bin/provider-state         + `quota` on the Copilot row of providers-state.json
                  /usr/local/bin/model-widen            + a sweep never probes a last-hope provider
                  /etc/litellm/providers-registry.json  + `discover: copilot` on the github_copilot entry
                  /etc/litellm/providers.yaml           - `provider_rpm.github_copilot: 3` and
                                                          `capacity.github_copilot: 6` (the hard-coded figures this
                                                          replaces); + `last_hope:` and `copilot_owner_reserve:`
  devtools (109)  /usr/local/share/review-panel/pages/providers.html   the card's plan line and the new reasons

providers.yaml is rewritten by timers, so it is edited by line, never replaced; every other file is patched by
exact context from unified diffs against the repo at `BASE` (origin/main when this was written). The live md5 of
each is printed against BASE's: a file that has drifted is patched only if every hunk's context is still there,
and a miss exits non-zero having written nothing. Nothing is restarted or enabled here; the operator's commands
are printed at the end, in order.

Usage:  python3 this.py [--host gateway|devtools] [--root DIR] [--apply]
        no --apply: report only (what is installed, what would change); nothing is written.
        --root prefixes every path, for a rehearsal against a copy.
Idempotent: a second run says "already installed". Every touched file gets a .bak-github-copilot-last-hope copy
beside it; Python, JSON and YAML are parsed before anything is written.
"""
import argparse
import ast
import hashlib
import io
import json
import os
import re
import shutil
import sys

SLUG = "github-copilot-last-hope"
BASE = "c784a38"
POLICY_REPO = "devtools-stacks/litellm/providers.yaml"
# repo path -> (live path, mode of a NEW file or None, md5 at BASE or None for a new file, md5 after install)
HOSTS = {
    "gateway": {
        "devtools-stacks/litellm/copilot_quota.py": ("/etc/litellm/copilot_quota.py", 0o644, None,
                                                     "fc0447776577bb37f6378cbca22b1a3d"),
        "devtools-stacks/litellm/model-plan": ("/usr/local/bin/model-plan", None,
                                               "e20b271a956a96e7869c9cc4e334dad0", "35f260a79eb203d6edf621778b273273"),
        "devtools-stacks/litellm/model-widen": ("/usr/local/bin/model-widen", None,
                                                "28d1ed235b9545a6d6f084ab30170346", "ec25394559e6f9d54c45ffb737fcbc6d"),
        "devtools-stacks/litellm/provider-discover": ("/usr/local/bin/provider-discover", None,
                                                      "f188a3e128ed407357cca0b33d2b907f",
                                                      "49d3a0f93ff9f9f5f926bab9a5d7fb73"),
        "devtools-stacks/litellm/provider-state": ("/usr/local/bin/provider-state", None,
                                                   "d0b5fdc21110c15c83348b8055500c72",
                                                   "2c2766c86570eb81259308f74703246e"),
        "devtools-stacks/litellm/quota_gate.py": ("/etc/litellm/quota_gate.py", None,
                                                  "d463471013b0fafd55354a425198de65", "fe93b31d345add4335d5c7fffdbc1eec"),
        "devtools-stacks/litellm/providers-registry.json": ("/etc/litellm/providers-registry.json", None,
                                                            "1b879a027f766a73f5809451df945eb7",
                                                            "bc8001f49ce8ebcd85ccd9e5263f80c8"),
        POLICY_REPO: ("/etc/litellm/providers.yaml", None, None, None),
    },
    "devtools": {
        "devtools-stacks/review-panel/pages/providers.html": (
            "/usr/local/share/review-panel/pages/providers.html", None,
            "93dcbc8b5c4b76f18de1c1cead559ba5", "296f8418d1ab39688195d7ad79b064fb"),
    },
}

# providers.yaml, by line. The two figures this replaces carry the stamp of the script that wrote them.
STAMP = "rig/.github-copilot-quota-is-monthly-not-daily.py, 2026-09-16"
OLD_FIGURES = re.compile(r"^  github_copilot: [36]   # " + re.escape(STAMP) + r"\n", re.M)
LAST_HOPE = """# GitHub Copilot is a few hundred requests a month shared with the owner's own editor: only ever the LAST link
# of `lead` and a link of `last-chance` (model-plan), never a link of a room lane. Its capacity is derived from
# its own token by copilot_quota.py - no number for it belongs in `capacity` or `provider_rpm`.
last_hope:
- github_copilot
"""
RESERVE = """# The share of Copilot's monthly chat requests the rig leaves untouched for the owner's own editor (0 to 0.9).
# The one setting of the quota; the rest comes from the token.
copilot_owner_reserve: 0.3
"""

STEPS = {"gateway": """
Installed on the gateway. Next, as root on the gateway (104), in this order. Nothing before step 4 changes routing.

  1. provider-discover github_copilot                  # read-only: the account's models and its plan (sku, requests
                                                       # left, the owner's reserve, per day); a token that expired is
                                                       # refreshed by LiteLLM's own code, nothing else is written
  2. provider-discover github_copilot --write          # the models into model-catalog.json (basket github_copilot)
  3. model-plan --apply                                # preview: read `== lead` (Copilot as the last two links, marked
                                                       # "last hope") and `== last-chance`; writes no live file
  4. model-plan --apply --write                        # installs the lanes and reloads litellm, which loads
                                                       # copilot_quota.py and the new quota_gate.py
  5. journalctl -u litellm --since -3min | grep -E "quota_gate|Traceback"      # no traceback
  6. provider-state                                    # providers-state.json gets `quota` for the panel card

Then the panel, on the devtools host (109), also in this order:

  7. python3 devtools-stacks/rig-core/install --ref <sha> --source-tar -   # rigcore (panel/provider_state, providers)
  8. python3 rig/.github-copilot-last-hope.py --host devtools --apply       # the page; then the same without --apply
                                                                            # must say "already installed"

The operator's proof - ONE real call forced onto the Copilot link of `lead` (costs 1 of the month's requests). On the
gateway, find the link, then on 109 call it with the bridge key (the lane refuses every other key):

  grep -B2 "model: github_copilot/" /etc/litellm/config.yaml | grep "model_name: lead"        # e.g. lead-fb4
  LINK=lead-fb4        # the FIRST of the lines above (the strongest model, kimi-k3)
  # on 109:
  URL=$(grep '^LITELLM_URL=' /etc/rig.conf | cut -d= -f2- | tr -d '"');
  KEY=$(grep '^LITELLM_KEY=' /opt/stacks/oh-telegram/.env | cut -d= -f2- | tr -d '"');
  curl -sS -m 150 "$URL/v1/chat/completions" -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \\
    -d '{"model":"'$LINK'","max_tokens":16,"messages":[{"role":"user","content":"Answer with the single word: ok"}]}' \\
    | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d.get("model"), "|", d["choices"][0]["message"]["content"][:40])'

It passes when it prints the Copilot model's name and an answer (not an HTTP error).
""", "devtools": """
Installed on the devtools host. The page reads the card's plan line from providers-state.json, which `provider-state`
(gateway, step 6) writes; it appears on the next carry of the mirror (about two minutes).
"""}

DIFF = r'''
diff --git a/devtools-stacks/litellm/copilot_quota.py b/devtools-stacks/litellm/copilot_quota.py
new file mode 100644
index 0000000..1372d05
--- /dev/null
+++ b/devtools-stacks/litellm/copilot_quota.py
@@ -0,0 +1,247 @@
+# -*- coding: utf-8 -*-
+"""GitHub Copilot's quota, read from the account's own token - the one place that knows it.
+
+rig-model-2026-10-04-github-copilot-last-hope. The cached token LiteLLM keeps for the signed-in account
+(`/root/.config/litellm/github_copilot/api-key.json`, refreshed in-process by LiteLLM's own `Authenticator`,
+never by code of ours) carries the plan: `sku`, `limited_user_quotas` ({chat, completions}, the requests LEFT
+this month: measured 2026-10-04, `completions` had fallen 2000 -> 1919 while the token was re-read) and
+`limited_user_reset_date`. Everything that needs to know how much Copilot can be spent asks here, and nobody
+writes the figure down: `model-plan` (capacity), `quota_gate` (skip it while spent), `provider-discover`
+(the plan it records) and `provider-state` (the panel card).
+
+The monthly budget is shared with the owner's own editor, so the rig never takes all of it: OWNER_RESERVE of
+the month's chat requests stays untouched. What is left above the reserve is spread over the days until the
+reset - requests per day, the unit `capacity` is in.
+
+A paid plan (Pro, Pro+, Business, Enterprise) carries no `limited_user_quotas`: its allowance is the month's
+premium requests, and the token does not say how many are used. Until an API that does is wired in, the
+allowance comes from PLAN_DEFAULTS (GitHub's published figures), assumed untouched, and the answer says
+`source: "default"` so the card can say it is an estimate.
+
+Pure rules take plain dicts and a clock; the only I/O is `read_token`, `read_state`, `write_state` and
+`credentials` (which asks LiteLLM for the live token - needed only to LIST models). Nothing here returns or
+prints the token's secret except `credentials`, whose result goes straight into a request header.
+"""
+import calendar
+import json
+import math
+import os
+import subprocess
+import time
+
+TOKEN_FILE = os.environ.get("COPILOT_TOKEN_FILE", "/root/.config/litellm/github_copilot/api-key.json")
+STATE_FILE = os.environ.get("COPILOT_QUOTA_STATE", "/etc/litellm/copilot-quota.json")
+LITELLM_PYTHON = "/root/.local/share/uv/tools/litellm/bin/python"
+
+# THE setting: the share of the month's chat requests the rig leaves for the owner's own editor. The policy
+# (`providers.yaml`, key POLICY_KEY) may override it; the settings registry
+# (docs/research/2026-10-04-settings-review.md) will expose that key later.
+OWNER_RESERVE = 0.30
+POLICY_KEY = "copilot_owner_reserve"
+
+# THE table: a plan's monthly allowance in requests, used only when the token states none. First match on a
+# substring of the sku wins, so `pro_plus` stands before `pro`. The unknown sku gets the smallest figure.
+PLAN_DEFAULTS = (("free", 200), ("pro_plus", 1500), ("proplus", 1500), ("enterprise", 1000),
+                 ("business", 300), ("pro", 300), ("individual", 300))
+UNKNOWN_PLAN = 200
+DAY = 86400
+
+
+def reserve(policy=None):
+    """The owner's reserve as a share in [0, 0.9]: the policy's `copilot_owner_reserve`, else OWNER_RESERVE.
+    A value that is not a number is ignored - a typo must not hand the owner's share to the rig."""
+    try:
+        value = float((policy or {}).get(POLICY_KEY))
+        if 0 <= value <= 0.9:
+            return value
+    except (TypeError, ValueError):
+        pass
+    return OWNER_RESERVE
+
+
+def allowance_for(sku):
+    """The monthly requests a plan gives, by its sku, from PLAN_DEFAULTS."""
+    sku = str(sku or "").lower()
+    for part, requests in PLAN_DEFAULTS:
+        if part in sku:
+            return requests
+    return UNKNOWN_PLAN
+
+
+def _add_month(epoch):
+    stamp = time.gmtime(epoch)
+    year, month = stamp.tm_year, stamp.tm_mon + 1
+    if month == 13:
+        year, month = year + 1, 1
+    day = min(stamp.tm_mday, calendar.monthrange(year, month)[1])
+    return float(calendar.timegm((year, month, day, stamp.tm_hour, stamp.tm_min, stamp.tm_sec)))
+
+
+def _next_reset(now):
+    """The first of the next month 00:00 UTC: when GitHub renews premium requests, for a plan whose token
+    states no reset date."""
+    stamp = time.gmtime(now)
+    return _add_month(calendar.timegm((stamp.tm_year, stamp.tm_mon, 1, 0, 0, 0)))
+
+
+def _day(now):
+    return time.strftime("%Y-%m-%d", time.gmtime(now))
+
+
+def _midnight_after(now):
+    return float((int(now) // DAY + 1) * DAY)
+
+
+def read_token(path=None):
+    """The plan fields of the cached token, or None when it is absent or unreadable. The secret is dropped
+    here: what comes back is safe to log."""
+    try:
+        with open(path or TOKEN_FILE, encoding="utf-8") as handle:
+            raw = json.load(handle)
+    except Exception:                                           # noqa: BLE001 - no token, no verdict
+        return None
+    if not isinstance(raw, dict):
+        return None
+    quotas = raw.get("limited_user_quotas")
+    return {"sku": str(raw.get("sku") or ""),
+            "quotas": quotas if isinstance(quotas, dict) else {},
+            "reset": raw.get("limited_user_reset_date"),
+            "expires_at": raw.get("expires_at")}
+
+
+def read_state(path=None):
+    try:
+        with open(path or STATE_FILE, encoding="utf-8") as handle:
+            data = json.load(handle)
+        return data if isinstance(data, dict) else {}
+    except Exception:                                           # noqa: BLE001
+        return {}
+
+
+def write_state(state, path=None):
+    """Atomic; a refusal to write (read-only host, no permission) is not an error: the state is a memory of
+    the month's total and the day's start, and the answer is still right without it."""
+    path = path or STATE_FILE
+    try:
+        tmp = path + ".tmp"
+        with open(tmp, "w", encoding="utf-8") as handle:
+            json.dump(state, handle, indent=1, sort_keys=True)
+        os.replace(tmp, path)
+        return True
+    except Exception:                                           # noqa: BLE001
+        return False
+
+
+def derive(token, now, share=OWNER_RESERVE, prior=None):
+    """The quota as the rig may spend it, and the state to remember. `(answer, state)`.
+
+    answer: sku, source ("token" | "default"), total, left (requests left this month), reserve (requests the
+    owner keeps), usable (left above the reserve), days_left, per_day, reset (epoch), spent (bool),
+    spent_until (epoch, or None), spent_why.
+
+    The total is not in the token (it carries what is LEFT), so it is the largest figure seen this period -
+    the first read of a period is taken to be the full allowance. A plan with no counter in its token (or a
+    cache whose period is over) is `source: "default"`: the allowance of PLAN_DEFAULTS, taken as untouched.
+    """
+    prior = prior or {}
+    sku = token.get("sku") or ""
+    quotas = token.get("quotas") or {}
+    chat = quotas.get("chat")
+    reset = token.get("reset")
+    reset = float(reset) if isinstance(reset, (int, float)) and reset > 0 else None
+    renewed = False
+    if reset is None:
+        reset = _next_reset(now)
+    while reset <= now:                  # a stale cache: its period is over, so the allowance is back
+        reset = _add_month(reset)
+        renewed = True
+    period = int(reset)
+    same_period = prior.get("period") == period and not renewed
+    default = allowance_for(sku)
+    if isinstance(chat, (int, float)) and not renewed:
+        source, left = "token", int(chat)
+        total = max(left, int(prior.get("total") or 0) if same_period else 0)
+    else:
+        source = "default"
+        total = left = default
+    reserved = int(math.ceil(round(total * share, 6)))      # round: 200 * 0.3 must be 60, not 60.0000001
+    usable = max(0, left - reserved)
+    days_left = max(1, int(math.ceil((reset - now) / float(DAY))))
+    per_day = usable // days_left
+    if usable and not per_day:
+        per_day = 1
+    today = _day(now)
+    # The day's own budget is fixed when the day starts, so a day cannot be spent twice by re-deriving it
+    # after each call: calls today = what was left at the start less what is left now.
+    if same_period and prior.get("day") == today and prior.get("day_left") is not None:
+        day_left, day_budget = int(prior["day_left"]), int(prior.get("day_budget") or 0)
+    else:
+        day_left, day_budget = left, per_day
+    used_today = max(0, day_left - left)
+    spent_until, why = None, ""
+    if usable <= 0:
+        spent_until = reset
+        why = "the owner's reserve is all that is left (%d of %d requests this month)" % (left, total)
+    elif day_budget and used_today >= day_budget:
+        spent_until = _midnight_after(now)
+        why = "today's share is used (%d of %d requests)" % (used_today, day_budget)
+    answer = {"sku": sku, "source": source, "total": total, "left": left, "reserve": reserved,
+              "reserve_share": share, "usable": usable, "days_left": days_left, "per_day": per_day,
+              "used_today": used_today, "day_budget": day_budget, "reset": int(reset),
+              "spent": spent_until is not None, "spent_until": int(spent_until) if spent_until else None,
+              "spent_why": why}
+    state = {"period": period, "total": total, "day": today, "day_left": day_left, "day_budget": day_budget}
+    return answer, state
+
+
+def summary(policy=None, now=None, persist=False, token_path=None, state_path=None):
+    """`derive()` over the live token and the remembered state, or None when Copilot has no token here.
+    `persist` writes the state back when it changed (a new period or day, a larger total) - the callers on
+    a timer say so; a per-request caller (`quota_gate`) does not."""
+    now = time.time() if now is None else now
+    token = read_token(token_path)
+    if token is None:
+        return None
+    prior = read_state(state_path)
+    answer, state = derive(token, now, reserve(policy), prior)
+    if persist and state != {k: prior.get(k) for k in state}:
+        write_state(state, state_path)
+    return answer
+
+
+def per_day_for(answer, multiplier=None):
+    """Requests per day for one model: the day's figure divided by what one call costs in premium requests
+    (a model whose `billing.multiplier` is 3 spends the quota three times as fast). 0 without an answer."""
+    if not answer:
+        return 0
+    try:
+        cost = max(1, int(math.ceil(float(multiplier)))) if multiplier else 1
+    except (TypeError, ValueError):
+        cost = 1
+    return int(answer.get("per_day") or 0) // cost
+
+
+def _from_litellm():
+    from litellm.llms.github_copilot.authenticator import Authenticator
+    from litellm.llms.github_copilot.common_utils import get_copilot_default_headers
+    authenticator = Authenticator()
+    key = authenticator.get_api_key()
+    return {"key": key, "base": authenticator.get_api_base(), "headers": get_copilot_default_headers(key)}
+
+
+def credentials():
+    """`(api_key, api_base, headers)` from LiteLLM's own `Authenticator` - it refreshes the token itself - or
+    raises. Used only to LIST models; the key goes straight into a request header and nowhere else.
+
+    In the litellm venv it is an import; anywhere else the venv's interpreter is asked, over a pipe."""
+    try:
+        data = _from_litellm()
+    except ImportError:
+        here = os.path.dirname(os.path.abspath(__file__))
+        code = ("import json, sys; sys.path.insert(0, %r); import copilot_quota; "
+                "print(json.dumps(copilot_quota._from_litellm()))" % here)
+        done = subprocess.run([LITELLM_PYTHON, "-c", code], capture_output=True, text=True, timeout=90)
+        if done.returncode != 0:
+            raise RuntimeError("LiteLLM's Authenticator could not give a token: %s" % done.stderr.strip()[-160:])
+        data = json.loads(done.stdout.strip().splitlines()[-1])
+    return data["key"], (data.get("base") or "https://api.githubcopilot.com"), data.get("headers") or {}
diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index 7f94a13..755eb3a 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -1586,16 +1586,18 @@ def split_by_last_chance(models, pol):
     return LAST_CHANCE.split_pool(models, pol, last_chance_registry())
 
 
-def plan_last_chance(marked, pol):
+def plan_last_chance(marked, pol, hope=()):
     """The `last-chance` lane: the marked providers' tool-capable models, provider by provider in the
-    configured order (the panel's number), best first within one provider.
+    configured order (the panel's number), best first within one provider. The `hope` rows (last-hope
+    providers, GitHub Copilot: they cost no money) stand after the free links of the queue and before the
+    first priced one - at its end when the queue holds no priced link.
 
     The order is the owner's, so none of the reorder passes an ordinary lane goes through (adjacency, one
     head per provider, ...) is applied: a queue that a scoring pass could shuffle is not a queue. Each
     candidate still passes `eligible()` - deny list, key, the 70000-token request size and the provider's
     request cap - and must be measured or declared tool-capable.
     """
-    if LAST_CHANCE is None or not marked:
+    if LAST_CHANCE is None or not (marked or hope):
         return []
     tier = last_chance_tier(pol)
     registry = last_chance_registry()
@@ -1620,7 +1622,18 @@ def plan_last_chance(marked, pol):
         names = LAST_CHANCE.names_of({"last_chance": {basket: 1}}, registry)
         picked.extend([row for row in ranked if str(row.get("provider") or "") in names]
                       [:int(pol.get("last_chance_per_provider") or LAST_CHANCE_PER_PROVIDER)])
-    return picked
+    hopeful = [dict(row) for row in hope]
+    for row in hopeful:
+        for flag in LANE_FLAGS:
+            row.pop(flag, None)
+    hopeful = [row for row in hopeful if eligible(row, tier, pol, LAST_CHANCE_LANE) and row.get("tool_call")]
+    normalize_pool(hopeful, LAST_CHANCE_LANE, tier)
+    for row in hopeful:
+        weighted_score(row, tier.get("want") or "quality", tier, LAST_CHANCE_LANE)
+    hopeful = sorted(hopeful, key=lambda row: stable_key(row, LAST_CHANCE_LANE))
+    hopeful = hopeful[:int(pol.get("last_hope_per_lane") or LAST_HOPE_PER_LANE)]
+    place = next((n for n, row in enumerate(picked) if not LAST_CHANCE.row_is_free(row)), len(picked))
+    return picked[:place] + hopeful + picked[place:]
 
 
 def no_free_head(name, tier, pool, picked, pol):
@@ -1741,9 +1754,10 @@ def lead_eligible(item, tier, pol):
     return True, ""
 
 
-def plan_lead(free_pool, marked_pool, pol):
+def plan_lead(free_pool, marked_pool, pol, hope=()):
     """The `lead` lane: the lead providers' tool-capable models (the owner's order, best first inside one
-    provider), then the strongest free models by rating, neighbours on different providers. Returns rows.
+    provider), then the strongest free models by rating, neighbours on different providers, then - last of
+    all - the best of the `hope` rows (the last-hope providers'; see below). Returns rows.
 
     A marked provider's PRICED rows are offered only while its `paid:` switch is on (`openrouter-watch` and
     `opencode-usage` turn it off at the money cap or the spent purse, and the lane stops spending with it); a
@@ -1797,12 +1811,76 @@ def plan_lead(free_pool, marked_pool, pol):
         if lead_eligible(row, tier, pol)[0]:
             free.append(row)
     free.sort(key=best_first)
-    return LEAD.chain(marked, free, per_provider=int(pol.get("lead_per_provider") or LEAD_PER_PROVIDER),
-                      free_per_provider=int(pol.get("lead_free_per_provider") or LEAD_FREE_PER_PROVIDER),
-                      max_len=int(pol.get("lead_chain_max") or LEAD_CHAIN_MAX))
+    chain = LEAD.chain(marked, free, per_provider=int(pol.get("lead_per_provider") or LEAD_PER_PROVIDER),
+                       free_per_provider=int(pol.get("lead_free_per_provider") or LEAD_FREE_PER_PROVIDER),
+                       max_len=int(pol.get("lead_chain_max") or LEAD_CHAIN_MAX))
+    # rig-model-2026-10-04-github-copilot-last-hope: the last-hope providers are the LAST links, after the cap,
+    # so a long free chain can never push them off the end.
+    seen = {(str(r.get("provider") or ""), str(r.get("id") or "")) for r in chain}
+    tail = []
+    for row in rated(hope):
+        ok, why = lead_eligible(row, tier, pol)
+        if not ok:
+            print("   lead: last hope %s/%s skipped: %s" % (row.get("provider"), str(row.get("id"))[:40], why))
+        elif row["_lead_rating"] is not None and row["_lead_rating"] >= float(tier.get("min_quality") or 0):
+            tail.append(row)
+    tail.sort(key=lambda row: (-row["_lead_rating"], -int(row.get("context") or 0), str(row.get("id") or "")))
+    return chain + [row for row in tail[:int(pol.get("last_hope_per_lane") or LAST_HOPE_PER_LANE)]
+                    if (str(row.get("provider") or ""), str(row.get("id") or "")) not in seen]
 # << rig-model-2026-10-04-a-presiding-service-for-planning-and-review
 
 
+# rig-model-2026-10-04-github-copilot-last-hope >>
+# A last-hope provider (`last_hope:` in providers.yaml - GitHub Copilot: a small monthly allowance shared with
+# the owner's own editor) is never a head or a middle link of a room lane, which makes hundreds of calls. It is
+# the LAST link of the lane `lead` (single-shot: split, review, scout) and sits in the `last-chance` queue after
+# the free links and before any priced one. Its capacity is its own token's: `copilot_quota` derives requests
+# per day from what is left this month above the owner's reserve; nothing about it is written down in
+# providers.yaml. `quota_gate` skips it while that is spent, the way it skips any spent provider.
+def _load_copilot_quota():
+    import importlib.util
+    here = os.path.dirname(os.path.abspath(__file__))
+    for base in (here, "/etc/litellm"):
+        path = os.path.join(base, "copilot_quota.py")
+        if not os.path.isfile(path):
+            continue
+        spec = importlib.util.spec_from_file_location("copilot_quota", path)
+        module = importlib.util.module_from_spec(spec)
+        try:
+            spec.loader.exec_module(module)
+        except Exception as error:                                # noqa: BLE001
+            print("  [!!] %s: %s" % (path, str(error)[:90]))
+            continue
+        return module
+    return None
+
+
+COPILOT = _load_copilot_quota()
+LAST_HOPE_PER_LANE = 2           # models taken from the last-hope providers into one lane
+
+
+def last_hope_names(pol):
+    """Every name the policy's `last_hope:` providers go by (basket, registry id, LiteLLM prefix)."""
+    baskets = [str(name) for name in (pol.get("last_hope") or []) if name]
+    if LAST_CHANCE is None or not baskets:
+        return set(baskets)
+    return LAST_CHANCE.names_of({"last_hope": {name: 1 for name in baskets}}, last_chance_registry(),
+                                "last_hope")
+
+
+def last_hope_capacity(prov, row, pol):
+    """Requests per day for a row of a last-hope provider, from its account's own token; None for any other
+    provider (the policy's `capacity` still decides there) or when the quota cannot be read (then the policy's
+    figure, or zero, stands - a provider whose allowance is unknown does not lead anything)."""
+    if COPILOT is None or str(prov) != "github_copilot" or str(prov) not in last_hope_names(pol):
+        return None
+    answer = COPILOT.summary(pol)
+    if not answer:
+        return None
+    return COPILOT.per_day_for(answer, row.get("premium_multiplier"))
+# << rig-model-2026-10-04-github-copilot-last-hope
+
+
 def notify_warn(text, kind):
     """One warn notice through the rig's own notice path (rig-notify writes the notices file first)."""
     try:
@@ -4928,6 +5006,9 @@ def main():
             if not midchain_ok_as_primary and prov in set(pol.get("midchain_unsafe") or ()):
                 continue
             m["capacity"] = cap_for(prov, m["id"])
+            live = last_hope_capacity(prov, m, pol)     # rig-model-2026-10-04-github-copilot-last-hope
+            if live is not None:
+                m["capacity"] = live
             # For a subscription the account is more accurate than a hand-written number: the purse is
             # shared, and it says outright how many steps this particular model still affords.
             from_purse = purse_capacity(m, pol)
@@ -4950,6 +5031,14 @@ def main():
     lead_pool = [dict(m) for m in models if str(m.get("provider") or "") in lead_names]
     if lead_only:
         models = [m for m in models if str(m.get("provider") or "") not in lead_only]
+    # rig-model-2026-10-04-github-copilot-last-hope: the last-hope providers' rows leave the pool every room
+    # lane plans from; only the lanes `lead` and `last-chance` read them.
+    hope_names = last_hope_names(pol)
+    hope_pool = [dict(m) for m in models if str(m.get("provider") or "") in hope_names]
+    if hope_pool:
+        models = [m for m in models if str(m.get("provider") or "") not in hope_names]
+        print("  %d of them are last hope (%s): kept out of every room lane" % (len(hope_pool), ", ".join(
+            sorted({str(m.get("provider")) for m in hope_pool}))))
     # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: from here on `models` is what
     # the ordinary lanes plan from; a marked provider's rows are in `lc_models` and nowhere else.
     models, lc_models = split_by_last_chance(models, pol)
@@ -5087,7 +5176,7 @@ def main():
         print("== %s  (presiding service: %s; request %d tokens; %d s per call; not probed)"
               % (LEAD_LANE, ", ".join(lead_baskets(pol)) or "nothing marked - the strongest free models",
                  int(lead_t["request_tokens"]), int(lead_t["timeout"])))
-        lead_rows = plan_lead(models, lead_pool, pol)
+        lead_rows = plan_lead(models, lead_pool, pol, hope_pool)
         if lead_rows:
             plan[LEAD_LANE] = lead_rows
             for n, m in enumerate(lead_rows):
@@ -5095,28 +5184,31 @@ def main():
                 print("   %s %-40s %-16s rating %s  %s"
                       % ("first   " if n == 0 else "then %-3d" % n, m["id"][:40], m["provider"],
                          "%.1f" % m["_lead_rating"] if m.get("_lead_rating") is not None else " -",
-                         ("lead place %d" % (marked_here + 1)) if marked_here is not None else "free"))
+                         ("lead place %d" % (marked_here + 1)) if marked_here is not None
+                         else ("last hope" if str(m.get("provider") or "") in hope_names else "free")))
         else:
             print("   [!!] no model passes the lane's conditions (tool calls, %d tokens of context): the lane "
                   "will not exist and its callers use `strong`" % int(lead_t["request_tokens"]))
         print()
     # << rig-model-2026-10-04-a-presiding-service-for-planning-and-review
     lc_note = ""
-    if LAST_CHANCE is not None and last_chance_baskets(pol) and (not args.tier or args.tier == LAST_CHANCE_LANE):
+    queue_names = ", ".join(last_chance_baskets(pol) + sorted({str(m.get("provider")) for m in hope_pool}))
+    if (LAST_CHANCE is not None and (last_chance_baskets(pol) or hope_pool)
+            and (not args.tier or args.tier == LAST_CHANCE_LANE)):
         print("== %s  (queue: %s; request %d tokens; not probed - a probe would spend money)"
-              % (LAST_CHANCE_LANE, ", ".join(last_chance_baskets(pol)),
-                 int(last_chance_tier(pol)["request_tokens"])))
-        queue_rows = plan_last_chance(lc_models, pol)
+              % (LAST_CHANCE_LANE, queue_names, int(last_chance_tier(pol)["request_tokens"])))
+        queue_rows = plan_last_chance(lc_models, pol, hope_pool)
         if queue_rows:
             plan[LAST_CHANCE_LANE] = queue_rows
             for n, m in enumerate(queue_rows):
-                print("   %s %-40s %-16s (place %d in the queue)"
+                place = LAST_CHANCE.rank_of(m["provider"], pol, last_chance_registry())
+                print("   %s %-40s %-16s (%s)"
                       % ("first   " if n == 0 else "then %-3d" % n, m["id"][:40], m["provider"],
-                         (LAST_CHANCE.rank_of(m["provider"], pol, last_chance_registry()) or 0) + 1))
+                         "place %d in the queue" % (place + 1) if place is not None else "last hope: no money"))
         else:
             lc_note = ("the last-chance queue (%s) has no tool-capable model that passes the lane's conditions "
                        "at %d tokens - the lane will not exist and the ladder ends at plan-paid"
-                       % (", ".join(last_chance_baskets(pol)), int(last_chance_tier(pol)["request_tokens"])))
+                       % (queue_names, int(last_chance_tier(pol)["request_tokens"])))
             print("   [!!] %s" % lc_note)
         print()
     # << rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
@@ -5297,7 +5389,9 @@ def main():
         _tier = (((POLICY_CACHE or {}).get("tiers") or {}).get(alias) or {})
         # The lane `lead` is in the owner's order and the rating's, and a twin or a pin would only reorder it.
         is_lead = LEAD is not None and alias == LEAD_LANE
-        if not is_lead:
+        # The queue's order is the owner's too: a twin on another provider would be put ahead of the last-hope
+        # allowance, or behind it, against the order the lane states.
+        if not is_lead and alias != LAST_CHANCE_LANE:
             picked = twin_first(picked, {"planned": [m for m in models if not m.get("_purse_spent")
                                                        and _twin_fits(m, _tier, alias)]})
         pin = None if is_lead else pinned_head(alias, entries)
diff --git a/devtools-stacks/litellm/model-widen b/devtools-stacks/litellm/model-widen
index 13a96da..4f7d671 100755
--- a/devtools-stacks/litellm/model-widen
+++ b/devtools-stacks/litellm/model-widen
@@ -225,8 +225,11 @@ def main():
 
     candidates = []
     declined = []
+    # A last-hope provider (GitHub Copilot: a few hundred requests a month, shared with the owner's editor) is
+    # never measured by a sweep: every probe would spend the allowance that is kept for the last link.
+    last_hope = set(policy.get("last_hope") or [])
     for provider, items in (catalog.get("models") or {}).items():
-        if provider not in enabled or provider in paused or provider == "ollama":
+        if provider not in enabled or provider in paused or provider == "ollama" or provider in last_hope:
             continue
         for item in items:
             mid = str(item.get("id") or "")
diff --git a/devtools-stacks/litellm/provider-discover b/devtools-stacks/litellm/provider-discover
index 27317e2..95408fe 100755
--- a/devtools-stacks/litellm/provider-discover
+++ b/devtools-stacks/litellm/provider-discover
@@ -243,6 +243,84 @@ def inherit_quality(rows):
     return rows
 
 
+# --------------------------------------------------------------------------------------- GitHub Copilot
+# rig-model-2026-10-04-github-copilot-last-hope. Copilot has no key to ask with: LiteLLM's own `Authenticator`
+# holds the signed-in token and refreshes it, so the listing goes through `copilot_quota.credentials()` and
+# the account's own `/models` endpoint. The plan (sku, requests left, the owner's reserve, the reset date) is
+# `copilot_quota.summary()`'s answer and is recorded beside the models.
+def copilot_module():
+    """`copilot_quota`, or None when it is not installed beside this script or in /etc/litellm."""
+    try:
+        import importlib
+        for base in (os.path.dirname(os.path.abspath(__file__)), "/etc/litellm"):
+            if base not in sys.path:
+                sys.path.insert(0, base)
+        return importlib.import_module("copilot_quota")
+    except Exception:                                             # noqa: BLE001
+        return None
+
+
+def policy():
+    try:
+        import yaml
+        return yaml.safe_load(io.open("/etc/litellm/providers.yaml", encoding="utf-8").read()) or {}
+    except Exception:                                             # noqa: BLE001
+        return {}
+
+
+def copilot_fetch(quota):
+    """`(payload, api_base)` from the signed-in account's own `/models`."""
+    key, base, headers = quota.credentials()
+    request = urllib.request.Request(base.rstrip("/") + "/models")
+    request.add_header("Accept", "application/json")
+    for name, value in headers.items():
+        request.add_header(name, value)
+    if "Authorization" not in headers:
+        request.add_header("Authorization", "Bearer " + key)
+    with urllib.request.urlopen(request, timeout=PATIENCE) as response:
+        return json.load(response), base
+
+
+def copilot_rows(payload, provider="github_copilot"):
+    """The catalogue rows of what Copilot lists and the rig can use: a chat model that states tool calls, is
+    not switched off for this account (`policy.state: disabled` would answer a policy error) and takes
+    `/chat/completions` (some are `/responses` only). The context is the window the account states; the
+    premium multiplier and the premium flag are `billing`'s, kept because a model that costs three requests a
+    call spends the month three times as fast."""
+    items = payload.get("data") if isinstance(payload, dict) else payload
+    rows = []
+    for item in items if isinstance(items, list) else []:
+        if not isinstance(item, dict) or not item.get("id"):
+            continue
+        caps = item.get("capabilities") if isinstance(item.get("capabilities"), dict) else {}
+        if caps.get("type") != "chat" or not (caps.get("supports") or {}).get("tool_calls"):
+            continue
+        if (item.get("policy") or {}).get("state") == "disabled":
+            continue
+        endpoints = item.get("supported_endpoints")
+        if isinstance(endpoints, list) and endpoints and "/chat/completions" not in endpoints:
+            continue
+        limits = caps.get("limits") if isinstance(caps.get("limits"), dict) else {}
+        context = limits.get("max_context_window_tokens")
+        if not isinstance(context, (int, float)):
+            context = (limits.get("max_prompt_tokens") or 0) + (limits.get("max_output_tokens") or 0)
+        row = {"id": str(item["id"]), "claimed": True, "provider": provider, "tools_claimed": True,
+               "tool_call": True}
+        if context:
+            row["context"] = int(context)
+        billing = item.get("billing") if isinstance(item.get("billing"), dict) else {}
+        if isinstance(billing.get("multiplier"), (int, float)):
+            row["premium_multiplier"] = billing["multiplier"]
+        if billing.get("is_premium") is not None:
+            row["premium"] = bool(billing["is_premium"])
+        if item.get("vendor"):
+            row["vendor"] = str(item["vendor"])
+        if item.get("preview"):
+            row["preview"] = True
+        rows.append(row)
+    return sorted(rows, key=lambda row: row["id"])
+
+
 def free_basket(item):
     """Is this provider's allowance a free one, according to the policy we route by?
 
@@ -306,10 +384,20 @@ def reachable_rows(rows, item, paid_on):
 FILLABLE = ("context", "tools_claimed", "tier", "usage_based_only", "price_claimed",
             "availability_recent", "quality", "quality_inherited_from", "context_inherited_from",
             # a published rating and how it was matched (rig-model-2026-09-23); a claim, not a measurement
-            "categories", "matched_as", "matched_by", "rating_source", "rating_weight", "quality_published")
+            "categories", "matched_as", "matched_by", "rating_source", "rating_weight", "quality_published",
+            # Copilot's own statements about a model (rig-model-2026-10-04-github-copilot-last-hope)
+            "tool_call", "premium_multiplier", "premium", "vendor", "preview")
+
 
+def plan_record(plan):
+    """The account's plan as it is written beside its models: the token's own figures and what the rig may
+    spend of them. Never the token."""
+    keep = ("sku", "source", "total", "left", "reserve", "reserve_share", "usable", "days_left", "per_day",
+            "reset", "spent")
+    return dict({key: plan.get(key) for key in keep}, at=int(time.time()))
 
-def merge_into_basket(basket, rows):
+
+def merge_into_basket(basket, rows, plan=None):
     """Fill the blanks in an existing basket from a fresh listing. Returns (filled, added, kept).
 
     Three rules, in order of how much they matter:
@@ -350,6 +438,8 @@ def merge_into_basket(basket, rows):
         "at": int(time.time()), "filled": filled, "added": added, "listed": len(rows),
         "note": "claims from the provider's own listing, filling blanks only; measurements untouched",
     }
+    if plan:
+        catalogue["enriched"][basket]["plan"] = plan_record(plan)
     io.open(CATALOGUE + ".bak-merge", "w", encoding="utf-8").write(
         io.open(CATALOGUE, encoding="utf-8").read())
     io.open(CATALOGUE, "w", encoding="utf-8", newline="\n").write(
@@ -358,20 +448,25 @@ def merge_into_basket(basket, rows):
 
 
 def discover(item, classes, write, write_all=False, merge=False):
+    # A provider the registry marks `discover: copilot` lists through the signed-in account (see above).
+    copilot = item.get("discover") == "copilot"
+    quota = copilot_module() if copilot else None
+    if copilot and quota is None:
+        return None, "copilot_quota.py is not installed beside provider-discover or in /etc/litellm"
     kind = classes.get(item.get("class") or "", {})
-    if not kind:
+    if not kind and not copilot:
         return None, "the class `%s` is not in the registry" % item.get("class")
     # A provider whose class is not discoverable names its models by hand: the registry entry carries a
     # `models` list, and that list goes through the same steps a listing does (normalise, rate, write).
     hand = [row for row in item.get("models") or [] if isinstance(row, dict) and row.get("id")]
-    if not kind.get("discoverable") and not hand:
+    if not kind.get("discoverable") and not hand and not copilot:
         return None, "class `%s` is not discoverable - its models are named by hand" % item["class"]
     base = item.get("api_base")
-    if not base and not hand:
+    if not base and not hand and not copilot:
         return None, "no api_base in the registry"
     key = ""
     keyless = False
-    if hand:
+    if hand or copilot:
         pass
     elif kind.get("needs_key") and item.get("secret") is not False:
         for name in item.get("env") or []:
@@ -393,13 +488,29 @@ def discover(item, classes, write, write_all=False, merge=False):
         base, path = "the registry", " models list"
     else:
         try:
-            payload = ask(base, path, key)
+            if copilot:
+                payload, base = copilot_fetch(quota)
+            else:
+                payload = ask(base, path, key)
         except urllib.error.HTTPError as error:
             return None, "HTTP %s from %s%s" % (error.code, base, path)
         except Exception as error:                                # noqa: BLE001 - the failure is the answer
             return None, str(error)[:110]
 
-    rows = normalise(payload, item["id"])
+    plan = None
+    if copilot:
+        rows = copilot_rows(payload, item.get("allowance") or item["id"])
+        plan = quota.summary(policy(), persist=write or merge)
+        if plan:
+            say("  %-14s plan %s (%s): %d of %d requests left this month, the owner's reserve %d%% = %d, "
+                "usable %d = %d a day until %s%s"
+                % (item["id"], plan["sku"] or "?", plan["source"], plan["left"], plan["total"],
+                   int(round(plan["reserve_share"] * 100)), plan["reserve"], plan["usable"], plan["per_day"],
+                   time.strftime("%Y-%m-%d", time.gmtime(plan["reset"])),
+                   ("; SPENT until %s" % time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(plan["spent_until"])))
+                   if plan["spent"] else ""))
+    else:
+        rows = normalise(payload, item["id"])
     rows = inherit_quality(rows)
 
     if keyless:
@@ -445,11 +556,14 @@ def discover(item, classes, write, write_all=False, merge=False):
     with_tools = len([row for row in rows if row.get("tools_claimed")])
     say("  %-14s %3d models, %d state a context length, %d claim tools"
         % (item["id"], len(rows), with_context, with_tools))
-    for row in rows[:5]:
-        say("      %-46s %s" % (row["id"][:46],
-                                ("%dk ctx" % (row["context"] // 1000)) if row.get("context") else ""))
-    if len(rows) > 5:
-        say("      … and %d more" % (len(rows) - 5))
+    shown = len(rows) if copilot else 5          # a short, account-specific list is read whole
+    for row in rows[:shown]:
+        say("      %-46s %-8s %s" % (row["id"][:46],
+                                     ("%dk ctx" % (row["context"] // 1000)) if row.get("context") else "",
+                                     ("x%s premium" % row["premium_multiplier"])
+                                     if row.get("premium_multiplier") is not None else ""))
+    if len(rows) > shown:
+        say("      … and %d more" % (len(rows) - shown))
 
     if not write and not merge:
         return rows, None
@@ -457,7 +571,7 @@ def discover(item, classes, write, write_all=False, merge=False):
     basket = item.get("allowance") or item["id"]
 
     if merge:
-        filled, added, total, error = merge_into_basket(basket, rows)
+        filled, added, total, error = merge_into_basket(basket, rows, plan)
         if error:
             return None, error
         say("      merged into `%s`: %d blank field(s) filled, %d model(s) added, %d in the basket"
@@ -473,6 +587,8 @@ def discover(item, classes, write, write_all=False, merge=False):
         "at": int(time.time()), "from": base.rstrip("/") + path, "count": len(rows),
         "note": "claimed by the provider, not measured; a tier is still earned through model-plan",
     }
+    if plan:
+        catalogue["discovered"][basket]["plan"] = plan_record(plan)
     io.open(CATALOGUE + ".bak-discover", "w", encoding="utf-8").write(
         io.open(CATALOGUE, encoding="utf-8").read())
     io.open(CATALOGUE, "w", encoding="utf-8", newline="\n").write(
@@ -501,7 +617,7 @@ def main():
     if args.all:
         targets = [item for item in known.values()
                    if (classes.get(item.get("class") or "", {}) or {}).get("discoverable")
-                   or item.get("models")]
+                   or item.get("models") or item.get("discover")]
     elif args.provider in known:
         targets = [known[args.provider]]
     else:
diff --git a/devtools-stacks/litellm/provider-state b/devtools-stacks/litellm/provider-state
index 5d9b164..cb3b42b 100755
--- a/devtools-stacks/litellm/provider-state
+++ b/devtools-stacks/litellm/provider-state
@@ -124,6 +124,28 @@ def paid_map():
         return {}
 
 
+def copilot_quota():
+    """The signed-in Copilot account's plan and what the rig may spend of it, for the card (`quota` on the
+    row): `copilot_quota.summary()` - the account's own token, never a figure written down here. None when the
+    reader is not installed or there is no token. Public fields only."""
+    try:
+        import importlib
+        for base in ("/etc/litellm", os.path.dirname(os.path.abspath(__file__))):
+            if base not in sys.path:
+                sys.path.insert(0, base)
+        module = importlib.import_module("copilot_quota")
+        import yaml
+        policy = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
+        answer = module.summary(policy, persist=True)
+    except Exception:                                             # noqa: BLE001 - the card shows no quota
+        return None
+    if not answer:
+        return None
+    keep = ("sku", "source", "total", "left", "reserve", "usable", "per_day", "days_left", "reset", "spent",
+            "spent_until", "spent_why", "used_today", "day_budget")
+    return {key: answer.get(key) for key in keep}
+
+
 def catalogue_counts():
     try:
         data = json.load(io.open(CATALOGUE, encoding="utf-8"))
@@ -501,6 +523,10 @@ def main():
                 if key in ("state", "account", "age_s", "user_code", "verification_uri",
                           "expires_in", "elapsed_s", "detail")
             }
+        if item.get("discover") == "copilot":
+            quota = copilot_quota()
+            if quota:
+                out["providers"][item["id"]]["quota"] = quota
 
     for name, row in sorted(out["providers"].items()):
         say("  %-14s %-10s key=%-5s catalogue=%-4s %s/%s%s"
diff --git a/devtools-stacks/litellm/providers-registry.json b/devtools-stacks/litellm/providers-registry.json
index 2a79990..f616be6 100644
--- a/devtools-stacks/litellm/providers-registry.json
+++ b/devtools-stacks/litellm/providers-registry.json
@@ -1433,6 +1433,7 @@
    "limits_doc": "https://docs.github.com/en/copilot",
    "why": "a connected account, not a key: the device flow signs in and the plan decides what answers. Our own editor subscription is already paid for, which makes this the cheapest paid capacity we could add",
    "allowance": "github_copilot",
+   "discover": "copilot",
    "class": "subscription",
    "limits": {
     "source": "a seat, not a rate: the plan's own premium-request counter is the limit"
diff --git a/devtools-stacks/litellm/quota_gate.py b/devtools-stacks/litellm/quota_gate.py
index c29b146..c273933 100644
--- a/devtools-stacks/litellm/quota_gate.py
+++ b/devtools-stacks/litellm/quota_gate.py
@@ -18,6 +18,9 @@ A provider is spent when, and only until its own reset:
     band): out until 00:00 UTC of that date, the moment `model-plan` itself stops treating it as paused.
     A `-free` basket (`openrouter-free`) applies to the free deployments of its provider only.
 
+  * github_copilot - `copilot_quota.summary()`: the requests its token says are left this month are down to
+    the owner's reserve (out until the plan's reset date), or today's share of the rest is used (out until
+    00:00 UTC). The figure is read from the account's token, never written down.
   * a provider whose `providers-state.json` row is failing with HTTP 402 - a spent allowance (a Mistral
     month), not a ban (rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider): out until its
     return time (`quota_402`), unless `quota-replan` has since seen it answer. Only a 402 that is still there
@@ -201,6 +204,47 @@ def learn_429(model, api_base, text, now):
     return "openrouter", until
 
 
+_COPILOT = []
+
+
+def _copilot():
+    """`copilot_quota` (the one reader of Copilot's quota), loaded once from beside this file or /etc/litellm;
+    None when it is not installed, which leaves Copilot unfiltered (fail open)."""
+    if not _COPILOT:
+        module = None
+        try:
+            import importlib.util
+            for base in (os.path.dirname(os.path.abspath(__file__)), ETC):
+                path = os.path.join(base, "copilot_quota.py")
+                if os.path.isfile(path):
+                    spec = importlib.util.spec_from_file_location("copilot_quota_for_gate", path)
+                    module = importlib.util.module_from_spec(spec)
+                    spec.loader.exec_module(module)
+                    break
+        except Exception:                                   # noqa: BLE001
+            module = None
+        _COPILOT.append(module)
+    return _COPILOT[0]
+
+
+def _copilot_spent(now, policy_path):
+    """`(until epoch, why)` while Copilot's own allowance - what its token says is left, above the owner's
+    reserve, or today's share of it - is used up, else None (rig-model-2026-10-04-github-copilot-last-hope)."""
+    module = _copilot()
+    if module is None:
+        return None
+    try:
+        import yaml
+        with open(policy_path, encoding="utf-8") as handle:
+            policy = yaml.safe_load(handle) or {}
+    except Exception:                                       # noqa: BLE001 - no policy: the default reserve
+        policy = {}
+    answer = module.summary(policy, now=now, persist=True)
+    if answer and answer.get("spent"):
+        return answer["spent_until"], "GitHub Copilot: " + answer["spent_why"]
+    return None
+
+
 def spent_now(now=None, openrouter=None, cloudflare=None, policy=None, pstate=None, state=None):
     """{provider: (until epoch, why, free_only)} for every provider known to be out until its reset.
 
@@ -221,6 +265,12 @@ def spent_now(now=None, openrouter=None, cloudflare=None, policy=None, pstate=No
                 and now < reset):
             out["cloudflare"] = (reset, "under %d%% of the day's allowance is left (%d of %d)"
                                  % (int(CLOUDFLARE_FLOOR * 100), int(left), int(limit)), False)
+    try:
+        hit = _copilot_spent(now, policy or POLICY_FILE)
+    except Exception:                                       # noqa: BLE001 - no verdict, nothing removed
+        hit = None
+    if hit:
+        out["github_copilot"] = (hit[0], hit[1], False)
     for basket, until in _paused(policy or POLICY_FILE).items():
         if now >= until:
             continue
diff --git a/devtools-stacks/review-panel/pages/providers.html b/devtools-stacks/review-panel/pages/providers.html
index 786e073..80df454 100644
--- a/devtools-stacks/review-panel/pages/providers.html
+++ b/devtools-stacks/review-panel/pages/providers.html
@@ -118,6 +118,14 @@ addDict({
     why_failing: "не працює: {error}",
     why_signin_pending: "чекає: відкрий картку й авторизуй код входу",
     why_press_save: "чекає: увійшли, але моделі ще не додано — натисни «зберегти»",
+    why_quota_spent: "чекає: квоту вичерпано до {until} — шлюз його не питає",
+    why_off_by_choice_flat_rate: "вимкнено свідомо: платна підписка, нею керує opencode-usage",
+    why_off_by_choice_paid: "вимкнено свідомо: платний провайдер, платні запити вимкнено",
+    why_disabled: "вимкнено: ключ є, але провайдера не ввімкнено — «зберегти» його вмикає",
+    why_not_supported: "чекає: увійшли, але шлюз ще не вміє перелічити його моделі",
+    planLabel: "план",
+    planLine: "{sku}: лишилось {usable} запитів цього місяця після резерву власника ({reserve}), близько {perDay} на день, оновлення {until}{est}",
+    planEstimate: " (оцінка: токен не каже, скільки витрачено)",
     why_no_traffic: "чекає: моделі додано, але через цього провайдера ще нічого не йшло",
     why_no_key_yet: "чекає: шлюз ще не бачить ключа — додай його й натисни «зберегти»",
     why_all_failing: "не працює: {failed} із {calls} викликів провалилось",
@@ -185,6 +193,14 @@ addDict({
     why_failing: "not working: {error}",
     why_signin_pending: "waiting: open the card and authorise the sign-in code",
     why_press_save: "waiting: signed in, but no models added yet - press save",
+    why_quota_spent: "waiting: quota spent until {until} - the gateway does not ask it",
+    why_off_by_choice_flat_rate: "off by choice: a paid subscription, managed by opencode-usage",
+    why_off_by_choice_paid: "off by choice: a paid provider, paid requests are off",
+    why_disabled: "off: a key is there but the provider is not enabled - save enables it",
+    why_not_supported: "waiting: signed in, but the gateway cannot list its models yet",
+    planLabel: "plan",
+    planLine: "{sku}: {usable} requests left this month after the owner's reserve ({reserve}), about {perDay} a day, renews {until}{est}",
+    planEstimate: " (an estimate: the token does not say how much is used)",
     why_no_traffic: "waiting: models are added, but nothing has gone through this provider yet",
     why_no_key_yet: "waiting: the gateway does not see a key yet - add one and press save",
     why_all_failing: "not working: {failed} of {calls} calls failed",
@@ -470,7 +486,20 @@ const caps = () => DATA.caps || {};
 
 // ---------------------------------------------------------------- what one card says
 
-const reasonText = row => (row.reason ? t("why_" + row.reason.code, row.reason.vars) : "");
+// A reason with a `kind` (off by choice: flat_rate | paid) has one sentence per kind: why_<code>_<kind>.
+const reasonText = row => (row.reason
+  ? t("why_" + row.reason.code + ((row.reason.vars || {}).kind ? "_" + row.reason.vars.kind : ""), row.reason.vars)
+  : "");
+
+// The account's plan, read off its own token by the gateway (Copilot): what is left this month after the
+// owner's reserve. Nothing here is a figure the page knows.
+const planLine = row => {
+  const q = row.quota;
+  if(!q) return "";
+  return t("planLine", {sku: q.sku || "?", usable: q.usable, reserve: q.reserve, perDay: q.per_day,
+                        until: new Date(q.reset * 1000).toISOString().slice(0, 10),
+                        est: q.source === "token" ? "" : t("planEstimate")});
+};
 
 // One input per name the registry lists in `env`. A name in `env_plain` (an account id, a region) is a
 // plain text box sent as typed; every other name is a secret and goes through the browser encryption.
@@ -678,6 +707,7 @@ const card = (row, data) => {
                           esc(registryLabel(data.tags, tag, tag)) + "</span>").join(" ") + "</div>" +
         "<div data-live=lines>" +
           rowLine("note", row.note && "<b>" + esc(t("stateNote")) + ":</b> " + foreign(row.note)) +
+          rowLine("plan", planLine(row) && "<b>" + esc(t("planLabel")) + ":</b> " + esc(planLine(row))) +
           rowLine("lastsave", last && "<b>" + esc(t("lastSave")) + ":</b> " + esc(last.text), last && last.bad) +
           rowLine("source", limits.source && "<b>" + esc(t("source")) + ":</b> " + foreign(limits.source)) +
           rowLine("altbase", row.api_base_alt && "<b>" + esc(t("altBase")) + ":</b> <code>" + esc(row.api_base_alt) +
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


def patch_policy(text):
    """providers.yaml, by line: drop the two hard-coded Copilot figures, add the mark and the reserve before
    `free_providers:` unless they are there. Returns (new text, state)."""
    new = OLD_FIGURES.sub("", text)
    anchor = re.search(r"^free_providers:\n", new, re.M)
    if anchor is None:
        sys.exit("providers.yaml has no `free_providers:` line to add the Copilot mark before")
    add = ""
    if not re.search(r"^last_hope:", new, re.M):
        add += LAST_HOPE
    if not re.search(r"^copilot_owner_reserve:", new, re.M):
        add += RESERVE
    new = new[:anchor.start()] + add + new[anchor.start():]
    return new, ("done" if new == text else "applied")


def check(text, real):
    first = text.split("\n", 1)[0]
    if real.endswith(".py") or (first.startswith("#!") and "python" in first):
        ast.parse(text)
    elif real.endswith(".json"):
        json.loads(text)
    elif real.endswith(".yaml"):
        try:
            import yaml
        except ImportError:
            return
        policy = yaml.safe_load(text) or {}
        for block in ("capacity", "provider_rpm"):
            if "github_copilot" in (policy.get(block) or {}):
                sys.exit("%s: `%s.github_copilot` is still there after the edit" % (real, block))
        if "github_copilot" not in (policy.get("last_hope") or []):
            sys.exit("%s: `last_hope` does not name github_copilot after the edit: %r" % (real, policy.get("last_hope")))


def md5(data):
    return hashlib.md5(data).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", choices=sorted(HOSTS), default="gateway")
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write; without it nothing is written")
    args = ap.parse_args()
    targets = HOSTS[args.host]
    files = split_diff(DIFF)
    missing = sorted(p for p in targets if p != POLICY_REPO and p not in files)
    if missing:
        sys.exit("the diff does not carry: %s" % ", ".join(missing))
    plan = []
    for repo, (live, mode, base_md5, new_md5) in sorted(targets.items()):
        real = args.root + live
        if repo == POLICY_REPO:
            raw = io.open(real, "rb").read()
            print("%s: md5 %s (written by timers: edited by line, never replaced)" % (real, md5(raw)))
            text, state = patch_policy(raw.decode("utf-8"))
            plan.append((real, text, state, mode, False))
            check(text, real)
            continue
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
            if md5(plan[-1][1].encode("utf-8")) != new_md5:
                sys.exit("%s: the text this script carries does not hash to %s - a bug in the script" % (real, new_md5))
        else:
            data = io.open(real, "rb").read()
            live_md5 = md5(data)
            if live_md5 == new_md5:
                print("%s: md5 %s = the installed version" % (real, live_md5))
            elif live_md5 == base_md5:
                print("%s: md5 %s = origin/main at %s (no drift)" % (real, live_md5, BASE))
            else:
                print("%s: md5 %s DIFFERS from origin/main at %s (%s): the hunks are matched by context below; "
                      "a miss stops the install" % (real, live_md5, BASE, base_md5))
            text, state = patch_text(data.decode("utf-8"), spec["hunks"], real)
            if state == "applied" and live_md5 == base_md5 and md5(text.encode("utf-8")) != new_md5:
                sys.exit("%s: patching %s gave md5 %s, not the expected %s - a bug in the script, nothing written"
                         % (real, BASE, md5(text.encode("utf-8")), new_md5))
            plan.append((real, text, state, mode, False))
        check(plan[-1][1], real)

    if all(state == "done" for _real, _text, state, _mode, _new in plan):
        for real, _text, _state, _mode, _new in plan:
            print("%s: already installed" % real)
        print("already installed: nothing to do")
        return 0
    for real, text, state, mode, new in plan:
        if state == "done":
            print("%s: already installed" % real)
        elif not args.apply:
            print("%s: would be %s" % (real, "created" if new else "patched"))
        else:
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
    if args.apply:
        print(STEPS[args.host])
    else:
        print("report only: nothing was written. Run again with --apply to install.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
