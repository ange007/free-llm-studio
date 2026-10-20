#!/usr/bin/env python3
"""model-plan: agent lanes survive the loss of one provider - measured, not forced.

Measured 2026-09-23 on LXC 104 (model-plan md5 706a618c, `model-plan --verify`, bench-big.json):

* Heads: `review` nim nemotron-3-super (the volume reserve, "least constrained of what exists"), `reasoning`
  nim nemotron-3-super ("every candidate is on a provider that already leads a lane - left alone"), `code`
  openrouter-free `cohere/north-mini-code:free`, `plan` google `gemini-3.5-flash-lite`. Two lanes on nim.
* No eligible agent-lane candidate on any provider passed the leading conditions - and one reason was the
  planner reading the wrong record. `big_for()` iterates a *set* of sibling providers and returns the first
  record it finds, so `openrouter-free|openrouter/free` (tools never measured, "unrouted") hid
  `openrouter|openrouter/free` (tools 1.0 through `proxy:code-fb1`, 30k 2/2). The bench files every
  `openrouter/` deployment under `openrouter|` (tool_probe PREFIX_TO_PROVIDER), so for an
  `openrouter-free` route the gateway verdict is *always* on the sibling. Set order follows the per-process
  hash seed, so the verdict - and with it the chain order - could differ between two runs of the planner:
  one of the sources of `rig-model-2026-09-23-the-planner-reshuffles-equal-fallbacks-on-every-run`.
* `one_head_per_provider()` promoted the first fit model on an untaken provider whatever its evidence:
  `code` got `north-mini-code:free`, whose tool call had never been measured through the gateway, ahead of
  a head with a measured 1.0 tool rate. Diversity bought by lowering the bar is what the task forbids.
* Lane-relative flags (`_low_capacity` against *this* lane's need, `_reserve` on the lanes that have one)
  were set on the shared catalogue dicts and leaked into every later lane.
* `BOOKED` (the second heavy lane "sees a budget that is already partly spent") reached the score only;
  the capacity gate that decides who may lead read the raw daily allowance, so two heavy lanes could both
  be headed on openrouter-free's 1,000 requests/day while review alone books 873.

Changes (each bounded; nothing lowers a floor):
  1. `big_for` merges its sibling records deterministically: the tool verdict from the record with a
     gateway path, newest first; the 30k size fields from the newest size measurement.
  1b. `eligible` applies its own "proven at our size, floor <= 60" rule to a model whose rating is our
     measurement too. With the right record read, `openrouter/free` (tools 3/3 through the gateway, 30k
     2/2) scored 40.7 on the measured scale (capped at 50) against a relieved floor of 50 and left every
     agent lane, while the same model with no verdict had passed: measuring made it less eligible.
  2. `chain_for` clears lane-relative flags on entry (a spent purse keeps its `_low_capacity`).
  3. The capacity gate subtracts what earlier lanes booked on the same provider.
  4. `one_head_per_provider` only promotes an alternative that is no more constrained to lead than the
     head it replaces (`lead_penalty`), and may take it from the lane's full candidate list, so a
     `midchain_unsafe` provider that is allowed to lead is not invisible to the rule.
  5. Stable ordering: every sort that orders candidates breaks ties by a 0.01 score bucket, then the
     route's position in the live chain (hysteresis), then provider and id.
  6. A per-lane summary: head provider, first three providers, and - where one provider leads more than
     one agent lane - why the best candidate elsewhere could not lead, with its numbers.

Idempotent; exact anchors, exits non-zero on a miss; ast.parse before install; mode preserved;
temp + os.replace; `.bak-agent-lanes-survive-one-provider`.
Usage: .agent-lanes-survive-one-provider.py [TARGET] [--out PATH]   (default target /usr/local/bin/model-plan)
"""
import ast
import os
import shutil
import stat
import sys
import tempfile

SLUG = "agent-lanes-survive-one-provider"
MARK = "# %s >>" % SLUG

args = [a for a in sys.argv[1:]]
out = None
if "--out" in args:
    i = args.index("--out")
    out = args[i + 1]
    del args[i:i + 2]
target = args[0] if args else "/usr/local/bin/model-plan"
out = out or target

src = open(target, encoding="utf-8").read()

REPLACEMENTS = []


