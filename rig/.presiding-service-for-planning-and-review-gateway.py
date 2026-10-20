#!/usr/bin/env python3
"""The presiding service - the lane `lead`, its gate and its panel fields - on the gateway (LXC 104).

rig-model-2026-10-04-a-presiding-service-for-planning-and-review. The owner marks a provider *lead* on its panel
card (the same request path as last chance) and the lane `lead` is built for single-shot planning, splitting and
review: the lead providers first, in the owner's order, then the strongest FREE models by rating (slow ones
included, 300 s per call). Only the rig's own single-shot callers may call it; a room key is refused and logged.

  gateway (104)   /usr/local/bin/model-plan       + the lane `lead` (lead providers in order, then the strongest
                                                   free models by rating, 80000-token requests, 300 s timeout,
                                                   only real incapacity keeps a model out, never probed, a lead
                                                   provider kept out of every room lane), `lead_gate.handler`
                                                   first in the callbacks
                  /usr/local/bin/provider-apply  + `lead` / `lead_order` in a panel request (writes the policy's
                                                   `lead:` block, answers with the sentence the card shows, and a
                                                   warning when the provider is also last chance)
                  /usr/local/bin/model-usage-json + usage.json `lead`: the lead providers and the lane's spend
                                                   per provider and caller (split, review, scout); additive
                  /etc/litellm/chain_deadline.py + the lane `lead` and its links get a 900 s chain budget
                                                   (every other lane keeps 240 s)
                  /etc/litellm/last_chance.py    + a policy block may be named (`lead:` is read like
                                                   `last_chance:`), and a provider marked BOTH may sit in the
                                                   lane `lead` as well as `last-chance`
                  /etc/litellm/lead_lane.py      new: the rules model-plan and the gate share (order, chain,
                                                   the gate's decision)
                  /etc/litellm/lead_gate.py      new: the lane is admitted for the bridge key (alias
                                                   `oh-telegram-*`), a key aliased `rig-lead` and aliases listed
                                                   in LEAD_CALLER_ALIASES; every other caller is refused with a
                                                   sentence, a journal line and a line in the refusal log

/etc/litellm/providers.yaml is NOT touched: the panel writes its `lead:` block, and no provider is marked lead by
this change. Until one is, the lane holds the strongest free models.

The change is carried as unified diffs against the repo files at the commit before it (`BASE`, origin/main),
applied by exact context: a hunk whose context is not in the live file exits non-zero and writes nothing (the
live file has drifted - look before going on). The live md5 of every patched file is printed against the md5 of
origin/main. Files that do not exist yet are created and never overwritten. Nothing is restarted or enabled here:
the operator's commands are printed at the end, in order.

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

SLUG = "presiding-service-for-planning-and-review-gateway"
BASE = "9d4d98d"
# repo path -> (live path, mode for a NEW file or None to keep the existing file's)
TARGETS = {
    "devtools-stacks/litellm/model-plan": ("/usr/local/bin/model-plan", None),
    "devtools-stacks/litellm/provider-apply": ("/usr/local/bin/provider-apply", None),
    "devtools-stacks/litellm/model-usage-json": ("/usr/local/bin/model-usage-json", None),
    "devtools-stacks/litellm/chain_deadline.py": ("/etc/litellm/chain_deadline.py", None),
    "devtools-stacks/litellm/last_chance.py": ("/etc/litellm/last_chance.py", None),
    "devtools-stacks/litellm/lead_lane.py": ("/etc/litellm/lead_lane.py", 0o644),
    "devtools-stacks/litellm/lead_gate.py": ("/etc/litellm/lead_gate.py", 0o644),
}
# md5 of each patched file at BASE (origin/main when this was written): what the live file should be before.
BASE_MD5 = {
    "devtools-stacks/litellm/model-plan": "dfc5398c888a236082fc7cab5974c633",
    "devtools-stacks/litellm/provider-apply": "beb7c269480e5edc6ee4e0d16e91cbdd",
    "devtools-stacks/litellm/model-usage-json": "b080837fec30497f1bceab508936cdda",
    "devtools-stacks/litellm/chain_deadline.py": "c506f2b3aeca409d015271589c2bdfc9",
    "devtools-stacks/litellm/last_chance.py": "991cc01d47ce44c6f27ce1520b7fc994",
}
STEPS = """
Installed on the gateway. Next, as root on the gateway, in this order:

  1. install -d /var/lib/litellm                   # the gate's refusal log (lead-refusals.jsonl) lives here
  2. model-plan --apply                           # preview only: prints the lane `lead` and the diff, writes
                                                  # nothing - read the head of the lane and its 300 s timeouts
  3. model-plan --apply --write                   # installs; adds lead_gate.handler FIRST in the callbacks,
                                                  # writes the lane `lead` and reloads litellm (chain_deadline
                                                  # is loaded again with it)
  4. journalctl -u litellm --since -2min | grep -E "lead_gate|chain_deadline: loaded"   # loaded, no traceback
  5. model-usage-json                             # usage.json now carries `lead` (the panel's spend line)

