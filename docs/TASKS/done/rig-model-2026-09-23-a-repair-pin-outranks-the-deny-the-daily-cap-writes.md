---
id: rig-model-2026-09-23-a-repair-pin-outranks-the-deny-the-daily-cap-writes
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "Spend log, 24 h to 2026-09-23 00:00 UTC: 592 of the 623 attempts on `gemini/gemini-3.6-flash` and
    `gemini/gemini-3.5-flash` (`model_capacity: 20` each) were virtual-key calls on `model_group =
    reasoning`, 04:00-09:00 EEST 09-22 (19, 152, 162, 56, 204 per hour). The lane's head was a
    `pin_head` entry written by `model-repair` (`reasoning -> gemini36`, later `-> gemini`)."
  - "`model-daily-cap` saw it every pass: `removed gemini/gemini-3.6-flash: 70 of 20 in a day` (05:16),
    `133 of 20` (05:46), `235 of 20` (06:16), and wrote the deny into `providers.yaml`
    (`kind: temporal, until: '2026-09-23', tiers: [code, review, reasoning, plan, fast, bulk, plan-paid]`)."
  - "The same passes then printed `denied gemini-3.6-flash is still routed as reasoning: daily limit
    (2026-09-22), spent 70 of 20` and `[!!] refusing to write: 1 lane(s) would be left with no deployment
    at all: review` - the re-plan that would have withdrawn the model from `reasoning` was refused whole
    because of a different lane, and the pin kept the capped model at the head regardless."
  - "Two separate defects, both in `model-plan` (being edited by another agent on 2026-09-23, so not
    touched here): a `pin_head` entry wins over a `deny` for the same model and lane; and the
    one-lane-would-be-empty guard refuses the entire write instead of the lane it is about."
  - "Mitigated from the other side on 2026-09-23 by `rig/.a-repair-probes-what-cannot-carry-the-lane.py`:
    `model-repair` no longer pins a denied model, or one whose `model_capacity` is below the lane's daily
    demand, and lifts such a pin of its own on its next pass. A pin written by hand, or by any future
    writer, still outranks the deny."
acceptance: "With a `pin_head` entry naming a model that `model-daily-cap` has just denied for that lane,
  the next `model-daily-cap` pass leaves the lane routing to something else - shown by the config after
  that pass - and a different lane that would be emptied by the same re-plan does not stop the
  withdrawal (it is reported, and the rest of the write goes in)."
generated_by: measurement
proposed_on: 2026-09-23
---

# A repair pin outranks the deny the daily cap writes

The daily cap did its job on paper: it counted the 20-a-day gemini flash models past their allowance and
wrote a deny. The lane kept routing to them for five hours anyway, because the model was there by a
`pin_head` entry, and the planner lets a pin win. The one re-plan that could have fixed it was refused as
a whole over an unrelated lane (`review` would have been left empty).

`model-repair` has stopped creating such pins, which removes the case that happened. The planner still
lets any pin beat a deny, and still turns "one lane would be empty" into "change nothing", so the next
writer of a pin - or the next deny on a lane that happens to be pinned - lands in the same hole.

## Closed 2026-10-11 - obsolete: model-repair no longer writes pins

0f8b8314 (archive: «fix: model-repair asks the planner and never pins; one-shot removal…») made model-repair never choose a lane's model: it records what it measured and asks the planner (gateway_store.request_plan); pin_head is written only by the owner, and the pins model-repair wrote were removed once. The pin-versus-daily-cap-deny collision came from repair pins and cannot arise from them any more.
