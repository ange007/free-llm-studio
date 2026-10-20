---
id: rig-inbox-2026-10-19-a-carried-stage-zero-card-asks-the-owner-to-merge-what-must-not-be-merged
project: free-llm
source: measurement (pie-js stuck-task pass, 2026-10-19)
severity: minor
depends_on: []
evidence:
  - "Inbox card `merge:components/pie-js/pie-js-32-filter-entries-recomposite-the-whole-stack-s0-make-the-check` stood in state `needs`, reason `merge_refused`, with a `merge` button (`on: true`) for 806+ minutes. The reason text says why it is refused: the stage-0 room is approved but its red test is carried to the last stage (s4), and both reach the base together. The dispatcher says the same (`approved and carried to the last stage: it is not merged on its own and gets no new room`)."
  - "So the card asks the owner for a decision that has no right answer: pressing `merge` would put a test that is red by design on `future`, and the next full-suite run of every other task would fail on it."
acceptance: "A merge card of a stage whose head is carried to a later stage (`carried_from` on a later stage, `parked.carried`...) is not in state `needs`: it is `waiting` on that later stage (with the stage's name in the reason), its `merge` action is off with the same reason, and it leaves the owner's inbox count. When the last stage merges, the card closes. A test builds the pie-js-32 shape (s0 approved, s2..s4 open) and asserts state, action and count."
---

# A carried stage-0 merge card is not the owner's to decide

## Outcome (2026-10-19, branch fix/heir-room-task, not installed)

Root cause: `panel/states.py` `task_state` answered a refused merge (`cause.gate == merge_refused_other`) as `needs / merge_refused` BEFORE it reached the `carried_ok` check, so a stage 0 whose merge was refused for being carried had a card with an enabled `merge` button. The `waiting / carried` answer already existed but was unreachable for it.

What changed: a room with `carried_ok` skips that refusal branch and is `waiting` with reason `carried_by` and the later stage's name (`stage`), read from the open task files' own `carried_from:` (`panel/stages.carriers`; the rows get `carried_from` and `carried_by` in `dash_tables`, the inbox fills them from its rows). It is no card, so there is no merge button and it is not in the owner's count; the stage closes with the last stage as before. The page text `tr_carried_by` is in both languages. Tests: `tests/test_carried_stage_zero_card_2026_10_19.py` (the pie-js-32 shape: s0 approved, s2..s4 open, plus the control without `carried_ok`).
