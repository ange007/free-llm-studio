---
status: superseded
superseded_by: "docs/research/2026-11-03-model-selection-plan.md S5 (paced day buckets) and S7 (rpm-per-key head cap)"
severity: medium
priority: P2
estimate_h: 2
source: agent (time-box work, owner decision 2026-10-19)
triage: "New (2026-10-19): the time-box moves five room lanes onto one route; the planner books a day, the provider limits a minute"
---

# After the time-box ships, read the minute peak and the cut rate of the route that heads the lanes

The planner admits a route to lead a lane when its tail is a bounded share of its calls and its row is cut at 45-60 s (`modelplan.evidence.timebox`). In the
rehearsal on 104 (2026-10-19) one NIM route (rated 77.6 for `code`, 83.4 for `plan`) leads five room lanes; the planner books 2,109 requests a day of the
provider's 57,600, but the provider limits 40 requests a minute across them, the `code` lane alone peaks at 22 a minute, and the route's busiest minute today (three
lanes) is 13. A 429 falls to the standby like a cut, and LiteLLM cools a deployment after `allowed_fails` 4 in a minute (`cooldown_time` 60 s).

What it wants, one day after the install, from the spend log and the journal: (1) per minute, the calls to that route and its 429s, against 40; (2) the cut rate
(`rig_box_cuts` on the answering rows, `box-cut:` in the journal) against the 14% the planner measured; (3) the served share of the `code` head (expected 83%), the
share of falls that were cuts, and how often the head was cooled; (4) the served model's rating at each lane's floor. If the minute peak is over the limit, a lane's
`timebox_max_cut_share: 0` (or the `plan` lane alone) takes it out; if the cut rate is over 20%, the box is held too short or the route has worsened.

Acceptance: the four figures are in the task's Outcome with the window, and `tiers.<lane>.timebox_max_cut_share` is decided for each lane the route heads.
