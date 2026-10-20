#!/usr/bin/env python3
"""A model's tool calling is inherited from the same model at another provider and confirmed by ONE probe: the gateway (LXC 104) half
and the panel page (LXC 109) half.

rig-model-2026-10-05-tools-are-inherited. ModelScope lists 33 models and its discovery says "0 claim tools", so the planner placed none
of them in a room lane; yet seven of the 33 are the same model as one that calls tools at another provider (the quality index already
knows it: `rating_match.Matcher`, an `exact` match). Measured the same day on the live catalogue (read-only): 127 rows would carry an
inherited tool call across 7 providers (7 at ModelScope and 1 at Cohere are the two that are enabled), 257 a context window, 118 an
output limit. What changes:

  gateway (104)   /etc/litellm/capability_carry.py   NEW  carry (tools, context = the smallest seen, output limit, input modalities) and
                                                          settle (ONE tool-call probe per provider+model, best-rated first, 5 a day per
                                                          provider, a 429 records nothing and is asked again an hour later)
                  /etc/litellm/plan_limits.py         + the probe's verdict (`tools`, `tools_at`) beside the plan verdicts: believed
                                                          for RECHECK (a month), dropped with the key's rows on a plan change; the
                                                          per-provider day budget and the 429 hold
                  /usr/local/bin/provider-discover    + carry_over after every merge/write, `--carry` (no network), the listing's own
                                                          output limit and input modalities; the id-based context copy is gone
                  /usr/local/bin/model-catalog        - fill_context (replaced by the carry through the quality index's matcher)
                  /usr/local/bin/model-plan           + settle before the lanes are planned; an inherited, unconfirmed model is in no
                                                          lane that needs tool calls (single-shot lanes may take it); a confirmed one
                                                          reads as tool-calling (`big_for`)
                  /usr/local/bin/provider-state       + `tools` {measured, inherited, refused} on every provider row
  devtools (109)  /usr/local/share/review-panel/pages/providers.html   one line per card: tool calling shown / likely / refused
                  (rigcore's `row.tools` is installed by devtools-stacks/rig-core/install, not here)

Each file is patched by exact context from the unified diff below, taken against the repo at `BASE`; capability_carry.py is written whole.
The live md5 is printed against BASE's: a file that drifted is patched only if every hunk's context is still there, and a miss exits
non-zero having written nothing. The gateway half holds /run/model-plan.lock, the lock model-plan itself writes under. Nothing is
restarted here; the operator's commands are printed at the end.

Usage:  python3 this.py [--host gateway|devtools] [--root DIR] [--apply | --rollback]
        no flag: report only, nothing is written. --root prefixes every path, for a rehearsal on a copy.
        --rollback (with --apply to write): puts every .bak-tools-inherited back and removes the new file.
Idempotent: a second run says "already installed". Every file it replaces keeps a .bak-tools-inherited copy beside it (an older
copy is never overwritten); Python is parsed before anything is written.
"""
import argparse
import ast
import fcntl
import hashlib
import io
import os
import sys

SLUG = "tools-inherited"
BASE = "856ced3"
LOCK = "/run/model-plan.lock"
# repo path -> (live path, md5 at BASE or "-" for a new file, md5 after the install)
HOSTS = {
    "gateway": {
        "devtools-stacks/litellm/capability_carry.py": ("/etc/litellm/capability_carry.py", "-:58d6556f5c7a629412a96370aaeef13e"),
        "devtools-stacks/litellm/plan_limits.py": ("/etc/litellm/plan_limits.py", "b73357e269e89e54884dac542a5c3f2a:da4b439bd4df0fab65d8c50d7cb81bf3"),
        "devtools-stacks/litellm/model-plan": ("/usr/local/bin/model-plan", "3be426123d6e1b4dfbd9388eddf5634a:a7157edf35c8b8bfe7c2c95b49acbe3e"),
        "devtools-stacks/litellm/provider-discover": ("/usr/local/bin/provider-discover", "49d3a0f93ff9f9f5f926bab9a5d7fb73:e31d189ac7e8fa5bbc6596162827485c"),
        "devtools-stacks/litellm/provider-state": ("/usr/local/bin/provider-state", "3f80864e666d4f32cd36124a56a31328:659442e0fe2e0c2be87d3b291732b2d0"),
        "devtools-stacks/litellm/model-catalog": ("/usr/local/bin/model-catalog", "6b33dd4023784b0abcce9074232dc48f:41a3e2038027e6f3f32aa0af6dd52c3a"),
    },
    "devtools": {
        "devtools-stacks/review-panel/pages/providers.html": (
            "/usr/local/share/review-panel/pages/providers.html", "e81faa723e365ad05fdd7141218870a6:b59b70a631b2c869102de9a0d1bd87e3"),
    },
}

STEPS = {"gateway": """
Installed on the gateway. Next, as root on the gateway (104), in this order. Nothing before step 4 changes routing.

  1. provider-discover --carry                         # no network: carries tools, context, output limit and modalities across the
                                                       # providers already in the catalogue; prints the totals and writes
                                                       # enriched.<basket>.inherited
  2. model-plan --apply                                # the preview. THIS IS THE FIRST PROBE RUN: for each enabled provider it asks, one
                                                       # tiny tool-call request per inherited model, best-rated first, at most 5 per
                                                       # provider a day, and prints "tools probe: <provider>/<model> calls a tool (...)".
                                                       # A 429 prints "answered 429 - nothing recorded". Read the lanes after it.
  3. python3 -c "import sys; sys.path.insert(0,'/etc/litellm'); import plan_limits as p; [print(k, r.get('tools')) for k, r in p.load()['models'].items() if 'tools' in r]"
                                                       # the verdicts, read-only
  4. model-plan --apply --write                        # installs the lanes (verdicts are kept, nothing is asked again) and reloads litellm
  5. provider-state                                    # providers-state.json gets `tools` for the card
  Rollback:  python3 this.py --host gateway --rollback --apply   (then model-plan --apply --write)
""", "devtools": """
Installed on the devtools host. The card shows the line once rigcore carries `row.tools`
(python3 devtools-stacks/rig-core/install --ref <sha> --source-tar -) and `provider-state` (gateway, step 5) has written `tools`;
the mirror carries it in about two minutes.
  Rollback:  python3 this.py --host devtools --rollback --apply
"""}

