---
id: rig-panel-2026-10-04-settings-s07-one-switch-silences-telegram
project: free-llm-studio
source: measurement
severity: minor
status: proposed
depends_on: [rig-panel-2026-10-04-settings-s01-one-registry-and-one-store]
evidence:
  - "rigcore/notify.py:28-31: telegram_off() is true on an empty token, on TELEGRAM_OFF=1, or when /data/telegram.off
    exists. notify.py:279 and :308 also silence on settings platform == none. That is three switches for one
    fact, and only `platform` is on the page."
  - "messenger_apply() and settings_write() both write `platform` and `notify_*` into settings.json, each with its
    own validation (rigcore/panel/settings.py:576-654 and :224-329)."
priority: P2
estimate_h: 1.5
triage: "notify.py:31 still reads `TELEGRAM_OFF` env and flag file; registry `platform` exists (2026-10-13)"
---

# One switch silences Telegram

## What to do

1. `notify.platform = none` in the registry becomes the only off switch.
2. `telegram_off()` reads only the token and that key.
3. Delete the `TELEGRAM_OFF` env read and the `telegram.off` flag file and its readers. Note the
   operator-facing replacement in TROUBLESHOOTING.md: `rig-setting`, or the panel.
4. `messenger_apply()` keeps only the token, the chat and the test. Platform and categories go through
   `settings.write()`.
5. Delete the stale "Three, not four" comment in `dash_messenger()`.

## Acceptance

- Choose "лише панель". The next bridge card is recorded on the panel with outcome `off` and nothing
  reaches Telegram.
- Choose Telegram, and the next card arrives.
- `grep -rn "telegram.off\|TELEGRAM_OFF" devtools-stacks` finds nothing.
