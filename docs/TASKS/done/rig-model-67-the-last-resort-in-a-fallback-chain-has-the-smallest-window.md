---
id: rig-model-67-the-last-resort-in-a-fallback-chain-has-the-smallest-window
project: free-llm
source: measurement
severity: major
evidence:
  - "Owner's own question, 2026-09-14: if a context-size limit was hit, why didn't condensation run first?
    Checked the live agent profile's condenser config - `max_tokens: 70000` - against the real failure:
    the conversation was 34411 tokens, well under that threshold, so condensation correctly did not
    trigger. Condensation was never the problem."
  - "Read the live /etc/litellm/config.yaml for the whole `reasoning` chain's own declared
    `max_input_tokens`: reasoning 262144, reasoning-fb1 262144, reasoning-fb2 262144, reasoning-fb3
    131072, reasoning-fb4 1000000, **reasoning-fb5 (openai/codestral-latest) 32000** - four to thirty
    times smaller than every sibling in the same chain."
  - "Confirmed live, room pie-js-15 (01638acd), 2026-09-13 ~23:22-23:24: reasoning through fb4 all
    returned RateLimitError (daily/weekly quota exhaustion across providers), and the chain's own last
    resort, fb5, returned litellm.ContextWindowExceededError - 'Max Input Tokens=32000, Got=34411' - on a
    conversation that is completely ordinary in size, nowhere near this profile's own condensation
    threshold. The room could not get a single completion through its entire chain at that moment."
acceptance: "the reasoning chain's last-resort fallback can actually accept a normally-sized conversation -
  proven either by removing/reordering codestral-latest so a request this size never reaches it as the
  only remaining option, or by measuring how often it's the sole survivor when the rest of the chain is
  exhausted and deciding from that number whether it belongs in this chain at all."
generated_by: measurement
---

# The one model kept in reserve for when everything else fails is the one least able to

A fallback chain earns its name by being there when the earlier links are gone. `reasoning-fb5` is
structurally unable to do that job for any conversation past roughly 32k tokens - a completely ordinary
size, not a pathological one, and one this same profile's own condenser considers more than half again
under its own trigger point. So the exact moment this rig relies on `fb5` most - every earlier link in the
chain already exhausted - is also the moment its tiny window makes it least likely to help.