# The embedded texts start after the newline that follows the opening quotes.
NEW = {
    "devtools-stacks/litellm/capability_carry.py": r'''
# -*- coding: utf-8 -*-
"""What a model can do is a fact about the model, not about the provider that lists it - ONE place carries it across.

Measured 2026-10-05 on the live catalogue: ModelScope lists 33 models, its discovery says "0 claim tools", and the planner placed none
of them in a room lane (a room lane needs tool calls). Yet seven of the 33 are the same model as one that calls tools at another
provider (deepseek-v4.1-flash on one, qwen3.8-27b on four, deepseek-v4-pro, glm-5.2 and glm-4.7-flash on a fifth). The quality index
already knows they are the same model (`rating_match.Matcher`: the match is `exact` or `family`); tool calling, the context window,
the output limit and the input modalities were not carried over.

`carry(models, matcher)` fills, for every row, the capability fields the row's own provider left empty, from the other rows the SAME
matcher says are the same model (an `exact` match; a `family` match is another snapshot and carries nothing). Who wins:

    a measurement  >  the provider's own statement  >  an inherited value

and an inherited value is always marked with where it came from (`<field>_inherited_from`), so nothing inherited is mistaken for a
statement. A donor is only ever a row's OWN or MEASURED value, never an inherited one, so nothing is inherited twice.

  tools            `tools_inherited_from` (+ `tools_inherited_basis`: measured | declared). It means "likely", not "yes": it
                   changes nothing for a lane that needs tool calls until ONE probe has shown a tool call come back (`settle`),
  context          the SMALLEST window any donor states (a provider may cap a model lower than the next one),
  max_output       likewise,
  input_modalities the modalities every donor states (the intersection: an image is not promised that one donor does not take).

`settle` is the confirmation. One tool-call probe per (provider, model), best-rated first, at most PROBES_PER_DAY per provider per UTC
day; the verdict is a row of the plan-verdict store (`plan_limits`: `tools`, `tools_at`), believed for RECHECK and dropped with the rest
of a key's rows when its plan changes. A probe answered with a 429 records nothing, is not counted, and holds the provider for an hour.

Pure rules over dicts; the only I/O is `ask_live` (one request) and the committer's read-modify-write of the verdict store.
"""
import os
import sys

for _base in (os.path.dirname(os.path.abspath(__file__)), "/usr/local/lib/free-llm", "/etc/litellm"):
    if os.path.isfile(os.path.join(_base, "plan_limits.py")) and _base not in sys.path:
        sys.path.insert(0, _base)
import plan_limits                                                 # noqa: E402

PROBE_TOKENS = 1024          # room for a reasoning model to think and still call; the probe is one request either way
SUMMARY_SHOWN = 40           # names per list in `tools_summary`

MIN_FIELDS = ("context", "max_output")        # a number: the smallest one seen wins
LIST_FIELDS = ("input_modalities",)           # a list: what every donor states


# ------------------------------------------------------------------------------------------------ inheritance
def identity(matcher, model_id):
    """The quality index's key for this model, or None. Only an `exact` match is the same model."""
    hit = matcher.match(model_id)
    return hit[0] if hit and hit[2] == "exact" else None


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def _own(row, field):
    """The row states `field` itself (a value that is not one it inherited)."""
    value = row.get(field)
    return bool(value) and (_number(value) or isinstance(value, list)) and not row.get(field + "_inherited_from")


def own_tools(row, measured):
    """What the row's own provider, or a measurement, says about tool calls: True / False / None."""
    if measured is not None:
        return measured
    for field in ("tool_call", "tools_claimed"):
        if row.get(field) is not None:
            return bool(row[field])
    return None


def bench_verdict(bench):
    """`measured(provider, model_id)` over the gateway bench (`bench-big.json`, keyed `provider|model`; `tools_ok` is the verdict):
    True / False, or None when this provider's model, under any name its account goes by, was never measured."""
    import provider_map

    def measured(provider, model_id):
        for name in [provider] + sorted(provider_map.account_names(provider) - {provider}):
            for model in (model_id, str(model_id).replace(":free", "")):
                verdict = (bench.get("%s|%s" % (name, model)) or {}).get("tools_ok")
                if verdict is not None:
                    return bool(verdict)
        return None
    return measured


def carry(models, matcher, measured=None):
    """Fill the empty capability fields of `models` ({provider: [row]}) from the same model elsewhere. Returns
    `{provider: {field: rows that now carry an inherited value}}` - providers with nothing left out.

    `measured(provider, model_id)` -> True / False / None is a measured tool verdict (the gateway bench); None when nothing is."""
    measured = measured or (lambda provider, model_id: None)
    groups = {}
    for provider, rows in models.items():
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict) or not row.get("id"):
                continue
            for field in ("tools_inherited_from", "tools_inherited_basis"):
                row.pop(field, None)                    # recomputed below: evidence that is gone takes its inheritance with it
            key = identity(matcher, row["id"])
            if key:
                groups.setdefault(key, []).append((provider, row))
    counts = {}

    def bump(provider, field):
        counts.setdefault(provider, {})[field] = counts.setdefault(provider, {}).get(field, 0) + 1

    for members in groups.values():
        if len(members) < 2:
            continue
        stated = [(provider, row, measured(provider, row["id"])) for provider, row in members]
        for provider, row, own_measure in stated:
            others = [(p, r, m) for p, r, m in stated if r is not row]
            if own_tools(row, own_measure) is None:
                proof = sorted(((0 if m is True else 1, p, r["id"]) for p, r, m in others
                                if m is True or (m is None and (r.get("tool_call") is True or r.get("tools_claimed") is True))))
                if proof:
                    row["tools_inherited_from"] = proof[0][1]
                    row["tools_inherited_basis"] = "measured" if proof[0][0] == 0 else "declared"
                    bump(provider, "tools")
            for field in MIN_FIELDS:
                if _own(row, field):
                    continue
                seen = [(r[field], p) for p, r, _m in others if _own(r, field) and _number(r[field])]
                if seen:
                    value, donor = min(seen)
                    row[field], row[field + "_inherited_from"] = value, donor
                    bump(provider, field)
            for field in LIST_FIELDS:
                if _own(row, field):
                    continue
                seen = [(p, set(r[field])) for p, r, _m in others if _own(r, field) and isinstance(r[field], list)]
                common = set.intersection(*[s for _p, s in seen]) if seen else set()
                if common:
                    row[field], row[field + "_inherited_from"] = sorted(common), sorted(p for p, _s in seen)[0]
                    bump(provider, field)
    return counts


# ------------------------------------------------------------------------------------------------ confirmation
def is_rate_limited(note):
    return str(note or "").startswith("HTTP 429")


def was_asked(note):
    """A request went out (and spent a slot of the day's budget). Not asked: no key, or the provider's allowance is known spent."""
    return not str(note or "").startswith(("no key", "skipped", "no endpoint"))


def ask_live(provider, model, timeout=60):
    """(ok, note) from ONE tool-call request straight at the provider: `ok` True when a tool call came back, False when only text did,
    None when we could not ask (the note says why). The fixture, the judgement and the transport are `tool_probe`'s."""
    import provider_map
    import tool_probe
    entry = provider_map.entry_of(provider) or {}
    base = str(entry.get("api_base") or "")
    if not base.startswith(("http://", "https://")):
        return None, "no endpoint"
    return tool_probe.direct_attempt(base.rstrip("/") + "/chat/completions", provider_map.env_of(provider), model,
                                     max_tokens=PROBE_TOKENS, timeout=timeout, provider=provider)


def key_of(provider):
    """The key a provider's verdict rows are filed under: its key variable's NAME (never the secret), else the keyless mark."""
    import provider_map
    return provider_map.env_of(provider) or plan_limits.KEYLESS


def committer(limits, path=None):
    """`commit(update)`: apply `update(store)` to the working store and to the file as it is right now (a probe takes seconds; the
    gateway writes the same file from its 429s meanwhile), then write the file."""
    def commit(update):
        fresh = plan_limits.load(path)
        update(fresh)
        update(limits)
        plan_limits.save(fresh, path)
    return commit


def settle(rows, limits, now, key_of=key_of, ask=None, commit=None, say=print):
    """Decide, for each row that inherited its tool calling, whether it is confirmed.

    A stored verdict decides at once: `tools` True marks the row `_tools_confirmed` and `tool_call` True (a lane may place it), False
    sets `tool_call` False (a lane that needs tool calls never does). With `ask` given, the rows still without a verdict are probed,
    best-rated first, within each provider's budget of the day. Returns `[(provider, model, ok)]` for the probes answered."""
    waiting = []
    for row in rows:
        if not row.get("tools_inherited_from") or row.get("tool_call") is not None:
            continue
        verdict = plan_limits.tools_of(limits, key_of(row.get("provider")), row["id"], now)
        if verdict is None:
            waiting.append(row)
        else:
            row["tool_call"] = verdict
            if verdict:
                row["_tools_confirmed"] = True
    answered = []
    if ask is None:
        return answered
    by_provider = {}
    for row in waiting:
        by_provider.setdefault(str(row.get("provider") or ""), []).append(row)
    for provider, group in sorted(by_provider.items()):
        group.sort(key=lambda r: (-(r.get("quality") or 0), r["id"]))
        for row in group:
            if plan_limits.probes_held(limits, provider, now) or plan_limits.probes_left(limits, provider, now) <= 0:
                break
            ok, note = ask(provider, row["id"])
            if ok is None and is_rate_limited(note):
                commit(lambda store, p=provider: plan_limits.probes_hold(store, p, now))
                say("   tools probe: %s answered 429 - nothing recorded, asked again later" % provider)
                break

            def record(store, p=provider, r=row, verdict=ok, asked=was_asked(note)):
                if asked:
                    plan_limits.probe_spent(store, p, now)
                if verdict is not None:
                    plan_limits.tools_verdict(store, key_of(p), r["id"], verdict, now, provider=p)
            if ok is None and not was_asked(note):
                continue
            commit(record)
            if ok is None:
                continue
            row["tool_call"] = bool(ok)
            if ok:
                row["_tools_confirmed"] = True
            answered.append((provider, row["id"], bool(ok)))
            say("   tools probe: %s/%s %s (inherited from %s)" % (
                provider, row["id"], "calls a tool" if ok else "did not call a tool", row.get("tools_inherited_from")))
    return answered


# ------------------------------------------------------------------------------------------------ the panel
def tools_state(row, provider, limits, now, measured=None, key_of=key_of):
    """`measured` | `refused` | `inherited` | None for one catalogue row: a gateway measurement or a confirming probe, a measured or
    probed refusal (or the provider's own `tool_call: false`), a still unconfirmed inheritance, else nothing to say."""
    if measured is not None:
        return "measured" if measured else "refused"
    verdict = plan_limits.tools_of(limits, key_of(provider), row.get("id"), now)
    if verdict is not None:
        return "measured" if verdict else "refused"
    if row.get("tool_call") is False:
        return "refused"
    if row.get("tools_inherited_from"):
        return "inherited"
    return None


def tools_summary(rows, provider, limits, now, measured=lambda provider, model_id: None, key_of=key_of):
    """`{measured: [model], inherited: [{model, from}], refused: [model], <each>_more}` for one provider's rows, or None when empty."""
    out = {"measured": [], "inherited": [], "refused": []}
    for row in rows or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        state = tools_state(row, provider, limits, now, measured(provider, row["id"]), key_of)
        if state == "inherited":
            out["inherited"].append({"model": row["id"], "from": row.get("tools_inherited_from")})
        elif state:
            out[state].append(row["id"])
    if not any(out.values()):
        return None
    for name in ("measured", "inherited", "refused"):
        out[name + "_more"] = max(0, len(out[name]) - SUMMARY_SHOWN)
        out[name] = out[name][:SUMMARY_SHOWN]
    return out
''',
}

