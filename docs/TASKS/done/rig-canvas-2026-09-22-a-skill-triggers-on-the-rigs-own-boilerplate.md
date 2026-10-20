---
id: rig-canvas-2026-09-22-a-skill-triggers-on-the-rigs-own-boilerplate
project: free-llm
source: owner-report
severity: minor
depends_on: []
evidence:
  - "The owner observed that a reviewer room shows the `self-infrastructure` skill and no other, and
    asked whether it belongs there. The reviewer in question (`7b5b02b0`) is reviewing
    `jqfsm-01-crlf-drift` - line endings in a jQuery plugin."
  - "`/root/.openhands-canvas/skills/self-infrastructure/SKILL.md` declares:
    `triggers: openhands, litellm, your own config, your own settings, your infrastructure, model
    routing, llm profile, add a skill, **sandbox**, proxmox, твоя інфраструктура, твої налаштування`."
  - "`sandbox` is in this rig's own standard brief text, not in the task. `DISPATCH_NOTES` contains
    *\"The sandbox has no browsers: `npx playwright test` dies at `browserType.launch`\"* and
    *\"run the same thing ... inside the sandbox instead\"*. Every dispatched room and every reviewer
    receives that text, so the trigger fires on boilerplate the rig writes to itself."
  - "The cost is not zero: `SKILL.md` is 7,182 bytes (~1,800 tokens) of Proxmox topology, LiteLLM
    routing and MCP server layout, carried on a review of line endings. Measured against the day's
    average of ~55,000 input tokens per call, it is small per call and paid on every call of every room
    that inherits the same brief."
  - "There are ~30 skill directories installed globally in that directory, all available to every
    conversation; `self-infrastructure` is visible here because its trigger matched, not because
    anything chose it for a reviewer. The reviewer's own agent state carries `skills: []`."
acceptance: "a reviewer of an ordinary code task does not load `self-infrastructure`, and a room that is
  genuinely working on this rig's own infrastructure still does - proven by the skill list of two live
  rooms, not by reading the trigger list."
generated_by: owner-report
proposed_on: 2026-09-22
---

# A skill triggers on the rig's own boilerplate

`self-infrastructure` is the right skill to exist and the right content to have. It is loading in the
wrong rooms, for a reason that has nothing to do with what those rooms are doing: the word `sandbox`
appears in the standard dispatch notes every room is given, and `sandbox` is one of its triggers.

## The shape of the fix

The trigger list is the thing to change, not the skill. `sandbox` is too common a word to identify a
conversation about this rig's own runtime - it is ordinary vocabulary for any room that runs tests. The
narrower triggers in the same list (`litellm`, `llm profile`, `model routing`, `proxmox`, `add a skill`,
`твоя інфраструктура`) all name something only an infrastructure conversation would say, and they are
enough on their own.

Worth checking while there: whether any other skill in that directory triggers on a word the rig's own
brief contains. The brief is long and shared by every room, so any trigger word inside it fires
everywhere and is invisible until someone looks at one room's skill list and asks why.

## Why it is filed as minor

It costs context rather than correctness - no room has failed because of it. But it is paid on every
call of every room, it is the kind of thing that stays for months once nobody is looking at it, and the
owner spotted it by eye, which means the skill list is visible enough to be worth keeping honest.

## Closed 2026-10-13 (triage): done

Evidence: live self-infrastructure SKILL.md triggers no longer include sandbox; rig/.a-trigger-word-lives-in-the-rigs-own-boilerplate.py
