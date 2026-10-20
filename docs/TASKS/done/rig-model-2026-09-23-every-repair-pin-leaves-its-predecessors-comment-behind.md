---
id: rig-model-2026-09-23-every-repair-pin-leaves-its-predecessors-comment-behind
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "`providers.yaml` on the gateway, 2026-09-23 03:10 EEST: the `pin_head:` block is 253 lines holding
    5 entries and 58 copies of the `# Pin written by model-repair on ...` comment, dated 09-17 to 09-23."
  - "`model-repair` `pin()` replaces an existing entry for the tier by skipping the `  <tier>:` line and
    its indented body, but not the comment run above it, then prepends a new comment and entry. Each
    re-pin of a tier therefore leaves one more orphaned 4-line comment behind."
  - "`unpin()` removes an entry together with the whole comment run before it, so once runs are stacked,
    lifting one pin deletes the explanations of earlier ones along with its own - the comments no longer
    say which entry they belong to."
acceptance: "After a pass that re-pins a tier that is already pinned, `pin_head:` holds exactly one
  marker comment per `model-repair` entry - shown by counting both in `providers.yaml` - and the 53
  orphaned comments present on 2026-09-23 are gone."
generated_by: measurement
proposed_on: 2026-09-23
---

# Every repair pin leaves its predecessor's comment behind

When `model-repair` writes a pin for a tier that is already pinned, it removes the old entry and keeps
the old entry's comment. Over a week this has left 58 copies of the same explanation above 5 entries.
That makes the block hard to read, and `unpin()` can no longer tell which comment belongs to which pin.

## Closed 2026-10-11 - obsolete: model-repair no longer writes pins

0f8b8314 (archive: «fix: model-repair asks the planner and never pins; one-shot removal…»): model-repair never pins, and a one-shot removal deleted the pins (and their marker comments) it had written; there is no re-pin pass left to pile up comments.