Nothing is marked lead, so the lane holds the strongest free models until the owner ticks a provider on the
panel card. A caller that is not the bridge key (a room, the master key) is refused on `lead`: one line in
`journalctl -u litellm | grep lead_gate` and in /var/lib/litellm/lead-refusals.jsonl.
"""

DIFF = r'''
diff --git a/devtools-stacks/litellm/chain_deadline.py b/devtools-stacks/litellm/chain_deadline.py
index b2b95e8..7e1be38 100644
--- a/devtools-stacks/litellm/chain_deadline.py
+++ b/devtools-stacks/litellm/chain_deadline.py
@@ -53,6 +53,7 @@ from litellm.integrations.custom_logger import CustomLogger
 from litellm.router import Router
 
 CHAIN_SECONDS = float(os.environ.get("CHAIN_DEADLINE_SECONDS", "240"))
+LEAD_SECONDS = float(os.environ.get("LEAD_DEADLINE_SECONDS", "900"))
 MIN_LINK_SECONDS = float(os.environ.get("CHAIN_MIN_LINK_SECONDS", "20"))
 KEY = "rig_chain"
 _LAST = collections.OrderedDict()          # request id -> the last exception a real attempt raised
@@ -77,6 +78,23 @@ def _metadata(kwargs):
     return None
 
 
+def budget_for(kwargs):
+    """The wall clock of the request: `CHAIN_SECONDS`, or `LEAD_SECONDS` for the lane `lead` and its links.
+
+    rig-model-2026-10-04-a-presiding-service-for-planning-and-review: `lead` is one single-shot answer from a
+    slow strong model with a 300 s timeout per call. The room's 240 s patience (the reason for the figure above)
+    is not the caller's there - the rig's own splitter or reviewer waits - so the lane gets room for three of its
+    own attempts. Every other lane is untouched.
+    """
+    try:
+        model = str((kwargs or {}).get("model") or "").split("/")[-1]
+        if model == "lead" or (model.startswith("lead-fb") and model[7:].isdigit()):
+            return LEAD_SECONDS
+    except Exception:                                             # noqa: BLE001 - the room's budget it is
+        pass
+    return CHAIN_SECONDS
+
+
 def _state(kwargs, create=False):
     metadata = _metadata(kwargs)
     if metadata is None:
@@ -88,7 +106,7 @@ def _state(kwargs, create=False):
         if not create:
             return None
         now = time.time()
-        state = {"id": uuid.uuid4().hex[:16], "start": now, "deadline": now + CHAIN_SECONDS, "attempts": 0}
+        state = {"id": uuid.uuid4().hex[:16], "start": now, "deadline": now + budget_for(kwargs), "attempts": 0}
         metadata[KEY] = state
     return state
 
@@ -132,7 +150,7 @@ def _clone(error, note):
 def _stopped(state, kwargs):
     elapsed = time.time() - state["start"]
     note = ("chain_deadline: %.0f s of this request's %.0f s spent after %d attempt(s), %.0f s left - "
-            "not opening %s" % (elapsed, CHAIN_SECONDS, state.get("attempts") or 0,
+            "not opening %s" % (elapsed, state["deadline"] - state["start"], state.get("attempts") or 0,
                                 max(0.0, state["deadline"] - time.time()), kwargs.get("model") or "another link"))
     last = _LAST.get(state["id"])
     error = None
diff --git a/devtools-stacks/litellm/last_chance.py b/devtools-stacks/litellm/last_chance.py
index 699a78f..a814e2a 100644
--- a/devtools-stacks/litellm/last_chance.py
+++ b/devtools-stacks/litellm/last_chance.py
@@ -31,6 +31,7 @@ key are refused with `REFUSAL` and the refusal is logged.
 import re
 
 LANE = "last-chance"
+LEAD_LANE = "lead"                  # lead_lane.LANE: the one lane a last-chance provider may also be in
 # The virtual key's alias on the gateway, and the canvas profile that keeps its value for the ladder.
 RUNG_ALIAS = "rung-last-chance"
 RUNG_PROFILE = "rung-last-chance"
@@ -51,13 +52,15 @@ def base_lane(name):
     return _LINK.sub("", str(name or "").split("/")[-1])
 
 
-def queue(pol):
+def queue(pol, key="last_chance"):
     """`[(order, basket)]` for the providers marked last chance, in the order they are tried.
 