def rep(old, new, count=1):
    REPLACEMENTS.append((old, new, count))


# 1. big_for: deterministic merge of sibling records ------------------------------------------------------
rep('''    names = {model, model.replace(":free", "")}
    for prov in siblings:
        for name in names:
            found = store.get("%s|%s" % (prov, name))
            if found:
                return found
    return {}
''', '''    # agent-lanes-survive-one-provider >>
    # Every record under any of the names, closest first - and merged, not "first found". `siblings` was a
    # set, so which record won followed the process's hash seed, and for an `openrouter-free` route the
    # bench's gateway verdict is always filed under `openrouter|` (tool_probe keys a deployment by its
    # `openrouter/` prefix). Measured 2026-09-23: `openrouter-free|openrouter/free` (tools never measured)
    # hid `openrouter|openrouter/free` (tools 1.0 via proxy:code-fb1, 30k 2/2), and the verdict could flip
    # between two runs of this planner.
    names = [model] + ([model.replace(":free", "")] if ":free" in model else [])
    keys = []
    for prov in [provider] + sorted(siblings - {provider}):
        for name in names:
            key = "%s|%s" % (prov, name)
            if key not in keys:
                keys.append(key)
    rows = [(rank, store.get(key)) for rank, key in enumerate(keys) if store.get(key)]
    if not rows:
        return {}
    merged = dict(rows[0][1])
    verdicts = [(rank, row) for rank, row in rows if row.get("tools_ok") is not None]
    if verdicts:
        _rank, best = max(verdicts, key=lambda pair: (str(pair[1].get("tools_path") or "").startswith("proxy:"),
                                                      str(pair[1].get("tools_when") or ""), -pair[0]))
        for field in BIG_TOOL_FIELDS:
            if field in best:
                merged[field] = best[field]
            else:
                merged.pop(field, None)
    sizes = [(rank, row) for rank, row in rows if row.get("big_tries") or row.get("big_ok")]
    if sizes:
        _rank, best = max(sizes, key=lambda pair: (str(pair[1].get("when") or ""), -pair[0]))
        for field in BIG_SIZE_FIELDS:
            if field in best:
                merged[field] = best[field]
    return merged
    # << agent-lanes-survive-one-provider
''')

rep('''def big_for(item):
''', '''# agent-lanes-survive-one-provider >>
BIG_TOOL_FIELDS = ("tools_ok", "tools_rate", "tools_note", "tools_path", "tools_when", "tools_forced",
                   "tools_fixture", "tools_served", "tools_floor")
BIG_SIZE_FIELDS = ("big_ok", "big_tries", "big_correct", "big_latency", "big_worst", "big_error", "chars",
                   "when")
# << agent-lanes-survive-one-provider


def big_for(item):
''')

# 1b. eligible: our own measurement qualifies the same way whether or not it also became the rating ---------
rep('''        if floor >= 40:
            # A demanding tier needs a real ranking: our bench is four small tasks, and passing them says
            # «competent», not «can plan». Cheaper tiers still take a measured-but-unranked model.
            return False
        return item.get("bench") is not None
    return have >= floor
''', '''        if floor >= 40:
            # A demanding tier needs a real ranking: our bench is four small tasks, and passing them says
            # «competent», not «can plan». Cheaper tiers still take a measured-but-unranked model.
            return False
        return item.get("bench") is not None
    # agent-lanes-survive-one-provider >>
    # The same rule as the unranked branch above, for a model whose rating *is* that measurement.
    # `measured_agentic()` is capped at 50 ("enough for a tier's threshold, 55 minus the relief"); with the
    # floor at 60 the relieved floor is 50, so a model whose tool call was measured through the gateway
    # (~40) failed where the same model with no verdict passed as "proven at our size". Measured
    # 2026-09-23 once `big_for` read the right record: `openrouter/free` (tools 3/3 via proxy:code-fb2, 30k
    # 2/2) and `nemotron-3-super` on nim (tools 1.0, 30k 1/1) left every agent lane - measuring a model
    # made it less eligible than not measuring it. The floor and the scale are unchanged: this only stops
    # the measurement from counting against the rule that already admits it.
    if (have is not None and have < floor and _cat == "agentic (our measurement)" and floor <= 60):
        big = big_for(item)
        if (big.get("big_ok") and big.get("big_correct") == big.get("big_ok")
                and big.get("tools_ok") is True):
            return True
    # << agent-lanes-survive-one-provider
    return have >= floor
''')

