---
id: rig-prompts-2026-10-04-bridge-made-rooms-skip-the-worker-and-reviewer-profiles
project: free-llm
source: independent-review
severity: major
depends_on: []
evidence:
  - "Only review-server's panel dispatch uses the 10-04 worker profiles (agent_profile_id = worker-*). Every
    room the bridge creates goes through rigcore.dispatch.start_conversation, which sends the canvas's global
    agent_settings (dispatch.py:179-247, :433): the reviewer (reviewer.py:334), the hand-over heir and the
    clean-round room (handover.py:532), the findings room (reviewer.py findings_task) and the conflict resolver
    (conflicts.py:183)."
  - "Reviewer f2f056fd (2026-10-03 22:47, the new 10-04 brief) measured: system prompt 16,357 chars,
    dynamic_context 24,412 chars holding 00-defaults, 01-workspace and ws-steps, 41 tools, and its first
    message pulled 5 keyword skills (cross-project-work, safe-code-changes, ws-grounding, ws-tests, ws-worktree)
    as 25,877 chars of extended_content. Its second message was the Ukrainian outbox hint, which pulled
    ws-output."
  - "So the reviewer is told 'You did not write it and you change nothing' (brief.py:14) and, by 01-workspace,
    'Make the first change to the task's code within 30 steps' (rule 26), 'Run validate_code on every file you
    changed' (43), 'call submit_task_outcome_v1' (46); by 00-defaults 'Question the task', 'Asking the user: the
    question goes last' and conversation_switch_model; system-suffix.md says both skills 'bind exactly as this
    message does'."
  - "Every bridge room also gets the ask tool (dispatch.py:454) and outbox_hint (dispatch.py:591-595, 7 rooms
    in the last 91). Panel rooms are told 'Nobody answers questions' (review-server:3988)."
  - "TOOL_PROFILES['review'] has no file_editor (dispatch.py:37-44), yet skill rule 8 and big-read-guard's
    refusal (big-read-guard.py:132-136) tell it to `view` with `view_range`."
  - "The canvas refuses agent_profile_id together with agent_settings (review-server:6106-6111), so a
    profile-based room cannot be built by adding a field to the bridge's current create body."
acceptance: "(1) A reviewer, a hand-over heir and a clean-round room created after the change each show, in
  their own SystemPromptEvent and first MessageEvent, no 00-defaults, no ws-steps, no keyword skill text and no
  outbox hint; the reviewer has no 01-workspace and no ask tool; the heir has the predecessor's worker profile
  (canvas agent profile name in its conversation tags); (2) the reviewer's first-call prompt tokens are at most
  12,000 (base_state.json usage_to_metrics); (3) rig-panel-2026-09-22-a-panel-asked-reviewer-inherits-a-writers-toolset
  and rig-canvas-2026-09-22-a-skill-triggers-on-the-rigs-own-boilerplate are closed by the same evidence."
generated_by: independent-review
proposed_on: 2026-10-04
---

# Bridge-made rooms skip the worker and reviewer profiles

## Why

The 10-04 prefix cut reached one room kind. The reviewer, the one role that most needs a narrow instruction, still starts with the worker's rules, the old defaults and about 26k chars of skills chosen by the words "git", "diff" and "test" in its own brief. Heirs and clean rounds get the same fat prefix the cut removed, plus an ask tool nobody answers.

## Stages (one slice)

- **A `reviewer` canvas agent profile**, written by `canvas-worker-profiles` from `worker-tool-profiles.json`:
  - tools: `terminal`;
  - ServerKit: `run_tests`, `run_unit_spec`, `validate_code`;
  - skills: none;
  - suffix: the operator line only;
  - no ask tool, no outcome tool, only `submit_review_v1`.
- **`start_conversation` takes a profile.**
  - When a canvas profile name is given, the create body carries `agent_profile_id` and no `agent_settings`. The room key and spend headers must still reach the room: the panel path solves this with create-idle, then switch, then send. Reuse that order.
  - Reviewers use `reviewer`.
  - Heirs, clean rounds and findings rooms use the predecessor's `agentprofile` tag.
- **Drop for non-chat rooms:**
  - `outbox_hint`, everywhere except rooms bound to a Telegram chat by a person;
  - the ask tool, in rooms created for a panel task.
- **The reviewer reads big files with `sed -n`.** The reviewer brief says it (`docs/research/2026-10-04-model-instructions-by-role.md` R5). `big-read-guard`'s text names both ways (R12).

## Out of scope

- The reviewer brief's own wording: `rig-prompts-2026-10-04-review-prompts-disagree-on-what-a-finding-is`.
- The memory index in every room: `rig-canvas-2026-10-04-the-memory-index-tells-every-room-a-false-serverkit-fact`.

## Outcome (2026-10-04): built and tested, not installed

Moved to `done/` on the owner's instruction; acceptance (1)-(2) need rooms created after the install (steps in
`rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes`, Outcome). The two 2026-09-22
tasks named in (3) are closed by that same evidence once measured.

**What changed.**
- `worker-tool-profiles.json` gains `roles`: `reviewer` (tools `terminal`; ServerKit `run_tests`,
  `run_unit_spec`, `validate_code`; no skills; no suffix) and `resolver` (`terminal`, `file_editor`;
  `validate_code`; no skills). `canvas-worker-profiles` writes them with their own `keep_skills` and
  `suffix_file`, so every skill the canvas would load (00-defaults, 01-workspace, ws-steps, keyword skills) is
  disabled for them.
- `dispatch.start_conversation(agent_profile=...)`: the create body carries `agent_profile_id` and no
  `agent_settings`; the operator's standing instruction rides in `agent_launch_additions` (the canvas's
  own field for it); the room is created idle, `profile_room_llm` puts it on its lane with the rig's spend
  headers and key (the panel's own order), then the goal and the brief are sent. A name the canvas does not
  offer, or no key to switch with, falls back safely (settings, or the profile's own LLM).
- Who gets what: the reviewer `reviewer` (on its lane at creation, no second switch); the resolver
  `resolver`; a hand-over heir, a clean round and a findings room the predecessor's own `worker-*` profile
  (`heir_profile`), else the settings as before.
- Ask tool and outbox hint only for a room a person talks to (`chat_room`): never for a profile-built room, a
  reviewer, a room with no topic, or any room of a panel task's lineage (`room.is_panel_room`, the
  `lineage=panel` tag `tag_panel_lineage` puts on heirs). No outcome tool for a reviewer or a resolver.
- The reviewer is told to read big files with `sed -n` (brief) and `big-read-guard` names both ways.

**Size.** Reviewer f2f056fd measured ~19k tokens of prefix text before tool schemas (system prompt 16,357 chars,
dynamic context 24,412, keyword skills 25,877) and 41 tools; the `reviewer` profile carries none of the skills,
only `terminal`, 3 ServerKit runners and the verdict tool. The first-call measurement (acceptance (2), <= 12,000 prompt tokens) needs
a live reviewer.

**Tests:** `tests/test_bridge_rooms_get_role_profiles.py` (8): the create body, no ask/outcome tool, the
switch before the goal and the brief, no outbox hint; the fallback; who is a chat room; heirs, findings rooms and
the resolver pass their profile; the lineage tag; the role profiles are lean; `canvas-worker-profiles`
disables every skill for a role and keeps the worker's. Pre-fix code: 8 of 8 fail.
