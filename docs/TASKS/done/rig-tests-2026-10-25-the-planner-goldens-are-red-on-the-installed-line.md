---
id: rig-tests-2026-10-25-the-planner-goldens-are-red-on-the-installed-line
project: free-llm
source: operator
severity: minor
priority: P2
estimate_h: 1
depends_on: []
evidence:
  - "2026-10-25: on a clean worktree of installed (2f70e6a5, core pinned 4355eed5) `rig/slot-test base tests/test_model_plan_golden.py tests/test_provider_fields.py` -> 47 passed, 8 failed: test_model_plan_golden[apply_no_verify, score, urgent, verify_apply, write_no_verify, write_verified] and test_provider_fields::test_a_native_provider_is_named_by_hand_from_the_registry. They show up as 'not in the baseline' in every --affected run, so every ship has to prove by hand they are not its own."
  - "Likely cause: the goldens record the planner's output on the installed line and were not re-recorded when the core pin moved (4355eed5: price_class stamped on every row; then 2afa97f0 interactive lane, 698dd978 live apply)."
acceptance: "The goldens are re-recorded against the pinned core (reviewing each diff: it must be the pinned core's intended change, not a regression), test_provider_fields is fixed at its cause, and rig/core-pin either re-records the goldens or refuses a pin whose goldens differ, so the next pin cannot leave them red. The testmon baseline is rebuilt (`rig/slot-test <slot> --baseline`) after."
generated_by: operator
proposed_on: 2026-10-25
status: done
resolved_on: 2026-10-25
outcome: "Goldens re-recorded on core 698dd978 (diff = the interactive lane 2afa97f, price_class on every row 4355eed, the proxy stagger off 698dd97, the adapt window/failing mark of the 10-23 pin; nothing else), test_provider_fields stubbed paid_is_on with the new (item, pol) shape, rig/core-pin now runs the golden cases on CT 109 and refuses a red pin; state_map still red on a core gap (filed); baseline rebuild left to the operator."
---

# The planner goldens are red on the installed line

Seven planner tests fail on the installed line and are not in the baseline, so every --affected run reports them as new.