# 2. chain_for: lane-relative flags do not leak ------------------------------------------------------------
rep('''    eligible_models = [m for m in models if eligible(m, tier, pol, name)]
    normalize_pool(eligible_models, name, tier)
''', '''    # agent-lanes-survive-one-provider >>
    # These flags are verdicts about *this* lane (its capacity need, whether it keeps a volume reserve) and
    # they were written onto the catalogue dicts every lane shares, so `review`'s need of 785 a day was
    # still marking models for `reasoning`, which needs 23. A spent purse is a fact about the account, set
    # in `main`, and keeps its mark.
    for m in models:
        for flag in LANE_FLAGS:
            m.pop(flag, None)
        if m.get("_purse_spent"):
            m["_low_capacity"] = True
    # << agent-lanes-survive-one-provider
    eligible_models = [m for m in models if eligible(m, tier, pol, name)]
    normalize_pool(eligible_models, name, tier)
''')

# 2b. a tool-call lane fills its chain with tool-proven models first ----------------------------------------
rep('''    if strict and relieved:
        ranked = strict + relieved
''', '''    if strict and relieved:
        ranked = strict + relieved
    # agent-lanes-survive-one-provider >>
    # On a lane where every step is a tool call, a model with a gateway tool verdict goes ahead of one
    # without, inside each group above. The chain is filled by a depth-limited round-robin on this order,
    # and only afterwards does the lane sort "leads" from "unproven" - so three unverified models on
    # score (glm-5.3 and deepseek-v4.1-flash on nim time out through the gateway at 90 s,
    # north-mini-code is in no deployment) took every slot, and `openrouter/free` (3/3 through the
    # gateway) never reached the chain it was the only fit head for. Measured 2026-09-23. The final order
    # already puts unproven links after proven ones; this decides which models get into the chain at all.
    if name in set(pol.get("require_tool_calls") or ()):
        called = [m for m in ranked if big_for(m).get("tools_ok") is True]
        ranked = called + [m for m in ranked if not any(m is c for c in called)]
    # << agent-lanes-survive-one-provider
''')

# 2c. a free link held back only by a limit stays in the chain ----------------------------------------------
rep('''            picked = (free_first + unproven_free + paid_after + unproven_paid
                      + reserve_late + local_last)
''', '''            # agent-lanes-survive-one-provider >>
            # A free link that is only short of a limit (tokens/min, the day's allowance left after busier
            # lanes booked it) may not lead, but it was not in any list here and vanished from the chain.
            limited_free = [m for m in picked if m.get("provider") not in paid
                            and m.get("provider") != "ollama"
                            and not any(m is f for f in free_first)
                            and not m.get("_reserve") and not m.get("_unproven") and not m.get("_weak_tools")
                            and (m.get("_low_capacity") or m.get("_low_tpm"))]
            # << agent-lanes-survive-one-provider
            picked = (free_first + limited_free + unproven_free + paid_after + unproven_paid
                      + reserve_late + local_last)
''')