DIFF = r'''
diff --git a/devtools-stacks/litellm/model-catalog b/devtools-stacks/litellm/model-catalog
index 2666661..f47b05a 100644
--- a/devtools-stacks/litellm/model-catalog
+++ b/devtools-stacks/litellm/model-catalog
@@ -543,25 +543,6 @@ def normalise(mid):
     return s.strip("-")
 
 
-def fill_context(catalog):
-    """A model listed by two providers has one context window; take it from whoever reports it."""
-    known = {}
-    for items in catalog.values():
-        for it in items:
-            if it["context"]:
-                known.setdefault(normalise(it["id"]), it["context"])
-    filled = 0
-    for items in catalog.values():
-        for it in items:
-            if not it["context"]:
-                ctx = known.get(normalise(it["id"]))
-                if ctx:
-                    it["context"] = ctx
-                    it["context_from"] = "another service"
-                    filled += 1
-    return filled
-
-
 def alias_map():
     """alias -> provider model id, from the live config: the bench measures aliases, not ids."""
     try:
@@ -672,9 +653,9 @@ def main():
             continue
         catalog[name] = enrich(got, quality, bench, provider_name=name)
 
-    borrowed = fill_context(catalog)
+    # What one provider leaves out and another states about the same model (context, output limit, modalities, tool
+    # calling) is filled by `provider-discover`'s last step (`capability_carry`), through the quality index's matcher.
     ext_stats = apply_external(catalog)
-    borrowed += fill_context(catalog)   # external data may unlock a second round of borrowing
 
     payload = {"policy": pol, "errors": errors,
                "counts": {k: len(v) for k, v in catalog.items()},
@@ -738,8 +719,6 @@ def main():
     notools = sum(1 for items in catalog.values() for i in items if i.get("tool_call") is False)
     if notools:
         print("Without tool calling: %d models — unusable for an agent step." % notools)
-    if borrowed:
-        print("Context for %d models was taken from another service — the same model identifier." % borrowed)
     if small:
         print("Rejected on context (<%dk): %d models — one agent step is ~22k input tokens." % (
             pol.get("min_context", 0) // 1000, small))
diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index b68ada7..41e2034 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -44,6 +44,10 @@ try:
     import plan_limits                                            # noqa: E402  (what each model's own 429s said its plan gives)
 except ImportError:                                               # the planner then plans by its declared capacities, and says so
     plan_limits = None
+try:
+    import capability_carry                                       # noqa: E402  (tool calling inherited from the same model elsewhere, and its one probe)
+except ImportError:                                               # an inherited model is then never confirmed, so no lane that needs tool calls takes it
+    capability_carry = None
 
 # Which LiteLLM prefix, key variable and base URL a provider needs, which names one provider goes by and which providers
 # are the local floor are `provider_map`'s answers, read from the provider registry. A basket the registry does not know
@@ -672,6 +676,14 @@ BIG_SIZE_FIELDS = ("big_ok", "big_tries", "big_correct", "big_latency", "big_wor
 # << agent-lanes-survive-one-provider
 
 
+def confirmed_by_probe(item, merged):
+    """`merged` (the bench's record of a route) with `tools_ok` True when the route inherited its tool calling and the one probe
+    (`capability_carry.settle`) has shown a call: a bench record of its own, when there is one, stands."""
+    if item.get("_tools_confirmed") and merged.get("tools_ok") is None:
+        return dict(merged, tools_ok=True, tools_path="probe: inherited from %s" % item.get("tools_inherited_from"))
+    return merged
+
+
 def big_for(item):
     """Measurements for this route, under any of the names it travels by.
 
@@ -698,7 +710,7 @@ def big_for(item):
                 keys.append(key)
     rows = [(rank, store.get(key)) for rank, key in enumerate(keys) if store.get(key)]
     if not rows:
-        return {}
+        return confirmed_by_probe(item, {})
     merged = dict(rows[0][1])
     verdicts = [(rank, row) for rank, row in rows if row.get("tools_ok") is not None]
     if verdicts:
@@ -715,7 +727,7 @@ def big_for(item):
         for field in BIG_SIZE_FIELDS:
             if field in best:
                 merged[field] = best[field]
-    return merged
+    return confirmed_by_probe(item, merged)
     # << agent-lanes-survive-one-provider
 
 
@@ -2417,6 +2429,11 @@ def eligible(item, tier, pol, tier_name=""):
         return False
     if item.get("tool_call") is False and tier_name not in TOOLS_OPTIONAL_TIERS:
         return False          # the agent works by calling tools; talking about them is not a fallback
+    if item.get("tools_inherited_from") and not item.get("_tools_confirmed") and tier_name not in TOOLS_OPTIONAL_TIERS:
+        # Tool calling inherited from the same model at another provider is "likely", not shown: a lane that works by
+        # calling tools takes the model only after ONE probe has made it call one (`capability_carry.settle`).
+        item["denied_reason"] = "tool calling is only inherited from %s, not yet confirmed here" % item["tools_inherited_from"]
+        return False
     # rig-bridge-2026-09-28-review-that-converges: review-static and arbiter are one completion each,
     # no tool call in the loop - a model with no measured tool call is not excluded here.
     # The floor is the tier's own request size, not one global number for every lane.
@@ -5298,6 +5315,12 @@ def main():
         print("Not on this plan (a learned per-day limit of 0, or a call the plan refused) - never placed in any lane: %s"
               % ", ".join(sorted(not_on_plan)))
     backfill_ratings(models)          # rig-model-2026-10-01: a near key in the index, never a guess
+    # Tool calling a model inherited from the same model at another provider is "likely": the stored probe verdicts decide at once, and a
+    # planning run (not a look: not `--check`, not `--no-verify`) asks the ones still without, one tiny request each, within each provider's day.
+    if capability_carry is not None and plan_limits is not None:
+        asking = (args.apply or args.verify) and not args.check and not args.no_verify
+        capability_carry.settle(models, LEARNED, time.time(), ask=capability_carry.ask_live if asking else None,
+                                commit=capability_carry.committer(LEARNED))
     # rig-model-2026-10-04-a-presiding-service-for-planning-and-review: the lead providers' rows are the
     # lane `lead`'s own (copies, so no ordinary lane's scoring touches them), taken before the last-chance
     # split so a provider marked both keeps its priced rows here as well; a lead-only provider's rows then
diff --git a/devtools-stacks/litellm/plan_limits.py b/devtools-stacks/litellm/plan_limits.py
index f9b50ec..d9646c5 100644
--- a/devtools-stacks/litellm/plan_limits.py
+++ b/devtools-stacks/litellm/plan_limits.py
@@ -14,6 +14,7 @@ Pure rules over a dict (`load` / `save` are the only I/O); the key is only ever
 """
 import json
 import os
+import time
 
 FILE = os.environ.get("QUOTA_GATE_LIMITS_FILE", "/etc/litellm/model-limits.json")
 RECHECK = 30 * 86400.0       # a monthly re-check: older rows are not believed
@@ -53,13 +54,19 @@ def _tail(model):
     return str(model or "").rsplit("/", 1)[-1]
 
 
-def row_for(store, key, model, now):
-    """The row of `key` and `model` that is still believed, else None. A model is named with or without its vendor path
+def _find(store, key, model):
+    """The stored row of `key` and `model`, believed or not. A model is named with or without its vendor path
     (`models/x`, `vendor/x`): the last part decides when the exact name is not there."""
     rows = store.get("models") or {}
     found = rows.get("%s|%s" % (key, model))
     if found is None:
         found = next((row for row in rows.values() if row.get("key") == key and _tail(row.get("model")) == _tail(model)), None)
+    return found
+
+
+def row_for(store, key, model, now):
+    """The row of `key` and `model` that is still believed, else None."""
+    found = _find(store, key, model)
     if found is None or now - float(found.get("at") or 0) >= RECHECK:
         return None
     return found
@@ -115,6 +122,56 @@ def verdict(store, key, model, usable, now, provider=None):
         row["provider"] = provider
 
 
+# What a model can do besides answer: the same rows carry `tools` (True | False) and `tools_at`, the verdict of ONE tool-call
+# probe (`capability_carry`). It is believed for RECHECK like every other row, and a plan change drops it with the rest (`plan`).
+PROBES_PER_DAY = 5           # tool-call probes one provider is asked per UTC day
+PROBE_HOLD = 3600.0          # a provider that answered a probe with a 429 is not asked again for this long
+
+
+def tools_verdict(store, key, model, ok, now, provider=None):
+    """Remember what one tool-call probe of `model` showed: a tool call came back (`ok` True) or it did not (False)."""
+    row = store["models"].setdefault("%s|%s" % (key, model), {"key": key, "model": model})
+    row.update(tools=bool(ok), tools_at=round(now, 1))
+    row.setdefault("at", round(now, 1))
+    if provider:
+        row["provider"] = provider
+
+
+def tools_of(store, key, model, now):
+    """True / False when a probe showed it less than RECHECK ago, else None (never asked, or asked too long ago)."""
+    row = _find(store, key, model)
+    if row is None or row.get("tools") is None or now - float(row.get("tools_at") or 0) >= RECHECK:
+        return None
+    return bool(row["tools"])
+
+
+def _day(now):
+    return time.strftime("%Y-%m-%d", time.gmtime(now))
+
+
+def probes_left(store, provider, now, limit=PROBES_PER_DAY):
+    """How many probes `provider` may still be asked today (UTC)."""
+    row = (store.get("probes") or {}).get(provider) or {}
+    return max(0, limit - (int(row.get("n") or 0) if row.get("day") == _day(now) else 0))
+
+
+def probe_spent(store, provider, now):
+    """Count one probe against today's budget of `provider`."""
+    row = store.setdefault("probes", {}).setdefault(provider, {})
+    if row.get("day") != _day(now):
+        row["day"], row["n"] = _day(now), 0
+    row["n"] = int(row.get("n") or 0) + 1
+
+
+def probes_hold(store, provider, now):
+    """A 429 answered the probe: leave `provider` alone for PROBE_HOLD. Nothing else is recorded, and the probe is not counted."""
+    store.setdefault("probes", {}).setdefault(provider, {})["hold_until"] = round(now + PROBE_HOLD, 1)
+
+
+def probes_held(store, provider, now):
+    return float(((store.get("probes") or {}).get(provider) or {}).get("hold_until") or 0) > now
+
+
 def plan(store, key, name, period=None):
     """`store["plans"][key]` for the plan `name` in `period`; a different plan or period drops every row of `key` first (nothing learned
     under the old one holds) and starts a fresh probe count."""
diff --git a/devtools-stacks/litellm/provider-discover b/devtools-stacks/litellm/provider-discover
index 95408fe..6cb476f 100755
--- a/devtools-stacks/litellm/provider-discover
+++ b/devtools-stacks/litellm/provider-discover
@@ -40,12 +40,22 @@ def _install_user_agent():
 
 _install_user_agent()
 
+# The shared modules: `rating_match` (the name matcher), `capability_carry` and `provider_map` (beside the gateway's other files).
+for _base in ("/etc/litellm", "/usr/local/lib/free-llm", os.path.dirname(os.path.abspath(__file__))):
+    if _base not in sys.path:
+        sys.path.insert(0, _base)
+try:
+    import rating_match                                        # noqa: E402
+except ImportError:                                            # discovery then lists and fills, and rates nothing
+    rating_match = None
+
 REGISTRY = os.environ.get("PROVIDER_REGISTRY", "/etc/litellm/providers-registry.json")
 # How many models to keep from an unauthenticated listing. Featherless answers with 21,920 of them, and a
 # catalogue nobody can read is worse than a short one.
 KEYLESS_CAP = 200
 CATALOGUE = "/etc/litellm/model-catalog.json"
 QUALITY_INDEX = "/etc/litellm/quality-index.json"
+BENCH_STORE = "/etc/litellm/bench-big.json"           # the gateway bench: `tools_ok`, the measured tool verdicts
 ENV_FILE = "/etc/litellm/.env"
 PATIENCE = 45
 
@@ -133,6 +143,16 @@ def normalise(payload, provider):
         top = item.get("top_provider") if isinstance(item.get("top_provider"), dict) else {}
         if "context" not in row and isinstance(top.get("context_length"), (int, float)):
             row["context"] = int(top["context_length"])
+        # The output limit and the input modalities, where the listing states them (OpenRouter nests both). What it does not state
+        # is filled from the same model elsewhere (`capability_carry`), never guessed here.
+        for source in (item.get("max_completion_tokens"), item.get("max_output_tokens"), top.get("max_completion_tokens")):
+            if isinstance(source, (int, float)) and not isinstance(source, bool) and source > 0:
+                row["max_output"] = int(source)
+                break
+        architecture = item.get("architecture") if isinstance(item.get("architecture"), dict) else {}
+        modes = architecture.get("input_modalities") or item.get("input_modalities")
+        if isinstance(modes, list) and modes:
+            row["input_modalities"] = sorted({str(mode).lower() for mode in modes})
         pricing = item.get("pricing") if isinstance(item.get("pricing"), dict) else {}
         if pricing:
             # Providers disagree about both the field names and the unit: OpenRouter says
@@ -169,6 +189,66 @@ def canonical(model_id):
     return "".join(ch for ch in name if ch.isalnum())
 
 
+def rating_matcher():
+    """The quality index's own name matcher (`rating_match.Matcher`) - the one every identity in the catalogue goes through - or None."""
+    try:
+        with io.open(QUALITY_INDEX, encoding="utf-8") as fh:
+            return rating_match.Matcher(json.load(fh) or {})
+    except Exception as error:                                    # noqa: BLE001 - then inherit only
+        say("      (no rating matcher: %s)" % str(error)[:80])
+        return None
+
+
+def load_json(path):
+    try:
+        with io.open(path, encoding="utf-8") as fh:
+            return json.load(fh) or {}
+    except (OSError, ValueError):
+        return {}
+
+
+def carry_over(catalogue):
+    """Fill the capabilities each provider left empty from the same model elsewhere (`capability_carry`) and write what was carried per
+    basket beside the enrichment record (`enriched.<basket>.inherited`). Returns the counts, or None when the matcher or the module is missing."""
+    matcher = rating_matcher()
+    if matcher is None:
+        return None
+    try:
+        import capability_carry
+    except ImportError as error:
+        say("      (capabilities are not carried across providers: %s)" % str(error)[:80])
+        return None
+    counts = capability_carry.carry(catalogue.get("models") or {}, matcher,
+                                    capability_carry.bench_verdict(load_json(BENCH_STORE)))
+    enriched = catalogue.setdefault("enriched", {})
+    for basket in set(counts) | set(enriched):
+        if counts.get(basket):
+            enriched.setdefault(basket, {})["inherited"] = counts[basket]
+        elif isinstance(enriched.get(basket), dict):
+            enriched[basket].pop("inherited", None)
+    total = {}
+    for fields in counts.values():
+        for field, n in fields.items():
+            total[field] = total.get(field, 0) + n
+    if total:
+        say("      carried from the same model under another provider: %s"
+            % ", ".join("%s %d" % item for item in sorted(total.items())))
+    return counts
+
+
+def carry_catalogue():
+    """`--carry`: `carry_over` on the catalogue as it is, written back (a copy of the old one beside it). Exit 1 when it cannot."""
+    catalogue = load_json(CATALOGUE)
+    if not catalogue.get("models"):
+        say("the catalogue could not be read: %s" % CATALOGUE)
+        return 1
+    if carry_over(catalogue) is None:
+        return 1
+    io.open(CATALOGUE + ".bak-carry", "w", encoding="utf-8").write(io.open(CATALOGUE, encoding="utf-8").read())
+    io.open(CATALOGUE, "w", encoding="utf-8", newline="\n").write(json.dumps(catalogue, ensure_ascii=False, indent=1))
+    return 0
+
+
 def inherit_quality(rows):
     """Give a discovered model the quality the ratings index already gave that model elsewhere.
 
@@ -194,25 +274,17 @@ def inherit_quality(rows):
             key = canonical(item.get("id"))
             if not key or key in known:
                 continue
-            # The window travels with the rating: a provider that lists ids and nothing else would
-            # otherwise be filtered by `min_context` before any tier looked at it.
-            known[key] = (float(item.get("quality") or 0) or None, basket,
-                          int(item.get("context") or 0) or None)
+            known[key] = (float(item.get("quality") or 0) or None, basket)
 
     # rig-model-2026-09-23: a discovered row is matched against the quality index itself, through the
     # matcher `model-catalog` uses. Copying `overall` from an identical id in another basket left 210
     # BenchLM-rated deployments unrated (zenmux `anthropic/claude-opus-5`, deepinfra
     # `deepseek-ai/DeepSeek-V4-Pro-0813`, ollama_cloud `deepseek-v4-flash:0731` ...), and carried no
     # categories, so a tier ranked on `agentic` could not rank them at all. Inheriting stays the fallback.
+    # The window and the other capabilities do not travel here: `carry_over` (below) takes them from the
+    # same model elsewhere, through the same matcher.
     rated = 0
-    try:
-        sys.path.insert(0, "/usr/local/lib/free-llm")
-        import rating_match
-        with io.open(QUALITY_INDEX, encoding="utf-8") as fh:
-            matcher = rating_match.Matcher(json.load(fh) or {})
-    except Exception as error:                                    # noqa: BLE001 - then inherit only
-        say("      (no rating matcher: %s)" % str(error)[:80])
-        matcher = None
+    matcher = rating_matcher()
     if matcher is not None:
         for row in rows:
             if row.get("quality"):
@@ -224,20 +296,12 @@ def inherit_quality(rows):
 
     taken = 0
     for row in rows:
-        if row.get("quality") and row.get("context"):
-            continue
-        key = canonical(row.get("id"))
-        hit = known.get(key)
-        if not hit:
+        if row.get("quality"):
             continue
-        quality, basket, context = hit
-        if quality and not row.get("quality"):
-            row["quality"] = quality
-            row["quality_inherited_from"] = basket
+        hit = known.get(canonical(row.get("id")))
+        if hit and hit[0]:
+            row["quality"], row["quality_inherited_from"] = hit
             taken += 1
-        if context and not row.get("context"):
-            row["context"] = context
-            row["context_inherited_from"] = basket
     if taken:
         say("      %d of them inherit a rating from the same model under another provider" % taken)
     return rows
@@ -386,7 +450,9 @@ FILLABLE = ("context", "tools_claimed", "tier", "usage_based_only", "price_claim
             # a published rating and how it was matched (rig-model-2026-09-23); a claim, not a measurement
             "categories", "matched_as", "matched_by", "rating_source", "rating_weight", "quality_published",
             # Copilot's own statements about a model (rig-model-2026-10-04-github-copilot-last-hope)
-            "tool_call", "premium_multiplier", "premium", "vendor", "preview")
+            "tool_call", "premium_multiplier", "premium", "vendor", "preview",
+            # the output limit and input modalities the listing states itself (what it leaves out is `capability_carry`'s)
+            "max_output", "input_modalities")
 
 
 def plan_record(plan):
@@ -440,6 +506,7 @@ def merge_into_basket(basket, rows, plan=None):
     }
     if plan:
         catalogue["enriched"][basket]["plan"] = plan_record(plan)
+    carry_over(catalogue)
     io.open(CATALOGUE + ".bak-merge", "w", encoding="utf-8").write(
         io.open(CATALOGUE, encoding="utf-8").read())
     io.open(CATALOGUE, "w", encoding="utf-8", newline="\n").write(
@@ -589,6 +656,7 @@ def discover(item, classes, write, write_all=False, merge=False):
     }
     if plan:
         catalogue["discovered"][basket]["plan"] = plan_record(plan)
+    carry_over(catalogue)
     io.open(CATALOGUE + ".bak-discover", "w", encoding="utf-8").write(
         io.open(CATALOGUE, encoding="utf-8").read())
     io.open(CATALOGUE, "w", encoding="utf-8", newline="\n").write(
@@ -606,7 +674,11 @@ def main():
                         help="fill the blanks in the existing basket instead of replacing it")
     parser.add_argument("--include-paid", dest="every", action="store_true",
                         help="write every model it lists, including the ones that need paid requests")
+    parser.add_argument("--carry", action="store_true",
+                        help="no network: only carry capabilities across the providers already in the catalogue, and write it")
     args = parser.parse_args()
+    if args.carry:
+        return carry_catalogue()
 
     try:
         known, classes = registry()
diff --git a/devtools-stacks/litellm/provider-state b/devtools-stacks/litellm/provider-state
index efa396a..23e35aa 100755
--- a/devtools-stacks/litellm/provider-state
+++ b/devtools-stacks/litellm/provider-state
@@ -130,6 +130,28 @@ def paid_map():
         return {}
 
 
+def tools_by_basket():
+    """`{basket: summary}` of how each provider's models stand on tool calling - measured (the gateway bench, or the one probe that made
+    an inherited model call a tool), inherited from the same model elsewhere and not yet shown, refused - from
+    `capability_carry.tools_summary`, for the card. {} when the module, the catalogue or the store is not there."""
+    try:
+        for base in ("/etc/litellm", os.path.dirname(os.path.abspath(__file__))):
+            if base not in sys.path:
+                sys.path.insert(0, base)
+        import capability_carry
+        import plan_limits
+        catalogue = json.load(io.open(CATALOGUE, encoding="utf-8"))
+        bench = capability_carry.bench_verdict(json.load(io.open("/etc/litellm/bench-big.json", encoding="utf-8")))
+    except Exception:                                             # noqa: BLE001
+        return {}
+    limits, now, out = plan_limits.load(), time.time(), {}
+    for basket, rows in (catalogue.get("models") or {}).items():
+        summary = capability_carry.tools_summary(rows if isinstance(rows, list) else [], basket, limits, now, bench)
+        if summary:
+            out[basket] = summary
+    return out
+
+
 def copilot_quota():
     """The signed-in Copilot account's plan and what the rig may spend of it, for the card (`quota` on the
     row): `copilot_quota.summary()` - the account's own token, never a figure written down here. None when the
@@ -431,6 +453,7 @@ def main():
     present = env_present()
     paid = paid_map()
     counts = catalogue_counts()
+    tools = tools_by_basket()
     spend, spend_note = spend_today()
     if spend_note:
         say("  spend log: %s" % spend_note)
@@ -522,6 +545,8 @@ def main():
             quota = copilot_quota()
             if quota:
                 out["providers"][item["id"]]["quota"] = quota
+        if tools.get(basket):
+            out["providers"][item["id"]]["tools"] = tools[basket]
 
     for name, row in sorted(out["providers"].items()):
         say("  %-14s %-10s key=%-5s catalogue=%-4s %s/%s%s"
diff --git a/devtools-stacks/review-panel/pages/providers.html b/devtools-stacks/review-panel/pages/providers.html
index 83c611d..82e4942 100644
--- a/devtools-stacks/review-panel/pages/providers.html
+++ b/devtools-stacks/review-panel/pages/providers.html
@@ -128,6 +128,7 @@ addDict({
     planLabel: "план",
     planLine: "{sku}: лишилось {usable} запитів цього місяця після резерву власника ({reserve}), близько {perDay} на день, оновлення {until}{est}",
     planEstimate: " (оцінка: токен не каже, скільки витрачено)",
+    toolsLabel: "виклик інструментів", toolsMeasured: "підтверджено", toolsInherited: "імовірно", toolsRefused: "відмовлено", toolsFrom: "успадковано від {name}",
     modelsLabel: "моделі плану", modelsUsable: "доступні", modelsRefused: "недоступна на цьому тарифі", modelsLimits: "ліміти з відповідей 429", perDay: "{n}/день", perMinute: "{n}/хв",
     why_no_traffic: "чекає: моделі додано, але через цього провайдера ще нічого не йшло",
     why_no_key_yet: "чекає: шлюз ще не бачить ключа — додай його й натисни «зберегти»",
@@ -206,6 +207,7 @@ addDict({
     planLabel: "plan",
     planLine: "{sku}: {usable} requests left this month after the owner's reserve ({reserve}), about {perDay} a day, renews {until}{est}",
     planEstimate: " (an estimate: the token does not say how much is used)",
+    toolsLabel: "tool calling", toolsMeasured: "shown", toolsInherited: "likely", toolsRefused: "refused", toolsFrom: "inherited from {name}",
     modelsLabel: "plan models", modelsUsable: "usable", modelsRefused: "not on this plan", modelsLimits: "limits its 429s named", perDay: "{n}/day", perMinute: "{n}/min",
     why_no_traffic: "waiting: models are added, but nothing has gone through this provider yet",
     why_no_key_yet: "waiting: the gateway does not see a key yet - add one and press save",
@@ -522,6 +524,19 @@ const modelsLine = row => {
     .filter(Boolean).join("; ");
 };
 
+// How the provider's models stand on tool calling (`row.tools`, from the gateway): shown to call a tool, "likely" because the same model
+// does at another provider (and not yet shown here), or refused. A model is in exactly one of the three.
+const toolsLine = row => {
+  const m = row.tools;
+  if(!m) return "";
+  const list = (names, more) => names.join(", ") + (more ? " +" + more : "");
+  const inherited = (m.inherited || []).map(r => r.model + " (" + t("toolsFrom", {name: r.from}) + ")");
+  return [(m.measured || []).length ? t("toolsMeasured") + ": " + list(m.measured, m.measured_more) : "",
+          inherited.length ? t("toolsInherited") + ": " + list(inherited, m.inherited_more) : "",
+          (m.refused || []).length ? t("toolsRefused") + ": " + list(m.refused, m.refused_more) : ""]
+    .filter(Boolean).join("; ");
+};
+
 // One input per name the registry lists in `env`. A name in `env_plain` (an account id, a region) is a
 // plain text box sent as typed; every other name is a secret and goes through the browser encryption.
 // Which is which is the registry's statement, never a guess from how the name looks.
@@ -730,7 +745,8 @@ const card = (row, data) => {
           rowLine("note", row.note && "<b>" + esc(t("stateNote")) + ":</b> " + foreign(row.note)) +
           rowLine("plan", planLine(row) && "<b>" + esc(t("planLabel")) + ":</b> " + esc(planLine(row))) +
           rowLine("planmodels", modelsLine(row) && "<b>" + esc(t("modelsLabel")) + ":</b> " + esc(modelsLine(row))) +
-          rowLine("lastsave", last && "<b>" + esc(t("lastSave")) + ":</b> " + esc(last.text), last && last.bad) +
+          rowLine("tools", toolsLine(row) && "<b>" + esc(t("toolsLabel")) + ":</b> " + esc(toolsLine(row))) +
+          rowLine("lastsave", last &&"<b>" + esc(t("lastSave")) + ":</b> " + esc(last.text), last && last.bad) +
           rowLine("source", limits.source && "<b>" + esc(t("source")) + ":</b> " + foreign(limits.source)) +
           rowLine("altbase", row.api_base_alt && "<b>" + esc(t("altBase")) + ":</b> <code>" + esc(row.api_base_alt) +
                   "</code> " + foreign(row.api_base_alt_note || "")) +
'''


