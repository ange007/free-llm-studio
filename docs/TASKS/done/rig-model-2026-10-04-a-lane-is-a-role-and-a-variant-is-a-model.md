---
status: done
closed: 2026-11-03
id: rig-model-2026-10-04-a-lane-is-a-role-and-a-variant-is-a-model
project: free-llm-studio
source: owner
severity: important
evidence:
  - "Owner, 2026-10-04: maybe make more lane variants - code-v1, code-v2, ... - and `code` takes one of them, the best,
    and when needed another code-* is used."
  - "Today a lane (code, review, reasoning, strong, ...) is a role plus a chain of DIFFERENT models (head, -fbN fallbacks,
    twins). A room on `code` is moved between models silently on a 429 or a timeout: the 10-03 review measured rooms
    talking to three models; `strong` was served 96% by nemotron-3-super, the same model as the lanes it escalates from;
    the reviewer choice (ca83461 (archive: «feat: the reviewer is chosen by the author's served model, findings…»)) has to guess the author's model from spend rows and the reviewer's from a lane head."
  - "Outcome statistics per lane mix models and say little about any one of them."
  - "Branch worktree-agent-a761307a1165b08cc (f115e7e (archive: «fix: gateway chains stop at their budget, room lanes are not led by a…»), not installed) already builds per-deployment `<lane>@1..4`
    aliases behind `room_pins: true`; the bridge never pins to them."
acceptance: "Stages, each a finished working slice:
  s1 gateway: model-plan builds, per room role (plan, code, review, reasoning, strong), N variants `<role>-v1..vN`, each
  bound to ONE model: its only fallbacks are twins of that model on other providers (same family, variant and size -
  never super->ultra, flash->flash-lite, 20b->120b). Variants are ranked by rating and measured health (served share,
  p95, failure rate); `<role>` stays as an alias whose chain is v1 -> v2 -> ... so existing callers keep working. A
  variant whose model is unrated or too slow for the role's step timeout is not built. N and per-role limits in policy.
  s2 bridge: a new room is pinned to one variant (recorded as `variant` and `variant_model` on the goal record); its
  conversation uses that variant's name, so its model cannot change underneath it. A variant outage moves the room to
  the next variant through the recorded switch + clean round (rigcore.lanes.switch_for_outage).
  s3 ladder and reviewer: escalation = next variant with a different, higher-rated model (no guessing from spend rows);
  the reviewer gets a variant whose model differs from the author's variant model and is rated at least as high.
  s4 statistics: model-outcomes and room-failures report per variant (role x model): rooms, merged, success rate;
  the planner may use it (later) to order variants.
  Each stage: tests on 109 (fail on old code), a dry-run of the lane list on a copy of the live config, and one live
  room after install showing a single model in its spend rows."
generated_by: owner
proposed_on: 2026-10-04
priority: P1
estimate_h: 8
triage: "Open: variants <role>-v1..vN built only on a held branch (ab3c94ad (archive: «feat: model-plan builds each room role as variants, one model per…»), a624d66f (archive: «feat: install scripts for room variants and the Delivered section»)), no variant_model in modelplan or rigcore; only switch_for_outage (rigcore/lanes.py:325) exists; install condition unmet (2026-10-18)"
---

# A lane is a role, and a variant is a model

Separate the role a room plays from the model that plays it. `code` stays the name rooms ask for; behind it sit
`code-v1`, `code-v2`, ... each holding exactly one model, so a room keeps its model, an escalation really changes it,
the reviewer is provably a different model, and the statistics finally say which model does which job well.

## Limits and failures (owner, 2026-10-04: a single-model variant will hit limits and fail, and switch anyway)

The switch cannot be avoided; what changes is how it happens. Hybrid, in this order:
1. A short 429 (rpm/tpm) waits and retries on the SAME variant (rpm_gate already waits); no switch.
2. A provider-level failure of the model goes to a twin of the same model on another provider.
3. A cross-model emergency fallback stays LAST in the variant chain, so a single request never dies.
4. The bridge watches the served model per room (spend rows by key alias). When a room has been served by a model
   other than its variant_model for more than N minutes or N calls (daily quota spent, model down), it makes a
   formal switch: record it, re-pin to the next variant, clean round with the handover note.
Per-model providers (groq, google, mistral) limit per model, so distinct variants spread load and add capacity.

## Install status (operator, 2026-10-04): built, held

Branch worktree-agent-a3320c10f76cc9813 (ab3c94a (archive: «feat: model-plan builds each room role as variants, one model per…»), a338cf5 (archive: «feat: a room is pinned to one gateway variant; outage, ladder and…»), 5c0521b (archive: «fix: variant tests and layer-style imports (wip)»), a624d66 (archive: «feat: install scripts for room variants and the Delivered section»)) delivers s1-s3, tested on 109
(1,932 passed). NOT installed: on the live supply the dry run gives code/review/reasoning a single variant,
nemotron-3-super (agentic 11.2), and strong a single nemotron-3-ultra (39.5). kimi-k3 (p95 346 s), laguna-xs-2.1
(183 s), gemini-3.x flash (20 requests/day), glm-5.3 (refuses) and qwen3.8-27b (groq request cap) do not pass the room
filters, and the router variant is absent while the openrouter-free band is paused. Pinning rooms now would move
code/review/reasoning from the auto-router head (which merges more) to nemotron-3-super. Install when a rated, fast
enough model exists for the room roles (the owner plans a strong model later; see the presiding-service task).
Rebase the branch onto origin/main first: rigcore, review-server and model-plan changed after it.

## Audit 2026-10-26 (REAL)

Still open: no variant_model in modelplan or rigcore; only switch_for_outage exists; variants live on a held branch (ab3c94ad, a624d66f). Large design; overlaps rig-model-2026-10-03-a-room-talks-to-three-models.

## Outcome (2026-11-03)

Closed as a duplicate of `rig-model-2026-10-03-a-room-talks-to-three-models`: same goal (a room keeps one model, a change of model is a recorded event, the ladder and the reviewer really change model). That task carries it by another mechanism, the gateway's `room_sticky` pin, `served_models` on the goal record and `model_switches`; core also keeps `strong` apart from `code` (`lane_roles.apart_from`, CHANGELOG 2026-10-31).

- Left: the `<role>-v1..vN` variant aliases exist only on the held branch (ab3c94ad, a624d66f) and are not wanted on top of `room_sticky`. The per-variant statistics (s4) are not built; per-model outcome statistics are the nearest existing thing. File a new task if per-model-per-role outcome reports are wanted.
