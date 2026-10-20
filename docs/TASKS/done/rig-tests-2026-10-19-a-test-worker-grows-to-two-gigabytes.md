---
id: rig-tests-2026-10-19-a-test-worker-grows-to-two-gigabytes
project: free-llm
source: operator-audit
severity: major
priority: P1
estimate_h: 3
depends_on: []
evidence:
  - "2026-10-19, CT 109 (fast-test-slots work): a plain `pytest -n 3` full run needs about 4.2 GB, with xdist workers of 1 to 2.2 GB each. Inside the
    5 GB test cap (/sys/fs/cgroup/lxc/109/ns/.lxc, memory.high 4.5-4.8 GB) it stalls at memory.high and times out; three runs in a row did.
    `rig/slot-test --full` now runs in chunks of 150 modules (399 s) to fit, which hides any failure that needs modules from two chunks in one worker."
  - "Collecting the whole tree costs about 2 GB per worker, so testmon's baseline is also built in chunks of about 100 modules."
  - "Known contributors to check: conftest and many tests exec-load whole scripts (bridge.py, review-server, rig-ship, host scripts) with
    SourceFileLoader into fresh module objects per test module, so each load keeps its own copy of every global; tests drop and re-import rigcore
    (`sys.modules` pops), so old module graphs may stay reachable; golden/fixture data held at module level."
acceptance: "(1) Measure the per-worker peak RSS of a full run and the top 10 test modules by retained memory (tracemalloc snapshot per module, or RSS
  after each module with -n 0 on a slice). (2) Fix the main causes (cache exec-loaded scripts per path in conftest, free module graphs after a
  module, no module-level big fixtures) until a monolithic `pytest -n 3` full run peaks under 3 GB on CT 109. (3) `rig/slot-test --full` goes back to
  one run (chunks only as a fallback). (4) A test that fails if one worker's RSS after the full collection exceeds a set bound."
generated_by: operator-audit
proposed_on: 2026-10-19
triage: "fixed on fix/test-suite-health (atexit callbacks kept every rigcore generation alive; monolithic -n 3 peaks at 415 MB per worker); waits for the merge and rig-ship of rig/pt.py (2026-10-19)"
---

# A test worker grows to two gigabytes

The rig's own suite no longer fits in memory as one run. Each pytest worker grows to 1-2.2 GB, so three of them fill CT 109's whole test
allowance and the suite has to be split into chunks.

## Outcome on branch fix/test-suite-health (2026-10-19)

Measured on CT 109 with `tests/suitehealth.py` (`--mem-report`, `-n 0` on slices of 110 modules, garbage collected before each reading):
one process over 110 modules grew from 60 MB to **1.15 GB** (about 10 MB per test module, 7473 dead module objects after 30 modules). Top
holders by modules (RSS added): test_review_that_converges +179 MB, test_stage_check_gate +118, test_review_calibration_2026_10_06 +118,
test_a_transient_preview_refusal_is_retried_with_backoff +112, test_reviewer_independence +99, test_one_door_for_telegram +97 - every module
that loads `bridge.py` or `review-server`, because each load imports a fresh `rigcore` generation (~65 modules).

Cause: `rigcore.common.dispatchnudge` calls `atexit.register(_drain)` at import. `atexit` keeps its callbacks in C, where the garbage collector
does not see them, and a function holds its module's namespace, so every `rigcore` the conftest purged (once per bridge load) and every module
a test dropped from `sys.modules` stayed alive to the end of the run. `--mem-orphans` counted them (`gc.get_objects()` finds modules that
`sys.modules` no longer holds): 3923 after 20 modules, 114 after the fix (the one collection-time generation test modules hold).

Fixes (tests/conftest.py): `atexit.register` is wrapped once to remember the callbacks of `rigcore`/`modelplan` modules and of fresh
`<name>_test_<n>` ones, and `_forget_atexit` unregisters them when `_purge_rigcore`, `_purge_modelplan` or the per-test fixture drops their
module; the per-test fixture now also drops the `<name>_test_<n>` modules a test registered itself (176 stayed). The same slices now peak at
**243 MB** (before: 1.15 GB).

Monolithic `pytest -n 3` over the 7243 tests of tests/ (not tier2/3), one process, 278 s: worker peaks **312, 273 and 415 MB** (they were
1-2.2 GB); the whole 5 GB cap of CT 109 peaked at 2.4 GB including the host's own services (about 4.2 GB for the run before, per the evidence
above). Collecting the whole tree costs ~150 MB per worker without testmon (the 2 GB figure is the testmon run, not re-measured).

- (1) done: `--mem-report` and the table above. (2) done. (3) `rig/pt.py` `run_full`: one process per directory, chunks of 150 as the
  fallback (killed, or not over in 60% of the time) and with `RIG_TEST_CHUNKED=1`; the baseline stays chunked (testmon workers not
  re-measured). Not live until `rig/pt.py` is installed as `/root/pt.py` on CT 109. (4) `tests/test_the_suite_stays_small_to_collect.py`
  (a subprocess collection of the tree, bound 300 MB), and `--worker-rss-limit-mb` for a run (the full run passes 1000).

## Closed 2026-10-19

On `installed` (6ca70dc2 (archive: «tests: one worker no longer grows to 2 GB, and the order-dependent…»), merged 852cf6ea (archive: «Merge branch 'fix/test-suite-health' into ship/atomic»), 2026-10-19). (1) measurement: `tests/suitehealth.py --mem-report` and the table above; (2) fixed (atexit callbacks kept every rigcore generation alive; monolithic `-n 3` workers peaked at 312, 273 and 415 MB, the
whole 5 GB cap at 2.4 GB); (3) `rig/pt.py` `run_full` is one run per directory with chunks as the fallback, and `/root/pt.py` on CT 109 has the md5 of rig/pt.py (e833b82e, read 2026-10-19), so it is live; (4) tests/test_the_suite_stays_small_to_collect.py
and `--worker-rss-limit-mb`. Not re-run on the installed line since the merge: a `rig/slot-test <slot> --full` (operator, once per install batch) is the next proof that one monolithic run still fits.
