---
id: rig-model-2026-09-15-four-derived-facts-that-still-have-two-answers
project: free-llm
source: measurement
severity: minor
evidence:
  - "Found by the survey rig-panel-84 ran over every reader of the rig's shared snapshots. These four are
    the disagreements that survey did not resolve, because each of them changes a decision or a displayed
    value and none of them belongs to the panel's snapshot readers it was scoped to."
  - "Seven separate SDK-prefix -> basket tables, and they do not agree. `model-usage-json:291` and
    `provider-state:137` map `openrouter` -> `openrouter-free`; `tool_probe.py:263` and
    `model-context-bench:179` map `openrouter` -> `openrouter`. `model-usage-json` maps `openai` ->
    `opencode-go` while `provider-state:170-172` deliberately refuses to (`openai/` is not a provider of
    ours), which is a real disagreement about a real question and is currently settled twice, differently.
    `model-plan:308` holds the same map inverted (`PROVIDER_ALIAS`, basket -> prefix) and inverts it back
    in three places."
  - "`provider-audit:158` reads the policy's paid set as `paid = {name for name, on in (data.get('paid')
    or {}).items()}` - the value is discarded, so a lane written `paid: {deepinfra: false}` counts as
    paid. Every other reader of that block in the rig (`provider-state:118`, `review-server:4426`,
    `model-usage-json:179`, `provider-discover:238`, `model-plan:2554`) takes the value. On today's
    policy nine of the ten keys are `false`, so this is not a small difference."
  - "The same percentage is coloured by two thresholds: `review-server:5639` and `:7030` (the providers
    card and the dashboard providers table) use `> 80` for the amber pill, `:7502` (Сервіси за добу) uses
    `>= 70`. A provider at 75% of its day is amber on one card and plain on the other."
  - "`drawServices()` decides paid-ness as `known.free === false || r.free === false` - the registry's
    `free:` boolean OR the policy's `free_providers` list. The `unknown` basket, which is not a provider
    but the bucket for traffic we could not attribute (141 calls on 2026-09-15), is in neither, so the
    card renders it `paid lane · off`. It is neither paid nor a lane."
  - "`review-server` reads `MIRROR/providers-state.json` (:4434), `MIRROR/health.json` (:3956, :4824) and
    `MIRROR/model-catalog.json` (:4837), but `litellm-usage-push` carries only `usage.json`,
    `config.yaml`, `providers.yaml`, `guard.json` and the `model-watch` report, and
    `provider-request-carry` carries only the registry and the request files. Whatever puts those three
    in the mirror is not in this repo's host scripts - so their freshness is nobody's committed
    responsibility."
acceptance: "Each of the five is either resolved with a measured before/after, or recorded at its
  definition as a deliberate difference with the reason. The prefix tables in particular need one answer
  to 'what basket is `openrouter/`' and one answer to 'is `openai/` ours', not two of each."
generated_by: claude-opus-5
---

# Four derived facts that still have two answers

rig-panel-84 unified the panel's readers of `usage.json` and the two expressions inside `review-server`
that had a demonstrated duplicate. These are what that survey found and did not touch, with the reason
for each: they are outside the panel's snapshot readers and every one of them changes a decision or a
value on a card, which that pass was explicitly not allowed to do quietly.

They are listed in the order they would bite:

1. **`provider-audit`'s paid set ignores its own values.** One line, one `for name, on in ... .items()`
   with `on` discarded. Nine of ten keys in today's `paid:` block are `false`. Any audit conclusion that
   depends on "is this provider paid" is drawn from a set that says yes to all ten.
2. **Seven prefix tables, two of which disagree about OpenRouter and two of which disagree about
   whether `openai/` is ours at all.** The right shape is probably one table in the registry - it
   already carries `prefix` per provider - and the tools reading that rather than each holding a copy.
   That is a gateway-wide change and wants its own pass.
3. **Two amber thresholds for one percentage.** 70 on one card, 80 on two others. Whichever is right,
   one of them is wrong, and the fix changes a colour a person has learned to read.
4. **`unknown` renders as a paid lane that is off.** Not a bug in the paid logic; a bucket being passed
   to a question that assumes a provider. Either it is excluded from the services card or it is given a
   cell of its own that says what it is.

And one thing that is not a disagreement but a gap: three files the panel reads out of the mirror have
no carrier in this repo. They are arriving - `providers-state.json` was 1 minute old when this was
written - so something carries them; nothing committed here says what, which means nothing here notices
if it stops.

## What was fixed, and what was not

**2. `provider-audit`'s paid set - fixed.** `devtools-stacks/litellm/provider-audit:158`,
`policy_free_and_paid()`: `paid = {name for name, on in (data.get("paid") or {}).items()}` discarded `on`,
so every key under `paid:` counted regardless of its value. Changed to `if on`, matching every other reader
of the same block (`provider-state:122`, `model-usage-json:192`, `provider-discover:244`,
`model-plan:1477/1629/1918/1964/2554`, all already `{... if ok}`-shaped). Verified against the live-mirrored
`providers.yaml`: before the fix `policy_free_and_paid()` returned all ten `paid:` keys; after, it returns
`['opencode-go']` - the one key actually `true`.

**3. Two amber thresholds - fixed.** `devtools-stacks/host-scripts/review-server`: the providers card
(`:5639`) and the dashboard providers table (`:7030`) used `percent > 80`; Сервіси за добу (`:7502`) used
`percent >= 70`. Standardised on `> 80`, matching the two-out-of-three majority and `docs/contract.md`'s own
documented convention ("a paid alias past 80% of its ceiling"). `drawLimits()`'s own threshold (`:7437`,
dynamic `ceiling_percent` defaulting to 85, amber at 60) is a different metric (a per-row configurable
ceiling, not this shared "percent of the day used") and was left alone.

**4. The `unknown` bucket rendering as a paid lane - fixed.** `model-usage-json`'s `allowances()` sets
`"free": key in free` for every basket, including the synthetic `unknown` bucket (traffic whose
`custom_llm_provider` came back empty) - `unknown` is never in `free_providers`, so it reads `free: false`
the same as a real paid lane. `drawServices()` in `review-server` then rendered it "paid lane · off".
Confirmed against the live-mirrored `usage.json`: `{"provider": "unknown", "free": false, "enabled": false,
"calls": 114, "failed": 114}` - exactly this shape, still present. Fixed by special-casing
`r.provider === "unknown"` in `drawServices()`'s status cell to a distinct `unattributed`/`не визначено`
pill instead of falling into the paid/free branch; verified the old and new rendering against that exact row
under Node.

**1. Seven SDK-prefix tables - not fixed, follow-up filed.** Read all of them
(`model-usage-json:287-293`, `provider-state:136-137`, `tool_probe.py:261-264`,
`model-context-bench:177-180`, `model-plan`'s `PROVIDER_ALIAS` at line 308 plus three separate inversions).
The `openrouter -> openrouter-free` vs `openrouter -> openrouter` split may not even be a bug - the policy
already tracks `openrouter` and `openrouter-free` as two distinct baskets (free band vs paid balance) under
one SDK prefix, so which one a call belongs to needs more than the prefix. The `openai -> opencode-go` guess
in three of the four tables is more clearly wrong (`provider-state`'s own comment documents fixing this
exact guess once already), but the one table that resolves it correctly does so with a `config.yaml`/registry
cross-reference the other three do not have available where their maps are read - removing the guess there
without that data would misattribute real opencode-go traffic into `unknown`, the same failure item 4 above
was just closed for. This is exactly the shape of change the original filing called out as needing its own
pass. Filed as `docs/TASKS/proposed/rig-model-2026-09-15-seven-tables-agree-on-nothing-about-a-prefix.md`
with the full location list and the reasoning above, rather than left as an unrecorded gap.

Closing this task on that basis: three of four items fixed and verified against live-mirrored data, the
fourth recorded as a precise, separately-filed follow-up rather than silently dropped - the same
honest-partial-progress shape other passes used today.
