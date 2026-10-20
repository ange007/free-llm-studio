---
id: rig-review-2026-10-19-an-heir-carries-review-ok-over-code-its-predecessor-rejected
project: free-llm
source: split from rig-merge-2026-10-19-a-heir-room-merges-with-no-task-and-the-task-stays-open (acceptance 2)
severity: major
depends_on: []
evidence:
  - "pie-js-40, 2026-10-18: the merge gate of the heir 6a396b94 said `review_ok: true` over a head whose own predecessor's round-1 review (a4094f83) had returned a blocker (`annotate-object.ts:225`, point-to-infinite-line distance) that was still in the merged `hitTest`. The merge itself is repaired by branch fix/heir-room-task (the heir resolves its task); the gate's reading of an inherited `review_ok` is not."
acceptance: "A `review_ok` carried by an heir is true only when the heir's OWN last review of the merged head said ok: a verdict of the predecessor on an older head does not count. A test builds an heir whose record carries the predecessor's `review_ok` and `review_head` and a different branch head, and asserts the merge gate refuses it until the heir's own review of that head says ok. See also done/rig-review-2026-10-18-an-heir-inherits-a-changes-verdict-it-never-earned (the same rule for a `changes` verdict)."
status: done
resolved_on: 2026-10-20
outcome: "branch fix/heir-review-ok: `merge_gate` now asks rigcore/merge/heirok.py (`approval_refusal`) after `review_approval_stale`. For an heir (`inherit_of`) holding a `review_ok`: a round of its own (`parked.has_own_review`) that approved exactly the head being merged counts; else a head, or a tree (`git.commit_tree`: a rebase/amend), that any room of the lineage (`roomtask.lineage`, the task's own walk, now also reading a retired record, `records.peek_retired`) rejected is refused; else an approval bound to no head is refused as carried. Reasons `merge.heir_rejected_head/_tree`, `merge.heir_ok_carried` in uk and en reach the owner's card as `merge_refused_other` (a person decides). Tests: tests/test_heir_review_ok_is_its_own_2026_10_19.py (heir of a rejected head refused, own new review allowed, clean lineage unchanged, tree, both languages, the card). Rule in docs/OPERATOR.md. Proven by tests only; not installed."
---

# An heir carries `review_ok` over code its predecessor rejected

The gate must read the review of the head being merged, by the room that owns that head. Split off from the heir-room task so the task fix could land without it.

## Outcome (2026-10-20)

Root cause: nothing in the gate asked whose review a heir's `review_ok` was, or what the lineage had said about the head. `CARRY_KEYS` (handover.py:1151) does not list `review_ok`, but it does carry `review_head`, `review_findings` and `review_rounds_history`, and `merge_gate` (merge/policy.py:485) read only `review_ok` and its head binding (`review_approval_stale`, which leaves an approval with no `review_ok_head` alone). A rejection recorded on the predecessor never reached the decision.

What the live record showed (CT 109, read-only): the 6a396b94 gate's `review_ok` was the heir's OWN round 2 (`last-chance` lane, `lower-rated reviewer`, 2026-10-18 01:29), bound to 457af4b, a later head than the f43716b a4094f83 rejected; the carried finding (`annotate-object.ts:225`) was in its brief and it did not see it still open. The 30-day ledger (23 merges, all inside the window; 10 on a predecessor's branch) holds no merge of a head or tree a lineage review had rejected, and none over an approval without a review of the heir's own: the gate was open, not used. The two heirs that merged after an earlier rejection (6a396b94, 9a6c51e2/pie-js-30-s2) both had an own review pass a later head, which stays allowed. A reviewer that misses an open finding is not something the record can tell from a right `ok`.