# 2d. a link that `main` will cut as midchain_unsafe does not use up the chain's depth -----------------------
rep('''    picked = []
    while len(picked) < depth:
        added = False
        for prov in order:
            if not by_provider[prov]:
                continue
            if picked and picked[-1]["provider"] == prov:
                continue          # never the same service twice in a row
            picked.append(by_provider[prov].pop(0))
            added = True
            if len(picked) >= depth:
                break
        if not added:
            break

    # Scarce tier: nothing else is left, so allow the same service again rather than leave the chain short.
    if len(picked) < depth:
        leftovers = [m for prov in order for m in by_provider[prov]]
        leftovers.sort(key=lambda m: -m.get("_score", 0))
        for m in leftovers:
            if len(picked) >= depth:
                break
''', '''    # agent-lanes-survive-one-provider >>
    # `main` removes every `midchain_unsafe` link behind the head. Counted here, two of `review`'s six
    # slots went to Gemini and were then cut, and the lane was written with four links - one of the two
    # left out was `openrouter/free`, its only head that passes every condition (2026-09-23). Such a link
    # stays in the list (it may still lead, and `one_head_per_provider` may promote it) but does not fill
    # a position.
    unsafe_here = set(pol.get("midchain_unsafe") or ())

    def filled():
        return len([m for index, m in enumerate(picked) if index == 0 or m["provider"] not in unsafe_here])
    # << agent-lanes-survive-one-provider
    picked = []
    while filled() < depth:
        added = False
        for prov in order:
            if not by_provider[prov]:
                continue
            if picked and picked[-1]["provider"] == prov:
                continue          # never the same service twice in a row
            picked.append(by_provider[prov].pop(0))
            added = True
            if filled() >= depth:
                break
        if not added:
            break

    # Scarce tier: nothing else is left, so allow the same service again rather than leave the chain short.
    if filled() < depth:
        leftovers = [m for prov in order for m in by_provider[prov] if prov not in unsafe_here]
        leftovers.sort(key=lambda m: -m.get("_score", 0))
        for m in leftovers:
            if filled() >= depth:
                break
''')

# 2e. the local yardstick only measures a lane the local model is in ---------------------------------------
rep('''    local_ms = (floor or {}).get("latency") or pol.get("local_latency_ms") or 45000
''', '''    local_ms = (floor or {}).get("latency") or pol.get("local_latency_ms") or 45000
    # agent-lanes-survive-one-provider >>
    # "Slower than the local model" means nothing on a lane the local model is removed from: on a tool
    # lane a floor that cannot call a tool is dropped below. Measured 2026-09-23: the floor is qwen3:4b
    # (catalogue latency 8.7 s, cannot call tools, absent from all four agent lanes), and
    # `nemotron-3-super` on nim - tools 1.0 through the gateway, 3.5 s per real step, 57,600 a day - was
    # marked unproven for a 10.5 s two-token probe and ranked below a head whose day was already booked
    # 1.6 times over. On such a lane the yardstick is the documented one (the policy's, else 45 s).
    if (floor is not None and name in set(pol.get("require_tool_calls") or ())
            and big_for(floor).get("tools_ok") is not True):
        local_ms = pol.get("local_latency_ms") or 45000
    # << agent-lanes-survive-one-provider
''')

# 3. capacity gate sees what earlier lanes booked -----------------------------------------------------------
rep('''    def capacity_blocks(m):
        cap = m.get("capacity") or 0
        if cap >= need:
            return False
''', '''    def capacity_blocks(m):
        cap = m.get("capacity") or 0
        # agent-lanes-survive-one-provider >>
        # What a busier lane already booked on this provider is not there for this one: `BOOKED` reached
        # the score and not this gate, so two heavy lanes could both be led from one 1,000-a-day account.
        booked = BOOKED.get(m.get("provider"), 0)
        if cap and booked:
            cap = max(0, cap - booked)
        # << agent-lanes-survive-one-provider
        if cap >= need:
            return False
''')

# 5. stable ordering ---------------------------------------------------------------------------------------
rep('''    ranked = sorted(eligible_models, key=lambda m: -m["_score"])
''', '''    ranked = sorted(eligible_models, key=lambda m: stable_key(m, name))
''')
rep('''        ranked = sorted(alive, key=lambda m: -m["_score"]) + rest
''', '''        ranked = sorted(alive, key=lambda m: stable_key(m, name)) + rest
''')
rep('''    order = sorted(by_provider, key=lambda p: -by_provider[p][0]["_score"])
''', '''    order = sorted(by_provider, key=lambda p: stable_key(by_provider[p][0], name))
''')
rep('''        leftovers.sort(key=lambda m: -m.get("_score", 0))
''', '''        leftovers.sort(key=lambda m: stable_key(m, name))
''')
rep('''        by_score = sorted(picked, key=lambda m: -(m.get("_score") or 0))
''', '''        by_score = sorted(picked, key=lambda m: stable_key(m, name))
''')
rep('''                best = min(spare, key=lambda m: (chain_penalty(m, needs), -(m.get("_score") or 0)))
''', '''                best = min(spare, key=lambda m: (chain_penalty(m, needs), stable_key(m, name)))
''')
rep('''        ranked = sorted(rest, key=lambda m: (chain_penalty(m, needs), -(m.get("_score") or 0)))
''', '''        ranked = sorted(rest, key=lambda m: (chain_penalty(m, needs), stable_key(m, name)))
''')
rep('''    smart.sort(key=rating, reverse=True)
''', '''    smart.sort(key=lambda m: (-round(rating(m), 1), stable_key(m, name)))
''')

