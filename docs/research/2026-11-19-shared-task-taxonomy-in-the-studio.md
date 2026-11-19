# The shared task taxonomy in the studio (phases 1 and 2)

The owner approved both phases. The vocabulary is the free-llm core's (`docs/contract.md` 1d); the one place in the studio is
`rigcore/common/taxonomy.py`, the facts are `rigcore/common/projectfacts.py`. (The parity doc this was to extend,
`2026-11-18-orchestration-parity-plugin-vs-studio.md`, is not in this branch; this note stands beside the other 2026-11-18 audits.)

## The vocabulary

| field | values | who sets it |
|---|---|---|
| `kind` | research, review, plan, debug, change | the scout (same call as the plan), or the author by hand |
| `writes` | true / false | the scout; research, review and plan never write, a change always does, a debug writes unless the file says `writes: false` |
| `difficulty` | light, normal, heavy | the scout; never light for a plan, a review or a debug; heavy when more than 10 files are affected |

An author's own front-matter value is never overwritten (`set_fields(..., overwrite=False)`). A `kind:` the taxonomy does not know (a legacy
`kind: measurement` or `decision`) is left as it is and reads as `change`.

## Phase 1 - vocabulary, no change to room behaviour

* Scout (`scout.py`): `SYSTEM` asks for the three fields; `validate` checks closed enums (a refused value is a problem, so one retry as today); after
  that, defaults: kind `change`, writes true, difficulty from today's route (small light, medium normal, large heavy), each said as an assumption line.
  A field that is simply absent is defaulted quietly. The route is NOT changed by the difficulty: the model's difficulty and the route's are both
  recorded (`plan.difficulty_route`, `record()["taxonomy"]`) and a disagreement is logged once.
* Splitter: every stage gets `kind`, `writes`, `difficulty` (`taxonomy.stage_fields`): a stage of a change task is a change that writes, and so is
  stage 0; the difficulty reads the stage's own `complexity`.
* Facts: `projectfacts.project_facts(root, base, files_affected)` - `files_total`, `files_affected`, `languages` (at most 8), `test_harness`
  (`packspec.runners_of` and the node unit runner; `[]` = none), `commits_recent` (30 days), `repo_size_kb`, `has_ci`. Time-capped (`FACTS_DEADLINE_S`),
  an unreadable fact is omitted, cached per base commit. It is laid on the scout prompt as a short block and sent as `context.project` in the
  assessment request (the door ignores it in heuristic mode).
* Panel: the task page shows `Kind: ... - writes code / report only - difficulty: ...` (catalogue strings en/uk in `pages/task.html`).

## Phase 2 - read-only kinds

A task with `writes: false` is a READ-ONLY room.

* Room: the brief and every successor's task block say "change no code, write ONE report `docs/reports/<task>.md`" with the sections of its kind
  (research: Findings, Sources; review: Findings; plan: Steps, Risks, Verification; debug: Root cause, Evidence, Proposed fix). No `check:` (the scout
  drops it); the report check is built in. A read-only task is never split and needs no stage 0.
* Gate rule (`gate/readonly.py`, called from `merge.policy._gate_answer`): the room passes when its diff against the base touches only the report
  (the room's own notes in `docs/TASKS/**/<task>.md` and its plan file are the rig's bookkeeping and do not count) and the report exists with every
  section holding text. Any other changed path fails with the paths named (code `other`: the room wrote code it was told not to); a missing report or
  section is `red`; a branch that could not be read is `unmeasured`. A `done` outcome is not asked for a test run.
* Merge: unchanged. The report is a docs-only diff and merges like any task result once the gate is open and the review approved.
* Review: the reviewer is told to read the report, not code (agent brief note and the static bundle's "Read-only task" part).
* Ladder: the same ladder; `difficulty: heavy` starts the first attempt on the strong lane (`ladder.first_rung`, an explicit `lane:` still wins), the
  reason is the recorded `why`. Light and normal keep today's rules.

## What stays different from the plugin

The plugin may stop and ask the owner. The studio's scout never asks: an open point becomes an assumption (`assumptions:`), a refused or missing
taxonomy answer becomes a default plus an assumption line, and only a real contradiction blocks (`needs a person`). The report is checked by
sections, not by reading it; the reviewer does that.

## Not done

A large task's parent file does not get `kind:` (it is split; the stages carry them). The merge gate's published-answer inputs (`GATE_INPUTS`) do not
include the task's `writes` (it is read from the task file, cached on the record's `task_facts`).