+    `key` names the policy block: the presiding service (`lead:`, see lead_lane.py) is marked the same way.
+
     A value of `false`/`null`/`0` is off. `true` (a flag with no number) sorts after every numbered entry,
     and ties are broken by name, so the queue never depends on the order the file lists things in.
     """
-    raw = (pol or {}).get("last_chance") or {}
+    raw = (pol or {}).get(key) or {}
     rows = []
     if not isinstance(raw, dict):
         return rows
@@ -80,18 +83,18 @@ def queue(pol):
     return rows
 
 
-def baskets(pol):
+def baskets(pol, key="last_chance"):
     """The marked baskets, in queue order."""
-    return [basket for _order, basket in queue(pol)]
+    return [basket for _order, basket in queue(pol, key)]
 
 
-def names_of(pol, registry=None):
+def names_of(pol, registry=None, key="last_chance"):
     """Every name a marked provider goes by: its basket, and the registry id / allowance it is filed under.
 
     A provider has more than one name in our files (`openrouter-free` the basket, `openrouter` the registry
     id and the LiteLLM prefix). A check that knew only one would let the other through.
     """
-    names = set(baskets(pol))
+    names = set(baskets(pol, key))
     # The pairs the registry would give, for a host whose registry cannot be read: same account, two names.
     for pair in SAME_ACCOUNT:
         if set(pair) & names:
@@ -167,6 +170,10 @@ def _offenders(cfg, pol, entry_names, registry=None):
     marked = names_of(pol, registry)
     if not marked:
         return []
+    # rig-model-2026-10-04-a-presiding-service-for-planning-and-review: a provider the owner marked BOTH
+    # last chance and lead may sit in the lane `lead` as well - the owner set both, and the lead lane is
+    # reachable only by the rig's own single-shot callers (lead_gate.py), never by a room.
+    lead = names_of(pol, registry, key="lead")
     out = []
     for entry in (cfg or {}).get("model_list") or []:
         if not isinstance(entry, dict) or base_lane(entry.get("model_name")) == LANE:
@@ -174,6 +181,8 @@ def _offenders(cfg, pol, entry_names, registry=None):
         names = set(entry_names(entry.get("litellm_params") or {}) or ())
         if not names & marked:
             continue
+        if base_lane(entry.get("model_name")) == LEAD_LANE and names & lead:
+            continue
         if entry_is_free(entry) and _split_account(names):      # the free band is a normal lane's to use
             continue
         out.append(entry)
diff --git a/devtools-stacks/litellm/lead_gate.py b/devtools-stacks/litellm/lead_gate.py
new file mode 100644
index 0000000..c94c182
--- /dev/null
+++ b/devtools-stacks/litellm/lead_gate.py
@@ -0,0 +1,98 @@
+# -*- coding: utf-8 -*-
+"""Only the rig's own single-shot callers may call the `lead` lane
+(rig-model-2026-10-04-a-presiding-service-for-planning-and-review, item 5).
+
+`lead` is the presiding service for splitting, review and scouting: one good answer per call. A coding room
+makes hundreds of calls and must never spend it. This callback is the gateway's half of that rule, modelled on
+`last_chance_gate`:
+
+  * a request for `lead` (or `lead-fbN`) is admitted when the caller's key alias is `oh-telegram-*` (the
+    bridge key rig-autodispatch and the bridge share), `rig-lead` (a key of its own for a scout), or one of
+    the aliases listed in the environment variable LEAD_CALLER_ALIASES (comma separated); and refused with a
+    403 and a sentence otherwise - a room key (`room-*`), the last-chance rung key, the master key and a key
+    with no alias are all "otherwise";
+  * every other lane is not this gate's business.
+
+Fail-closed for `lead`: an error inside this hook REFUSES a `lead` request (a paid lead provider spends
+money) and passes everything else through.
+
+Every refusal is one line in the journal and one JSON line in `LEAD_LOG` (default
+/var/lib/litellm/lead-refusals.jsonl) with the alias, the model and the room the caller named in
+`x-litellm-spend-logs-metadata` (a claim, not an identity). Every admitted call is one journal line with the
+caller it named, so the spend per caller kind (split, review, scout) can be read back.
+"""
+import json
+import os
+import sys
+import time
+
+sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
+import lead_lane                                             # noqa: E402
+
+try:
+    from litellm.integrations.custom_logger import CustomLogger
+except Exception:                                            # noqa: BLE001 - tests import this without litellm
+    class CustomLogger(object):                              # type: ignore[no-redef]
+        pass
+
+try:
+    from fastapi import HTTPException
+except Exception:                                            # noqa: BLE001
+    class HTTPException(Exception):                          # type: ignore[no-redef]
+        def __init__(self, status_code=500, detail=None):
+            super().__init__(str(detail))
+            self.status_code = status_code
+            self.detail = detail
+
+LOG = os.environ.get("LEAD_LOG", "/var/lib/litellm/lead-refusals.jsonl")
+
+
+def extra_aliases():
+    return tuple(a.strip() for a in os.environ.get("LEAD_CALLER_ALIASES", "").split(",") if a.strip())
+
+
+def _claimed(data):
+    """`(room, caller)` the request says it is, from the spend-log metadata the proxy already parsed."""
+    meta = (data or {}).get("metadata") or {}
+    said = meta.get("spend_logs_metadata") if isinstance(meta, dict) else None
+    if isinstance(said, dict):
+        return str(said.get("room") or ""), str(said.get("caller") or "")
+    return "", ""
+
+
+def _record(kind, alias, model, room, caller, why=""):
+    line = {"at": int(time.time()), "kind": kind, "alias": alias, "model": model, "room": room[:36],
+            "caller": caller[:40], "for": lead_lane.kind_of(caller)}
+    if why:
+        line["why"] = why[:240]
+    print("lead_gate: %s %s" % (kind, json.dumps(line, sort_keys=True)))
+    try:
+        with open(LOG, "a", encoding="utf-8") as handle:
+            handle.write(json.dumps(line, sort_keys=True) + "\n")
+    except OSError:
+        pass                                                  # the journal line above is the record
+
+
+class LeadGate(CustomLogger):
+    """Admit or refuse a request for the lead lane before anything else in the callback list sees it."""
+
+    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
+        model = str((data or {}).get("model") or "")
+        try:
+            alias = str(getattr(user_api_key_dict, "key_alias", None) or "")
+            allowed, why = lead_lane.decide(model, alias, extra_aliases())
+        except Exception as error:                            # noqa: BLE001
+            if lead_lane.base_lane(model) != lead_lane.LANE:
+                return data
+            allowed, why, alias = False, "the gate could not decide (%s), so it refused" % str(error)[:80], ""
+        if lead_lane.base_lane(model) != lead_lane.LANE:
+            return data
+        room, caller = _claimed(data)
+        if allowed:
+            _record("admitted", alias, model, room, caller)
+            return data
+        _record("refused", alias, model, room, caller, why)
+        raise HTTPException(status_code=403, detail={"error": why})
+
+
+handler = LeadGate()
diff --git a/devtools-stacks/litellm/lead_lane.py b/devtools-stacks/litellm/lead_lane.py
new file mode 100644
index 0000000..f89d324
--- /dev/null
+++ b/devtools-stacks/litellm/lead_lane.py
@@ -0,0 +1,160 @@
+# -*- coding: utf-8 -*-
+"""The `lead` lane: the presiding service for single-shot planning, splitting and review.
+
+rig-model-2026-10-04-a-presiding-service-for-planning-and-review. The 2026-10-04 design review
+(docs/research/2026-10-04-design-review-of-the-next-changes.md) recommends spending the strong model where one
+good answer is worth a lot - splitting a task, reviewing a diff, scouting a project - and not on coding rooms,
+which make hundreds of calls. This is the scaffold for that: a lane `lead`, built the way `last-chance` is,
+and a setting to choose which service presides over it.
+
+  * The owner marks a provider *lead* on its panel card (`lead:` in providers.yaml, `{basket: place}` like
+    `last_chance:`). Marked providers head the lane in that order.
+  * Behind them, and when nothing is marked, the lane is the strongest FREE models by rating - slow ones
+    included, with a 300 s timeout per call, because a single-shot answer tolerates minutes. Only real
+    incapacity keeps a model out (no tools, context too small, 404/410/401/402); the room-oriented denials
+    (too slow for a room, refuses a room's request size) do not apply here. Different providers are
+    fallbacks of each other.
+  * The lane is reachable only by the rig's own single-shot callers (`decide`): the bridge/autodispatch key
+    (alias `oh-telegram-*`) and a key with the alias `rig-lead`. A room key is refused and logged
+    (`lead_gate.py`). Rooms that write code never get it.
+
+A provider may be both lead and last-chance, but only when the owner sets both (the panel shows a warning);
+`last_chance._offenders` lets such a provider sit in `lead` as well as `last-chance`.
+
+Pure rules, no I/O and no litellm import: everything takes plain dicts. Shared by `model-plan` (builds the
+lane), `lead_gate` (the gateway callback) and tests.
+"""
+import os
+import re
+import sys
+
+sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
+import last_chance as _lc                                   # noqa: E402
+
+LANE = "lead"
+POLICY_KEY = "lead"
+# The aliases that may call the lane. The bridge and rig-autodispatch share the bridge key, whose alias is
+# `oh-telegram-<n>` (measured in the spend log); a future scout may use a key of its own, `rig-lead`.
+CALLER_ALIAS = "rig-lead"
+CALLER_PREFIXES = ("oh-telegram-",)
+# `spend_logs_metadata.caller` -> the kind the panel groups the lane's spend by.
+CALLER_KINDS = {"rig-autodispatch-split": "split", "lead-review": "review", "lead-scout": "scout"}
+KINDS = ("split", "review", "scout")
+_LINK = re.compile(r"-fb\d+$")
+
+REFUSAL = ("the lane `lead` is the presiding service for single-shot planning, splitting and review, and is "
+           "reachable only by the rig's own callers (the bridge key or the `rig-lead` key). This caller ('%s') "
+           "is not one of them, so the request was refused and logged. A room that writes code uses its own "
+           "lane: code, plan, review, reasoning, strong.")
+
+
+def base_lane(name):
+    """`lead-fb2` -> `lead`; `litellm_proxy/lead` -> `lead`."""
+    return _LINK.sub("", str(name or "").split("/")[-1])
+
+
+def queue(pol):
+    """`[(order, basket)]` for the providers marked lead, first place first (same rules as last chance)."""
+    return _lc.queue(pol, POLICY_KEY)
+
+
+def baskets(pol):
+    return _lc.baskets(pol, POLICY_KEY)
+
+
+def names_of(pol, registry=None):
+    """Every name a lead provider goes by (basket, registry id, LiteLLM prefix)."""
+    return _lc.names_of(pol, registry, POLICY_KEY)
+
+
+def rank_of(provider, pol, registry=None):
+    """The place of `provider` among the lead providers (0 first), or None when it is not marked lead."""
+    for place, basket in enumerate(baskets(pol)):
+        if provider in _lc.names_of({POLICY_KEY: {basket: 1}}, registry, POLICY_KEY):
+            return place
+    return None
+
+
+def marked_rows(models, pol, registry=None):
+    """The catalogue rows of the lead providers, in the owner's order (stable inside one provider)."""
+    names = names_of(pol, registry)
+    rows = [row for row in models if str(row.get("provider") or "") in names]
+    rows.sort(key=lambda row: rank_of(str(row.get("provider") or ""), pol, registry) or 0)
+    return rows
+
+
+def both_marked(pol, registry=None):
+    """The baskets marked both lead and last chance (the panel warns about these)."""
+    lead = names_of(pol, registry)
+    return sorted(b for b in _lc.baskets(pol) if _lc.names_of({"last_chance": {b: 1}}, registry) & lead)
+
+
+def _key(row):
+    return (str(row.get("provider") or ""), str(row.get("id") or ""))
+
+
+def chain(marked, free, per_provider=3, free_per_provider=2, max_len=8):
+    """The lane's rows, best first: `marked` (lead providers' rows, already in the owner's order, best first
+    inside a provider, `per_provider` of each) then `free` (strongest free models, rating first), with
+    neighbouring links on different providers wherever the pool allows - a chain exists so that one
+    provider's bad hour is survivable. A row appears once.
+    """
+    out, seen, counts = [], set(), {}
+    for row in marked:
+        provider = str(row.get("provider") or "")
+        if _key(row) in seen or counts.get(provider, 0) >= per_provider:
+            continue
+        seen.add(_key(row))
+        counts[provider] = counts.get(provider, 0) + 1
+        out.append(row)
+    fresh = {}
+    pool = []
+    for row in free:
+        provider = str(row.get("provider") or "")
+        if _key(row) in seen or fresh.get(provider, 0) >= free_per_provider:
+            continue
+        fresh[provider] = fresh.get(provider, 0) + 1
+        pool.append(row)
+    while pool and len(out) < max_len:
+        last = str(out[-1].get("provider") or "") if out else ""
+        pick = next((r for r in pool if str(r.get("provider") or "") != last), pool[0])
+        pool.remove(pick)
+        seen.add(_key(pick))
+        out.append(pick)
+    return out[:max_len]
+
+
+def decide(model, key_alias, extra_aliases=()):
+    """`(allowed, why)` for one request: the gate's whole rule.
+
+    `lead` (or a link of it) is allowed for the rig's own single-shot callers only: a key alias that starts
+    with `oh-telegram-`, is `rig-lead`, or is one of `extra_aliases`. A room key, the last-chance rung key, the
+    master key and a key with no alias are all refused. Everything else is not this gate's business.
+    """
+    if base_lane(model) != LANE:
+        return True, ""
+    alias = str(key_alias or "")
+    if alias and (alias == CALLER_ALIAS or alias in set(extra_aliases or ()) or alias.startswith(CALLER_PREFIXES)):
+        return True, ""
+    return False, REFUSAL % (alias or "no key alias")
+
+
+def kind_of(caller):
+    """`split`, `review` or `scout` for a spend row's `caller`; `other` for anything else."""
+    return CALLER_KINDS.get(str(caller or ""), "other")
+
+
+def hooked(cfg, module_present, name="lead_gate.handler"):
+    """Put the gate FIRST in `litellm_settings.callbacks` when its module is installed; True when added.
+    It and `last_chance_gate.handler` decide different lanes, so their order does not matter."""
+    if not module_present:
+        return False
+    settings = cfg.setdefault("litellm_settings", {}) or {}
+    cfg["litellm_settings"] = settings
+    callbacks = settings.get("callbacks") or []
+    if isinstance(callbacks, str):
+        callbacks = [callbacks]
+    if name in callbacks:
+        return False
+    settings["callbacks"] = [name] + list(callbacks)
+    return True
diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index cb00872..1ead932 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -1575,6 +1575,155 @@ def last_chance_violations(cfg, pol):
                                   last_chance_registry())
 
 
