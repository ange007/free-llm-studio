---
status: open
project: free-llm-studio
area: gateway/modelplan
filed: 2026-10-13
source: docs/research/2026-10-13-independent-improvement-audit.md §8
priority: P2
estimate_h: 3
triage: "depends_on rig-review-2026-10-13-author-model-label-is-wrong-in-20-of-27-rounds; own step 2 (Wilson-bound demotion guard split by runnable check) (2026-10-13)"
---

# Rate author routes by first-round review verdicts (low confidence: attribution)

Evidence, change, verification and risk: see the audit, section 8 ("Rate author routes by first-round review verdicts").
Universal rules only (no provider/model names); tests run on CT 109 only; a replacement deletes what it replaces.

Acceptance: the "Effect / verify" bullets of section 8, measured live after install.

## Follow-up measurement (2026-10-13): do not rank, build a demotion guard later

The bridge's `author_model` label matches the model that made most of the turns in only 7 of 27 rounds, and the round rows are duplicated by inherited records. With a fair attribution (gateway spend log; at least 80% of the turns by one model), one model approves 1 of 14 rounds against 7 of 9 for all others (p = 0.001). That difference is confounded by task difficulty: those were mostly tasks with no runnable check.

Order of work:
1. Record the served-model share since the last review: [[rig-review-2026-10-13-author-model-label-is-wrong-in-20-of-27-rounds]].
2. Then add a demotion guard (Wilson upper bound under 35% over at least 10 rounds in at least 6 rooms, split by whether the task has a runnable check).
3. Revisit ranking once a model has 30 or more attributed rounds.

## Triage note (2026-10-13)

Verifier (2026-10-13): this is NOT merged into the author-model-label task. That task (21 lines) says nothing about rating or a demotion guard; this file's step 2, the Wilson-bound demotion guard split by runnable check, is its own work. depends_on: rig-review-2026-10-13-author-model-label-is-wrong-in-20-of-27-rounds (do not rank before the label task lands).

## Progress (2026-10-18, branch fix/author-label-and-verdict-rating, not installed)

Steps 1 and 2 built, shadow only. The first landed round of each task is filed on its record (`first_round_review`), `route-verdicts` sums them per author route and stratum (runnable check or not) into `/var/lib/review-server/route-verdicts.json` (rows plus summary; older records are rebuilt once from the spend log). Guard: Wilson upper bound of the ok-rate under 0.35 over at least 10 first rounds in at least 6 rooms marks the route in `demote[stratum]`. Planner read point (not wired, the planner is not edited): `rigcore.review.routerating.demoted_routes(stratum)` / `is_demoted(model, stratum)`; on the gateway the same file is carried to `/etc/litellm/route-verdicts.json` by `litellm-usage-push`. Both return nothing while `mode` is `shadow`.

Read-only run on 109 (44 attributable first rounds, 30 days): nemotron-3-super 17 of 26 ok (Wilson upper 0.81), nobody is marked. The earlier "1 of 14" came from the lane-head label and an 80% dominance filter; with the spend-log author it does not reproduce. Step 3 (ranking at 30 or more attributed rounds per model) stays for later.
