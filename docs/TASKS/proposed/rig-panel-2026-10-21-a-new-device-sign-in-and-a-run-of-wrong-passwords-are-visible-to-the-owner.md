---
id: rig-panel-2026-10-21-a-new-device-sign-in-and-a-run-of-wrong-passwords-are-visible-to-the-owner
project: free-llm-studio
source: agent
severity: minor
evidence:
  - "Built 2026-10-21 (panel password, `rigcore.panel.auth`): a login, a refused login, a password change and a device sign-out are each one
    `actions.log` line (`panel login <ip> -> ok|refused 401|refused 429`, `panel password`, `panel devices`) and nothing else. The Access card lists
    devices with created and last-seen times, but a device that signed in at 03:00 is found only by someone who opens that card and reads the list."
  - "The throttle (`auth.Throttle`) is in memory: three free tries, then 2 s doubling to 15 min per address. A restart forgives every address, and the
    owner is never told that an address was locked."
acceptance: "A sign-in from a device the panel has not seen (a new label or address) and an address that reaches the 15-minute wait each leave one
  quiet row in the panel's notices inbox (`rigcore.panel.notices`), no Telegram sound (owner rule: sound only for decision cards and real failures);
  the Access card marks devices first seen in the last 24 h; tier 2 proves the rows and that a normal returning sign-in adds none."
generated_by: agent
proposed_on: 2026-10-21
priority: P3
estimate_h: 2
---

# A new device signing in, and a run of wrong passwords, are visible to the owner

The panel password is optional and the owner's LAN is the threat model, so this is a convenience, not a gap: the owner asked for remembered devices
and for brute-force protection, and both work. What is missing is the other half of "remembered": knowing that a new device was remembered. Today it
is an `actions.log` line.

Proposed: one quiet notice per first sight of a device (label + address), one per address that reaches the long wait; the Access card marks recent
devices. No new store: the notices inbox already exists and Telegram stays silent for it.