+# rig-model-2026-10-04-a-presiding-service-for-planning-and-review >>
+# The presiding service: the lane `lead`, for single-shot planning, splitting and review. The pure rules
+# (the owner's order, the chain, the gate's decision) live in `lead_lane.py` beside this file; this section
+# is the planner's half. Marked lead providers head the lane in the owner's order; behind them (and when
+# nothing is marked) stand the strongest FREE models by rating, slow ones included - a single-shot answer
+# tolerates minutes - and only real incapacity keeps a model out of it.
+def _load_lead_lane():
+    import importlib.util
+    here = os.path.dirname(os.path.abspath(__file__))
+    for base in (here, "/etc/litellm"):
+        path = os.path.join(base, "lead_lane.py")
+        if not os.path.isfile(path):
+            continue
+        spec = importlib.util.spec_from_file_location("lead_lane", path)
+        module = importlib.util.module_from_spec(spec)
+        try:
+            spec.loader.exec_module(module)
+            if module.baskets({"lead": {"probe": 1}}) != ["probe"]:      # an older last_chance.py beside it
+                raise RuntimeError("last_chance.py is too old for lead_lane.py")
+        except Exception as error:                                # noqa: BLE001
+            print("  [!!] %s: %s" % (path, str(error)[:90]))
+            continue
+        return module
+    return None
+
+
+LEAD = _load_lead_lane()
+LEAD_LANE = "lead"
+LEAD_GATE_MODULE = "/etc/litellm/lead_gate.py"
+# One single-shot request is about 80k tokens in; a slow strong model gets 300 s per call. `providers.yaml`
+# may override any key under `lead_tier:`.
+LEAD_TIER = {"want": "quality", "rating_category": "overall", "request_tokens": 80000, "min_quality": 40,
+             "max_step_seconds": 300, "timeout": 300, "exclude_providers": ["cloudflare", "opencode-go"]}
+LEAD_PER_PROVIDER = 3          # models taken from one marked provider before the next provider's turn
+LEAD_FREE_PER_PROVIDER = 2     # models taken from one provider for the free part of the chain
+LEAD_CHAIN_MAX = 8
+
+
+def lead_tier(pol):
+    tier = dict(LEAD_TIER)
+    tier.update(pol.get("lead_tier") or {})
+    return tier
+
+
+def lead_baskets(pol):
+    return LEAD.baskets(pol) if LEAD is not None else []
+
+
+def lead_hooked(cfg):
+    """List `lead_gate.handler` FIRST in litellm_settings.callbacks when its module is installed."""
+    if LEAD is None:
+        return False
+    return LEAD.hooked(cfg, os.path.exists(LEAD_GATE_MODULE))
+
+
+def lead_eligible(item, tier, pol):
+    """`(ok, why)`: whether a model can serve the lead lane. REAL incapacity only: a route the provider does
+    not serve or refuses for good (404/410/401/402, the probe's and triage's verdicts), a missing key, no
+    tool calls, a context or a provider request cap under the lane's request size, another modality.
+
+    The room-oriented rules do not apply: a deny scoped to the room lanes (`tiers: [code, ...]`), the
+    resting pause, `agent_unfit` and the failure-rate floors all describe what a room with hundreds of calls
+    needs, not one 300 s answer. `denied()` is asked with the lane's own name, so a scoped deny that does not
+    list `lead` stays silent and an unscoped one (a model that does not exist) still speaks.
+    """
+    why = denied(item, LEAD_LANE, pol)
+    if why:
+        return False, why
+    if wrong_modality(item, "plan") or is_fim_only(item):
+        return False, "another modality by the route's name"
+    absent = missing_key_for_provider(item.get("provider"))
+    if absent:
+        return False, "the key it reads, %s, is not in %s" % (absent, ENV_FILE)
+    if not item.get("tool_call"):
+        return False, "no measured or declared tool calls"
+    need = request_tokens_for(tier, pol)
+    if not item.get("context"):
+        return False, "unknown context"
+    if item["context"] < need:
+        return False, "context %d under the lane's %d" % (item["context"], need)
+    if over_request_cap(item, tier, pol):
+        return False, "the provider's tier does not accept requests of this size"
+    if item.get("provider") in LOCAL_SERVICES and not local_window_fits(LEAD_LANE, tier, pol):
+        return False, "the local deployment's window is under the lane's request size"
+    return True, ""
+
+
+def plan_lead(free_pool, marked_pool, pol):
+    """The `lead` lane: the lead providers' tool-capable models (the owner's order, best first inside one
+    provider), then the strongest free models by rating, neighbours on different providers. Returns rows.
+
+    A marked provider's PRICED rows are offered only while its `paid:` switch is on (`openrouter-watch` and
+    `opencode-usage` turn it off at the money cap or the spent purse, and the lane stops spending with it); a
+    row of a spent subscription purse is never offered. Nothing here is probed with a live call.
+    """
+    if LEAD is None:
+        return []
+    tier = lead_tier(pol)
+    registry = last_chance_registry()
+    paid_on = LEAD.names_of({"lead": {p: 1 for p, ok in (pol.get("paid") or {}).items() if ok}}, registry)
+    excluded = set(tier.get("exclude_providers") or ())
+
+    def rated(rows):
+        out = []
+        for source in rows:
+            row = dict(source)
+            for flag in LANE_FLAGS:
+                row.pop(flag, None)
+            row["_lead_rating"] = rating_of(row, LEAD_LANE, tier)[0]
+            out.append(row)
+        return out
+
+    def best_first(row):
+        return (-(row["_lead_rating"] if row["_lead_rating"] is not None else -1.0),
+                str(row.get("provider") or ""), str(row.get("id") or ""))
+
+    marked = []
+    for basket in lead_baskets(pol):
+        names = LEAD.names_of({"lead": {basket: 1}}, registry)
+        rows = [r for r in rated(marked_pool) if str(r.get("provider") or "") in names
+                and (r.get("free") or str(r.get("provider") or "") in paid_on) and not r.get("_purse_spent")]
+        good = []
+        for row in rows:
+            ok, why = lead_eligible(row, tier, pol)
+            if ok:
+                good.append(row)
+            else:
+                print("   lead: %s/%s skipped: %s" % (row.get("provider"), str(row.get("id"))[:40], why))
+        if not good:
+            print("   lead: %s is marked lead but has no usable model (paid switch off, purse spent or "
+                  "nothing tool-capable at %d tokens)" % (basket, int(tier["request_tokens"])))
+        good.sort(key=best_first)
+        marked.extend(good[:int(pol.get("lead_per_provider") or LEAD_PER_PROVIDER)])
+    free = []
+    for row in rated(free_pool):
+        provider = str(row.get("provider") or "")
+        if not row.get("free") or provider in excluded or row.get("_purse_spent"):
+            continue
+        if row["_lead_rating"] is None or row["_lead_rating"] < float(tier.get("min_quality") or 0):
+            continue
+        if lead_eligible(row, tier, pol)[0]:
+            free.append(row)
+    free.sort(key=best_first)
+    return LEAD.chain(marked, free, per_provider=int(pol.get("lead_per_provider") or LEAD_PER_PROVIDER),
+                      free_per_provider=int(pol.get("lead_free_per_provider") or LEAD_FREE_PER_PROVIDER),
+                      max_len=int(pol.get("lead_chain_max") or LEAD_CHAIN_MAX))
+# << rig-model-2026-10-04-a-presiding-service-for-planning-and-review
+
+
 def notify_warn(text, kind):
     """One warn notice through the rig's own notice path (rig-notify writes the notices file first)."""
     try:
