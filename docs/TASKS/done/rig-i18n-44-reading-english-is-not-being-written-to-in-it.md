---
id: rig-i18n-44-reading-english-is-not-being-written-to-in-it
project: free-llm
source: measurement
severity: major
evidence:
  - "Measured live 2026-09-13 on a real room, `pie-js-15`, `DEFAULT_LANG=uk`, dispatched against an
    English task file. Step 7 (agent reasoning): 'The task file and report need to be in Ukrainian (uk)'
    - the bare ISO code was read correctly, so that was never the actual defect. Step 39, same room, same
    task, no further language instruction issued in between: reasoning had drifted to plain English
    ('The git reset worked... My task branch... now points at bef9d95...')."
  - "The owner's own question named the mechanism before this was confirmed: `docs/TASKS/rig-i18n-28-*.md`
    (closed earlier tonight) and its panel-side twin both wrote the clause as \"...it applies here because
    nobody has written into this room. If a person does write here, answer in the language they used -
    theirs wins over this.\" That sentence names what should NOT override the default, but never names
    what does not count as \"writing here\" - and a room's own task file, source and docs are text it
    reads for the entire run, in whatever language the project happens to be in."
  - "Both call sites carry the identical gap: `review-server`'s `brief_language()` (the per-dispatch panel
    brief) and `oh-suffix-patch.py`'s `render()` (the always-on system suffix, `rig-i18n-28`'s other half).
    Neither said reading is different from being addressed."
acceptance: "a room dispatched with DEFAULT_LANG set against a task written in a different language holds
  the configured language through a long run, not only at the first step - proven by sampling reasoning
  content at the start and past the midpoint of a real multi-step task, the same way this task's own
  evidence was gathered, and confirming no drift."
generated_by: measurement
---

# The clause said whose language wins; it never said reading isn't writing

`rig-i18n-28` (closed earlier tonight) removed a literal that forced every model to answer in Ukrainian,
mid-conversation, over a neutral "mirror the person's own language" rule - and built the opposite shape:
`DEFAULT_LANG`, applied only where a room has no one addressing it. That fix is correct as far as it goes.
This is the gap sitting right behind it, found by testing the owner's own question against a live room
rather than reasoning about it in the abstract: **the rig's own neutral rule doesn't distinguish "someone
wrote to me" from "I read something"**, and a dispatched room reads nothing *but* its task file, the project's
source and its docs for the length of the run. On an English-language project, that is a wall of English the
model reasonably mirrors, exactly the instinct the rest of the rig depends on for a person's own chat message.

The live measurement makes the shape precise rather than theoretical: the model did not fail to understand
`DEFAULT_LANG=uk` - it named "Ukrainian (uk)" correctly on its own, unprompted, at step 7. It held that for a
while, and lost it by step 39, with no new instruction in between and no person having said anything - only
the task's own English material accumulating in its context.

## The fix

Both clauses now say plainly that reading is not being written to: `brief_language()`'s panel-dispatch text
and `oh-suffix-patch.py`'s always-on suffix clause each gained a line stating that the task file, source code
and docs a room reads are not a person addressing it, however much of that text there is or what language
it's in - only an actual chat message from a person counts, and only that overrides the default.

Deployed live on 2026-09-13 to both `/usr/local/bin/review-server` and `/usr/local/lib/oh-suffix-patch.py`
on LXC 109, via `rig/.language-drift-mid-task.py` (idempotent, anchored, `ast.parse`-validated). `render()`
was then actually run to push the updated suffix to the canvas backend (2474 → 2615 bytes) - editing the
`.py` file alone does not do this on its own, per the file's own docstring.

## A mistake made applying this fix, recorded rather than hidden

The first live patch replaced `/usr/local/bin/review-server` via a temp-file-then-`os.replace()` sequence
that did not carry the original file's executable bit onto the replacement. `systemd` then refused to start
it (`203/EXEC`, "Start request repeated too quickly" after five rapid failed restarts) - the panel was down
for roughly a minute before this was noticed and `chmod 755` restored it. The patch script (`rig/.language-drift-mid-task.py`)
now reads the original file's mode with `os.stat` and applies it to the replacement before the final
`os.replace`, so a future run of this same script - or the pattern it demonstrates, copied elsewhere - does
not repeat this. Confirmed live: `review-server` restarted cleanly and `/dash` answered `200` after the fix.

## What is not proven yet

This task's own acceptance criterion - holding the configured language through a *long* run, not drifting
back past the midpoint - was not re-tested after the fix, because the fix was applied while the very room
that exposed the gap (`pie-js-15`) was still running under the old wording. Whether the clarified sentence is
enough on its own, or whether a long enough run still drifts because the ratio of English material eventually
overwhelms one line near the start regardless of its precision, is an open question that needs a fresh,
full-length room dispatched under the new wording to answer - sampled at start and past the midpoint the same
way this measurement was taken. If it still drifts, the harder fix is likely a periodic reminder (e.g. at the
point a room calls `submit_task_outcome_v1`, since that is when its final report is actually written) rather
than a one-time instruction at the top of a long context.