# helpers: LANE_FLAGS, stable_key, previous_position, lead_penalty, lead_reasons ------------------------------
rep('''def chain_penalty(item, needs_tools):
''', '''# agent-lanes-survive-one-provider >>
LANE_FLAGS = ("_low_capacity", "_low_tpm", "_weak_tools", "_tools_unknown", "_unproven", "_reserve",
              "_reserve_strength", "_over_budget")
_PREVIOUS = {}


def previous_position(name, item):
    """Where this route stands in the live chain of lane `name` (0 = head), or 99 when it is not there.

    The tie-break that makes a re-plan with nothing new write the same file: two candidates the planner
    cannot tell apart keep the order the gateway already runs, instead of the order of the catalogue or
    of a set. rig-model-2026-09-23-the-planner-reshuffles-equal-fallbacks-on-every-run.
    """
    if "map" not in _PREVIOUS:
        table = {}
        try:
            live = load_yaml(CONFIG) or {}
        except Exception:                                         # noqa: BLE001 - no config, no history
            live = {}
        lanes = sorted({re.sub(r"-fb\\d+$", "", str(e.get("model_name") or ""))
                        for e in (live.get("model_list") or [])})
        for lane in lanes:
            chain, _mirrors = lane_chain(live, lane)
            for index, entry in enumerate(chain):
                route = str((entry.get("litellm_params") or {}).get("model") or "")
                table.setdefault(lane, {}).setdefault(route, index)
        _PREVIOUS["map"] = table
    route = PREFIX.get(item.get("provider"), "") + str(item.get("id") or "")
    return _PREVIOUS["map"].get(name, {}).get(route, 99)


def stable_key(item, name=""):
    """Sort key: score in 0.01 buckets, then the live position, then provider and id - never input order."""
    return (-int(round(float(item.get("_score") or 0) * 100)), previous_position(name, item),
            str(item.get("provider") or ""), str(item.get("id") or ""))


def lead_penalty(item, name, pol):
    """How constrained this model is as the head of lane `name`: 0 is a head that passes every condition.

    `chain_penalty` plus what sends a link to the tail: unmeasured at our size, broken at it, paid on a
    lane where paid may only fall back, local. `one_head_per_provider` compares two of these; it never
    trades a head for a more constrained one to buy provider diversity.
    """
    pol = pol or {}
    needs = name in set(pol.get("require_tool_calls") or ())
    score = chain_penalty(item, needs)
    if item.get("_unproven"):
        score += 8
    if big_unusable(item):
        score += 16
    paid = {p for p, ok in (pol.get("paid") or {}).items() if ok}
    if item.get("provider") in paid and name in set(pol.get("paid_fallback_only") or ()):
        score += 16
    if item.get("provider") == "ollama":
        score += 32
    return score


def lead_reasons(item, name, pol):
    """The conditions this model fails as a head of `name`, in words, with numbers where there are any."""
    pol = pol or {}
    needs = name in set(pol.get("require_tool_calls") or ())
    big = big_for(item)
    out = []
    if needs and item.get("_tools_unknown"):
        out.append("tool call not measured through the gateway (%s)"
                   % str(big.get("tools_last_error") or big.get("tools_path") or "never")[:40])
    if needs and item.get("_weak_tools"):
        out.append("tool rate %s < %s" % (item.get("_weak_tools"), pol.get("min_tool_rate")))
    if item.get("_low_tpm"):
        out.append("%s tokens/min < %d steps x %d" % (item.get("_low_tpm"), int(pol.get("min_steps_per_minute") or 0),
                                                     int(pol.get("step_context_tokens") or 110000)))
    if item.get("_low_capacity"):
        out.append("daily allowance %s, %s booked on it by the lanes planned so far, this one included"
                   % (item.get("capacity"), BOOKED.get(item.get("provider"), 0)))
    if item.get("_reserve"):
        out.append("volume reserve - below the lane's quality floor")
    if item.get("_over_budget"):
        out.append("%s s per step" % item.get("_over_budget"))
    elif item.get("_unproven") and not item.get("_tools_unknown"):
        if item.get("_slow") or item.get("probe_slow"):
            out.append("did not answer the probe in time")
        elif item.get("latency"):
            out.append("probe %d ms - slower than the local yardstick" % int(item.get("latency")))
        else:
            out.append("unproven")
    if big_unusable(item):
        out.append("fails at our request size")
    return out or ["passes"]
# << agent-lanes-survive-one-provider


def chain_penalty(item, needs_tools):
''')

