---
id: rig-panel-2026-10-04-settings-s09-dead-and-duplicate-knobs-removed
project: free-llm-studio
source: measurement
severity: moderate
status: proposed
depends_on: []
evidence:
  - "`filter` (SETTINGS_SCHEMA): /review only redirects (review-server:8315) and no page calls setting('filter').
    The live value `working` is not among its choices, so the page shows 'відкриті'."
  - "`refresh`: only pages/dash.html:2090 calls refreshSeconds(). now.html:363, inbox.html:141 and
    projects.html:300 hard-code 15000 ms; task.html:349 hard-codes 20000 ms."
  - "bridge.py:5646 WATCH_DEBOUNCE (from WATCH_DEBOUNCE_SECONDS, 30) is overwritten at bridge.py:9819 (WATCH_DEBOUNCE,
    45). THINK_EDIT_SECONDS is read and unused. OH_BASE_URL (.env, compose) and WORKTREE_TASKS (compose) are read by
    nothing."
  - "Compose sets TOOL_EVENTS, STREAM_DELTAS, RICH_TABLES, ASK_BUTTONS, AUTO_CLOSE_TOPIC, HISTORY_MESSAGES,
    SYNC_HISTORY_MESSAGES and TRANSCRIBE_MODEL to their code defaults."
  - "rig-autodispatch MAX_PER_DAY=200 and MIN_GAP_MIN=0 are no longer throttles (owner decision 2026-09-27)."
  - "PROJECT_PARALLEL_MIN/MAX/DEFAULT are defined in review-server and again in rig-autodispatch:1010.
    HOLD_LIMIT_DISPLAY and HOLD_MAX_AGE_H_DISPLAY copy room-outcome-audit."
  - "Gateway: budget_gate.py and ollama-watchdog are not installed live; enable_health_check_routing and
    background_health_checks are false; two pin_head entries expired on 2026-09-29 and 2026-09-30."
  - "goal-watch.timer's description says every 20 minutes; it runs every 5."
  - "The allowed_users placeholder in SETTINGS_SCHEMA is a real Telegram id: the same 9-digit number occurs in the
    bridge's live state.json."
priority: P2
estimate_h: 3
triage: "WATCH_DEBOUNCE, THINK_EDIT_SECONDS, OH_BASE_URL, MAX_PER_DAY, MIN_GAP_MIN all still present; `filter` setting still in registry (2026-10-13)"
---

# Dead and duplicate knobs are removed

## What to do

Delete each item in the evidence, or derive it from its owner. Each line is its own small commit:

1. `filter`: delete the schema entry and the `CARRIED_KEYS` `reviewFilter`.
2. `refresh`: make now, inbox, projects and task use `refreshSeconds()`, with 0 meaning off. Delete the
   hard-coded intervals.
3. Delete the first `WATCH_DEBOUNCE` line, `THINK_EDIT_SECONDS`, `OH_BASE_URL`, `WORKTREE_TASKS`, and the
   compose lines equal to defaults.
4. Delete the `MAX_PER_DAY` and `MIN_GAP_MIN` code paths.
5. Export the `PROJECT_PARALLEL_*` bounds once from rigcore. Room-outcome-audit's hold limits come from
   one constant both read.
6. Remove `budget_gate.py` and `ollama-watchdog` from the repo, or install them. Remove the false
   health-check settings from model-plan's output. Let `litellm-unpin` clear expired `pin_head` entries
   in the repo copy too.
7. Fix the goal-watch timer description.
8. Replace the placeholder ids with obviously made-up digits, such as 123456789.

## Acceptance

- Each grep in the evidence finds nothing, or exactly one definition.
- The /settings screenshot no longer shows "Стартовий фільтр рев'ю".
- A refresh of 30 s is observed on /now with the network log, at 2 requests in 60 s.
- The bridge starts, and `docker logs` shows no NameError.
- The panel source contains no number that occurs in the bridge state.
