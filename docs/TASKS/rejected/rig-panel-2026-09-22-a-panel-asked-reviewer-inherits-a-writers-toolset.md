---
id: rig-panel-2026-09-22-a-panel-asked-reviewer-inherits-a-writers-toolset
project: free-llm
source: analysis
severity: minor
depends_on:
  - rig-bridge-2026-09-22-a-reviewer-is-watched-by-nothing
evidence:
  - "The question 'does a reviewer need a different profile from a task room' is already answered on the
    bridge side and answered well. `bridge.py:start_reviewer()` creates the reviewer with
    `tools_profile=\"review\"`, and `TOOL_PROFILES[\"review\"]` is `tools: [terminal]`, `mcp:
    [serverkit]` - with the reason written beside it: *\"A reviewer without a file editor: the ban on
    editing must be a property of the toolset, not a request in the text.\"* The two sub-agent
    definitions agree - `oh-subagents/code_reviewer.md` and `reviewer.md` both declare `tools: terminal`
    only, and `code_reviewer.md` spells out why there is no `file_editor`: *\"a judge who can edit starts
    repairing instead of judging.\"*"
  - "So the answer is yes, and it is already implemented - on one of the two paths. The **canvas agent
    profiles** have no read-only member at all: `default`, `backend` and `frontend` all carry
    `file_editor`, and `lite` carries `terminal` + `file_editor` and no `task_tool_set`. A reviewer
    started through an agent profile rather than through `agent_settings` would get an editor."
  - "Which path a reviewer takes is not this file's to change: `start_reviewer` and the whole reviewer
    lifecycle live in `bridge.py`, and the panel only drops a `<cid>.reviewer.json` into `REVIEW_DIR`
    for the bridge's `take_reviews` loop to pick up (`review-server`, the `action == \"review\"` branch).
    The panel therefore cannot choose a reviewer's toolset today even in principle."
acceptance: "either a reviewer started from the panel's button is shown to run with no `file_editor` -
  read off the conversation's own `agent.tools`, not off the code that started it - or a fifth agent
  profile exists whose tools are `[terminal]` and the reviewer path is shown to use it."
generated_by: rig-scan
proposed_on: 2026-09-22
---

# A panel-asked reviewer inherits a writer's toolset

Raised while making the dispatcher choose an agent profile per task. The dispatcher now does; the
reviewer path was checked at the same time and is worth writing down, because it is half-solved in a way
that is easy to mistake for solved.

## What is already right

`bridge.py` does the correct thing, deliberately and with the reasoning in the file: a reviewer gets
`terminal` and `serverkit` and nothing else. No editor, so it cannot start repairing what it is meant to
judge; `serverkit` so it can run the tests itself rather than believe a summary. The two sub-agent
definitions used for delegated reviews say the same.

## What is not

That toolset is a **bridge** concept (`TOOL_PROFILES`), expressed through `agent_settings` on the create
call. The **canvas** concept - an agent profile, which is what `dispatch_task` now selects per task - has
no read-only member. All four carry `file_editor`. So the moment a reviewer is started by anything that
picks an agent profile rather than building `agent_settings` by hand, the ban stops being a property of
the toolset and becomes a request in the text again - which is exactly the failure mode
`TOOL_PROFILES["review"]`'s own comment was written about.

Nothing does that today. It is one design decision away from happening, and the cheap insurance is a
fifth agent profile - `reviewer`, `tools: [terminal]`, `mcp: [serverkit]` - written by
`canvas-agent-profiles` alongside the other four, so that both paths can express the same rule. Note
that `canvas-lane-follow` would then also have to know its name, or it will be the one profile whose
`llm_profile_ref` is never moved off a dead lane.

## Closed 2026-10-13 (triage): obsolete

Reason: dispatch.profile_for role reviewer/resolver -> `roles` of worker-tool-profiles (dispatch.py:140, canvas-worker-profiles)