# 4. one_head_per_provider: never a more constrained head, and see the whole candidate list -----------------
rep('''def one_head_per_provider(name, picked, taken, pol=None):
''', '''def one_head_per_provider(name, picked, taken, pol=None, pool=None):
''')
rep('''    head = str(picked[0].get("provider") or "")
    if head and head in taken:
        # Fitness is part of the choice''', '''    # agent-lanes-survive-one-provider >>
    # "Fitness decides who may lead, the head rule decides who does": so the head is the least constrained
    # fit link before the provider question is asked. Measured on `review`, 2026-09-23: chain_for returned
    # `UNFIT:ling-3.0-flash-sante | nemotron-3-super:free (passes) | ... | glm-5.3 (no gateway tool verdict)`;
    # the fitness-blind adjacency pass lifted glm-5.3 to second place, `demote_unfit` then removed the
    # unfit head, and glm-5.3 inherited the busiest lane. `min` keeps the chain's own order among equals.
    if pol is not None:
        fit_rows = [row for row in picked if not unfit_reason(row, pol)[0]]
        if fit_rows:
            best = min(fit_rows, key=lambda row: lead_penalty(row, name, pol))
            if best is not picked[0] and (unfit_reason(picked[0], pol)[0]
                                          or lead_penalty(best, name, pol) < lead_penalty(picked[0], name, pol)):
                print("   %s: %s leads - %s had reached the head with less evidence (penalty %d against %d)"
                      % (name, str(best.get("id"))[:40], str(picked[0].get("id"))[:40],
                         lead_penalty(picked[0], name, pol), lead_penalty(best, name, pol)))
                picked = [best] + [row for row in picked if row is not best]
    # << agent-lanes-survive-one-provider
    head = str(picked[0].get("provider") or "")
    if head and head in taken:
        # Fitness is part of the choice''')

