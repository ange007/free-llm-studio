---
id: rig-model-2026-09-15-declared-tool-support-past-openrouter
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "OpenRouter's declaration is now imported and live (`openrouter-tools-declared`, 2026-09-15): 63 of the
    68 `openrouter|*`/`openrouter-free|*` routes carry `tools_declared`, 59 true and 4 false. That reaches
    68 of the 1144 entries in `/etc/litellm/model-catalog.json` - **6%** of the catalogue. The other 1076
    entries have no declared tool support from any source."
  - "The two baskets with the most unmeasured routes are untouched by it. `model-catalog.json` holds 81
    `nim` and 37 `opencode-go` entries, and after the widen fix those two still supply 9 of the top 14 rows
    of `model-widen`'s 84-deep probe queue (measured 2026-09-15). Neither was checked for a public
    declaration; only OpenRouter's API was verified live, and the import was scoped to it on purpose."
  - "A second claim namespace already exists and nothing reconciles it with the first. `model-catalog.json`
    carries `tools_claimed` on **293** of its 1144 entries and `tool_call` on **176**, written by the
    discovery path; `provider-discover:290` states the rule they are meant to obey ('a value we measured is
    never replaced - `tools_ok`, latency and bench results outrank any claim'). `bench-big.json` now carries
    `tools_declared` on 63 rows under the same rule. Two fields, two files, one meaning, and no tool that
    reads both."
  - "Berkeley BFCL, the second-highest-value source named in
    rig-model-2026-09-15-public-benchmark-catalogues-for-the-unmeasured-pool, was not attempted. That
    report's own estimate is 40-50 further models via name matching, and it puts the matching work at
    12-20 hours because stripping provider prefixes and `-instruct`/`-it`/`:free` suffixes is where the
    false matches come from - exactly the risk `tools_declared_id` was added to make visible."
  - "Five routes in the OpenRouter baskets have no entry under their id and so can never gain a declaration
    from this source: `openrouter/bodybuilder`, `openrouter/fusion`, `openrouter/pareto-code` and
    `stealth/ox-alpha` (twice). The first three are OpenRouter's own router meta-models and the last is a
    stealth listing; each needs a decision rather than a matcher."
  - "Unrelated, found in passing and cheap: `nim:nvidia/vila` is a vision model and sits 10th in the live
    probe queue. `model-widen.SKIP_MARKS` lists `neva`, `kosmos` and `fuyu` but not `vila`, so a night's
    budget can still be spent on something that can never become an agent tier."
acceptance: "either a declaration source is verified live for the `nim` and `opencode-go` baskets and
  imported under the same `tools_declared*` namespace and the same never-touch-a-measurement rule, or it is
  measured that no such source exists for them and that is written down; `tools_claimed` in
  `model-catalog.json` and `tools_declared` in `bench-big.json` are reconciled into one meaning with one
  reader, or the reason for keeping two is stated; a BFCL import, if built, reports its match rate and
  records what each row was matched against, so a wrong match is visible rather than silent."
generated_by: measurement
proposed_on: 2026-09-15
priority: P2
estimate_h: 3
triage: "`tools_declared` only from openrouter-tools-declared; provider-discover:168-172 writes separate `tools_claimed` (unverified for nim/opencode-go) (2026-10-13)"
---

# The declaration reaches 6% of the catalogue, and a second claim field already exists

`openrouter-tools-declared` did what it was scoped to do and stopped there, which was the right call for
the one API that had been verified live. What it leaves is a clear shape for the next step and one small
piece of tidying that should not be bundled into it.

**The two baskets that matter most are the two it does not reach.** `nim` (81 catalogue entries) and
`opencode-go` (37) dominate the probe queue after the widen fix, and every one of those probes costs a real
request. If NVIDIA's NIM catalogue or OpenCode's model list publishes a tool-support flag, that is the same
free win again on a larger surface. If it does not, saying so once is worth more than checking again next
quarter. The point is to *measure* whether the source exists, not to assume either way — the same discipline
that turned "OpenRouter covers 41 of our models" into the measured 49 of 51.

**Two claim namespaces is one too many.** `tools_claimed` is already on 293 catalogue entries and
`tool_call` on 176, both written by the discovery path, both governed by the rule `provider-discover:290`
spells out. `tools_declared` now says the same kind of thing in a different file with a different name and
a provenance marker the older pair does not have. Either the older fields grow provenance and one reader
serves both, or the split is deliberate and the reason belongs in a comment where the next person will
find it. What must not happen is a third one.

**BFCL is a matching problem wearing a data problem's clothes.** Its value is real — explicit multi-turn
function-call measurement — but the whole cost sits in mapping `nim/meta/llama-3.1-70b-instruct` onto
`llama-3.1-70b` without quietly attributing a base model's competence to a provider's custom variant.
`tools_declared_id` exists so a match can be audited after the fact; a BFCL import should use the same
escape hatch and publish its match rate rather than its coverage estimate.
