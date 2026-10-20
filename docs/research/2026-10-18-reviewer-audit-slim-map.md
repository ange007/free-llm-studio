# reviewer.py and room-outcome-audit slim map (2026-10-18)

Two files were the largest left that held logic nobody could read in one sitting: `rigcore/review/reviewer.py` (1,901 lines, listed in
`UNNORMALISED` of `tests/test_rigcore_layout.py` because its ~120 blank lines would have crossed the 2,000-line hard limit) and the CT 109 host
script `devtools-stacks/host-scripts/room-outcome-audit` (1,964 lines). Branch `refactor/reviewer-audit-slim`, from `installed`.
Behaviour is identical in both: defs are cut verbatim by an `ast`-driven script (kept out of the repo, `.scratch/`), only a reference to a def that
changed module is rewritten (`name` -> `_alias.name`), so a stub set on the owning module still reaches every caller.

## reviewer.py

Measured with `ast` on CT 109: about 60 top-level defs and constants, three of them over 150 lines (`land_review_round` 295, `start_reviewer` 189,
`auto_fix_round` 98). Every def has a reader (checked by a word count over `devtools-stacks`, `tests`, `rig`); nothing was dead but the unread `import io`.

| module | lines | holds |
|---|---|---|
| `review/start.py` | 398 | the door and its refusals: `start_reviewer`, `review_refused`, `reviewers_of`, `pending_reviewer`, `drop_review_if_subject_over`, `retry_void_round`, `task_scope`, `is_main_tree`, `reviewer_alive` |
| `review/verdict.py` | 233 | the tool call and reading it: `REVIEW_TOOL_SPEC` (byte-identical, `test_rigcore_review_canary`), `reviewer_verdict`, `review_tool_call`, `verdict_nudge_once`, `publish_findings` |
| `review/watch.py` | 189 | live reviewers: `follow_reviewers` and its card, `reviewer_stuck`, `live_reviewer_conversations`, `is_reviewer`, `retire_reviewer` |
| `review/watchdog.py` | 100 | `reviewer_watchdog` (needs `start`, `watch`, `verdict`) |
| `review/claim.py` | 142 | a room's own outcome claim: `capture_outcome`, `say_outcome`, `reject_done_over_bad_run`, `quote_problem_of`, `OUTCOME_MARKS` |
| `review/fixround.py` | 341 | the text and record of a fix round: `auto_fix_round`, `review_fix_note`, `fix_round_objective`, `settle_fix_round`, `findings_task`, `review_minors` |
| `review/redgate.py` | 188 | red-gate rounds: `red_gate_fix_round`, the repeat identity (`red_gate_signature`), the block and its lift |
| `review/escalate.py` | 120 | `escalate_implementer`, `escalation_lane`, `preview_build_failed` |
| `review/landing.py` | 475 | `land_review_round`, `land_reviewer_verdict`, `collect_reviewer_verdicts`, `drop_stale_approval`, `review_diff` |

`reviewer.py` is deleted; nothing stands in for it. Callers name the owning module (`decide`, `telegram/*`, `supervise/stall`, `review/sweeps`,
`goal-watch.py`), bridge.py star-imports the nine (one line became nine), `moves.json` points its 37 reviewer entries at the new owners.
Three private helpers that two modules now share are public: `_has_place` -> `fixround.has_place`, `_round_entry` -> `fixround.round_entry`,
`_nudge_has_place` -> `verdict.nudge_has_place`.

One import cycle is left on purpose: `start` <-> `landing` (a static review lands inside `start_reviewer`; a void round restarts a reviewer from
`landing`). Each reaches the other only inside functions. `land_review_round` (295 lines) is one function still: its filter, arbiter and bookkeeping
share about forty locals, and cutting it would change text, not just place.

## room-outcome-audit

