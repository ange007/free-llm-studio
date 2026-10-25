---
id: rig-panel-2026-10-04-a-room-question-without-a-telegram-topic-has-no-inbox-card
project: free-llm-studio
source: follow-up
severity: minor
evidence:
  - "Slice 2 of the panel redesign (Потребує мене) reads the open room questions from the bridge's state file:
    `bindings[<chat>:<thread>].ask_open`, which `offer_asked()` writes only for a room bound to a Telegram topic
    (rigcore.panel.inbox.asks_from_state). A room with no topic (a panel-dispatched room, or a topic that could not be
    created) that calls `ask_user_v2` gets `say(chat_id, ...)` to nowhere and no `ask_open`: the question exists only in
    the room's own log, so the inbox has no card and the badge does not count it."
  - "design.md 1.3 already names the fix: 'the bridge keeps `ask_open` per cid, not only per Telegram topic binding'."
acceptance: "(1) a question a room asks through `ask_user_v2` is kept under the room's own key (`STATE['rooms']['room:<cid>']`,
  the table `binding_key_for()` already searches) whether or not a Telegram topic exists; (2) `asks_from_state` reads both
  tables, so the inbox lists it and `POST /api/ask` answers it through the same `answer_ask`; where there is no Telegram
  message, `clear_ask` edits nothing and the room still gets the answer; (3) a test with a room that has no topic."
generated_by: follow-up of the Потребує мене slice
proposed_on: 2026-10-04
priority: P2
estimate_h: 1.5
triage: "inbox.py reads bridge bindings; `room:<cid>` pseudo-bindings exist (notify.py) but not proven to reach inbox. Unverified (2026-10-13)"
---

# A room question without a Telegram topic has no inbox card

Owner's rule: every card Telegram sends also exists in the panel. The converse is not true yet: a question that never
reached Telegram never reaches the panel either. Small, and it closes the gap the inbox slice left on purpose (it reuses
the bridge's existing per-topic state rather than inventing a second store).
