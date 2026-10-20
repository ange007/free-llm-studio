---
id: rig-review-2026-10-20-a-weaker-reviewer-approves-alone
project: free-llm
source: operator
severity: major
priority: P1
estimate_h: 3
depends_on: []
evidence:
  - "pie-js-40 (2026-10-18): the heir room 6a396b94 merged head 457af4b on its own round-2 review. That review came from the last-chance lane (a lower-rated reviewer) at 01:29. The predecessor a4094f83 had rejected an earlier head, f43716b, with a blocker at annotate-object.ts:225. The blocker was in the heir's review brief and was still open, and the weaker reviewer did not see it. The operator later rewrote the task with the defects that had merged (segment vs infinite line, ellipse not centred, rounded corners)."
  - "The 2026-10-20 heir gate (dc6845d5) cannot catch this: the approval was the heir's own and bound to the merged head. The record cannot tell a weak 'ok' from a correct one."
  - "Today an approval counts the same whichever lane and model gave it: the review lane's head, or a last-chance fallback rated far below the review lane's floor."
acceptance: "(1) A review answered by a model rated below the review lane's own floor (tier min_quality, derived) cannot let a merge through alone. Its approval is recorded as weak, with the model and rating. (2) A weak approval goes either to a second review on a model at or above the floor, when the lane has one available within the room's budget, or to the owner's card as a decision, with the reviewer's model and the open findings shown. (3) A rejection from a weak reviewer still counts: a weak 'no' blocks, a weak 'yes' does not merge. (4) The rule is data: the floor comes from the planner's tier, no model names. (5) Tests: a weak approval does not auto-merge; a strong one does; a weak rejection blocks. (6) A read of the last 30 days: how many merges rested on a reviewer below the floor, named."
generated_by: operator
proposed_on: 2026-10-20
status: done
resolved_on: 2026-10-21
outcome: "Every landed round records `review_strength` (strong/weak) and `review_strength_info` (rigcore/common/reviewstrength.py): weak is a reviewer `overall` rating under the review lane's floor (`below_floor`), under the author's (`below_author`, added the same day on the owner's decision), or unknown (`unknown`, fail-closed), and the record names the clause. `merge_gate` refuses a weak `ok` for every door (button, command, auto-merge, watchdog) with `merge.weak_approval` (reviewer model, the bar its rating failed, open findings; uk and en), which is the owner's card (`merge_refused_other`); `start.second_review` asks once per head, automatically, for a review on a model rated at or over both the floor and the author's rating, else the card says none could be asked. A weak `no` blocks as before. Tests: tests/test_weak_reviewer_approves_alone_2026_10_21.py. Report: rig/weak-review-report. Rule in docs/OPERATOR.md. The floor is read from what the gateway serves, not from a published planner number (see the Outcome). Proven by tests and a read-only report on CT 109; not installed."
---

# A weaker reviewer approves alone

A merge can rest on an approval from a fallback model rated well below the review lane's floor. That is how pie-js-40 merged with a blocker still open.

## Outcome (2026-10-21)

