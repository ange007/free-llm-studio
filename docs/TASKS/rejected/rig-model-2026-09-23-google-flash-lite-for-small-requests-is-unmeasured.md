---
id: rig-model-2026-09-23-google-flash-lite-for-small-requests-is-unmeasured
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "gemini-3.1-flash-lite as `snippet-fb1`, 2026-09-23 15:55-16:08 UTC: 10 of 10 bench calls and 3 size
    probes (16:40-16:45) answered HTTP 503 `This model is currently experiencing high demand. Spikes in
    demand are usually temporary.` gemma-4-26b-a4b-it: 2 of 10 answered, the rest 503 and one timeout
    (measurements/snippet-lane-bench-2026-09-23.md)."
  - "providers.yaml `model_capacity`: gemini-3.5-flash-lite 1000, gemini-3.1-flash-lite 1000, everything
    else matching `gemini` 20 a day. Nothing on the rig reads these from Google; they were not checked."
  - "gemini-3.5-flash-lite led `plan` that day (usage.json: 476 calls), so it was not tried for `snippet`:
    the point of the lane is to use what the room lanes do not."
acceptance: "gemini-3.1-flash-lite measured with `snippet-lane-bench.py` on a day Google answers it (5 tasks
  x 2 plus the size probe), and each Google model's daily allowance in `model_capacity` either confirmed
  from Google's own quota page or response headers, or marked as unconfirmed beside the number."
generated_by: measurement
proposed_on: 2026-09-23
---

# Google's flash-lite for small requests is unmeasured

Google has the largest free per-minute token budget on the rig (250k), which is exactly what a small,
bursty lane wants. On the afternoon the snippet lane was measured, Google's flash-lite answered nothing
but 503s, so the lane went in without it. One re-run on a normal day decides whether it gets a link.

## Allowances recorded (2026-09-23), the bench still owed

Google's own 429s in LiteLLM_SpendLogs, 2026-09-04..23 (ai.google.dev lists no numbers; a 200 carries no
rate headers; nothing on a 20/day model was spent to find this):
`GenerateRequestsPerDayPerProjectPerModel-FreeTier` limit 20 for gemini-2.5-flash, gemini-3-flash-preview,
gemini-3.5-flash, gemini-3.6-flash, gemini-3.7-flash, gemini-3.8-flash;
`GenerateContentInputTokensPerModelPerMinute-FreeTier` limit 250000 for gemini-3.1-flash-lite,
gemini-3.5-flash-lite, gemini-3.7-flash; limit 0 for the image models. No refusal ever named a request
quota for the flash-lite models or gemma, so `model_capacity` now says, beside each number, which are
confirmed (the 20s) and which are not (flash-lite 1000/day: lower bounds 351/day and 16/minute served for
3.5-flash-lite, 179/day for 3.1-flash-lite). Limits are per model per project: Google is in
`per_model_providers`, so each gemini model is its own pool in `share_account_rates`.

Still open: the `snippet-lane-bench.py` run of gemini-3.1-flash-lite. It answered 2 of 2 by name at 21:11
UTC (it was 503 all afternoon), which says the day may have come; the bench was not run here because the
snippet lane is another agent's live pilot.

## Closed 2026-10-13 (triage): obsolete

Reason: Asks hand bench of one named model for hand-written `snippet` lane (config.yaml:286); policy forbids hand-tuned model names