1,964 lines: the mark-store, notice and HTTP helpers, a 280-line `main()` with two self-contained blocks in it, six recovery passes, a one-time migration.
Now `rigcore/audit/` (layer 12, HOST_SAFE, its own namespace in the defined-once test) and a 150-line script (docstring, bootstrap, `main`, CLI).

| module | lines | holds |
|---|---|---|
| `config` | 50 | addresses, paths, windows (env read at import) |
| `deps` | 31 | the optional imports and their "did not import" fallbacks (`_records`, the cause modules) |
| `notices` | 76 | `say`, `tell` (rig-notify), `record_failures` |
| `store` | 141 | the mark store: `load_known`, `save` (merge under lock), `mark`, `note_judged`, `drop_mark` |
| `canvasapi` | 184 | canvas/panel calls: `call`, `delete_room`, `fetch_room`, `settled`, `room_error_event`, `error_classification` |
| `taskfacts` | 242 | branch and task-file facts, three-valued: `task_branch_empty`, `branch_touched_task_file`, `find_project_for_task` |
| `judge` | 203 | `judge_room`, `note_verdict`, `revisit_marks`, `keep_the_clock` |
| `question` | 52 | `answer_once` |
| `resume` | 126 | `resume_transient` |
| `hold` | 287 | `hold_stranded_lane` |
| `stranded` | 212 | `replace_stranded`, `report_stranded_reviewers`, `report_rooms_without_test_tools` |
| `keys` | 132 | `drop_room_key`, `sweep_room_keys` (cut out of `main`) |
| `finished` | 146 | `audit_finished_rooms` (the loop cut out of `main`) |
| `migrate` | 169 | `--migrate-causes` |

The seam: the script star-imports every module and calls `rigcore.common.forward.install(__name__, modules)`, which swaps its class so that
`setattr(script, name, value)` also writes into the module that lists `name` in `__all__`. Without it a test's `m.call = stub` changed a copy and
`replace_stranded` kept calling the real `call`. Config constants are read as `_config.STATE` at call time, never copied, so `m.STATE = path` works.

Dead and removed: `usable` in `main` and in `hold_stranded_lane` (assigned, never read), the `import filestore` fallback (the next line imports from
`rigcore.common`, so it could not run). Renamed: the audit's `last_error_event` -> `room_error_event` (`rigcore.common.lastevent` owns the name).
Not moved on purpose: `sys.path.insert(0, "/usr/local/lib/free-llm")` stays in the script, placed after the first rigcore import and before `keys`
(which imports the host library `room_keys` by name): the order decides which `room_keys` a test run reads.

## Proof

- tests pinned to the old module follow it (28 files; aliases renamed, a few `setattr` targets moved to the module whose caller they feed);
  `test_rigcore_layout` no longer lists `reviewer.py`; the Cyrillic ratchets follow the lines (`verdict.py` 1, `audit/stranded.py` 1,
  model-text `escalate_implementer` 3).
- `room-outcome-audit --migrate-causes` (dry run) prints the same output from the baseline tree and this one, run on CT 109.
- `/root/suite.sh`, compared with `/root/suite-rac.out` by `comm -13`: see the report that came with the branch.
- A pass over the new modules with `pyflakes`: no undefined name, no unused import.

## Deploy

rigcore release first (`rig-core/install`: it carries the nine `review/*` modules, `audit/*`, `common/forward.py`, `bridge.py`, `goal-watch.py`,
`moves.json`), then the script `room-outcome-audit` to `/usr/local/bin`. The other order breaks the next timer run once (the new script imports
`rigcore.audit`). Because `audit` is HOST_SAFE, an install that changes it also restarts review-server; it does not need to.

## Not done

- `land_review_round` (295 lines) and `start_reviewer` (189) are still single functions.
- `rig-core/install` could treat `audit` like `panel` (no restart of the container or review-server for a change in it).
- Other host scripts that carry their logic (`rig-autodispatch`, `canvas-lane-follow`) can use `common.forward` the same way.