What was built (acceptance 1-5). `independence.review_floor` gives the floor and `pick_for_task` the reviewer's and the author's `overall` ratings, `reviewstrength.assess` the verdict (strong, or weak by one clause: `below_floor`, `below_author`, `unknown`; the floor is read first, an unknown author rating switches the author clause off, a round with no pick is weak), `landing` records it on the record and the round, `policy.merge_gate` refuses a weak `ok` after the heir check, `start.second_review` asks one second review per approved head (`review_min_rating` = the larger of the floor and the author's rating -> `choose_reviewer_lane(min_rating=)`; `review_refused` lets that head be read again; its other refusals stand), and `landing` lets a stronger reader's `changes` withdraw a weak `ok` without the arbiter's one-verdict-per-head hold. "Within the room's budget" is the existing one: one second review per head, and `review_refused`'s own limits (red check, a reviewer still due, silent reviewers over `REVIEW_MAX_VOID`).

The author clause is the folded-in proposal `rig-review-2026-10-21-an-approval-from-a-reviewer-under-its-author-is-weak-too` (owner, same day: "a second review, automatic", not a card at once, not left as is). The first reading below showed that the floor alone would not have held pie-js-40, whose reviewer was weaker than its author, not than the lane. The author is the model that served the reviewed turns (`author_served`; its fallback is the head of the lane the room stands on); a model with a quarter of the turns counts too, and the best rating of them is the bar.

Acceptance 4 is met in rule, not in source: the floor of `review` is not a number anyone stores. The planner derives it every run (`resolve_lane_rules`: 0.5 quantile of `overall` over the routes that pass its hard checks, 57 in `model-plan --check` on 2026-10-21) and prints it only in its report; `model-guard`'s `floors` carries the policy-pinned tiers only. So `review_floor` applies the same quantile to the distinct rated models the gateway serves (59.9 on the live config: 24 rated models). It is a stand-in, 2-3 points above the planner's own; filed `rig-model-2026-10-21-the-planner-publishes-each-lanes-derived-floor` so the planner's number replaces it.

## Evidence (30 days)

`rig/weak-review-report --config -` on CT 109, read-only, 2026-10-21 (after the author clause), over the 56 merged rooms on record (live and retired records, oldest merge 2026-09-26, so the window is covered; each room's last five rounds). First reading, floor clause only, over the 52 rooms then on record: 0 under the floor, 5 unknown, 18 under the author by the lane's own `independence` label.

- **21 of 56 would have been held** (37.5%): 0 under the floor (59.9 derived; the same at 57), 5 with an UNKNOWN reviewer rating, 16 over the floor but under the author.
- The 5 unknown are rounds from before `reviewer_model` was recorded, which name a lane (`review`, `review-static`) and no model: pf-04-stripe-gets-a-json-title-and-tariff-search-never-matches (2026-10-18, libs/php-foundation), foundation-test-13-app-kernel-startup-crash (2026-10-14, libs/@foundation), vicus-prod-47-s1-manual-checkout-carries-hours (2026-10-06, vicus), pie-js-12-s5-loader-double-decode and pie-js-12-s1-history-serialize (2026-10-05, components/pie-js).
- The 16 under the author are named in the report. By reviewer: gemini-3.5-flash-lite (61) 4, glm-5.3 (71.9) 6, Qwen3.8-27B (70.5) 4, deepseek-ai/DeepSeek-V4.1-Flash (72.5) 1, gemini-3.6-flash (70.7) 1; in every one the author was rated 77. The merges are in pie-js (8), kontrl (4), vicus (3), libs/@foundation (1).
- **pie-js-40's heir (6a396b94, merged 2026-10-18) is among them**: reviewer `openai/Qwen/Qwen3.8-27B`, rated overall 70.5 (agentic 78.3), over the floor and 6.5 under its author's 77. The floor clause would not have held it; the author clause does.
- Passing both bars: 22 (2 of them with the author's rating unknown, held to the floor only); overruled by the owner: 1; no `ok` round left in the record: 12. The lowest reviewer over the floor is gemini-3.5-flash-lite at 61 (1.1 over).

Cost to read: in this month 21 merges would have waited for a second review on a model rated 77 or more (or for the owner). Whether a model at or over 77 is available when asked is not measured here; when none is, the card names the author clause.

## Review fixes (2026-10-21, independent review)

A, B: the second review's record states only what is true (`pending`, `asked` only after a reviewer started, `none` only when a lane answers and none reaches the bar, retried every 5 minutes, the owner's after 6 hours); a second reader that voids out with no other to follow ends it as `none`. C: while a second review is asked or pending for the current head the refusal is the rig's wait (`refusal_gate` -> `second_review`, no owner card, no verdict card), and a state belonging to another head is ignored. D: the first pick aims at a strong review. E: the reviewer is judged by the model(s) that answered its room, the weakest with a real share deciding. F: the author bar counts models with a real share of the whole room's work, on work lanes only. Rule in docs/OPERATOR.md.

F, what was chosen: a model counts toward the author's bar when it did at least a quarter (`AUTHOR_SHARE_MIN`, as before) of the room's calls over the WHOLE room, not only since the last round; a call counts only when it was made on one of the room's work lanes (`WORK_LANES`: the review pool's agent lanes `strong`, `reasoning`, `review`, `plan`, `code` and the ladder's `plan-paid` and `last-chance`), read from the spend row's `model_group` with `-fbN` links folded in. That lane test is the only way the rows tell a condenser or one-shot helper call from the room's own work (the caller field reads `room` for both); a row that names no lane stays.

D, measured (CT 109, read-only, live gateway config of 2026-10-21, floor 59.9): the review pool's heads by `overall` are `strong` step-5-preview 77.0, `code` Qwen3.8-27B 70.5, `reasoning`/`review`/`plan` gemini-3.5-flash-lite 61.0, `review-static` nemotron-3-ultra 58.8, `lead` unrated. Of the 24 distinct authors named by the rounds on record (313 rounds), the new first pick is strong for 23 of them (284 rounds, 91%): the only lane at the bar for any author rated above 70.5 is `strong` (77.0), and it is picked. For an author rated 77 (kimi-k3: 44 rounds) the `strong` head step-5-preview reaches 77 and is picked; **for an author rated 77 that IS step-5-preview (29 rounds, 9%) no non-author lane reaches 77 (the next is 70.5)**, so the first pick is weak, the second review finds no model either, and the merge goes to the owner's card naming the author clause. Two costs follow: nearly every review now goes to the `strong` lane (one model), and a gateway that changes the `strong` head changes all of this.

## Not done

- A record from before the install carries no `review_strength` and is not judged (the gate reads only what was recorded); a reviewer that was already running at the install carries a pick with no `overall`, and its round is read as one from before (`note_strength` clears any strength).
- A static review (one completion on the bridge's own key) has no reviewer room and no key of its own, so it is judged by the lane head it was sent to; an agent reviewer is judged by its own room's spend (fix E). When the spend log holds no call of it yet, the lane head stands too.
- Not done from the review: #8 (strength follows the approver of the standing ok, not the last reader: a later reading that keeps an ok on record by demotion still overwrites `review_strength`) and #7 (one rig failure notice when the quality index is empty or unreadable: with no index every reviewer is unrated and every approval weak, loud on every card but with no single notice).
