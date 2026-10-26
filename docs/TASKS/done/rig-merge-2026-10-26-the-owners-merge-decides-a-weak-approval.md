---
id: rig-merge-2026-10-26-the-owners-merge-decides-a-weak-approval
project: free-llm-studio
source: owner
severity: major
status: done
resolved_on: 2026-10-26
outcome: "policy.owner_merge_allowed: a person's merge on a weak-approval refusal records the owner's word on the approved head (reviewstrength.owner_accepts) and asks the gate again; the task page keeps that merge live; cards.js says handed-over and then the bridge's outcome; a merge card on a project that does not auto-merge says why (decide.automerge_why_not)"
depends_on: []
evidence:
  - "Owner, 2026-10-26: confirmed the weak-approval cards of 5f91db9d and 1e09d3a4, the panel said 'Зроблено', the cards stayed and the task page's 'злити' was disabled."
  - "CT 109 reviews/<cid>.decision.result: 1e09d3a4 decision 1793018215691 (posted 12:36:55Z) refused at 12:37:15Z, 5f91db9d decision 1793018225064 (12:37:05Z) refused at 12:38:41Z - both 'ворота злиття зачинені - Не злито: єдине схвалення дав рев'ювер ... Або перекрий вердикт сам'. Bridge log: 'картка: <cid>: merge (panel) -> refused'."
  - "merge.policy.merge_gate refused every weak ok (reviewstrength.weak_refusal) whoever pressed; only review_overruled lifted it, and the inbox card for that refusal offers merge/park/reviewer, never overrule. panel.taskpage.decide_of disabled merge on any shut gate. cards.js run() toasted i_done on the hand-over and watched /api/answer/result for 30 s only (the 5f91db9d refusal came after 96 s)."
  - "c843943a: /var/lib/rig/settings.json projects['components/vue-edit-form-inputs'].level = auto-review, so decide._automerge_rows skips it; goal-watch sent the merge card at 11:47:26Z ('картка: c843943a: merge -> повідомлення') and its text did not say why the rig would not merge it. The panel card did say 'Автозлиття для проєкту вимкнене'."
acceptance: "A person's merge (panel card, task page, Telegram card, /merge) on a weak-approval refusal merges when every other gate passes and records review_strength strong, clause owner_accepted, accepted_by; auto-merge never does; other refusals are untouched; the task page's merge is live on a weak_approval gate; the card says the bridge's outcome; the Telegram merge card on a non-auto-merge or held project says why. Run: rig/slot-test <slot> tests/test_the_owners_merge_decides_a_weak_approval_2026_10_26.py tests/test_gate_states_are_codes_2026_10_22.py tests/test_weak_reviewer_approves_alone_2026_10_21.py tests/test_f1_review_fixes_2026_10_22.py"
generated_by: agent
proposed_on: 2026-10-26
priority: P1
estimate_h: 2
---

# The owner's merge decides a weak approval

The weak-approval refusal hands the decision to the owner, and the owner's merge press was refused by that same refusal. One rule now answers
"does a person's merge press lift this refusal": `mergecode.OWNER_DECIDES` (the refusals that are the owner's to decide) and
`policy.owner_merge_allowed` (every door a person merges through). The record keeps whose approval it was and that the owner accepted it
(`review_strength_info.clause: owner_accepted`); a later head is judged anew. See the rule in docs/OPERATOR.md (the weak-approval section).

After shipping, the two rooms whose press was refused need the owner's merge pressed again (their records still say weak; nothing re-applies a refused press).
