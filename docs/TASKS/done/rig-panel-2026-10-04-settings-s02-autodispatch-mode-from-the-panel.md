---
id: rig-panel-2026-10-04-settings-s02-autodispatch-mode-from-the-panel
project: free-llm
source: measurement
severity: important
status: proposed
depends_on: [rig-panel-2026-10-04-settings-s01-one-registry-and-one-store]
evidence:
  - "The Now page says 'Перемикач у /etc/rig-autodispatch.conf' (review-panel/pages/now.html:74). The owner has
    no control for it; it was flipped by shell for the 2026-10-05 experiment and the 2026-09-29 canary."
  - "Live /etc/rig-autodispatch.conf on 109 says `off`. rig-autodispatch reads it each tick (CONF, line 172);
    the rig-ops MCP `autodispatch_mode` writes it."
---

# The owner turns autodispatch off, dry or on from the panel

## What to do

1. Add the registry key `dispatch.mode` with choices off, dry and on, default dry. It reloads on the next
   tick and has `confirm_uk` "Кімнати почнуть працювати й витрачати квоту. Увімкнути?" for `on`.
2. Make rig-autodispatch read `rigcore.common.settings.get("dispatch.mode")`.
3. Make the MCP `autodispatch_mode` call `settings.write`.
4. Delete `/etc/rig-autodispatch.conf`, its example file, and the conf parsing in rig-autodispatch.
5. Add the control to /settings (group "Робота", a 3-way segmented control). On the Now page, replace the
   path text with a link to it.

## Acceptance

- Choose `пробно` on the phone layout. The next tick's journal shows dry decisions. Choose `вимк`, and
  the next tick reads nothing.
- Turning `увімк` asks once, in one sentence. Cancel leaves it unchanged.
- The history line shows who changed it and when, and one tap restores the previous mode.
- `grep -rn "rig-autodispatch.conf" devtools-stacks rig` finds nothing outside the migration script.

## Closed 2026-10-11

Done by d45591cd (archive: «settings: one registry, one store, autodispatch mode and…») (S02): dispatch.mode (off / dry / on) is a three-way control on /settings, asks once before 'on', keeps the previous value for undo, and rig-autodispatch reads it each tick. Verified at HEAD: no match for rig-autodispatch.conf anywhere under devtools-stacks.
