---
id: rig-tests-2026-10-11-the-suite-fails-differently-on-every-run
project: free-llm
source: operator
severity: important
depends_on: []
evidence:
  - "Slot taskdone on 109, same 38 test files (every test touching may_start/may_resume/start_conversation/
    admit_room/superseded, plus test_rigcore_layers.py), five runs of the same tree: 1 failed / 403 passed;
    23 errors; 6 errors; 22 errors; 1 failed. The parent commit (slot tdbase) gives the same picture, so no
    single change causes it."
  - "The errors are all at setup, in pytest itself: `_pytest/fixtures.py:1221 assert not self._finalizers`
    (AssertionError), hitting whole files at a time: test_stale_run_regate.py, test_stale_verdict_sweep.py,
    test_sibling_attempts.py. Each of these files passes when run alone. A fixture whose finalizer is left
    registered by an earlier file (a fixture that raises after addfinalizer, or a module/session fixture
    re-entered) is the usual cause."
  - "The single failures move around: test_rig_autodispatch_refusal_backoff.py::
    test_room_still_holds_superseded_active_attempt_when_recommended_known in one run,
    ::test_room_still_holds_active_room_with_no_recommendation_known in another. The file alone: 16 passed."
  - "tests/test_one_door_for_telegram.py::test_a_forum_group_with_the_rig_topic_known_gets_the_notice_in_that_topic
    fails on its own every time, base included: it compares against the stub chat id but gets the real one,
    so it reads the live rig config instead of the test's. It must never see a real chat id (owner rule:
    ids are never printed - this assert prints one)."
  - "The full suite cannot be finished in a slot: one agent's run stopped at test_copilot_install, a second was
    killed by the slot's 4 GB memory cap at 91%."
acceptance: "(1) The same 38-file set passes 5 runs in a row in one slot, with no setup errors; (2)
  test_one_door_for_telegram passes alone and in the set, and reads no config outside its tmp dir (a test
  that sets the live config path unreadable still passes); (3) the full suite finishes in one slot under
  its memory cap, with the peak RSS reported. Proven by rig-test-env run logs."
generated_by: operator
---

# The rig's tests fail differently on every run

Installs are checked by running the targeted tests in a 109 slot. When the same tree gives 1 failure on one
run and 23 setup errors on the next, a real regression can't be told apart from noise. That is what happened
on 2026-10-11 while checking the task-done gate (0166d40d (archive: «stop: a task done on the base branch gets no room, and rooms already…»)): the parent commit had to be run side by side to
show the failures were not new.

Three separate defects, listed under evidence:

1. **Leaking fixture finalizers.** The errors come from pytest's own setup assertion, so some earlier test
   leaves a fixture half torn down. Find it by bisecting the file order (`-p no:randomly` if present;
   otherwise run pairs in a fixed order), then fix that fixture rather than reordering files.
2. **A test that reads the live config.** test_one_door_for_telegram finds the real chat id. Isolate it the
   way the other messenger tests do, and make sure no assertion message can print a real id.
3. **Full-suite memory.** Find which test pushes the slot past 4 GB, then bound it or mark it heavy so it
   runs on its own.
