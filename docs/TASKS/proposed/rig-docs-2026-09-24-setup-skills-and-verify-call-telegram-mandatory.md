---
id: rig-docs-2026-09-24-setup-skills-and-verify-call-telegram-mandatory
project: free-llm-studio
source: audit
severity: minor
evidence:
  - "`SETUP-NEW-RIG.md` (and `.uk.md`) at 6467fc9 (archive: «fix: a room ends with a card the owner can open»): the prerequisites table marks the Telegram bot as
    required ('yes'). 'Four are mandatory: `TG_BOT_TOKEN`, `TG_ALLOWED_CHATS`, `CANVAS_SESSION_KEY`,
    `LITELLM_URL`'. 'merging itself stays a person's decision in Telegram - there is no merge button in any
    panel view, by design' - the review page has a merge button (`decide('merge')`, review-server ~903), and
    the owner's rule (2026-09-24) makes the panel the primary surface."
  - "`openhands-canvas/skills/01-workspace.md` (+ `oh-skills/01-workspace.md.tmpl`, `openhands/skills/`):
    'Everything you write in the thought field and in reports is read by a person in Telegram'.
    `skills/automations-here/SKILL.md`: 'Results reach the user through Telegram'.
    `skills/self-infrastructure/SKILL.md`: tiers and tool sets 'are switched by the Telegram bridge'."
  - "`host-scripts/oh-verify-infra`: an empty `TG_BOT_TOKEN` or an empty allow-list is reported with `bad`,
    so a rig deliberately without Telegram never verifies clean."
  - "review-server `MESSENGER_READERS` claims `canvas-watch` reads `TG_BOT_TOKEN`; it sends nothing."
acceptance: "SETUP-NEW-RIG (both languages) presents the panel as how the rig is operated and Telegram as an
  optional mirror, with 'required: no' and a section on what Telegram adds. No sentence says a merge or
  any other decision happens only in Telegram. The skills say the person reads the panel (and the chat, if
  there is one). `oh-verify-infra` reports 'Telegram not configured (optional)' as `ok`/info, and keeps
  `bad` for a token that is set but refused by Telegram. `grep -rn -i 'in telegram' SETUP-NEW-RIG*.md
  devtools-stacks/*/skills devtools-stacks/oh-skills` returns only lines that describe Telegram as
  optional."
generated_by: claude-opus-5.5
proposed_on: 2026-09-24
priority: P2
estimate_h: 3
triage: "SETUP-NEW-RIG.md:44 still says `yes` required; oh-verify-infra:124 still reports unset token as `bad` (2026-10-13)"
---

# Setup, skills and verify call Telegram mandatory

The words still describe the rig from before the panel existed: a Telegram bot you drive from your phone.
A new rig is told it cannot run without one, the agents are told who reads them, and the verifier fails
a rig that has chosen not to use Telegram.

This is the cheapest of the Telegram gaps, and the one to do last: the docs should describe the panel
after the panel can do what they will promise.

Related: `docs/telegram-dependency-audit.md` (gap 9).
