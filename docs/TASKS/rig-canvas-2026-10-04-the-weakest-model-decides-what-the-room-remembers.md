---
id: rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers
project: free-llm-studio
source: owner
severity: important
evidence:
  - "Owner, 2026-10-04: are prompts trimmed correctly now - the main topic, a short overall description and the
    important details kept? Do we do it without small models?"
  - "Canvas condenser on LXC 109 (/root/.openhands-canvas/settings.json agent_settings.condenser): llm_summarizing,
    max_tokens 45000 (lowered from 70000 on 2026-10-04), keep_first 6, max_size 320, no `llm` of its own - so the
    summary is written by the room's own model, mostly nemotron-3-super (AA 13) or gpt-oss-20b (AA 10)."
  - "Real summary, room cef83df6 (kontrl-ts-16e-vue-components-lang-ts), event 720: structured USER_CONTEXT /
    TASK_TRACKING / COMPLETED / PENDING / CURRENT_STATE, but USER_CONTEXT restates the task as 'convert Vue 2 Options
    API components to Vue 3 Composition API', a drift from the task id - the weak model re-frames the task in its own
    summary."
  - "Rig-side helpers already exist: goal_after_condense (restates the goal after a condensation), remember_instruction
    (owner notes outside the history), obs-cap (rule-based observation trimming), the outline/big-read guard."
acceptance: "(1) the condenser runs on its own LLM: a stronger, fast lane (candidates: gemini-3.5-flash-lite on `plan`,
  AA-rated ~61 with p95 ~6 s, or `lead` when condensations are rare), set as the condenser's llm in the worker and
  reviewer profiles (canvas-agent-profiles / canvas-worker-profiles), with the room's model as fallback; (2) after each
  condensation the bridge checks the summary for the task id, the stage's check: command and the open plan items, and
  re-injects whatever is missing in one message (extend goal_after_condense, no second nudge); (3) the summary template
  asks to keep the task statement VERBATIM from the brief rather than restated; (4) an offline comparison on >=10 real
  condensations: summaries by the room model vs the condenser lane, scored against what the room did next (task drift,
  lost file names, lost open items); (5) measure after install: condensations per room, task-drift incidents, tokens."
generated_by: owner
proposed_on: 2026-10-04
priority: P1
estimate_h: 4
triage: "2026-10-19: acceptance 1 to 4 done and on installed (condense lane 34f42cd8 (archive: «fix: a condense lane that cannot summarise no longer blocks a room…»); merge 01e7d9e7 (archive: «Merge branch 'feat/condenser-summary-check' into ship/cnd») of feat/condenser-summary-check, 2026-10-18 20:04: rigcore/common/summarycheck.py, nudges.condense_gaps, TASK_VERBATIM in CONDENSER_DIGEST, rig/condense-summary-eval.py and the offline comparison in this file). Open: acceptance 5, measure after install (condensations per room, task-drift incidents, tokens) - awaiting live proof, nothing read since 2026-10-18 20:04"
---

# The weakest model decides what the room remembers

The room's own model writes the summary that replaces its history, so the model least able to do the task also
decides what of the task survives. Give the condenser a better model and check what it kept.

## Offline comparison, 2026-10-18 (acceptance 4)

`rig/condense-summary-eval.py` over every condensation on CT 109 (389 in 62 rooms, 2026-08-18 to 10-18); the model behind each
summary is the gateway's own record (`LiteLLM_SpendLogs.request_id` = the event's `llm_response_id`). Shares are of the
condensations the fact exists for; "check" is the spec or command named in DONE WHEN, "file names" are the files the room had touched
and touched again within its next 25 actions. Since 10-08 (condense lane plus FILES_READ prompt), 329 condensations:

| summary written by | n | task id lost | check lost | branch lost | open items lost | file names lost |
|---|---|---|---|---|---|---|
| step-5-preview (the `condense` lane head) | 92 | 42% of 43 | 7% of 91 | 79% of 42 | 56% of 17 | 11% of 227 |
| nemotron-3-super-120b (room model, fallback) | 63 | 6% of 16 | 57% of 61 | 38% of 16 | 62% of 17 | 23% of 179 |
| north-mini-code:free (fallback) | 27 | 48% of 21 | 19% of 27 | 81% of 21 | 72% of 5 | 10% of 50 |
| openrouter/free (fallback) | 25 | 55% of 20 | 21% of 24 | 80% of 20 | 68% of 11 | 26% of 46 |
| nemotron-3.5-super-vl (fallback) | 23 | 86% of 14 | 5% of 22 | 93% of 14 | 18% of 3 | 14% of 56 |
| laguna-xs-2.1 / codestral-latest (fallback) | 43 | 100% of 10 | 50% of 42 | 91% of 11 | 66% of 6 | 31% of 92 |
| all | 329 | 50% of 131 | 26% of 316 | 76% of 131 | 59% of 65 | 17% of 828 |

Reading it: the lane's head is not better at keeping the task id (42% lost) than the room's own model (6%), but it keeps the check
(7% against 57%) and loses fewer file names (11% against 23%). Half of all summaries do not carry the task id verbatim, three in four
not the branch, and 59% of the open items are gone: the bridge check is needed whichever model writes. Limits: the task id exists in
the first message of only 13 rooms (three of them hold 81 of the 131 rows), so the id and branch columns are a few rooms; the branch is
taken from the user messages (a brief names an older branch next to the current one, so any of them counts).

## Audit 2026-10-26 (PARTLY)

Acceptance 1-4 done (condense lane 34f42cd8, summarycheck.py, nudges.condense_gaps, merge 01e7d9e7). Remains acceptance 5: condensations per room, task-drift incidents and tokens after install; nothing read since 2026-10-18.