@@ -4116,6 +4265,10 @@ def as_entry(alias, item):
     # definition — the route has to say so.
     params = {"model": PREFIX.get(item["provider"], "") + item["id"],
               "timeout": 120}
+    # rig-model-2026-10-04-a-presiding-service-for-planning-and-review: a single-shot answer from a slow strong
+    # model is worth waiting for - the lane `lead` and its links carry the lane's own timeout (300 s).
+    if LEAD is not None and LEAD.base_lane(alias) == LEAD_LANE:
+        params["timeout"] = int(lead_tier(POLICY_CACHE).get("timeout") or 300)
     env = KEY_ENV.get(item["provider"])
     if env:
         params["api_key"] = env
@@ -4466,6 +4619,18 @@ def main():
             "%d %s" % (n + 1, b) for n, b in enumerate(last_chance_baskets(pol))))
     NO_FREE_LANES.clear()
     # << rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
+    # rig-model-2026-10-04-a-presiding-service-for-planning-and-review >>
+    # A provider marked lead is planned for the lane `lead` whether or not `enabled` lists it (the mark is the
+    # owner's instruction; it is out when paused or refusing). One that no ordinary lane plans from stays out
+    # of every ordinary lane: the mark opens the lane `lead`, not the room lanes.
+    lead_names, lead_only = set(), set()
+    if LEAD is not None and lead_baskets(pol):
+        lead_names = LEAD.names_of(pol, last_chance_registry())
+        lead_only = lead_names - enabled
+        enabled |= (lead_names - set(on_pause) - set(broken_providers))
+        print("Lead (presiding service, order): %s" % ", ".join(
+            "%d %s" % (n + 1, b) for n, b in enumerate(lead_baskets(pol))))
+    # << rig-model-2026-10-04-a-presiding-service-for-planning-and-review
     # A spent purse is a consequence, not a footnote. Crossing the ceiling used to change nothing here:
     # the planner re-planned three lanes onto a subscription window at 100% of 85 within the same hour,
     # because the only reading of the purse was a per-model capacity that returns `None` for the free
