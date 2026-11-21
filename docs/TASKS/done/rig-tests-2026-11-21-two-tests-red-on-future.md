---
id: rig-tests-2026-11-21-two-tests-red-on-future
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "Both red tests had a different wrong side. The thread list: the bridge starts topic_loop on purpose since d2f2d68c, so the test now expects it. The condense check: a regression of summarycheck - b906fc09 reworded RUN_THEM (Run them yourself -> Run these exact calls yourself) and the GREEN_RULE ending, which were copied as DONE WHEN end markers, so the check fact took in the rule sentences; _DONE_END now also ends at an indented line that starts with a capital (a rule line; a call line starts with its lower-case name), so a later rewording cannot do it again. summarycheck stays stdlib-only. Both tests plus every test of summarycheck/condense: 325 passed on CT 109."
source: measurement
severity: minor
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 1
files: tests/test_auto_merge_does_not_hold_the_events_loop.py, tests/test_condense_summary_check.py
evidence:
  - "rig/slot-test on origin/future f53d46e4 (2026-11-21): tests/test_auto_merge_does_not_hold_the_events_loop.py::test_the_events_loop_does_not_run_the_merge_pass_and_its_own_thread_does fails - 'At index 2 diff: <function topic_loop> != <function serve_forever>; Left contains one more item'. The bridge starts a topic_loop thread since d2f2d68c (topics: the topic passes run in their own bridge thread); the test still lists the old threads."
  - "Same run: tests/test_condense_summary_check.py::test_the_facts_are_read_from_the_task_block_the_rig_wrote fails at line 31 - assert facts['check'].count('\\n') <= 2 (got 3); the check text now starts 'DONE WHEN: these calls are green:' followed by the run_unit_spec line(s) and a blocked-state sentence. Not determined which commit changed the brief's check block, nor whether the condense facts reader or the test is the one to change."
  - "Both fail identically on a tree with the 2026-11-21 fixes applied, so they are not caused by those."
acceptance: "Both tests pass on CT 109 (rig/slot-test <slot> tests/test_auto_merge_does_not_hold_the_events_loop.py tests/test_condense_summary_check.py). For the first, the expected thread list names topic_loop (and still proves the events loop does not run the merge pass). For the second, the room's notes say whether the extra line is a regression of the condense facts reader (then the reader is fixed and the bound stays) or a deliberate change of the brief (then the test's bound follows it, with the reason in the test)."
---

# Two tests are red on future

Two tests fail on `origin/future` (f53d46e4) in the 2026-11-21 full run, both because the code moved and the test did not, or the reverse:

- the bridge's thread list gained `topic_loop` (d2f2d68c), which the events-loop test does not expect;
- the condense facts reader returns a three-line check block where the test allows two.

## How to check it is done

`rig/slot-test <slot> tests/test_auto_merge_does_not_hold_the_events_loop.py tests/test_condense_summary_check.py` passes.

## Boundaries

No change to the bridge's threads or to the brief's wording only to make a test pass; decide which side is wrong first.
