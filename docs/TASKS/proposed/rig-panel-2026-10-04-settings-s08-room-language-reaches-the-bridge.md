---
id: rig-panel-2026-10-04-settings-s08-room-language-reaches-the-bridge
project: free-llm-studio
source: measurement
severity: minor
status: proposed
depends_on: [rig-panel-2026-10-04-settings-s01-one-registry-and-one-store]
evidence:
  - "The panel's 'Мова кімнат' writes /etc/rig.conf DEFAULT_LANG (RIG_CONF_KEYS, rigcore/panel/settings.py:140)
    and is read by dispatch_task() only. The bridge reads DEFAULT_LANG from its own .env (config.py:99), copied
    there by rig-stack-env when the container is created. A change on the page does not reach bridge rooms or
    nudges until an operator recreates the container."
priority: P2
estimate_h: 2.5
triage: "DEFAULT_LANG still in rig.conf, compose, bridge; RIG_CONF_KEYS and rig_conf_write alive (panel/settings.py:90) (2026-10-13)"
---

# Room language has one source and reaches every room

## What to do

1. Add the registry key `rooms.language` (choice uk or en, default uk, reload: room).
2. The bridge's `i18n` and `dispatch.py` read it through `settings.get`.
3. `rig-stack-env` and `canvas-agent-profiles` read it through `rig-setting`.
4. Delete `DEFAULT_LANG` from `/etc/rig.conf`, the repo's `rig.conf`, the bridge `.env` and compose.
5. Delete `RIG_CONF_KEYS` and `rig_conf_write()`. Nothing else on the page writes rig.conf.

## Acceptance

- Switch to `en` on the page. The next room started from Telegram gets an English brief and English
  nudges, with no restart.
- `grep -rn DEFAULT_LANG devtools-stacks` finds only the registry migration.
