---
description: Find measurable problems in this project and record them as tasks with evidence
---

Find problems in the project and write them down as tasks that can then be done one at a time.

## 1. The measured part first

Find the generator and run it:

```bash
for d in . .. ../.. ; do [ -x "$d/.tools/task-forge" ] && echo "$d/.tools/task-forge" && break; done
```

Run the path it prints: `python3 <path> --path . --write --todo-days 30`

It collects only what can be proven: findings from an independent review (`file:line`), a missing or red
test suite, unticked `- [ ]` items in `PLAN*`/`OPEN_WORK`, the state of the project's memory, `TODO/FIXME`
older than N days (dated through `git blame`), and uncommitted work in the tree. The result is
`docs/TASKS/<id>.md` + `index.json`.

## 2. Then what the script cannot see

The script measures, it does not judge. Read the project yourself and add tasks in the same format for
what only reading reveals: validation missing at a boundary, data with no index under a query,
duplication of something the shared package already has, a layer where logic ended up in the wrong place,
tests missing for the most expensive path.

**The rule without which a task does not get written:** every one has **evidence** (`file:line` or a
command's output) and an **acceptance criterion** — the command that verifies it is done. "This could use
a refactor" is not evidence.

## 3. If it is about an interface — open it

Reading the code shows the intent; the page shows the consequence. Measured on 2026-08-28 in vicus: from
the controllers the tariff-change flow read as working, while on the open page it was dead (zero options
in the list, the button disabled, zero requests for tariffs) — because of three lines taking the user id
from a storage path the application does not have. Two of that day's four blockers were only findable
from a browser.

So for anything visible — a page, a tab, a form — take three readings and put **their numbers** into the
evidence:

1. **the console**: how many errors per load (not "looks fine" but "8 errors");
2. **the network**: whether the request **happened at all** — a missing request looks like an empty state
   and reads as "there is no data";
3. **the visible text**: raw placeholders (`%s`, `%d`), `undefined`, `NaN`, empty lists, disabled buttons.

A finding from the code with no run behind it is a hypothesis, and it goes into the task as a hypothesis,
not as a defect.

## 4. The format

The same one the generator uses: front matter (`id`, `project`, `source`, `severity`, `evidence`,
`acceptance`), then the heading, "what it is / what it should become", a "How to check it is done" section
and "Boundaries".

At the end, say briefly how many tasks there are and which of them are worth doing first (blocker → major
→ minor), and do not start doing them in the same pass: reconnaissance and work mix badly.
