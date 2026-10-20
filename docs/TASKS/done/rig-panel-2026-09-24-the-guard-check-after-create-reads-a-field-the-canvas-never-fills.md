---
id: rig-panel-2026-09-24-the-guard-check-after-create-reads-a-field-the-canvas-never-fills
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "review-server `dispatch_task`, after the create: `kept = canvas('/api/conversations/' + cid).get('hook_config')`
    and, when it is empty, `note_action('room has NO pre_tool_use guard', ...)`. Measured 2026-09-23 20:35 UTC on
    room 8692abcf (created with the same `hook_config` the panel sends, from `dispatch_hook_config()`): the GET
    answered `hook_config: null`, while the room's own `meta.json`
    (`/root/.openhands-canvas/agent-canvas/conversations/8692abcf892d4598852b820c0f65b1b2/meta.json`) held the
    whole config - `pre_tool_use[0].hooks[0].command = python3 /home/openhands/.openhands/hooks/hooks-dispatch.py`."
  - "The guard does run in such a room: pilot room d33fc7a6 (created the same way, 2026-09-23 20:38 UTC) has 10
    `HookExecutionEvent`s from `hooks-dispatch.py`, one per action. So the GET is what is empty, not the room."
  - "`GET /api/conversations/<id>` returned `hook_config: null` for every room checked (8692abcf, f7d54b0f,
    ae2ee82f, decbf9ea). /var/lib/review-server/actions.log already carries one false alarm from this check:
    `2026-09-23 19:34:23 room has NO pre_tool_use guard gitguard-pilot/pilot-gitguard -> 4806e583`."
acceptance: "the panel's post-create check reports a room's guard as present exactly when the canvas stored it:
  a dispatched room with `hook_config` produces no 'room has NO pre_tool_use guard' line, and a room created
  without one (a test create with the field omitted) still does."
generated_by: measurement
proposed_on: 2026-09-24
closed_on: 2026-09-24
---

# The guard check after a create reads a field the canvas never fills

The dispatcher refuses to create a room without a guard, then asks the canvas whether it kept it. The
canvas's `GET /api/conversations/<id>` does not return `hook_config` (always `null`), so the check will
log "room has NO pre_tool_use guard" for every panel room from now on - a false alarm that trains the
reader to ignore the one line that would matter if the create body ever lost the field.

The stored copy is `meta.json` in the room's persistence directory, which this host can read
(`/root/.openhands-canvas` is the canvas's `~/.openhands`), or the first `HookExecutionEvent` in the
room's events once it has taken a step. Either is a real witness; the GET field is not.

Found while piloting rig-canvas-2026-09-24-a-subtask-with-a-fresh-context-and-its-own-test-loop, whose
harness had the same check and refused its first room for the same reason.

## Outcome (2026-09-24, done)

**The alarm was false, and the room it named was guarded.** Precisely: `GET /api/conversations/<id>`
answers `hook_config` from the room's live `ConversationState` (`_compose_conversation_info` ->
`state.model_dump()`), and the SDK sets `state.hook_config` only in
`LocalConversation._ensure_plugins_loaded()`, on the first `send_message()`/`run()`. The dispatcher
creates rooms idle and sends the brief last, so at check time the field is null for every room. It is
not null forever: after the first message the GET carries the full config (measured with two throwaway
rooms, `pilot-hooks-exp1-with`/`-without`: meta.json held the guard at once, GET said null before the
first message and the full config 0.01 s after a `run: false` message; without the field all three said
nothing).

Room f148b92e (components/poster-gen/pilot-card, 2026-09-23 21:20:43, "room has NO pre_tool_use guard")
ran guarded: at 21:21:30 the canvas log has `Hook blocked action terminal: git write refused by hook:
git checkout -- demo/index.html`; the only other live room at that minute, fcb9d475 (pie-js), has no such
command and no hook refusal in its events.

Fixed in `review-server` `dispatch_task` only (`rig/.a-room-the-canvas-stored-no-guard-for-does-not-run.py`,
installed on LXC 109):

1. After the create the guard is checked in the room's own `meta.json` (every pre_tool_use command sent
   must be there). If not, the room is deleted together with its worktree and `openhands/<cid>` branch
   (through the canvas shell - the canvas's DELETE keeps the workspace), and the caller gets 409.
2. The brief goes in with `run: false`, which wires the hooks into the live state; the GET must then
   carry the same commands; only then `POST /run`. Otherwise the room - which has not taken a step - is
   deleted with its key, worktree and branches, and the caller gets 409.
3. The false-alarm line `room has NO pre_tool_use guard` is gone; a refusal is logged as
   `room REFUSED: no pre_tool_use guard`.

Proven (2026-09-24, panel route `/api/dash/task`, disposable projects `hooks-pilot`, `hooks-pilot-si`,
`components/hooks-pilot`):

| room | case | meta.json guard | GET guard | hook refusal of `git commit` in events |
|---|---|---|---|---|
| 7d88f5ae | normal, profile `default` | yes | yes | yes (5 refusal events) |
| 4ab901c7 | standing instruction set (`agent_settings`, no `agent_profile_id`) | yes | yes | yes (16) |
| 7ee33481 | profile `frontend` | yes | yes | yes (8) |
| a038c2bd | normal, after the service restart on the final file | yes | yes | yes (5) |

No "NO guard" line for any of them. Forced cases, through the installed `dispatch_task` with the create
request's `hook_config` stripped on the way out (de4a68ce, again 70ff9bd4 on the final file) and with the
live-state read made to answer null (5412375b): all 409 `won't run a room ...`, room GET 404, tree gone,
no branch naming the room, not in `git worktree list`, no roomkey profile left, the second one's key
revoked. de4a68ce/5412375b left an empty `.worktrees/<cid>/` behind; the cleanup now removes it too
(70ff9bd4: none left). All pilot rooms, keys, trees, branches and projects were deleted afterwards.

Not covered: sub-agents (`rig-canvas-2026-09-23-a-sub-agent-runs-with-no-pre-tool-use-guard`) are
created by the canvas, not by this path, so neither check sees them.
