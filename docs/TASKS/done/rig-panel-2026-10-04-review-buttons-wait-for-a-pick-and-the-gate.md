---
id: rig-panel-2026-10-04-review-buttons-wait-for-a-pick-and-the-gate
project: free-llm
source: measurement
severity: moderate
evidence:
  - "Live / (review), 2026-10-04: with no task picked, 'надіслати нотатки', 'злити' and 'лишити гілку' are enabled
    (disabled=false at 1440, 390 and 360 px); 'злити' opens a confirmation for 'без гілки' and then posts cid null
    (review.html decide()). docs/research/panel-redesign-2026-10-04/shots-other/review_desk_light.png"
  - "pie-js-25 picked: the card says 'ворота: зачинені - рев'ю просило правки', and 'злити' looks exactly as it does
    when the gate is open. .../shots-other/review_desk_light_picked.png"
  - "At 390 px, picking a task opens the card pane; the decision buttons are at y = 1 574 px in an 844 px viewport.
    .../shots-other/review_p390_dark_picked.png"
  - "The header count '26 / 47' carries no unit; the header says 'diff' and its toggle 'дифф'."
acceptance: "(1) the three decision buttons are disabled until a task is picked, with the reason as their title;
  (2) when the gate is closed, 'злити' is drawn as secondary with the gate's reason under it, and its confirmation
  repeats that reason (merging stays possible - the decision is the owner's); (3) on a phone the decision bar is sticky
  at the bottom of the card pane; (4) '26 з 47 задач', and one spelling of diff. Proven by a tier-3 test on 109 that
  loads / with no pick and asserts the buttons are disabled, plus a screenshot at 390 px with a task picked."
generated_by: claude-opus-5.5 (other-pages review)
proposed_on: 2026-10-04
---

# The review buttons wait for a pick, and show the gate

The standalone review lives until the redesign's slice 4, the Task page, replaces it. Until then, its
merge, park and send buttons act with nothing picked. Merge looks the same whether the gate is open or
closed, and on a phone the buttons sit two screens below the card.

These are small, safe fixes. Do not rebuild the page. Slice 4 does that.

## Closed 2026-10-13 (triage): done

Evidence: review.js d_gate_off / d_gate_open / d_no_room (lines 25-33), gate shown on decide row
