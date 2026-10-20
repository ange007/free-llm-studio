---
id: rig-model-2026-10-19-a-capability-deny-that-traffic-contradicts-is-never-re-decided
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "providers.yaml on LXC 104, 2026-10-19: deny `nvidia/nemotron-3-ultra-550b-a55b`, kind `capability`, tiers code, review, reasoning, plan,
    plan-paid, reason 'auto: refuses our requests (2026-09-08), 6/7 failed at ~58k tokens', `recheck_after: 2026-10-07` - twelve days
    overdue. The index rates it 55.3 for coding (over code's bar of 55) and 79.8 for reasoning."
  - "Spend log, 14 days to 2026-10-19, requests of 50k tokens and over: nim 281 of 282 answered (50-58k 92/92, 58-70k 71/71, 70k+ 118/119),
    the openrouter :free copy 267 of 267; 6,271 of 6,354 calls on the `strong` lane, which admits it. The ban says it refuses these sizes."
  - "model-daily-cap `recheck_denies`: `RECHECK_PROBES` and `LIFT_KINDS` hold `structural` only; a `capability` entry is 'listed as due and
    left for model-widen'. model-widen skips every denied model (its `deny_matches` filter), so nothing re-decides a due capability ban.
    15 of the 37 deny entries are `capability`, all with `recheck_after` between 2026-10-02 and 2026-10-07, all overdue; two auto-refusal entries
    (`qwen/qwen3.8-27b:free`, `stealth/space-bunny-alpha`, 2026-10-02) carry no kind at all and are never lifted."
  - "Why the kind was closed: a success count cannot contradict 'prose where a tool call belongs' (the gateway records prose as a success;
    codestral-2508 198/198, nemotron-3-nano-omni 122/128, muse-glimmer 28/28 are denied for exactly that). A refusal is a different claim:
    HTTP answers at a request size, which the spend log counts directly."
acceptance: "A ban written from a refusal (`model-refusals`' '# auto: refuses our requests') is re-decided from the spend log by the existing
  lift bar (20+ answers on 2+ days, 95%, a quiet tail) counted at or over the request size the ban names, and lifted into the one-week
  `agent_unfit` probation (fallback only, never a head), with `check_relapse` putting it back. Every other `capability` ban is still never
  lifted by a count, but a due one is measured by the instrument that owns it (`model-context-bench --tools-only` through `model-widen`)
  instead of being skipped because it is denied. Proven by a fixture (a refusal ban with 282 answers at 58k lifts; a prose ban with a
  perfect count does not) and, on the host, by `model-daily-cap --recheck --dry-run` naming nemotron-3-ultra."
generated_by: measurement
proposed_on: 2026-10-19
priority: P3
estimate_h: 4
---

# A capability deny that traffic contradicts is never re-decided

Found while measuring capacity at the bar for the `code` lane (`rig-model-2026-09-30-more-capacity-from-the-providers-we-already-have`,
section 'Outcome, item (2) for the `code` lane'). Nothing is lost on `code` today: nemotron-3-ultra's p95 is 129 s, so it would be a fallback and
never a head. The cost is the principle the 2026-09-21 design stated - 'a ban only a person can remove outlives its cause' - for the
kind that holds most of the overdue entries.

Needs an independent design review before code: the `capability` kind was closed on purpose, and the change opens one door of it (a refusal is
measurable) while the other (prose, no tool call) stays closed.
