---
id: rig-review-2026-10-22-non-blocking-findings-become-improvement-tasks
project: free-llm
source: owner-request
severity: major
priority: P1
estimate_h: 6
depends_on: []
evidence:
  - "Owner, 2026-10-22: «а ти знаєш як працює codeRabbit і подібні рецензенти? Можливо й тут треба подібні перевірки? Типу як мінімум у вигляді додаткових задач на \"виправлення\"/\"покращення\" якщо це не критично?»"
  - "Today the reviewer may report only blocker/major (`rigcore/review/brief.py:25`); `review/anchors.py` drops minor/nit/style/readability findings and caps the rest (`dropped_minor`, `dropped_style`, `dropped_over_cap`) - useful observations are thrown away."
  - "CodeRabbit-like reviewers: a per-file/hunk pass with context, static analysis (linters, type checks) fed to the model, severities with only critical blocking, committable suggestions, learnings from dismissed findings."
acceptance: "(1) The reviewer returns two lists: blocking findings (blocker/major, as today, gate the merge) and improvements (minor, refactor, missing tests, style), which never block. (2) Improvements are collected per task into ONE follow-up task file in the project's docs/TASKS/proposed/ ('Покращення після <task>'), deduplicated against existing proposed tasks and earlier dismissals, linked to the parent task, with the file:line and a suggested change each. (3) The review packet carries the project's own lint/type-check output on the changed files (the commands the project already has; none invented). (4) An optional cheap per-file single-shot pass on a review-capable lane finds improvements, so the agentic reviewer spends its steps on blocking questions. (5) Improvement tasks are not dispatched automatically by default (a project setting may allow it when the queue is empty). (6) Tests; a 14-day read of how many dropped findings would have become improvement tasks."
generated_by: operator
proposed_on: 2026-10-22
status: done
resolved_on: 2026-10-22
outcome: "Acceptance 1, 2, 3, 5 (by placement) and 6 done; 4 (the per-file pass) and the idle-queue setting of 5 are follow-ups, filed as proposed tasks. A reviewer returns findings and improvements (submit_review_v3); the landing keeps the improvements by hash; a merged task gets ONE <task>-improvements task in proposed/; the packet carries the project's own validate and lint on this head. Commits ea1f8594c, 9c5bc73f3, 4db689fb6, c6038a312 and two fixes from --affected (439c05281, f79f9769f)."
---

# Non-blocking review findings become improvement tasks

The reviewer's minor findings are dropped today. Keep them: blocking findings gate the merge as now, the rest become one
improvement task per reviewed task, for the owner to promote.

## Outcome (operator, 2026-10-22)

1. **Two lists.** `submit_review_v3` (a client tool is registered globally by name, so a changed schema is a new name; v2 and v1 are still read) carries
   `findings` (blocker/major, anchored, at most five: unchanged) and `improvements` (kind: refactor, tests, style, readability, other; `where` path:line; `what` -> the exact change; at most 8).
   `brief.IMPROVEMENT_RULE` tells the reviewer they cost no call ("never spend a tool call looking for one": the packet's budget of ten calls stays for doubts); the static prompt has the same key.
   Improvements ride after the findings as `minor` items tagged with `kind` (`findings.improvement_findings`); the author, the card text and `findings.json` get only the untagged ones. ea1f8594c.
2. **One task per reviewed task, deduplicated.** `landing.land_review_round` keeps them on the task's record (`review_improvements`, by `finding_hash`, so a later round replaces an item and never repeats it) after dropping what is not about a changed
   file at a line, what the arbiter dismissed for the task (the existing `review_dismissed` memory) and what a blocking finding of the round already says. 9c5bc73f3.
   Written only once the task MERGES (a task that is abandoned, split or re-planned leaves nothing behind): `panel.improvefile` (sweep every 120 s in review-server) commits `docs/TASKS/proposed/<task>-improvements.md`
   ("Improvements after <task>", `parent:`, the file:line, kind and change of each item) through `split.commit_files` - the owner / scout / splitter commit path - dropping what an improvement task of the project already lists
   as proposed, queued or REJECTED (a rejection is a dismissal), updating the same file in place when the task lands more, adding nothing once the owner has decided. 4db689fb6.
3. **Lint and type check in the packet.** Nothing new runs: the gate already runs the project's own checkers on the changed files (`validate_code`, `lint_code` through sk-validate, which lints only with a config the project ships - eslint, phpstan, phpcs, ruff - and invents none)
   and keeps the result on the record. `packet.checks_section` puts it in the packet (the validate line, a failing validate's lines verbatim, the lint notes as file:line), says "NOT measured on this head" for a result of another head, and adds nothing when the gate measured neither.
   The gate now keeps the line a lint note names. c6038a312.
4. **Per-file pass: not built.** The agent reviewer lists improvements from what it reads anyway and the static one has the same key; a per-file completion is worth its calls only if that proves too thin. Filed with its measurement:
   `docs/TASKS/proposed/rig-review-2026-10-22-a-cheap-per-file-pass-finds-the-improvements-so-the-agent-reviewer-keeps-its-calls-for-blocking-questions.md`.
5. **Not dispatched by default.** The file is a proposal in `proposed/`, which the dispatcher never reads (it works the queue); it waits for the owner on the Proposals page, with its parent shown. The setting that lets an empty queue take them is a follow-up:
   `docs/TASKS/proposed/rig-review-2026-10-22-improvement-tasks-may-fill-an-empty-queue.md`.
6. **Tests.** `tests/test_review_improvements_2026_10_22.py` (the schema and the brief, a v1/v2/v3 call, the landing over a mixed round, an improvements-only round, an update by hash, an item outside the diff / about a dismissed place / the same as a finding, the file's text and its read-back, the dedup, the packet section, the lint line),
   `tests/tier2/test_improvement_tasks_filing.py` (real scratch repositories and the real review-server: nothing before the merge, one task once, the Proposals row with its parent, the dispatcher's task list not having it, an update in place, the rejected / proposed dedup, the owner's decision standing, a refused commit retried).
   The review tool's pinned digest is now 29343bec0aa2... (v3).

### The 14-day read (CT 109, read-only, 702 goal records, 2026-10-08 .. 2026-10-22)

- 229 landed review rounds in the window (a record keeps its last five), 77 tasks with a record touched, 69 of them reviewed, **35 merged** (all reviewed).
- What the old rules dropped, by the counts the records keep (the findings' texts are not kept): `dropped_minor` **0** (the old tool's enum was blocker|major, so a reviewer could not say it), `dropped_style` 7 over the rounds (4 over the tasks), `dropped_over_cap` 1,
  `dropped_unanchored` 57 and `dropped_out_of_scope` 5 (blocking claims, not improvements).
- So under the old reviewers 3 tasks had anything that would have become an improvement, **2 of the 35 merged ones (6%), one item each** - and that is a floor, not a forecast: nobody was asked for improvements. What the new brief yields is `review_dropped.improvements_kept` per merged task; read it after a week
  (the follow-up task above decides from it whether a per-file pass is needed).

### Not done / known edges

- A reviewer created before the install keeps `submit_review_v2`: its verdict is read, but a nudge to it names v3.
- A task with rooms in more than one project files its improvements in the room's first project.
- An improvement an author already applied in a fix round before the merge is still filed (its line may have moved); the file says "leave an item as it is when the code has moved on".
- The improvement task has an acceptance and files but no `check:`; the scout routes it like any task without one.
