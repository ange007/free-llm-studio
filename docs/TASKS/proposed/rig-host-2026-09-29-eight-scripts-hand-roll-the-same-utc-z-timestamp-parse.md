---
id: rig-host-2026-09-29-eight-scripts-hand-roll-the-same-utc-z-timestamp-parse
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "The exact expression datetime.fromisoformat(<x>.replace(\"Z\", \"+00:00\")) (or an equivalent str(...).replace(\"Z\", \"+00:00\") feeding it) appears independently at devtools-stacks/litellm/opencode-usage:194-195 (two sites), devtools-stacks/host-scripts/shared-checkout-write-watch:112, rig-update:274, review-server:5393, rig-overseer:560, oh-sandbox-reap:59, room-outcome-audit:234, and oh-conversation-monitor:152 — 8 files, 9 call sites."
  - "No shared helper for this exists anywhere in devtools-stacks/ or rig/ (grep for a def with iso/utc in the name found none acting as this parse's shared home)."
acceptance: "One parse_iso_z(s) helper (new module, e.g. devtools-stacks/host-scripts/rig_time.py) is imported by all 8 files instead of each repeating the .replace(\"Z\", \"+00:00\") call; a fixed set of sample timestamps (with and without a Z suffix, with and without fractional seconds) produce byte-identical datetime objects before and after the change."
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 2
triage: "`replace(\"Z\"` still in 10+ files; no `rig_time.py` (2026-10-13)"
---

# Eight scripts hand-roll the same UTC "Z" timestamp parse

## Why
Canvas conversation timestamps and room-record timestamps arrive as ISO-8601 strings with a trailing `Z`,
which Python's `datetime.fromisoformat` before 3.11 cannot parse directly. Eight independent files work
around this the same way, inline, rather than through one helper. It is low-risk duplication (the fix is
one line, unlikely to be wrong), but it is the kind of thing that is wrong in exactly one of the eight
copies the day someone changes the source format (e.g. adds microsecond precision inconsistently) and
only seven of eight get fixed.

## What changes
Add `parse_iso_z(s)` to a small new shared module and update the 8 call sites to import it. No behaviour
change intended — this is a pure extraction.

## Out of scope
- Any change to how timestamps are produced upstream (canvas, bridge.py's own goal records) — only the
  parsing side is touched.
- Broader time-handling review (timezones other than UTC, daylight-saving edge cases) — none of the 8
  sites need it and none was found to mishandle it.

## Depends on
None.
