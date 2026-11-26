---
name: rig-task-writing
description: How to write a task file the rig's rooms can carry out alone - field by field (what each front-matter field means, its allowed values, where to get the data), what the body must name, the id per project, where the file goes and how to submit it (rig-ops task_propose, checked by the one readiness check). Use whenever you are about to file, write or edit a task, a proposal or an improvement for the rig - the operator, its subagents, the reviewers and the rooms.
---

# Writing a task a weaker model can carry out alone

A task is written by a strong model and carried out by a weaker, free one, in a room that sees the project's tree and nothing
else: not your chat, not the review you read, not your screenshots. The room does what the file says. So the file must say where,
what, and how to know it is done. One check at the door of the queue decides whether it does (`rigcore.common.taskready`);
this skill is how to pass it on the first try. It does not repeat the check's rules: ask the check, it answers in sentences.

## How to submit: never write the file by hand

1. Draft the fields (below).
2. `rig-ops task_propose(project, fields, dry_run=True)`: nothing is written; the answer is `ready` and a list of findings, each a
   code, the named detail and a sentence (`message`) that says what to change. Fix what it names and ask again.
3. `rig-ops task_propose(project, fields)`: the panel commits the file into the project's `docs/TASKS/proposed/` in its
   canonical tree, as the owner's commit path does. The answer carries the id and the path.
4. Later: `rig-ops task_check(project, task_id)` says again what the queue would say. The owner moves a proposal to the queue on
   the Proposals page; the same check runs there, so a task that passed here passes there.

A note (a finding with `note: true`) never refuses; it tells you something the dispatcher will do about the task.

