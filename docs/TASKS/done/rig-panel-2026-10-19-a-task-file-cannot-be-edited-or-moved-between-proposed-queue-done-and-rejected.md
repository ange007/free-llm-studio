---
id: rig-panel-2026-10-19-a-task-file-cannot-be-edited-or-moved-between-proposed-queue-done-and-rejected
project: free-llm
source: owner
severity: moderate
evidence:
  - "The owner, 2026-10-19: edit a task in the panel (title, goal, acceptance, priority, depends_on) and move it between proposed / queue / done / rejected. Today the panel writes a task file in three ways only: `taskwrite.add_task_write` (a new file), `taskfile.edit` (an assumption, a note, `whole`, `clear`) and `taskclose.move_task_file_committed` (queue -> done)."
  - "Where a task lives, measured: `docs/TASKS/<id>.md` (queue, what the dispatcher reads), `docs/TASKS/proposed/` (nobody reads it), `docs/TASKS/done/` (closed; a `done/` file satisfies a dependent's `depends_on`), and `docs/TASKS/rejected/` (the rig repo's own triage folder, 72 files, read by `backlog-gen` and the overseer; a file in `done/` with `status: rejected` is the rig-proposals skill's older form)."
  - "A file the owner edits by hand lifts the dispatcher's version-bound parks (`editsig.observe` sees a brief hash no rig writer registered), so the panel's edit goes through the same writer as the scout's (`split.commit_files`) without registering it: an owner edit is the lever the caps document."
acceptance: "From a task row or the task page the owner edits title, text under the title, acceptance, priority (`severity`) and `depends_on`, and moves the task between the four places; each change is ONE commit by `owner` in the project's own tree (never pushed), front-matter fields are replaced in place with the same key order, boxes and sections under the title survive, a rejection needs a reason, a move into the queue needs an acceptance and a known severity, `depends_on` names existing tasks without a loop, a file with uncommitted edits is refused by name, and every changing request answers 409 `working` while a room works the task. Proven by `tests/tier2/test_panel_controls_api.py` (the edit, the five moves, the refusals, the working refusal, the log without the text) and `tests/test_panel_project_task_controls_2026_10_19.py` (the text edits keep the shape)."
generated_by: owner
proposed_on: 2026-10-19
---

# Edit a task file in the panel

`rigcore.panel.taskedit` (`read_form`, `apply`), `GET/POST /api/dash/task-edit`, the form in `taskctl.js`. `rigcore.split.commit_files` gained an `author` so the commit is `owner <owner@panel>`, the identity `add-task` already uses.

## Out of scope
- Renaming a task (its id is its file name and every `depends_on`, `parent` and branch refers to it).
- Moving a parent's stages together with it.
