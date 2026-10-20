---
name: ws-steps
description: 'How much work to fit into one step and why a step costs a whole context: gather the checks into
  one call instead of splitting them into small requests. Always on: its triggers never occurred in real tasks,
  and a step costs 26 seconds of model time.'
---

# ws-steps

## One call, several checks — a step costs a whole context

Every tool call resends the entire conversation to the model: measured here, about 68k input tokens per step,
35 million for one task. The cost is in the round trip, not in the command, so **group what you already know
you need to look at** into a single call with labelled sections:

    grep -rn "TariffOrder" kontrl/app | head -20; echo "=== billing config"; \
      sed -n '1,40p' kontrl/config/billing.php; echo "=== composer"; grep -n guzzle kontrl/composer.json

**One command string, sections joined by `;` or `&&`.** The terminal tool refuses several commands in one call —
«Cannot execute multiple commands at once» — so newlines between them cost a step and change nothing. A trailing
`\` continues the same command across lines when it gets long.

**Reading files is where this is ignored most.** Measured on two live runs (2026-09-06): one batched 7 of its 8
terminal calls and read no file bare; the other batched 5 of 33 and made 19 separate `file_editor view` calls.
`view` takes one path and cannot batch — so when you want several files, that is a terminal call with a loop,
not one editor call per file. A step here costs 38-42k input tokens, so five files read separately are about
160k tokens spent on nothing but round trips.

Trim each section (`head`, `sed -n`, `--max-count`) so one call cannot flood the context it just saved. The
same applies to verification — one script that runs the checks and prints a summary — and to mechanical edits
across many files, where a short python or sed script beats twenty separate calls.

**Comparing or reading a set of files is one call, not one per file.** This is the case that gets it wrong
most often. Measured on a real cleanup task: 92 terminal calls, of which 69 were single reads, 6,022,175
input tokens over 97 model calls — 62k per step. Reading seven pairs of files as fourteen `cat` calls costs
about 800k tokens more than reading them in one:

    # wrong — fourteen steps
    cat kontrl/libs/php-foundation/src/Billing/Gateways/NovaPayGateway.php
    cat libs/php-foundation/src/Billing/Gateways/NovaPayGateway.php
    …

    # right — one step
    for f in NovaPay Fondy WayForPay LiqPay PayPal Payoneer Wise; do
      echo "=== $f"; diff -u kontrl/libs/php-foundation/src/Billing/Gateways/${f}Gateway.php \
        libs/php-foundation/src/Billing/Gateways/${f}Gateway.php || true
    done

Do not batch these:

- **Writes you want reviewed.** `file_editor` per file gives a diff the user can read and undo.
- **Anything git.** Never put git commands in a script: the guard reads the command it is handed, and a script
  that hides `git add` from it is the one thing that turns a prohibition into an accident.
- **Steps that depend on the previous answer.** If you cannot say what the second command should be until you
  see the first result, that is a decision, not a batch.
- **Slow or risky runs** — migrations, installs, test suites: keep them alone so a failure is unambiguous.

**A new file needs its directory to exist.** `file_editor` writes through a temporary file in the target directory,
so creating `tests/Feature/Panel/SomeTest.php` when `Panel/` does not exist fails with `[Errno 2] No such file or
directory` naming a `.tmp` path — nothing about the missing directory. `mkdir -p` first, in the same call as the
rest of the preparation.

## Changes batch too, not only reads

A step costs the same whether you read or write. Measured on this rig: **26 seconds of model time per call**
(566 calls over six hours) and **38-42k input tokens per step** (two runs, 2026-09-06), so ten separate edits
are four minutes and about 400k tokens spent not on the work but on model -> tool -> model round trips.

When the changes are **known in advance and mechanical** — the same replacement across several files, a series
of renames, adding the same line to five configs, creating a dozen similar files — write **one script** and run
it in a single call. The script must:

* check itself before writing (the file exists, the pattern occurs exactly as many times as you expect) and stop
  if not — a silent replacement in the wrong place is worse than ten slow edits;
* print what exactly it changed, one line per file — that is your evidence in the report;
* leave a copy behind, or be reversible.

The same goes for verification: `git status`, `git diff --stat`, a few `grep`s and a test run are one shell call
with `;` between the commands, not five.

### Filter before you read, and anchor the patch on line numbers

Two rules measured on a large mechanical edit (a 13,000-line file, 968 lines to change, done in eight rounds
instead of 968 calls):

* **Do not read a file to find the lines you will change — print only those lines, with their numbers.** A
  twenty-line script that walks the file and emits `<n>|<line>` for what matches your criterion turns a 13k-line
  file into 60 lines of context. Reading the file whole and then editing costs the whole file twice.
* **Address the change by line number plus a guard, not by a long exact string.** Write a table of
  `[line, new text]`, and let the apply script refuse any line that no longer matches what you expected. An
  exact-string replacement looks safer and is not: it fails silently on look-alike characters (`'` against `ʼ`,
  `-` against `—`), and three of five such replacements missed for that reason on this same file.

Build the table as a file with `file_editor`, not inside a shell one-liner: quotes and backticks in a quoted
argument get executed by the shell, and that has already corrupted a script here. Parse the table before applying
it — a table that does not parse is one wasted call, a table applied half-way is an hour.

### When a script is the mistake instead

* when each next change depends on what the previous one showed: separate steps are exactly what is needed here,
  otherwise a wrong assumption is applied forty times instead of once;
* when there is a single edit: a script for one replacement is an extra file and an extra step;
* when you have not yet read what you are editing. Look first, then batch.

The measure is simple: **before making a third call of the same kind in a row, stop and gather the rest into one.**
