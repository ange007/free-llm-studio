---
id: rig-review-2026-10-26-second-reviews-landed-under-the-bar-and-dead-merge-handlers
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "1e09d3a4 (CT 109 goal record): round 2 (the second review) answered by openrouter/nvidia/nemotron-3.5-super-vl:free rated 61.1 with review_strength_info.picked_model the same model, picked_rating 61.1, against needed_rating max(57.5, 77-5) = 72; review_second 'done', review_unanswered {models: [nvidia_nim/deepseek-ai/deepseek-v4.1-flash], asks: 0}. The rule says the second review is asked only of a reader at or over the bar."
  - "5f91db9d: review_strength_info (round 2, lane strong) says picked_model nemotron 61.1 (under the bar max(57.5, 70.6-5) = 65.6) and model openai/Qwen3.8-27B (the author's own, clause same_model_first), while the round-2 history row says reviewer_model nemotron; review_second 'done', review_unanswered asks 0 - no re-ask (REASK_MAX 2) happened."
  - "rigcore/telegram/callbacks.py: cb_mrg_nomrg (mrg:/nomrg:) and cb_rvfix_rvskip (rvfix:/rvskip:) are listed in CALLBACKS_ANY after cb_card, whose matcher (prefix in CARD_BUTTONS) takes every one of those prefixes first, so both are unreachable; each is a second copy of the merge and overrule rules (cb_rvfix_rvskip writes review_overruled without review_overruled_by or hygiene_overruled). Two tests call cb_mrg_nomrg directly (test_gate_states_are_codes_2026_10_22, test_f1_review_fixes_2026_10_22)."
acceptance: "(1) Find why a second review was picked or landed on a reader under needed_rating with no re-ask, and fix it so a second review under the bar is re-asked or carded as the rule says (tests in test_reviewer_answered_by_a_fallback_2026_10_24.py). (2) Delete cb_mrg_nomrg and cb_rvfix_rvskip and move their two tests onto cb_card -> decide.card_act, so one rule decides the Telegram merge and overrule."
generated_by: agent
proposed_on: 2026-10-26
priority: P2
estimate_h: 3
---

# Second reviews landed under the bar; two dead Telegram merge handlers

Found while fixing rig-merge-2026-10-26-the-owners-merge-decides-a-weak-approval. Not measured further: which pick the second review of 1e09d3a4 and
5f91db9d actually asked (the `review:` log lines of goal-watch around 2026-10-26 03:00-11:00Z and 2026-10-25 17:30-18:30Z) and why `reask_second`
did not fire.

## Done (2026-10-26)

Measured: the bridge's own `review:` lines were lost with its restart at 12:22; the gateway spend log answers instead. 1e09d3a4: one `lead` call on the
bridge key at 11:03:23 (step-5-preview, the author's own model), then reviewer room 8927cd11 on `strong` served by nemotron-3.5-super-vl (61.1) from
11:05. aa54c740 (same pattern, a third room): two `lead` calls 19:26-19:33 on 2026-10-25, then room 8f5ea6b7 on `strong`. 5f91db9d: room 5f261a3a on
`strong` at 22:14, served by Qwen3.8-27B (the author's own model), with no static call before it (a static read refused before calling - lane missing
or bundle over the cap - is the reading that fits; its log line is gone). Cause: `second_review` (review/start.py) tested only ITS pick; `start_reviewer` picked
again, the static read on `lead` did not land, and the agent-pool fallback (`first_review_pick(pool=AGENT_POOL)`) took `choose_reviewer_lane`'s ranking
when no head reached `min_rating` (`cands = [meets] or cands`) and started that room unchecked. At the landing `answered_under_ask` saw a head under the
bar, so the round was `done` with `asks: 0`.

Fix: `reviewstrength.reaches_bar` is the one test of a second review's reader, asked by `second_review` and by `start.second_reader_short` for the pick a
room is really started for; `reviewstrength.lands_short` makes a second review whose answering model is weak be asked again (`reask_second`, bounded),
past the bound the card says `merge.weak_short`; `judged_pick` carries `answered_other` by `canonical`. The five unreachable card handlers are deleted and
the two tests go through `cb_card` -> `decide.card_act`. Rule: docs/OPERATOR.md (weak approval section).

Not changed: a static read on `lead` that keeps failing is retried with every `sweep_second_review` pass (5 min) until `SECOND_PENDING_MAX_S` (6 h).
