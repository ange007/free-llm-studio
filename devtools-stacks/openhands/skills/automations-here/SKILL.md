---
name: automations-here
description: Where this deployment's automation service lives and how to authenticate to it. Use together with openhands-automation whenever creating, listing or triggering automations.
triggers:
- автоматизаці
- автоматизацію
- automation
- automations
- розклад
- за розкладом
- cron
- щодня
- щоранку
- щотижня
- scheduled
- schedule
---

# Automations on this deployment

The automation service is **local**, not OpenHands Cloud. Use these values instead of the defaults in
`openhands-automation`:

    OPENHANDS_HOST="http://agent-canvas:8000"        # API base: ${OPENHANDS_HOST}/api/automation/v1
    OPENHANDS_API_KEY="$AUTOMATION_API_KEY"          # injected as a secret, do not print it

Check first, as the skill says: `GET ${OPENHANDS_HOST}/api/automation/v1/capabilities` with
`Authorization: Bearer ${OPENHANDS_API_KEY}`. What this deployment answers today:

- `triggerKinds: ["cron"]` — schedules work, minimum interval 60 s, any timezone (use `Europe/Kyiv`)
- `eventSources: []` — **webhooks are unavailable**: no `AUTOMATION_WEBHOOK_SECRET`, and the agent server has
  no public URL, so inbound deliveries cannot arrive. Do not offer a webhook trigger; if a task needs to react
  to an external service, use the polling pattern from `openhands-automation` on a cron schedule.
- features: `presetPrompt`, `presetPlugin`, `conversationDispatch`, `mcpTools`, `repoClone`; no `kvStore`
- maximum run duration 1800 s

Results reach the user through Telegram: a run creates a conversation on this same agent server, and the
bridge reports conversations it is bound to. Say so when proposing an automation, and keep the run's final
message short enough to read on a phone.
