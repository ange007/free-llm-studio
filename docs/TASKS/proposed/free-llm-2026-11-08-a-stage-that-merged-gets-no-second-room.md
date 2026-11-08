---
id: free-llm-2026-11-08-a-stage-that-merged-gets-no-second-room
project: free-llm-studio
status: proposed
priority: P2
severity: major
source: measurement
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/dispatcher/eligibility.py, tests/test_a_merged_stage_gets_no_second_room_2026_11_08.py
check: rig/slot-test <slot> tests/test_a_merged_stage_gets_no_second_room_2026_11_08.py
evidence:
  - "2026-11-06..08 (/api/dash/rooms): efi-feature-missing-inputs-s3-tel-inputmode-mask merged twice (rooms c94ddfa8 and 7fdc242c, 226 calls); efi-a11y-combobox-label-and-focus-s9-listbox-hidden(-improvements) merged twice (4abf85be, e9b12f9e; the stage took 3 rooms, 408 calls)."
acceptance: "tests/test_a_merged_stage_gets_no_second_room_2026_11_08.py: the dispatcher opens no room for a task whose branch of any earlier attempt is already merged into the base (the merge record or the task file in done/), and says so in one line; a task re-opened by the owner after the merge is dispatched again; fails before the change and passes after it."
---

# A stage that already merged gets no second room

Two stages merged twice in two days: a second room redid work the base already had. Ask the merge record before opening a room.
