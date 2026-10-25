---
id: rig-panel-2026-09-24-an-agents-outbox-reaches-only-a-telegram-topic
project: free-llm-studio
source: audit
severity: minor
evidence:
  - "`bridge.py` at 6467fc9 (archive: «fix: a room ends with a card the owner can open»): `OUTBOX = \"/canvas/outbox\"`. `drain_outbox()` sends files to `outbox_target()`'s
    topic and moves them to `outbox/sent/`. `relay_screenshots()` forwards a room's screenshots. Both run
    only inside `events_loop()`, which does not start without a bot token."
  - "The skills every room reads say the outbox is how a person sees an artefact:
    `openhands-canvas/skills/01-workspace.md` 'A file in `outbox` goes to a person's chat' and 'the bridge
    sends it to the topic itself (images as photos, the rest as documents)'; the same in
    `ws-output/SKILL.md` and `oh-skills/01-workspace.md.tmpl`."
  - "review-server has no reference to `outbox` (grep, 6467fc9 (archive: «fix: a room ends with a card the owner can open»))."
acceptance: "On a rig with no Telegram, a file a room puts into its outbox appears on that room's panel
  row or modal within a minute, with name, size, time and a download link; images preview inline. With
  Telegram configured, the file is still sent to the topic, and the panel marks it as delivered. The
  skills' wording says 'is shown to the person on the panel (and in the chat, if there is one)'."
generated_by: claude-opus-5.5
proposed_on: 2026-09-24
priority: P2
estimate_h: 3
triage: "no `outbox` route in review-server (2026-10-13)"
---

# An agent's outbox reaches only a Telegram topic

The rooms are taught to put the artefact of a decision (a diff, a screenshot, a report) into the outbox,
because "a person will see it". Without Telegram nobody does, and the file just sits in `/canvas/outbox`.

## Shape

`GET /api/dash/outbox?cid=` lists the room's outbox files: `outbox/` plus `outbox/sent/`, with the owning
room taken from the same attribution `outbox_target()` uses. `GET /api/dash/outbox/file` streams one file,
read-only, from a path confined to the outbox. The room modal and the review page show the list. Nothing is
moved by the panel: `sent/` stays the bridge's delivery record.

Related: `docs/telegram-dependency-audit.md` (gap 7).
