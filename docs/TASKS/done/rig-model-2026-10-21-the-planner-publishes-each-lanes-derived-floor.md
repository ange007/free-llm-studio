---
id: rig-model-2026-10-21-the-planner-publishes-each-lanes-derived-floor
project: free-llm-core
source: measurement
severity: minor
priority: P3
estimate_h: 2
depends_on: []
evidence:
  - "The floor of `code`, `review` and `reasoning` is derived by `modelplan.lane_rules.resolve_lane_rules` on every run (`_state.FLOORS`, `tier[\"min_quality\"]`) and printed only in the planner's report (`model-plan --check` on 2026-10-21: `floor review: derived 57`). `guard.json` `floors` holds the policy-pinned tiers only (`model-guard.floors()` reads `providers.yaml`), so no process outside the planner can read the number the lane admits a head by."
  - "rig-review-2026-10-20-a-weaker-reviewer-approves-alone needs the review lane's floor in the bridge. `independence.review_floor` stands in with the same quantile over the models the gateway serves: 59.9 against the planner's 57 on the live config (2026-10-21)."
acceptance: "The planner writes each lane's effective floor (policy-pinned or derived, with its source sentence) to a store the mirror carries to CT 109 and the panel (`litellm-usage-push`), e.g. `lane-floors.json` beside `guard.json`; `independence.review_floor` reads the review lane's number from it and keeps its own quantile only as the fallback for a gateway whose file is missing or older than a day. A test pins the file's shape and that the reader prefers it."
generated_by: measurement
proposed_on: 2026-10-21
status: done
resolved_on: 2026-10-21
outcome: "Core 0533578 (branch feat/review-lane-overall): the planner writes `lane_floors` {version 1, written, lanes: {lane: {floor, category, source pinned|derived|none, why}}} into guard.json (not a new store: guard.json is already carried to CT 109 and the panel) on every --apply --write, under the store's lock beside `served` and `degraded`; model-guard keeps the key. Rig: `independence.published_floor` reads the review lane's number from it (fresh = under a day, version 1, category overall); `review_floor` returns it when given and keeps the gateway-quantile stand-in only for a missing, unreadable, stale or foreign file; `pick_for_task` does both and `floor_source` says which answered. Tests: core tests/lane-floors-published.py (the shape), tests/test_the_planner_publishes_lane_floors_2026_10_21.py (the reader prefers it, every way a file is no floor). Proven by tests and goldens; not installed: it needs the core pin, the planner's next --write (guard.json gets the key), and `docker compose up -d` for oh-telegram (the /guard.json mount)."
---

# The planner publishes each lane's derived floor

Core change (free-llm-core `modelplan`), then a re-pin. Until then the review lane's floor in the bridge is a stand-in 2-3 points above the planner's own.

## Outcome (2026-10-21)

- The document lives in `guard.json` under `lane_floors`, not in a new `lane-floors.json`: `litellm-usage-push` already carries guard.json to the mirror on CT 109 and the panel reads it there, so no transport changes. The writer is `modelplan.lane_rules.publish_floors`, called by `commit` after the config is written; the golden of `--apply --write` now holds `guard.json.golden` with the 11 lanes (`code` 39.7 derived, `review` and `reasoning` 55 derived, `plan` 60 pinned, ...).
- The reader is `rigcore.review.independence.published_floor(lane, guard, now)`: a document older than a day (or stamped more than a day ahead), of another version, with no entry for the lane, or read in another rating than `overall` publishes nothing, and `review_floor(..., published=)` then keeps its own quantile. A published null floor (the planner found fewer than 3 rated routes) is an answer, not a gap: no floor, nothing to be under. The bridge container mounts `guard.json` as `/guard.json` (compose.yaml); `RIG_GUARD` names another file (the tests set it to a file that does not exist).
- No model or provider name anywhere; the floor is the planner's `tier["min_quality"]`, the number the lane admits a head by.

## Evidence

- The stand-in is not a close copy. 2026-10-21 afternoon: 59.9 against the planner's 57. The same evening, on the live config: `rig/weak-review-report` read a review-lane floor of 69.0 (0.5 quantile over 31 models the gateway serves), `model-plan --check` on LXC 104 printed `floor review: derived 59: the 0.5 quantile of overall on 33 routes that pass the hard checks`. The stand-in reads what the gateway serves, which is what the planner already chose to serve, so it drifts up by 3 to 10 points.
- What the difference decides: `rig/weak-review-report` over the 56 merged rooms on record (2026-10-21 evening): with the stand-in 69.0, 22 would be held - 5 under the floor (all gemini-3.5-flash-lite, rated 61), 5 unknown, 12 under the author; with the planner's 59, 21 - 0 under the floor, 5 unknown, 16 under the author (four of the five gemini rounds are held by the author clause, one passes). The floor clause held what the stand-in said and not what the planner would.

## Not done

- Not installed. After the core pin and the planner's next `--apply --write`, `/etc/litellm/guard.json` carries `lane_floors`; until then (and until the oh-telegram stack is recreated for the mount) the reader falls back, as before.
- The `floors` key of guard.json (the policy's pins, stepped by model-guard) is unchanged; `lane_floors` is the number each lane is actually held to.
