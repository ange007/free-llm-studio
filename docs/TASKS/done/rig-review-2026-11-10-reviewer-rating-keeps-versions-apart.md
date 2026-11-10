---
id: rig-review-2026-11-10-reviewer-rating-keeps-versions-apart
project: free-llm-studio
status: done
resolved_on: 2026-11-10
outcome: "_entry finds a model by its exact key or a name the index entry carries (names, written by core rating_match); named_keys holds each name as written. canonical() still drops dots for identity between two names (a different question: are these the same served model). Commit: fcc1c9845."
priority: P2
severity: major
source: measurement
estimate_h: 1
files: devtools-stacks/rig-core/rigcore/review/independence.py
check: rig/slot-test <slot> tests/test_reviewer_rating_keeps_versions_apart_2026_11_10.py
evidence:
  - "review/independence.py _entry tried key.replace('.', '') and named_keys indexed each name dot-less too, so x-2.5 met the index key x25 (docs/OPERATOR.md forbids it: a version is never merged with its dot dropped)."
acceptance: "x-2.5 reads no rating from an index holding only x25; a name the entry carries is found as written."
---

# Reviewer rating keeps versions apart

_entry finds a model by its exact key or a name the index entry carries (names, written by core rating_match); named_keys holds each name as written. canonical() still drops dots for identity between two names (a different question: are these the same served model).
