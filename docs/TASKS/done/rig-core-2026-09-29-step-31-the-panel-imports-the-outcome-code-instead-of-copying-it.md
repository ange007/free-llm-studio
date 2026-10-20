---
id: rig-core-2026-09-29-step-31-the-panel-imports-the-outcome-code-instead-of-copying-it
project: free-llm
source: measurement
severity: important
depends_on:
- rig-core-2026-09-29-step-05-the-merge-itself-and-the-outcome-tool-move-out
- rig-core-2026-09-29-step-30-panel-pages-become-files
evidence:
- 'bridge.py and review-server share 10 function names: 5 identical in code (render_outcome_section, _trim_note,
  crlf_only_dirt, latinize, outcome_tool_call), 5 diverged (branch_state 12/67 lines, cached, known_projects, starting_instruction,
  tag_fit).'
- review-server carries the OUTCOME_TOOL_SPEC block verbatim (~80 lines, OUTCOME_COPY_END) because the container
  could not import from the host; outcome_tool_drift() exists only to notice the copies diverging.
acceptance: 'review-server imports render_outcome_section, _trim_note, outcome_tool_call, OUTCOME_TOOL and OUTCOME_TOOL_SPEC
  from rigcore.outcome, latinize from rigcore.common.text and crlf_only_dirt from rigcore.merge.policy''s pure predicate,
  the OUTCOME_COPY block and its drift parser are deleted (the dispatch JSON keeps outcome_tool_drift: ""), tests/test_outcome_tool_has_one_definition.py
  passes, and `rig/run-tests` tiers 1-3 plus `rig/panel-smoke` and one panel dispatch are green after the install.'
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 31: The panel imports the outcome code instead of copying it

Part of `rig-panel-2026-09-29-the-panel-server-carries-its-whole-front-end-as-python-strings`; design `docs/research/2026-09-29-rig-core-module-design.md`.

This removes the duplicate `render_outcome_section` that the umbrella task names. The five diverged
pairs are reconciled afterwards, one fix per commit, each with a test. They are not part of this step.

## Status 2026-09-30 (mostly done, one item deliberately deferred)

review-server now imports `render_outcome_section`, `outcome_tool_call`, `OUTCOME_TOOL`,
`OUTCOME_TOOL_NAMES`, `OUTCOME_TOOL_SPEC`, `OUTCOME_STATES` and `OUTCOME_MARKER` from `rigcore.outcome`,
and `_trim_note`/`latinize` from `rigcore.common.text` (where step 05 actually placed `_trim_note`,
not `rigcore.outcome` itself as this file's own acceptance line assumed - `rigcore.outcome` reads it
from there internally too). The whole `OUTCOME_COPY` block - the verbatim `OUTCOME_TOOL*` copy,
`BRIDGE_SRC`, `OUTCOME_COPY_END`, `_outcome_decls()` and `outcome_tool_drift()` itself - is deleted;
the dispatch JSON keeps its `outcome_tool_drift` key as a constant `""` so `/api/dash/...` callers see
no shape change. `tests/test_outcome_tool_has_one_definition.py` (new, 5 tests) shown failing against
the pre-fix code for the right reason (object identity, `hasattr`, and a literal-text check on the
deleted names) and passing after.

**Deliberately NOT done: `crlf_only_dirt` still stays as review-server's own local copy, not imported
from `rigcore.merge.policy`.** Measured before writing any code: `rigcore.merge.policy` is not in
`rigcore.__init__.HOST_SAFE` (`frozenset({"common", "findings", "outcome", "infra_fault", "panel"})`),
and its own `crlf_only_dirt()` (policy.py:371, both branches) still reads
`_legacy._CRLF_ALLOWLISTED_UNTRACKED` - `_CRLF_ALLOWLISTED_UNTRACKED` has not itself moved out of
bridge.py yet (grepped: it exists nowhere else). `rigcore._legacy.__getattr__` raises `AttributeError`
outright when `_legacy.bind()` has never run in the calling process - and review-server's own process
never runs bridge.py, so it never calls that bind. Importing `crlf_only_dirt` as the acceptance names
it would not be a pure move: it would turn `project_dirty_check()` - a real merge-safety gate,
called before letting a CRLF-only-dirty tree past a merge - into one that throws on the first real
untracked file it sees, live. Left as review-server's own copy (unchanged, still the byte-identical
twin the design's own evidence measured) until `_CRLF_ALLOWLISTED_UNTRACKED` itself moves to a
HOST_SAFE location, or `rigcore.merge.policy` loses this particular `_legacy` reference - whichever
the bridge-track split does first; a note for that step, not fixed here since it is out of this
step's ownership (bridge.py/`rigcore.merge.*` belong to the parallel agent).

Proof: `rig/run-tests` tiers 1-3 on Linux (109, a real git clone) - 1318 passed/4 skipped tier 1
pytest (parent's 1313 + this step's 5 new tests), 28 node --test, 32 tier 2, 50 passed/2 skipped tier
3. Live on 109: parity checked before install; installed via temp file + os.replace keeping mode
(0755) + `systemctl restart review-server`; live md5 now `07c98e07...`; `journalctl -u review-server`
free of Traceback; `rig/panel-smoke` against the live panel: 0 findings; page snapshots (/, /tasks,
/dash, /providers, /settings) byte-identical before and after. review-server: 10249 -> 10098 lines
(net -151: the OUTCOME_COPY block, the duplicate render_outcome_section/_trim_note/latinize, and
CYR, replaced by a ~20-line import block and short comments).

This file stays in `proposed/`, not `done/`, because its own acceptance line names `crlf_only_dirt`
and that one item is not done, for the measured reason above - not an oversight.

## Closed 2026-10-13 (triage): done

Evidence: Its status section: the OUTCOME copy is deleted, review-server imports from rigcore.outcome. Only `crlf_only_dirt` stays local (needs `_CRLF_ALLOWLISTED_UNTRACKED` moved to a host-safe module). Close it, and carry the leftover into step 33.

The one leftover (`crlf_only_dirt`) is carried into rig-core-2026-09-29-step-33-the-panels-core-areas-move-and-review-server-becomes-an-entry-point.