This is not a condenser bug. Condensation is tuned to the primary model's real headroom (`max_tokens:
70000`, well above ordinary conversation sizes) and did exactly what it was configured to do. The problem
is one link in the chain carrying a window four to thirty times smaller than its five siblings, with
nothing in `model-plan`'s own chain-building logic (or the condenser) accounting for the weakest window in
an active chain rather than only the primary's.

## What to check before fixing

Read how `model-plan` orders and fills a lane's fallback chain, and decide the shape of the fix - remove
`codestral-latest` from the `reasoning` chain's tail (there are five other members with real headroom to
absorb its slot), reorder it earlier where a smaller, cheaper model backing a fresher conversation is more
plausible, or - the more general fix, if this pattern turns out to repeat across other lanes - have the
condenser (or whatever decides when to shrink) consider the smallest window among the *currently reachable*
fallback links, not only the primary model's, so a conversation is kept small enough for wherever it might
actually have to land. Check the other lanes' own chains (`code`, `plan`, `review`, `fast`, `bulk`) for the
same shape before assuming this is unique to `reasoning`.

## Closed, 2026-09-14

Read `model-plan`'s chain-building path in full before touching anything (`eligible()`, `chain_for()`,
`request_tokens_for()`, `over_request_cap()` in `/usr/local/bin/model-plan`). Confirmed the mechanism: a
model's context only has to clear the single **global** `min_context` (25000, `providers.yaml`) to be
`eligible()` for any lane; nothing in `chain_for()`'s ordering (score, tool-call reliability, capacity,
tpm, `chain_penalty`, `smart_first`, `demote_unfit`) looks at a candidate's window relative to its
chain-mates. `request_tokens_for()` does support a per-tier override (`tier.get("request_tokens")`), but
only `over_request_cap()` and `size_evidence_applies()` read it - the basic context floor in `eligible()`
(line ~1318) reads the global policy value directly, not the tier's. So `codestral-latest` (llm7, context
32000) landing at the tail of an agentic lane is not a one-off - nothing prevents it (or any other
small-window model) from being picked for `reasoning`/`code`/`plan`/`review`/`plan-paid` again on a future
re-plan, whenever its score briefly outranks whatever else is left standing.

Checked whether `codestral-latest` backs anything else first, per the task's own warning: yes - grepping
the gateway's own `config.yaml.bak-*` snapshots, the llm7 copy has previously backed `plan-fb5`,
`code-fb5`, `review-fb6`, `fast-fb1` and `bulk-fb3` as well as `reasoning-fb5`. `fast` and `bulk` declare
`request_tokens: 6000` - comfortably inside its 32000 window - so those two are not the problem; `code`,
`plan`, `review`, `reasoning` and `plan-paid` are, since their real traffic runs to this profile's
70000-token condensation threshold.

**Lever chosen**: removed `codestral-latest` from the size-sensitive lanes only, through the mechanism
`providers.yaml` already has for exactly this shape of problem - the `deny` list, scoped by
`providers: [llm7]` (so the separate `mistral/codestral-latest` deployment, context 256000, is untouched)
and `tiers: [code, review, reasoning, plan, plan-paid]`. This is the identical tier list already used for
`nvidia/nemotron-3-ultra-550b-a55b` ("refuses our requests... 6/7 failed at ~58k tokens") and
`codestral-2508` right next to it - both size/capability denials scoped to the same five agentic lanes
while leaving `fast`/`bulk` alone. Chose this over reordering: reordering does not change whether a
34k+-token request fails on this model, only whether something with real headroom is still there after
it - removing it from the lanes where requests actually run that large is the direct fix, not a
mitigation. Chose it over the general "condenser considers the chain's own weakest reachable window" fix
named as the task's third option: that is a real architectural change (condensation would have to know
which links are *currently* reachable, i.e. not rate-limited, at decision time) and is out of scope for a
single-model fix; filed as follow-up below rather than attempted in this pass.

Applied by hand-editing `/etc/litellm/providers.yaml` (this file is the hand-edited policy, not the
generated one - confirmed against the task's own framing and this rig's convention). Used a small,
throwaway, idempotent Python script (guarded on the new key already being present, `ast`-clean, backed up
the live file first with `shutil.copy2` before writing) rather than a raw `sed`, to keep the YAML
insertion textually exact and to validate with `yaml.safe_load` that the new `deny.codestral-latest` entry
parsed with the intended `providers`/`tiers` shape before commiting it to disk. Backup left at
`/etc/litellm/providers.yaml.bak-the-last-resort-in-a-fallback-chain-has-the-smallest-window` (mode
preserved, 644, matching the live file). The script itself was scratch (per this rig's own convention for
one-shot agent helpers) and was deleted after use, not kept - unlike `rig-model-54`/`rig-model-59`, this
change did not patch an installed tool's source, only a hand-edited data file already meant to be edited
this way.

**Verified live**, on the real gateway (LXC 104, not a copy): re-ran `/usr/local/bin/model-plan --apply
--write` (a normal re-plan, the same invocation `model-autoroute`'s own timer uses) after the edit. The
regenerated `/etc/litellm/config.yaml`'s `code`, `plan`, `review`, `reasoning` and `plan-paid` chains now
declare only 131072-262144 `max_input_tokens` across every member - no `codestral-latest`, no outlier.
`model-plan --check` (dry run) confirms `codestral-latest` still appears as a fallback candidate in `fast`
and `bulk` only (score 0.83 and 0.61 respectively) - it was excluded from the five lanes asked for, not
removed from the gateway. `systemctl status litellm` came back `active (running)` immediately after the
write with no restart loop, and `journalctl -u litellm` shows real `POST /chat/completions` traffic
returning `200 OK` within seconds of the restart - the one `401` in the log in that window is an
unrelated pre-existing `open-webui` key-format mismatch, not caused by this change.

**Checked the other lanes for the same shape**, as asked: read the live, just-regenerated `config.yaml`
for every member of `code`, `plan`, `review`, `fast`, `bulk` and `reasoning/plan-paid` and their declared
`max_input_tokens`. All five other lanes are already in the 131042-262144 range end to end today - no
chain currently has a tail four-plus times smaller than its head. Not fixing anything further there in
this pass: there is nothing live to fix, and the general prevention (a per-tier context floor inside
`eligible()`, not just the global `min_context`) is the real structural fix for "this could recur
anywhere" - filed as a new follow-up task rather than attempted here, since it changes `model-plan`'s own
eligibility function rather than a policy file and deserves its own verification pass.

**Follow-up filed**: `docs/TASKS/proposed/rig-model-68-eligible-checks-one-global-context-floor-not-the-tiers-own.md`
(see below) - `eligible()` (`/usr/local/bin/model-plan`) filters context against the single global
`pol.get("min_context")` rather than `request_tokens_for(tier, pol)`, which already exists and already
carries a per-tier override; the two other call sites that check context size
(`over_request_cap`/`size_evidence_applies`) use the tier-aware helper, `eligible()` alone does not. That
gap is why any lane can pick up a model whose window fits the global floor (25000) but not that lane's own
real traffic, and is the general form of what this task's specific symptom was an instance of.