rep('''    head = str(picked[0].get("provider") or "")
    if head and head in taken:
        # Fitness is part of the choice, not something to sequence around: whichever order this pass ran
        # in, picking by provider alone could hand the head back to a model `demote_unfit` had just pushed
        # down - which it did, twice.
        def leadable(row):
            if str(row.get("provider") or "") in taken:
                return False
            if pol is not None and name in AGENT_LANES and unfit_reason(row, pol)[0]:
                return False
            return True

        alternative = next((index for index, row in enumerate(picked[1:], start=1) if leadable(row)), None)
        if alternative is None:
            print("   %s: every candidate is on a provider that already leads a lane (%s) - left alone"
                  % (name, ", ".join(sorted(taken))))
        else:
            print("   %s: %s already leads another lane, so %s leads here instead"
                  % (name, head, picked[alternative].get("provider")))
            picked = [picked[alternative]] + [row for index, row in enumerate(picked)
                                              if index != alternative]
''', '''    head = str(picked[0].get("provider") or "")
    if head and head in taken:
        # Fitness is part of the choice, not something to sequence around: whichever order this pass ran
        # in, picking by provider alone could hand the head back to a model `demote_unfit` had just pushed
        # down - which it did, twice.
        # agent-lanes-survive-one-provider >>
        # And no more constrained than the head it replaces. Measured 2026-09-23: `code` was handed
        # `north-mini-code:free`, whose tool call had never been measured through the gateway, in place of
        # a head with a measured 1.0 - diversity bought by lowering the bar. The alternatives come from
        # the lane's whole candidate list (`pool`), because a `midchain_unsafe` provider may lead a lane
        # and had already been cut from every position this pass could see.
        bar = lead_penalty(picked[0], name, pol)

        def leadable(row):
            if str(row.get("provider") or "") in taken:
                return False
            if pol is not None and name in AGENT_LANES and unfit_reason(row, pol)[0]:
                return False
            return lead_penalty(row, name, pol) <= bar

        candidates = list(picked[1:]) + [row for row in (pool or []) if not any(row is p for p in picked)]
        alternative = next((row for row in candidates if leadable(row)), None)
        if alternative is None:
            # Every provider with an equal head already leads a lane: then the one leading the fewest.
            # Two providers passing the conditions for four lanes is two lanes each, not three and one.
            # The booked allowance is already inside `lead_penalty` (`_low_capacity`).
            mine = HEAD_COUNT.get(head, 0)

            def lighter(row):
                prov = str(row.get("provider") or "")
                if prov == head or HEAD_COUNT.get(prov, 0) >= mine:
                    return False
                if pol is not None and unfit_reason(row, pol)[0]:
                    return False
                return lead_penalty(row, name, pol) <= bar

            fewer = [row for row in candidates if lighter(row)]
            if fewer:
                alternative = min(fewer, key=lambda row: HEAD_COUNT.get(str(row.get("provider") or ""), 0))
                print("   %s: every provider with an equal head already leads a lane; %s leads %d, %s %d - "
                      "%s leads here" % (name, head, mine, alternative.get("provider"),
                                         HEAD_COUNT.get(str(alternative.get("provider") or ""), 0),
                                         alternative.get("provider")))
                picked = [alternative] + [row for row in picked if row is not alternative]
            else:
                print("   %s: no candidate on a provider outside %s leads with the same evidence - left alone"
                      % (name, ", ".join(sorted(taken))))
        else:
            print("   %s: %s already leads another lane, so %s leads here instead"
                  % (name, head, alternative.get("provider")))
            picked = [alternative] + [row for row in picked if row is not alternative]
        # << agent-lanes-survive-one-provider
''')

# main: keep the full candidate list, pass it, summarise -----------------------------------------------------
rep('''        picked = chain_for(name, tier, models, pol, prober=prober, store=store,
                          timeout=args.probe_timeout, force=args.reprobe)
''', '''        picked = chain_for(name, tier, models, pol, prober=prober, store=store,
                          timeout=args.probe_timeout, force=args.reprobe)
        full = list(picked)                    # agent-lanes-survive-one-provider: before any position is cut
''')
rep('''        picked = one_head_per_provider(name, picked, HEADS_TAKEN, pol)
''', '''        picked = one_head_per_provider(name, picked, HEADS_TAKEN, pol, pool=full)
''')
rep('''        plan[name] = picked
        if not picked:
            print("   nothing fits: relax the conditions or enable another service")
            continue
''', '''        plan[name] = picked
        # agent-lanes-survive-one-provider >>
        if name in AGENT_LANES and picked:
            LANE_SUMMARY[name] = {
                "head": picked[0], "penalty": lead_penalty(picked[0], name, pol),
                "why": lead_reasons(picked[0], name, pol),
                "first3": [str(m.get("provider") or "?") for m in picked[:3]],
                "others": [(m, lead_penalty(m, name, pol), lead_reasons(m, name, pol)) for m in full
                           if m.get("provider") != picked[0].get("provider") and m.get("provider") != "ollama"
                           and not unfit_reason(m, pol)[0]],
            }
        # << agent-lanes-survive-one-provider
        if not picked:
            print("   nothing fits: relax the conditions or enable another service")
            continue
''')
rep('''    if store is not None and prober is not None:
        prober.save(store)
''', '''    # agent-lanes-survive-one-provider >>
    if LANE_SUMMARY:
        print("Agent lane heads (lead penalty 0 = passes every condition to lead):")
        leaders = {}
        for lane in [n for n, _t in ordered_tiers if n in LANE_SUMMARY]:
            row = LANE_SUMMARY[lane]
            leaders.setdefault(str(row["head"].get("provider")), []).append(lane)
            print("   %-10s %-16s %-40s penalty %-2d first 3: %s (%d providers)%s"
                  % (lane, row["head"].get("provider"), str(row["head"].get("id"))[:40], row["penalty"],
                     ", ".join(row["first3"]), len(set(row["first3"])),
                     "" if not row["penalty"] else " - " + "; ".join(row["why"])[:90]))
        shared = {provider: lanes for provider, lanes in leaders.items() if len(lanes) > 1}
        for provider, lanes in sorted(shared.items()):
            print("   %s leads %d agent lanes (%s)" % (provider, len(lanes), ", ".join(lanes)))
        # Per lane: which providers have a head that passes, and why each other provider's best does not.
        for lane in [n for n, _t in ordered_tiers if n in LANE_SUMMARY]:
            row = LANE_SUMMARY[lane]
            passing = sorted({str(row["head"].get("provider"))} if not row["penalty"] else set())
            best_of = {}
            for m, penalty, why in sorted(row["others"], key=lambda o: (o[1], stable_key(o[0], lane))):
                best_of.setdefault(str(m.get("provider")), (m, penalty, why))
            passing = sorted(set(passing) | {p for p, (_m, penalty, _w) in best_of.items() if not penalty})
            print("   %-10s providers with a head that passes: %s" % (lane, ", ".join(passing) or "none"))
            for provider, (m, penalty, why) in sorted(best_of.items()):
                if penalty:
                    print("      %-16s best %s - penalty %d: %s"
                          % (provider, str(m.get("id"))[:36], penalty, "; ".join(why)[:100]))
        print()
    # << agent-lanes-survive-one-provider
    if store is not None and prober is not None:
        prober.save(store)
''')
rep('''BOOKED = {}
''', '''BOOKED = {}
LANE_SUMMARY = {}                              # agent-lanes-survive-one-provider: per agent lane, for the report
HEAD_COUNT = {}                                # agent-lanes-survive-one-provider: agent-lane heads per provider
''')
rep('''    taken.add(str(picked[0].get("provider") or ""))
    return picked
''', '''    taken.add(str(picked[0].get("provider") or ""))
    lead = str(picked[0].get("provider") or "")    # agent-lanes-survive-one-provider
    HEAD_COUNT[lead] = HEAD_COUNT.get(lead, 0) + 1  # agent-lanes-survive-one-provider
    return picked
''')


