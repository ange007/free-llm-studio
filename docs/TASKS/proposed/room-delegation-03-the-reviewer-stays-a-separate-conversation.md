---
id: room-delegation-03-the-reviewer-stays-a-separate-conversation
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "A `TaskAction` runs **inside a live conversation** - it is a tool call, and the tool call needs an agent
    step to happen in. Review is triggered after a room reaches `finished`, at which point that conversation
    is over. There is no live conversation left to host the call, so a reviewer subagent has to be spawned by
    something else, and every candidate host fails a different way (below)."
  - "`start_reviewer` (bridge.py:10793) states the independence requirement in its own docstring:
    *\"Separate, because the author of the work is its worst reviewer: they know what they meant and read the
    diff as intended rather than as written.\"* A subagent spawned by the room under review is that author."
  - "The parent writes the subagent's brief. Measured in the 2026-09-21 proof run: the room composed the
    delegated prompt itself (`\"Read the file /tmp/sa-proof/service.conf and report ...\"`) inside its
    `TaskAction`. `system_prompt` and a narrow `tools` list are fixed per definition, but the *prompt* is
    authored by the caller at call time - so the author would choose what gets reviewed and how it is framed."
  - "The verdict would stop being independently readable. `collect_reviewer_verdicts` (bridge.py:11352) reads
    the reviewer **conversation's** own events and writes the task's card from them. A subagent's answer
    returns as a `TaskObservation` into the parent, and the parent then writes the finish message - leaving
    the author free to soften or summarise the verdict before it reaches the card."
  - "The working directory cannot be chosen. `start_reviewer` passes `work_dir=home` deliberately, after a
    measured failure: *\"conversations created before the trees were mounted into the sandbox hold a path that
    does not exist there, and the reviewer ended up in /workspace, i.e. reading master instead of the
    branch.\"* A subagent always runs in its parent conversation's working directory and has no way to point
    elsewhere."
  - "The seat saving is smaller than it looks. `start_reviewer` already creates its conversation with
    `needs_claim=False`, and its docstring says it *\"does not count as a task - otherwise a review would look
    like work and eat the limit.\"* A reviewer already consumes no task seat, so converting it to a subagent
    saves a conversation record and a key, not a seat."
acceptance: "no change is made to `start_reviewer`'s spawn mechanism on the strength of subagents; and the
  two reviews lost on 2026-09-21 are addressed where they actually failed - a reviewer whose creation fails
  because a lane is briefly unavailable is retried or falls back to another lane, proven by a reviewer
  created successfully while its first-choice lane is refused."
generated_by: measurement
proposed_on: 2026-09-21
owner_decision: "2026-09-28: deferred with room-delegation-00"
priority: P2
estimate_h: 2
triage: "decision record; remaining: retry when reviewer creation fails on a briefly unavailable lane (not checked) (2026-10-13)"
---

# The one job subagents are wrong for

Subagents are the right answer for the bounded, context-heavy jobs - read this and summarise, run these
tests and report. They are the wrong answer for review, and the reason is not cost but who is speaking.

## Every possible host fails

A `TaskAction` needs a live conversation to run in. There are exactly three candidates and none works:

* **The room itself, before it finishes.** This is the only host that is naturally alive at the right moment,
  and it is the author. It writes the subagent's brief, receives the verdict privately as a
  `TaskObservation`, and then writes the finish message the card is built from. Independence is not reduced
  here, it is inverted: the author gains editorial control over its own review.
* **A short-lived host conversation created to issue the call.** This is a separate conversation - the very
  thing the change was meant to avoid. It costs everything `start_reviewer` costs plus a nested agent, and
  buys nothing.
* **The bridge's own loop.** The bridge is not an agent and takes no agent steps; it cannot emit a
  `TaskAction` at all. It can only create conversations, which is what it already does.

## Whether a narrow definition restores independence

It does not, and this is worth stating rather than assuming. `system_prompt` and `tools` are fixed in the
definition and genuinely constrain the reviewer - `reviewer.md` and `code_reviewer.md` both deny the editing
tool for exactly this reason. But the **prompt** is written by the caller on each invocation. A definition
can tell the reviewer how to read a diff; it cannot stop the author from deciding which diff, with what
framing, and what to do with the answer afterwards. The independence `start_reviewer` buys is structural -
a different conversation, reading the branch fresh, whose output is collected by the bridge and not by the
author - and no combination of definition fields reproduces that.

## What actually went wrong on 2026-09-21

Two reviews died when a gateway lane briefly vanished, leaving `error` rooms and no review. That is a
resilience failure in reviewer *creation*, not evidence against the mechanism. A reviewer subagent would
have failed the same way for the same reason - the lane was gone. The fix belongs where the failure is:
retry, or fall back to another lane, when creating the reviewer conversation.

## Where the review-shaped definitions still earn their place

`reviewer.md` and `code_reviewer.md` are installed and correct, and they are useful - as a **self-check the
room runs on itself before finishing**, which is a different and honestly weaker thing than the independent
review. Worth having, worth never confusing with the gate. If they are ever wired in, they should be named
so the card cannot mistake one for the other.

> Written 2026-09-21 as the explicit judgement the owner asked for, after establishing what is actually
> possible rather than assuming the review case had to fit.