While the rig-ops server is not connected: `POST /api/dash/add-task` on the panel with the same fields and `"strict": true`
(`rig/mcp/README.md` shows the request), or the "add a task" form on the panel's tasks page. Do not write the file and commit it
yourself: the door is the first place the check runs, and a file written around it is found out only when a room fails on it. A file you
do commit by hand (a worktree commit, because the door cannot write on the rig's own detached tree) is still checked, offline, by
`tests/test_proposed_tasks_are_ready_2026_11_26.py`: it runs the same `taskready` over `docs/TASKS/proposed/*.md`, and a file that is not
ready fails it unless `tests/proposed-tasks-not-ready.json` already lists it (that baseline only shrinks). Run `task_propose(..., dry_run=True)` first:
it checks the same, also where a write could not land.

`check` is the project's plain test command on ONE test file (`python3 -m <runner> tests/<file>.py` for a python project), nothing that selects
or reorders tests (`-k`, `-m`, `-p`). The planner (`rigcore.common.checkplan`) drops the flags that only change the output or stop at the first
failure (`-q`, `-x`, `-v`, `--tb=...`): the runner sets its own. Until 2026-11-26 the module form was refused as "no runner" in any form (only the
bare runner name was known), so an older hand-committed file may still be listed in the baseline as not measurable.

File a task the same turn you find the problem, whether or not you fix it yourself; chat is lost, the file is not.

## The fields, one by one

Front matter is YAML at the top of `docs/TASKS/proposed/<id>.md`; `task_propose` writes it from `fields`.

| field | what it is | where you get it |
|---|---|---|
| `id` | the file name without `.md` | see "The id" below; leave it out and the panel makes one from the project's numbering and the title |
| `project` | which tree the task is worked in: the path under the projects root (`kontrl`, `components/pie-js`, `free-llm`) | the `project` argument; the names are in `rig-ops tasks()` and are the folders under `~/Domains` |
| `source` | what made you write it: `measurement` (you ran something and read numbers), `review` (you read code or a diff), `analysis`, `owner-report`, `agent` | your own situation; do not claim a stronger source than you had |
| `severity` | the one rank the dispatcher sorts by: `critical`, `major`, `moderate`, `minor` | judge by cost of leaving it: critical = something is down or loses data now; major = a real, repeated cost with a known fix; moderate = worth doing, nobody is blocked; minor = polish |
| `priority` | an optional label (`P1`..`P3`) a reader may like; it ranks nothing | optional, usually leave it out |
| `depends_on` | ids of tasks that must be done first; each must exist | `ls docs/TASKS docs/TASKS/proposed` in the project; a task that cannot start before another says so here, not in prose |
| `parent` | the task this one improves or follows up | the id of that task |
| `evidence` | a list of facts that are true now, each a string | see "Evidence" below |
| `acceptance` | ONE sentence a script could check | see "Acceptance" below |
| `estimate_h` | hours one room needs for the whole task, reading and tests included | see "Size" below |
| `files` | the source files the change touches (comma-separated, project-relative) | `grep`/`git grep` for the symbol you name; the scout sizes and routes the task from this list |
| `check` | the one command that fails before the change and passes after it | the project's own test command from its handbook, run on the one test you name; optional when the acceptance already names the test. Name a NEW test file here (list it in `files`): a test file that already exists passes on the base before any work, and the dispatcher holds such a task. The file must sit where the project's runner collects tests (its config's `include`), or it never runs |
| `check_expect` | `red` only: the check names an existing test that fails on the base NOW, and the task is to make it pass | run the check on the base first and paste its red line into the evidence; leave the field out otherwise |
| `generated_by` | who wrote it; the tool sets it to `agent` | never `owner` unless the owner dictated the words: the triage never rejects an owner's task without asking |
| `proposed_on` | the date | the tool sets it |

Fields not in this table are not written; a task blocked on something outside the repository says so in the body, in words.

### Evidence

Evidence is what makes the task true, and what the room can open. Each item is a fact plus where to see it:

- a file in the project, as `path:line` or `path`, relative to the project root: `app/Http/Controllers/PushController.php:48`;
- a commit by its sha, when the fact is in history;
- the numbers of a run, pasted as text with the date and the command that gave them (a count, a duration, an error line);
- a screenshot or a log is evidence only once it is a file inside the project (commit it under `docs/TASKS/evidence/<id>/` before
  you propose, then cite that path); otherwise describe what it shows in words, with the numbers.

Do not write "see the review", a path on your machine or on a host, or a path into another repository: the room cannot open them.
Say what they said.

### Acceptance

One sentence that names the check: the test file and the test's name (or a spec), and what it must show, or the exact command
from the project's handbook with the test it runs. Say it fails before the change and passes after, and that the rest of that
test file stays green. If no test exists yet, the first thing the task asks for is the test (and its path), and the acceptance
names it.

Not acceptance: "works", "is clean", "is faster", a feeling, "the owner is happy". A decision for the owner is not a task for a room:
write it as a question in the body and leave the task in the proposals.

### Size

A room is a free model working alone for a few hours at most; a task that needs more fails, burns tokens and gets split by the scout
anyway. Estimate in hours of that room's work, honestly. If your estimate is large, split it yourself: one task per independently
mergeable step, each with its own check, linked with `depends_on`. The check tells you the limit in its message and treats a large
estimate as a note, not a refusal: the dispatcher plans before it opens a room. A mid-size task - above the limit up to 12 hours, or 4 to
6 named source files, and nothing else that calls it large - is not cut first: it gets one whole room on the strong lane, and is cut only
when that room's ladder ends (2026-11-20). The rig cuts a task once; it never cuts a stage again, so a stage you write by hand must be small
enough for one room.

## The body

Below the front matter: `# Title` (one line, what changes, not "fix X"), then short paragraphs and lists:

1. **Why**: the problem in two sentences, with the evidence referred to by number.
2. **What changes**: the files and the functions, in the order to touch them. A weaker model follows a list of files better than a goal.
3. **How to verify**: the exact command, with the test name, and the result that means done.
4. **Out of scope**: what the room must not touch (other modules, formatting, a refactor it will be tempted by).
5. Anything the room must not guess: a choice already made, a name to use, a limit.

Write in the language the project's other tasks use; keep one problem per task.

## The id

Look at the project's own ids first (`ls docs/TASKS docs/TASKS/proposed docs/TASKS/done`) and follow them:

- application projects: `<prefix>-<n>-<the-problem-as-a-slug>`, the prefix being the project's (`kontrl-`, `vicus-`, `pie-js-`, `efi-` for
  vue-edit-form-inputs, `vbb-` for vue-block-builder, `pf-`, `foundation-`); some add an area (`kontrl-api-40-...`). Take the next number;
  the panel does this itself when you give no `id`;
- the rig itself (`project: free-llm`): `rig-<area>-<YYYY-MM-DD>-<the-problem-as-a-sentence>`; the areas are the ones already in use
  in `docs/TASKS`; pass the id in `fields.id`, the panel cannot make a date-shaped one;
- a stage of a split task: the scout names it (`<parent>-s1-...`); do not.

An id is never reused: the door refuses one that exists anywhere in the project.

## A good one and a bad one

A task a weaker model can carry out alone (the check passes it):

```good-task
---
id: kontrl-api-41-push-token-endpoint-rejects-an-empty-token
project: kontrl
source: measurement
severity: moderate
depends_on: []
evidence:
  - "app/Http/Controllers/PushController.php:48 stores the request's token without looking at its length"
  - "a POST to the push-token endpoint with token \"\" answers 200 and adds a row (live run 2026-10-20: 3 empty rows in push_tokens)"
acceptance: "tests/Feature/PushTokenTest.php::test_an_empty_token_is_refused fails before the change and passes after it, and the rest of PushTokenTest stays green."
generated_by: agent
proposed_on: 2026-10-23
estimate_h: 2
files: app/Http/Controllers/PushController.php, tests/Feature/PushTokenTest.php
---

# A push-token request with an empty token is refused

The endpoint accepts `token: ""` and stores it (evidence 2), so the sender later tries to push to nobody.

## What changes

1. `tests/Feature/PushTokenTest.php`: add `test_an_empty_token_is_refused` (POST with an empty token, expect 422 and no new row).
2. `app/Http/Controllers/PushController.php`: validate the token as required and non-empty before it is stored.

## How to verify

Run the project's test command on `PushTokenTest`: the new test fails first, passes after the change, the others stay green.

## Out of scope

Other endpoints of the controller, the response format, the table's schema.
```

A task a room cannot carry out (the check refuses it, and says why, line by line):

```bad-task
---
id: fix-push
project: kontrl
severity: very-high
evidence:
  - "see the review"
  - "/home/me/shots/push-after.png"
acceptance: "push works"
estimate_h: 20
---

# Fix push

Make push work properly everywhere and clean up the notification code.
```

What is wrong with it: the evidence points at something the room cannot open (a sentence about a review, a file on someone's
machine); the acceptance names no check; no file is named; "properly everywhere" and "clean up" have no end; twenty hours is not
one room's work. The check answers with three lines for it (the file on someone's machine, no named check, the size); the rest a
reader or the door turns back: "see the review" is no evidence, the id has no project prefix, `very-high` is not a severity (the panel maps a few common words such as `high`; write
the real one), and there is no list of files or steps to follow.

## Before you submit

- Could a model that has never seen this project, with only the tree, start from the first line of "What changes"?
- Is every path in the evidence real, and relative to the project root?
- Does the acceptance name a test, and does the body say how to run it?
- Is it one problem, small enough for one room, and is what must not be touched said?