TAG = "agent-lanes-survive-one-provider"
# What a fully patched file carries: every tag the new texts add, and none of the anchors they replace
# (an anchor that a later new text contains again, like `def big_for(item):`, is not checked).
EXPECTED_TAGS = sum(new.count(TAG) - old.count(TAG) for old, new, _n in REPLACEMENTS)
GONE = [old for old, _new, _n in REPLACEMENTS if not any(old in n for _o, n, _c in REPLACEMENTS)]


def patched_ok(text):
    return text.count(TAG) == EXPECTED_TAGS and not [old for old in GONE if old in text]


def main():
    if TAG in src:
        if not patched_ok(src):
            print("[!!] %s is partly patched: %d of %d tags, %d anchor(s) still present"
                  % (target, src.count(TAG), EXPECTED_TAGS, len([o for o in GONE if o in src])))
            return 2
        print("already applied: %s" % target)
        if out != target:
            shutil.copy2(target, out)
        return 0
    text = src
    for old, new, count in REPLACEMENTS:
        found = text.count(old)
        if found != count:
            print("[!!] anchor matched %d time(s), expected %d:\n%s" % (found, count, old[:200]))
            return 1
        text = text.replace(old, new)
    ast.parse(text)
    assert patched_ok(text), "the patched text does not carry every change"
    mode = stat.S_IMODE(os.stat(target).st_mode)
    if out == target:
        backup = "%s.bak-%s" % (target, SLUG)
        if not os.path.exists(backup):
            shutil.copy2(target, backup)
    folder = os.path.dirname(os.path.abspath(out)) or "."
    handle, tmp = tempfile.mkstemp(dir=folder, prefix=".%s." % os.path.basename(out))
    with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, out)
    check = open(out, encoding="utf-8").read()
    ast.parse(check)
    assert check.count("agent-lanes-survive-one-provider >>") >= 8, "markers missing after install"
    assert "for prov in siblings:\n        for name in names:" not in check
    assert "pool=full" in check and "def lead_penalty" in check and "def stable_key" in check
    assert stat.S_IMODE(os.stat(out).st_mode) == mode
    print("installed: %s (mode %o)" % (out, mode))
    return 0


if __name__ == "__main__":
    sys.exit(main())
