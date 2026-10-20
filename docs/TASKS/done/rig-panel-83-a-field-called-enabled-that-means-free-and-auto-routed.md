---
id: rig-panel-83-a-field-called-enabled-that-means-free-and-auto-routed
project: free-llm
source: measurement
severity: minor
evidence:
  - "Opened out of rig-panel-81 rather than folded into it: fixing that bug required only that the paid-lane
    lookup resolve, and it now does. This is the second, separate question that bug exposed - whether the
    field that stood in for the answer should be named what it is named."
  - "`model-usage-json`'s `allowances()` sets `\"enabled\": key in enabled`, where `enabled =
    set(rules.get(\"enabled\") or [])` is providers.yaml's top-level `enabled:` list. That list is the set
    of free providers routed automatically - currently `google, mistral, nim, ollama, groq,
    openrouter-free, cerebras, llm7`. It is not, and has never been, the set of lanes that are switched on:
    `opencode-go` carried 829 calls on the day rig-panel-81 was measured while its `enabled` read `false`."
  - "The same row also carries `\"policy_name\": key if key in per_day or key in enabled else None`, which
    is `null` for `opencode-go` for the same reason - a second field on the same row already reading as
    \"this provider is not in the policy\" about a provider the policy has a `paid:` entry and a purse
    ceiling for."
  - "Nothing is currently wrong on the page: `drawServices()` now resolves `known.paid_on` before it ever
    consults `r.enabled`, and the `|| r.enabled === true` arm is dead for paid lanes. The risk is that the
    name invites the next reader to use it as \"is this on\" somewhere new, which is exactly how
    rig-panel-81 happened - the field was not misread by accident, it was misread because of what it is
    called."
acceptance: "Either the field is renamed to what it means (something like `auto_routed` or `free_enabled`)
  across `model-usage-json`'s `allowances()` and every reader of `usage.json`'s allowance rows, or it is
  left alone with a comment at its definition stating what it does and does not mean. Whichever is chosen,
  the now-dead `|| r.enabled === true` arm in `drawServices()`'s status cell is resolved with it -
  currently it is a fallback that can only ever be wrong for the lanes that reach it."
generated_by: claude-opus-5
---

# A field called `enabled` that means free-and-auto-routed

## Why this is separate

rig-panel-81 fixed a card that showed a working paid lane as off. The direct cause was a key mismatch, and
the fix was to publish the resolved key so the lookup stops missing. That is done and verified.

What that bug also showed, and what this task is for, is that the fallback it fell through to was not a
worse answer to the same question - it was a confident answer to a different one. `allowances()`'s
`enabled` field means "this provider is in providers.yaml's free auto-route list". Read as "this provider
is enabled", it is wrong for every paid lane, permanently and by construction.

This is deliberately not bundled into rig-panel-81's close. That close is a data-consistency fix with a
measured before and after; this is a naming decision with a blast radius across every reader of
`usage.json`'s allowance rows, and it deserves its own decision rather than being smuggled in behind a
bug fix. The project's own guidance is to avoid speculative restructuring - so this is filed with what is
concretely known (one field, one misleading name, one dead fallback arm it produced) and no design
attached.

## Scope when picked up

- `devtools-stacks/litellm/model-usage-json`, `allowances()`: the `enabled` and `policy_name` fields.
- `devtools-stacks/host-scripts/review-server`, `drawServices()`: the `shown` filter (`r.enabled === true`
  decides which zero-traffic providers are listed at all - that use is *correct* under the current meaning
  and would need to survive any rename) and the now-dead `|| r.enabled === true` arm in the status cell.
- Any other consumer of `usage.json`'s allowance rows.

## What was done (2026-09-15)

Renamed, and the file it lives in bumped to version 2 to say so. A second field was renamed with it: the
snapshot carried **two** fields called `enabled`, in two row sets, answering two different questions, and
the page showed both at once - one on the `Ліміти` card, one on `Сервіси за добу`. That pairing is what
rig-panel-81 looked like from the outside.

```
limits.rows[].enabled  ->  limits.rows[].lane_on      the policy's `paid:` switch for that lane
allowances[].enabled   ->  allowances[].auto_routed   the basket is in the policy's `enabled:` list
```

- `devtools-stacks/litellm/model-usage-json`: both renames, `"version": CONTRACT_VERSION` = 2, and the
  local `enabled` set renamed to `auto_routed` at its source so the name cannot be reintroduced by
  copying the line. `policy_name` now also asks the `paid:` map, so `opencode-go` stops reading `null`
  ("the policy says nothing about this basket") about a lane the policy gives a purse ceiling. Nothing
  reads `policy_name` today - checked across the repo - so this changes a value no card shows.
- `devtools-stacks/host-scripts/review-server`: every read of `usage.json` now goes through one
  accessor, `usage_snapshot()`, which checks the version and translates version 1's two names into
  version 2's on the way in (`usage_forward()`). The browser is handed the new names only - the old key
  is removed rather than left beside the new one, because a field that answers a different question is
  not a fallback.
- `drawLimits()` reads `r.lane_on`; `drawServices()`'s `shown` filter reads `r.auto_routed`, which is the
  one question that field answers and the one use of it that was always correct.
- The dead arm is gone: the status cell is now `known.paid_on === true` alone. A lane whose switch
  cannot be resolved reads off, which is the true answer to "we could not find the switch" - not the
  confident answer to a different question.
- `devtools-stacks/host-scripts/litellm-usage-push`: `CONTRACT_VERSION=2`. It warns and carries either
  way by design, so this only stops a false alarm every fifteen minutes.
- `docs/contract.md` §2: the field list, what each of the two names means, and a paragraph under the
  version rule saying what moved and why.

### The cross-host transition

`model-usage-json` writes on the gateway (104) and `review-server` reads on the panel host (109), with a
carrier between them, so there is always a window where one side is newer than the other. Handled by
order and by tolerance rather than by hope: the **reader went first**, accepting version 1 and 2 and
normalising 1 forward, and only then the writer. The reverse window - an old reader meeting a version 2
file - was therefore never opened. Measured at each step against the live panel:

```
panel deployed, mirror still version 1 : served payload carries auto_routed/lane_on, every card unchanged
carrier ran 16:29, mirror version 2    : served payload version 2, every card unchanged
```

An unknown version is refused rather than guessed, which is what the version is for
(`.scratch` replay against the accessor itself):

```
version 1 -> 11 allowances, 13 limit rows, no error
version 2 -> 11 allowances, 13 limit rows, no error
version 3 -> 0, 0, "usage.json is version 3 and this panel reads 1 or 2 - it refuses to guess"
absent    -> 0, 0, the same sentence
```

### Verified live

Both hosts deployed with `.bak-usage-v2` backups and modes preserved; `ast.parse` before each install,
`node --check` on all four extracted page scripts, `review-server` restarted and `active` with a clean
journal. Every card the change can reach was replayed from the live endpoints before and after and the
output is identical, line for line: `Ліміти` (5 rows, `opencode-go` purse ON/ON/ON, OpenRouter balance
OFF, free band ON), `Сервіси за добу` (11 rows, `opencode-go` = paid lane · ON, nine free lanes,
`unknown` unchanged), the Providers page (10 rows with traffic or state, `paid_on` unmoved for all 49),
the Rooms tab and the task modal's review button (`error` → offered, `stuck`/`paused` → withheld, the
table and the modal agreeing). The served dashboard page carries `r.lane_on` three times and
`r.auto_routed` once, and `r.enabled` zero times.

Not done: `litellm-usage-push` runs on the hypervisor, which does not accept this machine's key, so its
one-line `CONTRACT_VERSION=2` is committed but not installed. Until somebody installs it the carrier
prints "usage.json says version 2; this carries version 1 ... carried anyway" every fifteen minutes. It
carries correctly - that is the tool's own documented choice - so this is noise, not breakage.
