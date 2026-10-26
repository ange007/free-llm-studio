---
id: rig-room-2026-10-13-a-room-system-prompt-without-the-sections-no-room-uses
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "Measured 2026-10-13 from a worker room's `SystemPromptEvent` on CT 109 (18 tools): system prompt 16.1k chars,
    tools 24.8k, dynamic context 19.6k. About 15k tokens a turn, identical every turn."
  - "The 16.1k system prompt is the SDK's own `system_prompt.j2`, resent unchanged: `PULL_REQUESTS` (a room never
    opens one), `SECURITY_RISK_ASSESSMENT` (the room has `security_analyzer: null`), `EXTERNAL_SERVICES`,
    `SELF_DOCUMENTATION`, `VERSION_CONTROL` (tells the room to commit; a hook refuses it). Roughly 6-8k chars
    nothing in this rig uses. Rig text cannot reach it today: the template is inside the image."
  - "The SDK's `Agent` takes `system_prompt` verbatim or a `system_prompt_filename` relative to its prompt dir
    (`openhands/sdk/agent/base.py:215-262`), so a trimmed template can be mounted and named in the agent profile."
acceptance: "a worker profile names a trimmed system prompt that keeps the git-write, secrets and scope guidance,
  and the SystemPromptEvent of a new room is at least 6k chars shorter; first-round ok rate over 20 rooms is not
  lower than the control."
generated_by: rig-room-2026-10-13-shrink-the-fixed-prefix
priority: P1
estimate_h: 4
triage: "2026-10-19: merged to installed (7b42b345 (archive: «Merge branch 'feat/prompt-prefix-cut' into ship/ppc»), feat/prompt-prefix-cut): switch rooms.lean_prompt_profiles (default worker-app), shared template prompts/room-system-prompt.j2; the template and workspace-rules-more.md are on CT 109 in /root/.openhands-canvas/prompts (dated 2026-10-18 17:12). Open: the 6k-char target is not reached (-5150 chars, -1115 tokens measured on the real SDK) and the first-round ok-rate over 20 rooms against the control (rig/prompt-prefix-ab.py, rig/room-prompt-ab.sh) has not been read - awaiting live proof"
---

# A room's system prompt without the sections no room uses

Not done in the prefix pass because it needs an A/B on one profile first (the risk named in audit section 9) and
touches the image's prompt mechanism, not rig text. The always-on skill and the subagent descriptions were cut
in that pass; this is the largest remaining fixed block that is ours to change.

## What was found and built (2026-10-13)

The image (SDK 1.49.3) has no `system_prompt.j2`: the default prompt is assembled from a section registry
(`sdk/context/prompts/presets.py`, static sections in a fixed order, then a dynamic tier). A profile has no field for another prompt
(`AgentProfile` is `extra="forbid"`), but `Agent.system_prompt_filename` takes an absolute path and renders it as Jinja (static part only; the
dynamic tier - suffix, skills, secrets, date - still comes from the registry).

- `devtools-stacks/etc-openhands/room-system-prompt.j2`: the default text minus PULL_REQUESTS, SECURITY_RISK_ASSESSMENT, EXTERNAL_SERVICES and
  SELF_DOCUMENTATION, VERSION_CONTROL replaced by the rig's git-write rule; every other section verbatim, same order, no variable.
  Rendered: 15235 -> 10078 chars (-5157, about -1.3k tokens). Short of the 6k in the acceptance: `MEMORY` (0.9k, tells the room to write
  into AGENTS.md) is the next candidate, left in so the A/B changes only what the proposal named.
- `canvas_ui_tool.py` (the mounted launch patch): a profile with `/root/.openhands-canvas/prompts/<profile name>.j2` launches its rooms on that
  file. No file, no change. Not applied live.

### A/B, one profile (`worker-app` by default: the profile that reaches 20 rooms soonest)

1. Extract the branch on CT 109 (`git archive p1-prompt | tar -x -C /tmp/p1`).
2. `SRC=/tmp/p1 /tmp/p1/rig/room-prompt-ab.sh on worker-app --apply`, then restart agent-canvas once between rooms. Check
   `docker logs agent-canvas | grep 'room prompt'` shows the patch, and after the first new worker-app room `... profile worker-app launches on`.
3. Prove it on that room: its `SystemPromptEvent.system_prompt` is about 5k chars shorter and still holds `<SECURITY>` and
   `Do not run git commands that write`.
4. Collect about 20 rooms on worker-app with the file, and take the previous 20 worker-app rooms as the control (same projects mix; both
   after the 2026-10-13 prefix trim is installed, so only the system prompt differs).
5. Compare: review first-round ok rate (rooms approved at the first review / reviewed), calls per merged task (gateway spend log rows per
   merged room), tokens per turn (mean `prompt_tokens` of a room's first 10 calls from the gateway). Not lower first-round ok rate and
   fewer tokens per turn: widen to the other worker profiles (`... on worker-lib`, `... on worker-site`). Otherwise
   `rig/room-prompt-ab.sh off worker-app --apply`; new rooms are back on the SDK prompt, running rooms are unaffected.

## Measurement 2026-10-27 (full tables: rig-room-2026-10-13-shrink-the-fixed-prompt-prefix)

The template was installed on 109 but reached 2 of 78 rooms in 7 days: the setting named `worker-app` only and 72 of 78 rooms run `worker-lib`
(SystemPromptEvent: 16,093 chars in 76 rooms, 10,078 in 2). The one-profile A/B never accumulated 20 rooms. Changed 2026-10-27: `rooms.lean_prompt_profiles`
defaults to `*` (settings.py, room_prompt_switch.py, hints, tests, OPERATOR); live the setting is absent from /rig/settings.json, so the new
default reaches new rooms once room_prompt_switch.py is installed on the canvas (rig/room-prompt-ab.sh install; rigcore first, restart agent-canvas
between rooms). Simulated: -1,115 tokens on every cold call and every call of a non-caching route: -2.7M uncached tokens of 105M on the reported
routes, up to -10.1M more on routes that report nothing; warm calls unchanged. Check after a day: `rig/prompt-prefix-ab.py all --since <day>` now
prints uncached tokens and the cold share by arm. Still open: the 20-room first-round ok-rate against the control (the arms are now a
before/after by date, since every profile moves together), and the 6k-char target (-5.7k reached).

## Audit 2026-10-26 (PARTLY)

Merged to installed (7b42b345, template room-system-prompt.j2, lean_prompt_profiles). Remains: the 6k-character target (reached -5150 chars) and the first-round ok-rate over 20 rooms against the control (rig/prompt-prefix-ab.py not read).
