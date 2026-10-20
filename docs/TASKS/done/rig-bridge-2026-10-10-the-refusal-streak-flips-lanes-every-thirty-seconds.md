---
id: rig-bridge-2026-10-10-the-refusal-streak-flips-lanes-every-thirty-seconds
project: free-llm
source: measurement
severity: medium
evidence:
  - "bridge log 2026-10-08 20:52-21:12, room 880cacb2: `switch: 880cacb2 -> reasoning не приліпилось (спроба 2/2)` / `refusal streak: перемкнути з code на reasoning не вдалось`, then the same back to `code`, about every 30 s for 20 minutes (40+ pairs); the goal record shows two `outage` switches (`6 refusals in a row on code`, `14 refusals in a row on reasoning`)."
  - "Same room: `sandbox POST .../goal/resume -> 409 Conversation run or goal loop already running`."
acceptance: "After a switch that did not take, `refusal_streak_recover` waits (backoff) before trying again and does not alternate between two lanes; a test drives two failing switches and shows one attempt per backoff window."
generated_by: rig-triage
proposed_on: 2026-10-10
---

# The refusal streak flips lanes every thirty seconds

When neither lane's switch takes, the recovery alternates `code` <-> `reasoning` on every pass. Nothing changes, and
every attempt is a canvas call and two log lines.