def split_diff(text):
    """{repo path: [[(op, line), ...]]} from a `git diff` (modified files only, no binary files)."""
    files, hunks, hunk = {}, None, None
    for line in text.split("\n"):
        if line.startswith("diff --git "):
            hunks, hunk = [], None
            files[line.split(" b/", 1)[1].strip()] = hunks
        elif hunks is None:
            continue
        elif line.startswith("@@"):
            hunk = []
            hunks.append(hunk)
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
    if real.endswith(".py") or (first.startswith("#!") and "python" in first):
        ast.parse(text)


def md5(data):
    return hashlib.md5(data).hexdigest()


def write(real, text, mode):
    tmp = real + ".tmp-" + SLUG
    io.open(tmp, "w", encoding="utf-8", newline="\n").write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, real)
    assert io.open(real, encoding="utf-8").read() == text


def hold_the_lock(root):
    """model-plan's own lock: with it held, no planner run reads or writes the files while they change."""
    path = root + LOCK
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = io.open(path, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("%s is held: model-plan is running. Nothing was written; run again when it has finished." % path)
    return handle


def rollback(host, root, apply):
    done = 0
    for repo, (live, _md5s) in sorted(HOSTS[host].items()):
        real, backup = root + live, root + live + ".bak-" + SLUG
        if repo in NEW:
            if os.path.exists(real):
                print("%s: %s" % (real, "removed" if apply else "would be removed"))
                if apply:
                    os.remove(real)
                done += 1
        elif os.path.exists(backup):
            print("%s: %s from %s" % (real, "restored" if apply else "would be restored", backup))
            if apply:
                os.replace(backup, real)
            done += 1
        else:
            print("%s: no backup %s - nothing to restore" % (real, backup))
    print("rolled back" if apply and done else ("nothing to roll back" if not done else "report only: add --apply to roll back"))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", choices=sorted(HOSTS), default="gateway")
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write; without it nothing is written")
    ap.add_argument("--rollback", action="store_true", help="put the backups back and remove the new file (with --apply)")
    args = ap.parse_args()
    lock = hold_the_lock(args.root) if args.host == "gateway" and args.apply else None
    if args.rollback:
        return rollback(args.host, args.root, args.apply)
    files = split_diff(DIFF)
    plan = []
    for repo, (live, md5s) in sorted(HOSTS[args.host].items()):
        base_md5, new_md5 = md5s.split(":")
        real = args.root + live
        if repo in NEW:
            text = NEW[repo][1:]
            if md5(text.encode("utf-8")) != new_md5:
                sys.exit("%s: the embedded file has md5 %s, not %s - a bug in the script, nothing written" % (repo, md5(text.encode("utf-8")), new_md5))
            if not os.path.exists(real):
                print("%s: absent - will be created" % real)
                state = "new"
            elif md5(io.open(real, "rb").read()) == new_md5:
                print("%s: md5 %s = the installed version" % (real, new_md5))
                state = "done"
            else:
                sys.exit("%s exists with another md5 - not this script's file; look before going on" % real)
            check(text, real)
            plan.append((real, text, state, 0o644))
            continue
        if repo not in files:
            sys.exit("the diff does not carry %s" % repo)
        data = io.open(real, "rb").read()
        live_md5 = md5(data)
        if live_md5 == new_md5:
            print("%s: md5 %s = the installed version" % (real, live_md5))
        elif live_md5 == base_md5:
            print("%s: md5 %s = origin/main at %s (no drift)" % (real, live_md5, BASE))
        else:
            print("%s: md5 %s DIFFERS from origin/main at %s (%s): the hunks are matched by context below; "
                  "a miss stops the install" % (real, live_md5, BASE, base_md5))
        text, state = patch_text(data.decode("utf-8"), files[repo], real)
        if state == "applied" and live_md5 == base_md5 and md5(text.encode("utf-8")) != new_md5:
            sys.exit("%s: patching %s gave md5 %s, not the expected %s - a bug in the script, nothing written"
                     % (real, BASE, md5(text.encode("utf-8")), new_md5))
        check(text, real)
        plan.append((real, text, state, os.stat(real).st_mode & 0o7777))
    if all(state == "done" for _real, _text, state, _mode in plan):
        for real, _text, _state, _mode in plan:
            print("%s: already installed" % real)
        print("already installed: nothing to do")
        return 0
    for real, text, state, mode in plan:
        if state == "done":
            print("%s: already installed" % real)
        elif not args.apply:
            print("%s: would be %s" % (real, "created" if state == "new" else "patched"))
        else:
            backup = real + ".bak-" + SLUG
            if state == "applied" and not os.path.exists(backup):
                io.open(backup, "wb").write(io.open(real, "rb").read())
            write(real, text, mode)
            print("%s: %s%s" % (real, "created" if state == "new" else "patched", "" if state == "new" else " (backup %s)" % backup))
    if args.apply:
        print(STEPS[args.host])
    else:
        print("report only: nothing was written. Run again with --apply to install.")
    del lock
    return 0


if __name__ == "__main__":
    sys.exit(main())
