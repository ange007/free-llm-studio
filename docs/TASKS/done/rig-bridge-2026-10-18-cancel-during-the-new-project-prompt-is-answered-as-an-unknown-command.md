---
id: rig-bridge-2026-10-18-cancel-during-the-new-project-prompt-is-answered-as-an-unknown-command
project: free-llm
source: measurement
severity: minor
evidence:
- 'read while splitting `handle` (bridge slim 2, 2026-10-18): the "new project" button (`callbacks.cb_project_new`, callbacks.py:565) answers "Або /cancel, щоб не створювати" and
  sets `awaiting == "new_project"`. The next message is read by `commands.relay_message` (commands.py:290), whose first test is `if cmd == "/cancel": set_awaiting(key, None);
  "Скасовано."`. `commands.handle` never gets there for `/cancel`: `/cancel` is not in `COMMAND_HANDLERS`, and the check just before `relay_message`
  (`if cmd.startswith("/"): "Невідома команда."; return`) answers every unknown word that starts with a slash. So the branch is unreachable and the prompt
  invites a command that is refused.'
- 'consequence, by the same reading: after `/cancel` the topic is still `awaiting == "new_project"`, so the person''s next ordinary message is taken as the new project''s
  name (or answered "Назва має бути латиницею..." from the same branch).'
acceptance: `/cancel` while a topic awaits a project name clears the wait and answers "Скасовано."; a test in tests/ drives `handle` with the topic in that state and asserts the answer
  and that `awaiting` is empty afterwards; `/cancel` with nothing awaited still answers as an unknown command (or says there is nothing to cancel).
generated_by: measurement
proposed_on: 2026-10-18
priority: P3
estimate_h: 1
---

# `/cancel` during the new-project prompt is answered as an unknown command

Why: the prompt names a way out that never worked; the topic stays waiting for a name and reads the next message as one.

What changes: `commands.handle` lets `/cancel` through to `relay_message` while `awaiting(key) == "new_project"` (or `/cancel` becomes a command of its own). Left unchanged in
bridge slim 2 on purpose: that slice moved code and changed no behaviour. Out of scope: any other command.

# Acceptance (met)

- `commands.handle` hands `/cancel` to `relay_message` while the topic awaits `new_project`; it clears the wait and answers "Скасовано.". With nothing awaited, or
  another topic's wait, `/cancel` is still the unknown-command answer, and another unknown word during the prompt is refused with the wait kept.
- tests/test_cancel_during_the_new_project_prompt.py (4 tests): passed on 109, with the rest of the suite (bridge slim 3).
