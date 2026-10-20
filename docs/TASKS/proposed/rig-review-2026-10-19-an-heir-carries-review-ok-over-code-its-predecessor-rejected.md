---
id: rig-review-2026-10-19-an-heir-carries-review-ok-over-code-its-predecessor-rejected
project: free-llm
source: split from rig-merge-2026-10-19-a-heir-room-merges-with-no-task-and-the-task-stays-open (acceptance 2)
severity: major
depends_on: []
evidence:
  - "pie-js-40, 2026-10-18: the merge gate of the heir 6a396b94 said `review_ok: true` over a head whose own predecessor's round-1 review (a4094f83) had returned a blocker (`annotate-object.ts:225`, point-to-infinite-line distance) that was still in the merged `hitTest`. The merge itself is repaired by branch fix/heir-room-task (the heir resolves its task); the gate's reading of an inherited `review_ok` is not."
acceptance: "A `review_ok` carried by an heir is true only when the heir's OWN last review of the merged head said ok: a verdict of the predecessor on an older head does not count. A test builds an heir whose record carries the predecessor's `review_ok` and `review_head` and a different branch head, and asserts the merge gate refuses it until the heir's own review of that head says ok. See also done/rig-review-2026-10-18-an-heir-inherits-a-changes-verdict-it-never-earned (the same rule for a `changes` verdict)."
---

# An heir carries `review_ok` over code its predecessor rejected

The gate must read the review of the head being merged, by the room that owns that head. Split off from the heir-room task so the task fix could land without it.
