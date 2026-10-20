---
id: room-delegation-02-the-bridge-ships-subagent-definitions-that-cannot-run
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "`bridge.py:1970 canvas_agent_definitions()` reads `SUBAGENTS_DIR` (`/subagents`, which is
    `/root/oh-subagents` mounted into `oh-telegram`) and attaches the result as `agent_definitions` on every
    room creation (`bridge.py:2747-2749`). Its docstring gives the reason: *\"Nothing can be mounted into the
    Canvas container, so the definitions travel with each request.\"*"
  - "That reason no longer holds. `docker inspect agent-canvas` shows
    `/root/.openhands-canvas -> /home/openhands/.openhands`, and `get_user_persistence_dir()` inside the
    container returns `/home/openhands/.openhands`, so the loader's user-level path
    `/home/openhands/.openhands/agents` is a mounted host directory. Definitions installed there on
    2026-09-21 are served by `POST /api/sub-agents`: eight agents, each with a resolvable profile."
  - "The bridge mangles the one field that matters. For any `model:` without a `/` it rewrites the value to
    `litellm_proxy/<alias>`. But `model:` is an **LLM profile name** resolved against `LLMProfileStore`
    (`openhands/sdk/subagent/registry.py`), and no profile on this rig contains a `/` - they are `bulk`,
    `code`, `fast`, `plan`, `plan-paid`, `reasoning`, `review`, `review-paid`. So **no** value in
    `/root/oh-subagents` can produce a valid profile name; the rewrite guarantees failure."
  - "The failure is live, not hypothetical. Room `902c23b8` called a subagent at 2026-09-21T21:39:12 and the
    `TaskObservation` came back `is_error: true` with
    `Failed to execute task: Profile litellm_proxy/bulk not found in profile store. Available profiles:
    ['bulk', 'plan-paid', 'review-paid', 'roomkey-902c23b8', 'code', 'plan', 'fast', 'reasoning', 'review']`."
  - "Correcting the files cannot fix it, because the registry is process-global and first-wins:
    `_register_agent_definitions` (conversation_service.py:564) and `register_file_agents`
    (local_conversation.py:1516) both call `register_agent_if_absent`. Room `902c23b8` was created at
    21:32 - after the corrected files were installed at 21:31 - carried an empty `agent_definitions` list,
    and still resolved `code-explorer` to the poisoned value at 21:39. Whichever source registers a name
    first owns it until the agent-server process restarts."
  - "`md5sum /root/oh-subagents/*.md` matches the pre-fix repo copies exactly (e.g. `code_explorer.md`
    `58d16b7af6fa37f896d7374b271b21ad`, `reviewer.md` `60335db1c12a3316468c926e7998f998`), confirming that
    directory is the same month-old set and not a separately maintained one."
acceptance: "a freshly created room calls `TaskAction` with `subagent_type: code-explorer` and receives a
  `TaskObservation` with `is_error: false` carrying the subagent's answer; and `POST /api/sub-agents` and the
  definition the task tool actually executes name the same profile, checked by reading both rather than
  assuming they agree."
generated_by: measurement
proposed_on: 2026-09-21
status: done
outcome: "the bridge-side fix (rig/.subagents-load-from-disk-not-from-the-request.py, commit cd85b7f (archive: «fix: sub-agent definitions are read from disk, not shipped with every…»),
  2026-09-22) stopped attaching agent_definitions and deleted the litellm_proxy/ rewrite; this file's
  own 'Applied 2026-09-22' note left the required agent-server restart as the remaining unmet half.
  room-delegation-04's proof run (2026-09-22T00:31Z) demonstrates the full acceptance: a freshly
  created room's TaskAction resolved code-explorer to the correct profile bulk (not the poisoned
  litellm_proxy/bulk) and received a non-error TaskObservation carrying a real answer, matching what
  /api/sub-agents lists - so the restart evidently happened and the registry poisoning is gone.
  Re-read 2026-09-27: both files' evidence chains together satisfy this acceptance in full."
---

# The definitions that travel with the request overwrite the ones that work

Two copies of the same eight subagent definitions exist, and the broken copy wins.

The working copy is on disk at `/home/openhands/.openhands/agents` (host: `/root/.openhands-canvas/agents`),
installed 2026-09-21, parsing cleanly, every `model:` naming a profile that exists. `POST /api/sub-agents`
lists all eight.

The broken copy is `/root/oh-subagents`, unchanged since 2026-09-07, which the bridge reads on **every** room
creation and attaches to the request. Because registration is first-wins and process-global, one room
created early in the agent-server's life is enough to pin the broken definition for every room afterwards -
including rooms that send no definitions at all.

## The fix, and the judgement in it

The mount exists now, so the whole "definitions travel with each request" mechanism is obsolete. The
smallest correct change is to **stop sending `agent_definitions`** - delete the three lines at
`bridge.py:2747-2749` and let the file-based loader do its job. That also deletes the
`litellm_proxy/<alias>` rewrite problem rather than patching it.

If the mechanism is kept for some reason not visible from here, then the rewrite at
`canvas_agent_definitions()` must go regardless: it converts a valid profile name into an invalid one, every
time, by design.

Either way the agent-server must be restarted once after the change, because the poisoned registry does not
clear on its own. That is the only disruptive step, and it is worth stating plainly rather than discovering
it when the fix appears not to work.

> `bridge.py` was owned by another agent on 2026-09-21, so this was filed rather than applied. The
> definitions themselves are already corrected and installed; this is the one remaining thing between them
> and a room that can actually use them.

## Applied 2026-09-22 — the bridge half

`rig/.subagents-load-from-disk-not-from-the-request.py`, commit `cd85b7f` (archive: «fix: sub-agent definitions are read from disk, not shipped with every…»). Three changes:
the call site no longer attaches `agent_definitions`; the `"litellm_proxy/" + model` rewrite is deleted so
a future caller cannot re-poison the registry; `canvas_agent_definitions()` is marked RETIRED with the
measurement in its docstring. md5 parity repo == host == container `75bf3c429aef3645572943b659c98a50`,
bridge restarted and taking webhooks for room `902c23b8`.

**Still open, and the task stays open until it is done:** the agent-server has not been restarted, so the
registry poisoned earlier in its life is still poisoned. Room `902c23b8` was `running` on a real dispatched
task (`pie-js-15`), and restarting `agent-canvas` would have interrupted it. The restart must happen once
no room is running, and the acceptance above — a room getting `is_error: false` back from a
`TaskAction` — must then be demonstrated. Until that run exists, no sub-agent has ever successfully
executed on this rig.
