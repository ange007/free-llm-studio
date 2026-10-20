---
severity: minor
priority: P2
estimate_h: 2
triage: "no `decision.stage` writer in bridge or panel (2026-10-13)"
---

# The decision status row has a clock but names no stage

The row «зливаю… 0:45» (`rig-panel-2026-10-04-a-decision-shows-no-lasting-state-while-it-runs`) says what is being done and for how long. The task asked for the
stage too («· перевірка гілки»). The bridge keeps none: `card_act` runs `card_merge` synchronously inside `take_reviews`, and nothing is written between the
`.decision.json` the panel leaves and the `.decision.result` the bridge writes at the end (minutes).

## Acceptance
- `card_merge` (bridge.py) writes `reviews/<cid>.decision.stage` (`{id, stage, at}`) at each step it already has: the gate, the validate run, the merge, the push.
- `rigcore.panel.decisions.pending` reads it next to the decision file and puts `stage` (a code) in the answer; the page words the codes beside the clock.
- A stage file for another decision id is ignored. Tier 2: a pending decision with a stage file answers it; tier 3: the row shows it.
