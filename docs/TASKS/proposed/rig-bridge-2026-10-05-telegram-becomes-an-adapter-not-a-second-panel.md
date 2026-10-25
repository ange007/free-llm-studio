---
id: rig-bridge-2026-10-05-telegram-becomes-an-adapter-not-a-second-panel
project: free-llm-studio
source: independent-review
severity: moderate
depends_on: []
evidence:
  - "docs/research/2026-10-05-structural-review.md §1.1 G1: rigcore/telegram/ plus notify.py is 5,447 lines;
    telegram/commands.py:handle is one 1,237-line function serving about 45 slash commands (/backend, /tier,
    /profile, /pair, /subs, /sync, /dbreset, /orphans, /branches, /diff, /merge ...)."
  - "The panel already serves tasks, rooms, decisions, settings and providers. Owner page-originated writes in
    /var/lib/review-server/actions.log 2026-09-21..10-04: 29 (settings 9, provider 8, demo 3, ...)."
  - "Usage of Telegram commands cannot be measured today: 14 days of `docker logs oh-telegram` (11,994 lines)
    hold no line for a received command or a button press."
  - "Two notice gates: litellm/rig-notify (quiet hours, digest, repeat counter) and rigcore/notify.py
    gate_quiet / the quiet-hours digest at :192 - the same policy implemented twice."
  - "common/backend.py keeps a backend switch with one entry; /backend is one of the commands."
acceptance: "(1) For 14 days before any deletion, the bridge counts each received command and callback by
  name into a small JSON file (no message text), and the counts are attached to this task; (2) Telegram
  keeps: room and review notifications, the card with its buttons, answering a room's question, and the
  commands the counts show the owner used at least twice; every other command is removed and the panel
  link replaces it in /help; (3) rigcore/notify.py no longer implements quiet hours, digest or dedup;
  notices from the bridge go through the same gate as rig-notify (one implementation, one settings source);
  (4) commands.py + callbacks.py + notify.py shrink by at least 2,500 lines, and no function in
  rigcore/telegram is longer than 150 lines; (5) a tier-2 test drives the kept buttons and the question
  reply; one live room in a 109 slot sends its card, takes a button and ends normally."
generated_by: independent-review
proposed_on: 2026-10-05
priority: P2
estimate_h: 12
triage: "handle() bridge.py:7477-8726 (~1250 lines), notify.py 779 lines; no command counter, s1 not started (2026-10-13)"
---

# Telegram becomes an adapter, not a second panel

## Why

The owner steers through the panel. Telegram started as the only UI and kept every command it ever had. It is now a second full UI, with a 1,237-line handler, a second notice gate, and topic machinery that several older tasks keep patching. These include `a-task-gets-many-telegram-topics`, `per-room-guards-follow-only-rooms-bound-to-a-telegram-topic` and `a-rooms-ending-decisions-exist-only-as-telegram-buttons`.

What only Telegram gives is a push to the phone, a button and a quick reply. That is an adapter's job.

## Stages

- **s1: count.** Add the command and callback counter and wait 14 days. This is the owner decision point: the counts plus a short list go to the owner, who marks what stays.
- **s2: one notice gate.** Route the bridge's notices through rig-notify's gate (or a shared module), and delete the `gate_*` half of `notify.py`.
- **s3: cut the commands.** Split `handle()` into a table of the kept commands and delete the rest, along with `/backend` and `common/backend.py`'s one-entry switch.
- **s4: topics.** If the owner keeps no per-room chat, binding and topic creation reduce to "one chat, cards with links". Close the topic-related proposed tasks as superseded.

## Out of scope

- The panel's own pages. They are measured separately once page views are logged.
