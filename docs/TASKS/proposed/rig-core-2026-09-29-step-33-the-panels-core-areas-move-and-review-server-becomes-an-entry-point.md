---
id: rig-core-2026-09-29-step-33-the-panels-core-areas-move-and-review-server-becomes-an-entry-point
project: free-llm-studio
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-32-the-panels-side-areas-move-to-rigcore-panel
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 2): rooms 42 functions 1,139 lines, tasks 38/1,302, dispatch 46/1,726 (dispatch_task 481), close 24/626
  (move_task_file_committed 144), http 5/797 (Handler 676) - touched by dispatch 19, tasks 16, http 13, rooms 12
  of 48 commits since 2026-09-22.'
acceptance: The rooms, tasks, dispatch, close and http areas live in rigcore/panel/, /usr/local/bin/review-server
  is under 60 lines, `rig/rigcore-move-check` passes for review-server, `rig/run-tests` tiers 1-3 are green with
  the parent's count, the install reports md5 parity, and after the install `rig/panel-smoke`, one panel dispatch
  and one owner decision through /api/decide pass.
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 14
triage: "2026-10-19: rooms, tasks, dispatch and close moved to rigcore/panel (d888d2a0 (archive: «review-server slim 1: panel/admission.py is roomadmission.py (its…») and neighbours: taskrows, taskclose, dispatching, rooms, roomstops, taskwrite; refactor/review-server-slim-1). review-server is still 2755 lines (class Handler from line 1852 to about 2698) against under 60. Open: http (Handler as a route table: slim map, Proposed next slices 1 and 2), the git and cache base (step 32), the crlf_only_dirt carry-over (review-server:1273-1276), and the live proofs (panel dispatch, the /api/decide pass)"
---

# Step 33: The panels core areas move and review server becomes an entry point

Part of `rig-panel-2026-09-29-the-panel-server-carries-its-whole-front-end-as-python-strings`; design `docs/research/2026-09-29-rig-core-module-design.md`.

`http` moves last. Its route table stays in one file. The host git I/O stays on the host; only the rules are shared.

## Merged from rig-core-2026-09-29-step-31-the-panel-imports-the-outcome-code-instead-of-copying-it.md (2026-10-13)

Source closed to `docs/TASKS/done/rig-core-2026-09-29-step-31-the-panel-imports-the-outcome-code-instead-of-copying-it.md` (full text preserved there).

Carry-over (verifier): the OUTCOME copy is deleted and review-server imports from rigcore.outcome. Only `crlf_only_dirt` stays local: review-server:4922-4925 still has its own `_CRLF_ALLOWLISTED_UNTRACKED` and `crlf_only_dirt`. Move `_CRLF_ALLOWLISTED_UNTRACKED` and `crlf_only_dirt` to a host-safe rigcore module as part of this step.

### Acceptance carried from the source

> review-server imports render_outcome_section, _trim_note, outcome_tool_call, OUTCOME_TOOL and OUTCOME_TOOL_SPEC from rigcore.outcome, latinize from rigcore.common.text and crlf_only_dirt from rigcore.merge.policy's pure predicate, the OUTCOME_COPY block and its drift parser are deleted (the dispatch JSON keeps outcome_tool_drift: ""), tests/test_outcome_tool_has_one_definition.py passes, and `rig/run-tests` tiers 1-3 plus `rig/panel-smoke` and one panel dispatch are green after the install.