@@ -4527,6 +4692,13 @@ def main():
             models.append(m)
     print("Catalogue: %d models from the enabled services (%s)" % (len(models), ", ".join(sorted(enabled))))
     backfill_ratings(models)          # rig-model-2026-10-01: a near key in the index, never a guess
+    # rig-model-2026-10-04-a-presiding-service-for-planning-and-review: the lead providers' rows are the
+    # lane `lead`'s own (copies, so no ordinary lane's scoring touches them), taken before the last-chance
+    # split so a provider marked both keeps its priced rows here as well; a lead-only provider's rows then
+    # leave the pool every ordinary lane plans from.
+    lead_pool = [dict(m) for m in models if str(m.get("provider") or "") in lead_names]
+    if lead_only:
+        models = [m for m in models if str(m.get("provider") or "") not in lead_only]
     # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: from here on `models` is what
     # the ordinary lanes plan from; a marked provider's rows are in `lc_models` and nowhere else.
     models, lc_models = split_by_last_chance(models, pol)
@@ -4655,6 +4827,29 @@ def main():
     # The queue. Built from the marked providers' models alone, in the configured order, and never verified
     # with a live call: a probe of a pay-as-you-go model is a small purchase, and nothing is sold here without
     # the ladder asking for it.
+    # rig-model-2026-10-04-a-presiding-service-for-planning-and-review >>
+    # The presiding service. Lead providers' models first, in the owner's order; then the strongest FREE
+    # models by rating (nothing marked: that is the whole lane). Never probed - a probe of a paid lead model
+    # is a small purchase, and the free ones are rated, not raced.
+    if LEAD is not None and (not args.tier or args.tier == LEAD_LANE):
+        lead_t = lead_tier(pol)
+        print("== %s  (presiding service: %s; request %d tokens; %d s per call; not probed)"
+              % (LEAD_LANE, ", ".join(lead_baskets(pol)) or "nothing marked - the strongest free models",
+                 int(lead_t["request_tokens"]), int(lead_t["timeout"])))
+        lead_rows = plan_lead(models, lead_pool, pol)
+        if lead_rows:
+            plan[LEAD_LANE] = lead_rows
+            for n, m in enumerate(lead_rows):
+                marked_here = LEAD.rank_of(str(m.get("provider") or ""), pol, last_chance_registry())
+                print("   %s %-40s %-16s rating %s  %s"
+                      % ("first   " if n == 0 else "then %-3d" % n, m["id"][:40], m["provider"],
+                         "%.1f" % m["_lead_rating"] if m.get("_lead_rating") is not None else " -",
+                         ("lead place %d" % (marked_here + 1)) if marked_here is not None else "free"))
+        else:
+            print("   [!!] no model passes the lane's conditions (tool calls, %d tokens of context): the lane "
+                  "will not exist and its callers use `strong`" % int(lead_t["request_tokens"]))
+        print()
+    # << rig-model-2026-10-04-a-presiding-service-for-planning-and-review
     lc_note = ""
     if LAST_CHANCE is not None and last_chance_baskets(pol) and (not args.tier or args.tier == LAST_CHANCE_LANE):
         print("== %s  (queue: %s; request %d tokens; not probed - a probe would spend money)"
@@ -4808,10 +5003,16 @@ def main():
     # no model left) must lose its rows, not keep the ones a previous run wrote.
     owns_queue = (not args.tier) or args.tier == LAST_CHANCE_LANE
 
+    # The lane `lead` is this file's too (rig-model-2026-10-04): a lead lane that is no longer wanted, or has
+    # no model left, loses its rows rather than keeping the ones a previous run wrote.
+    owns_lead = (not args.tier) or args.tier == LEAD_LANE
+
     def ours(alias):
         alias = str(alias or "")
         if owns_queue and LAST_CHANCE is not None and LAST_CHANCE.base_lane(alias) == LAST_CHANCE_LANE:
             return True
+        if owns_lead and LEAD is not None and LEAD.base_lane(alias) == LEAD_LANE:
+            return True
         return alias in plan or bool(fb_pattern and fb_pattern.match(alias))
 
     entries = [e for e in (cfg.get("model_list") or []) if not ours(e.get("model_name"))]
@@ -4839,9 +5040,12 @@ def main():
         # at the head of four room lanes, where its 10k neurons a day cannot carry one 70k-token call.
         # ...and its request cap: groq qwen3.8-27b (7k cap) became the twin on  (70k requests).
         _tier = (((POLICY_CACHE or {}).get("tiers") or {}).get(alias) or {})
-        picked = twin_first(picked, {"planned": [m for m in models if not m.get("_purse_spent")
-                                                   and _twin_fits(m, _tier, alias)]})
-        pin = pinned_head(alias, entries)
+        # The lane `lead` is in the owner's order and the rating's, and a twin or a pin would only reorder it.
+        is_lead = LEAD is not None and alias == LEAD_LANE
+        if not is_lead:
+            picked = twin_first(picked, {"planned": [m for m in models if not m.get("_purse_spent")
+                                                       and _twin_fits(m, _tier, alias)]})
+        pin = None if is_lead else pinned_head(alias, entries)
         # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: a pin may reorder, and it
         # may not put a last-chance provider into a lane that is not the queue.
         if pin and alias != LAST_CHANCE_LANE and last_chance_violations(
@@ -5065,6 +5269,9 @@ def main():
     if last_chance_hooked(cfg):                   # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
         print("   last_chance_gate.handler added FIRST in litellm_settings.callbacks: only the ladder's key "
               "may call the last-chance lane")
+    if lead_hooked(cfg):                          # rig-model-2026-10-04-a-presiding-service-for-planning-and-review
+        print("   lead_gate.handler added FIRST in litellm_settings.callbacks: only the rig's own single-shot "
+              "callers may call the lead lane")
     mirrored = local_context_fallbacks(cfg)
     if mirrored:
         print("   ollama: context_window_fallbacks mirror the ordinary chain for %s - an oversize prompt "
diff --git a/devtools-stacks/litellm/model-usage-json b/devtools-stacks/litellm/model-usage-json
index 251a26f..9cd0ca7 100644
--- a/devtools-stacks/litellm/model-usage-json
+++ b/devtools-stacks/litellm/model-usage-json
@@ -553,6 +553,46 @@ def last_chance_section(rules):
     queue.sort(key=lambda row: (row["order"] is None, row["order"] or 0, row["provider"]))
     return {"queue": queue, "day": rows(24), "week": rows(168)}
 
+# rig-model-2026-10-04-a-presiding-service-for-planning-and-review, item 6: what the presiding lane `lead` has
+# spent, per provider and per caller kind (split, review, scout). Additive (no version bump). The caller is the
+# `caller` field of the `x-litellm-spend-logs-metadata` header the rig's single-shot callers send
+# (`rigcore.gateway.spend_metadata`, `rigcore.split.gateway_complete`); `model_group` is the lane and its links.
+LEAD_SQL = """
+SELECT coalesce(nullif(metadata->'spend_logs_metadata'->>'caller',''), nullif(metadata->>'caller',''), '?') AS caller,
+       coalesce(nullif(custom_llm_provider,''), 'unknown') AS provider,
+       count(*) AS calls,
+       coalesce(sum(prompt_tokens), 0) AS tok_in,
+       coalesce(round(sum(spend)::numeric, 5), 0) AS spend
+FROM "LiteLLM_SpendLogs"
+WHERE (model_group = 'lead' OR model_group LIKE 'lead-fb%%')
+  AND "startTime" > (now() AT TIME ZONE 'UTC') - interval '%d hours'
+GROUP BY 1, 2
+ORDER BY spend DESC
+LIMIT 60;
+"""
+LEAD_COLUMNS = ("caller", "provider", "calls", "tok_in", "spend")
+LEAD_KINDS = {"rig-autodispatch-split": "split", "lead-review": "review", "lead-scout": "scout"}
+
+
+def lead_section(rules):
+    """usage.json `lead`: the lead providers as the policy has them, and the spend of the last day and week
+    per caller kind."""
+    def rows(hours):
+        out = rows_of(LEAD_SQL % hours, LEAD_COLUMNS)
+        for row in out:
+            row["spend"] = float(row.get("spend") or 0)
+            row["kind"] = LEAD_KINDS.get(str(row.get("caller") or ""), "other")
+        return out
+    queue = []
+    for basket, value in (rules.get("lead") or {}).items():
+        if value in (False, None, 0):
+            continue
+        order = value if isinstance(value, int) and not isinstance(value, bool) else None
+        queue.append({"provider": str(basket), "order": order})
+    queue.sort(key=lambda row: (row["order"] is None, row["order"] or 0, row["provider"]))
+    return {"queue": queue, "day": rows(24), "week": rows(168)}
+
+
 snapshot = {
     "version": CONTRACT_VERSION,
     "written": int(time.time()),
@@ -563,6 +603,7 @@ snapshot = {
     "day": {"rows": day, "totals": totals(day)},
     "room_share": {"hour": room_share(room_share_hour), "day": room_share(room_share_day)},
     "last_chance": last_chance_section(rules),
+    "lead": lead_section(rules),
     "allowances": allowances(rules),
     "cooldowns": router_cooldowns(),
     "limits": {
diff --git a/devtools-stacks/litellm/provider-apply b/devtools-stacks/litellm/provider-apply
index 37103be..86508eb 100755
--- a/devtools-stacks/litellm/provider-apply
+++ b/devtools-stacks/litellm/provider-apply
@@ -391,6 +391,67 @@ def set_last_chance(provider, item, on, order):
             % (basket, int(order), (" (same place as %s: ties go by name)" % ", ".join(same)) if same else ""))
 
 
+def set_lead(provider, item, on, order):
+    """Mark a provider as the presiding service (lead) for single-shot planning, splitting and review, or
+    clear the mark, with its place among the lead providers.
+
+    rig-model-2026-10-04-a-presiding-service-for-planning-and-review. The policy holds `lead: {basket: order}`,
+    written exactly the way `last_chance:` is; `model-plan` builds the lane `lead` from it - the marked
+    providers first, in this order, then the strongest free models. Marking lead does not touch the last-chance
+    mark and the reverse: a provider is both only when the owner sets both, and the sentence says so. An entry
+    that is switched off stays as `false`, so the file remembers it was there. Returns the sentence the panel
+    shows after the save.
+    """
+    basket = item.get("allowance") or provider
+    text = io.open(POLICY, encoding="utf-8").read()
+    try:
+        import yaml as _yaml
+        loaded = _yaml.safe_load(text) or {}
+        current = loaded.get("lead") or {}
+        both = basket in (loaded.get("last_chance") or {}) and (loaded.get("last_chance") or {}).get(basket) not in (
+            False, None, 0)
+        paid = bool((loaded.get("paid") or {}).get(basket))
+    except Exception:                                             # noqa: BLE001
+        current, both, paid = {}, False, False
+    taken = {b: v for b, v in current.items() if isinstance(v, int) and not isinstance(v, bool) and v > 0}
+    if not on and basket not in current:
+        # Every Save on a card sends the switch (false is a value); a provider that was never marked gets no
+        # `lead: {x: false}` line out of an ordinary save.
+        return "lead: off for %s (it was not marked)" % basket
+    if on and order is None:
+        order = (max(taken.values()) + 1) if taken else 1
+    value = str(int(order)) if on else "false"
+    entry = "  %s: %s   %s %s\n" % (basket, value, MARK, datetime.date.today().isoformat())
+    block = re.search(r"^lead:\n((?:  .*\n|\n)*)", text, re.M)
+    if block:
+        body = block.group(1)
+        if re.search(r"^  %s:" % re.escape(basket), body, re.M):
+            body = re.sub(r"^  %s:.*$" % re.escape(basket), entry.rstrip("\n"), body, count=1, flags=re.M)
+        else:
+            body = body.rstrip("\n") + "\n" + entry
+        text = text.replace(block.group(0), "lead:\n" + body, 1)
+    else:
+        text = (text.rstrip("\n") + "\n\n"
+                "# Providers that preside over single-shot planning, splitting and review: the lane `lead`,\n"
+                "# tried in this order (1 first), then the strongest free models. Rooms that write code never\n"
+                "# get it. Written from the panel next to the switch that made it necessary.\n"
+                "lead:\n" + entry)
+    refused = policy_write(text, "lead")
+    if refused:
+        return refused
+    if not on:
+        return "lead: OFF for %s" % basket
+    same = sorted(b for b, v in taken.items() if v == int(order) and b != basket)
+    note = "lead: ON for %s, place %d" % (basket, int(order))
+    if same:
+        note += " (same place as %s: ties go by name)" % ", ".join(same)
+    if both:
+        note += "; WARNING: %s is also last chance - its money is spent by the last rung AND by the lead lane" % basket
+    elif not paid:
+        note += "; the paid switch is off, so only its free models are offered until it is on"
+    return note
+
+
 def plan_check():
     """What the planner would do, without writing anything."""
     result = subprocess.run(["bash", "-c", "set -a; . /etc/litellm/.env; set +a; model-plan --apply"],
@@ -575,6 +636,8 @@ def policy_forget(basket):
             note = "dropped from paid"
         elif section == "last_chance" and re.match(r"^  %s:\s" % re.escape(basket), bare):
             note = "dropped from last_chance"
+        elif section == "lead" and re.match(r"^  %s:\s" % re.escape(basket), bare):
+            note = "dropped from lead"
         if not note:
             out.append(line)
             continue
@@ -1042,6 +1105,21 @@ def handle(path, known, caps_spec, dry_run):
         else:
             out["did"].append(set_last_chance(provider, item, bool(request["last_chance"]), order))
 
+    # ---- the lead mark (the presiding service), carried exactly like the last-chance mark above
+    if "lead" in request:
+        order = request.get("lead_order")
+        try:
+            order = int(order) if order not in (None, "") else None
+        except (TypeError, ValueError):
+            return {"ok": False, "error": "lead_order is not a number"}
+        if order is not None and not 1 <= order <= 99:
+            return {"ok": False, "error": "lead_order must be between 1 and 99"}
+        if dry_run or action == "check":
+            out["did"].append("would mark lead %s%s" % (
+                "ON" if request["lead"] else "off", (", place %d" % order) if order else ""))
+        else:
+            out["did"].append(set_lead(provider, item, bool(request["lead"]), order))
+
     # ---- the route: asked before the slow steps below, so a missing name or a refusing provider is known
     # first. Never on a dry run; on a check it is only a real request when nothing was left unwritten.
     if not dry_run:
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
