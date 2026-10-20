---
id: rig-panel-84-five-readers-of-one-snapshot-and-no-door-between-them
project: free-llm
source: owner-request
severity: minor
evidence:
  - "The owner's instruction, after three bugs of one shape in one day: «нам варто б уніфікувати код щоб
    він мав менше подібних помилок та неточностей з різними джерелами правди». The three were
    rig-panel-80 (a provider's `waiting` state computed two ways, neither consulting `in_catalogue`),
    rig-panel-81 (a name resolved twice inline and never published, so the reader's lookup missed and
    fell through to a field answering a different question) and rig-panel-82 (`GATE_EMPTY` listed five
    fields, the renderer all three views share reads six)."
  - "`usage.json` was opened three separate times inside `review-server` - `dash_usage()` at 2312,
    `dash_providers()` at 4461, `dash_accounts()` at 4808 - each with its own try/except and its own
    idea of what an unreadable file means, and not one of them looked at `version`. `dash_routes()` in
    the same file has refused an unknown `health.json` since it was written, so the pattern existed; it
    simply was not applied to the file the dashboard is mostly made of."
  - "`usage.json` carried two fields called `enabled` answering two different questions -
    `limits.rows[].enabled` is the policy's `paid:` switch (`model-usage-json:195`),
    `allowances[].enabled` is membership of the policy's top-level `enabled:` list (`:298`) - and the
    page showed both at once, one per card. That is the pair a reader compared in rig-panel-81."
  - "`paid_on` on every provider row was `bool(paid_state.get(alias))`, where `alias` is the registry's
    `allowance`. `providers.yaml`'s `paid:` block is keyed `openrouter`, which is that provider's *id*;
    its allowance is `openrouter-free`. Replayed over all 49 registry entries: exactly one entry -
    `openrouter` - has its id in the `paid:` map and its allowance not, so its switch could never
    resolve, whatever the policy said. It reads `false` today and the policy says `false` today, which
    is why nothing showed."
  - "The mapping registry-id -> allowance (`item.get(\"allowance\") or item[\"id\"]`) is written out
    fourteen times across the repo, twice in `review-server` alone. The expressions agree; what did not
    travel was the *resolved value*, which is what rig-panel-81 actually was."
acceptance: "Every reader of `usage.json` in the panel goes through one accessor that checks the version
  and spells the fields one way; the fields the shared gate renderer reads are checked against the
  shared gate payload at startup rather than by somebody noticing; the paid switch resolves under both
  names a provider may be filed under. No displayed value moves: the four cards named in the request -
  Providers, Ліміти, Сервіси за добу, Rooms and the task modal's review button - replay identically from
  the live endpoints before and after, and identically again once the gateway writes the new version."
generated_by: claude-opus-5
---

# Five readers of one snapshot and no door between them

This is the survey the owner asked for after rig-panel-80, -81 and -82, and the part of it that could be
unified without moving what any card shows. The rename it produced is its own task (rig-panel-83).

## The map: who derives what, from where, and whether they agree

| fact | who computes it | from | agree today? |
|---|---|---|---|
| the snapshot itself | `dash_usage`, `dash_providers`, `dash_accounts` - three opens, three try/excepts, no version check | `MIRROR/usage.json` | yes, by coincidence |
| "is this lane's paid switch on" | `model-usage-json:195,210,228` (`limits.rows[].enabled`); `review-server:4522` (`paid_on`); `provider-state:488` | `providers.yaml: paid` | yes today; `openrouter`'s could never resolve |
| "is this provider free and auto-routed" | `model-usage-json:298` (`allowances[].enabled`) | `providers.yaml: enabled` | it was *named* like the row above |
| "is this provider free" | registry `free:` (`review-server:4482`); policy `free_providers` (`model-usage-json:297`); `access` (`panel.js:485`) | three files | no - the page ORs two of them |
| "the effective enabled set" | `model-usage-json:262` raw list; `model-catalog:611` list ∪ paid; `model-plan:2535` list − paused − broken ∪ paid | one list, three meanings | no, and deliberately so |
| registry id -> allowance | fourteen copies of `item.get("allowance") or item["id"]` | the registry | yes - the value did not travel, not the rule |
| SDK prefix -> basket | seven separate tables (`model-usage-json`, `provider-state`, `policy-drift`, `chain-audit`, `tool_probe.py`, `model-context-bench`, `model-plan` inverted) | literals | **no** - `openrouter`→`openrouter` in two of them, `openrouter-free` in the rest |
| "is a room's gate open" | `bridge.py: merge_allowed()` decides; `room_gate`/`room_gate_of`/`GATE_EMPTY` carry; `gateBits()` renders | room tags | yes since rig-panel-82 - by one list matching another by hand |
| provider `state` | `provider-state:444-482` ladder; `review-server:4486` traffic fallback; `:4542` sign-in map; `panel.js:461` `seen` fallback | four rules | three fallbacks for one fact |
| "nothing has routed here yet" note | `provider-state:458` and `review-server:4557` | `in_catalogue` | yes - two verbatim copies (rig-panel-80 wrote both) |
| share-of-day pill | `review-server:5639,7030` (`> 80` wait) vs `:7502` (`>= 70` wait) | the same percent | **no** |
| "is a lane usable" | `model-guard:560-571`; `canvas-lane-follow:305-400`; `room-outcome-audit:383` and `:544` (two spellings of one test); `review-server:6681` `VERDICT_CLASS` | `guard.json` | yes on values, four spellings |

## What was unified

All of it inside `review-server`, which is one file on one host - and that is not a coincidence, it is
the constraint. `model-usage-json` runs on the gateway and `review-server` on the panel host; between
them there is a carrier and not an import statement. Where the seam crosses hosts the only thing that can
be unified is the *snapshot's own shape*, which is what rig-panel-83 did.

- **One door onto `usage.json`.** `usage_snapshot()` reads it once per caller, checks `version` against
  `USAGE_VERSIONS`, refuses an unknown one with a sentence instead of drawing a card out of a shape
  nobody promised, and normalises version 1's field names forward (`usage_forward()`). The three private
  opens are gone.
- **One expression for the allowance name.** `allowance_of(item)`, used by both places in this file that
  had it written out.
- **One paid switch, asked under both names.** `paid_switch(paid_state, item)` tries the allowance and
  then the id, because `providers.yaml`'s `paid:` block is keyed by lane and one lane is filed under its
  id. Replayed over all 49 registry entries: no row's `paid_on` changes today, and `openrouter` stops
  being unanswerable.
- **The gate field lists are compared, not trusted.** `gate_fields_missing()` lifts the field names
  `gateBits()` reads out of the page's own source at startup and checks them against `GATE_EMPTY`. It
  prints a line naming the missing field and does not refuse to start. This is exactly rig-panel-82's
  bug, and it was invisible for as long as it existed because a fallback that fires looks like a
  fallback that was not needed.
- **One status source in the services cell.** The `||` that let a weaker source answer when the stronger
  one failed to resolve is gone (rig-panel-83).

## What was deliberately left alone

- **The fourteen copies of `item.get("allowance") or item["id"]` on the gateway.** They are the same
  expression and they agree; what failed in rig-panel-81 was that the resolved value was not published,
  not that the rule differed. Unifying them means a shared module on a host whose tools are deliberately
  standalone single files, deployed one by one - a change to twelve live tools to remove a duplication
  that has never disagreed. Not worth it on this evidence.
- **The provider `state` ladder computed on both hosts.** `provider-state` writes it on the gateway and
  `review-server` recomputes it for the live `rig-api` path on purpose, because the file is up to two
  minutes old and a device-code flow lives fifteen. That duplication is the price of the fast path and
  it is documented at both ends; collapsing it means moving the note into the `rig-api` response, which
  is a protocol change and its own decision.
- **"Is this provider free", derived from three files.** `known.free === false || r.free === false` in
  `drawServices()` is the same `||` shape, and it currently makes the `unknown` basket - which is not a
  provider at all, it is the bucket for traffic we could not attribute - render as "paid lane · off".
  Resolving that changes what a card shows, which this pass was explicitly not allowed to do quietly.
  Filed rather than fixed.
- **The seven SDK-prefix tables, `provider-audit`'s paid set that ignores its values, and the 70-vs-80
  share threshold.** All three are real disagreements found by this survey, all three are outside the
  panel's snapshot readers, and each changes a decision if touched. Filed as
  `rig-model-2026-09-15-four-derived-facts-that-still-have-two-answers`.
- **`devtools-stacks/host-scripts/dash-page.html`.** A 716-line copy of the dashboard page carrying the
  pre-`paid_on` `drawLimits`/`drawServices`. Nothing splices it: the only installer that reads a
  `*-page.html` is `rig/install.py`, which reads its own directory, and both exports exclude it. It is
  dead weight rather than a second source of truth, so it was not renamed with the rest - but it is
  worth deleting, and `rig/install.py` + `rig/panel.js` + `rig/*.html` are a live-but-frozen hand-run
  path that would overwrite the current panel with 2026-09-08's.

## Verified

`ast.parse` on the whole server, `node --check` on all four extracted page scripts, and a check that
`usage.json` is opened exactly once in the file and `r.enabled` appears zero times. Deployed to both
hosts with `.bak-usage-v2` backups and modes preserved, `review-server` restarted, `active`, journal
clean and no gate-gap line (which is the self-check passing). Every card replayed from the live
endpoints before the change, after the panel deploy while the mirror was still version 1, and again
after the gateway wrote version 2: identical all three times, line for line.
