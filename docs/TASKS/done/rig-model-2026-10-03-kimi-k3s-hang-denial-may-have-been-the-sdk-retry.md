---
id: rig-model-2026-10-03-kimi-k3s-hang-denial-may-have-been-the-sdk-retry
project: free-llm
source: measurement
severity: moderate
evidence:
  - "model-plan's denial of nvidia_nim/moonshotai/kimi-k3 on the code lanes reads 'hangs through the litellm proxy
    to a full SocketTimeoutError (chain_deadline exhausted at ...'; on `strong` it stays head with 31 ok of 72 calls
    at about 105 s."
  - "Reproduced 2026-10-03 on LXC 104: a `nvidia_nim/` row costs three connections per attempt because the OpenAI
    SDK's own 2 retries run under the router (litellm drops max_retries on that route), so a 120 s row takes about
    360 s. kimi-k3's 'hang' is measured through exactly that path."
  - "rig/.gateway-chains-overrun-and-strong-repeats-the-room-model.py switches the SDK retries off."
acceptance: "After the gateway change is installed and a day has passed: kimi-k3's attempts through the gateway are
  counted again (calls, ok, p90 latency from the spend log); if its p90 is under the lane's row timeout and its
  failure rate under 20%, the deny on the code lanes is lifted by the owner's file (providers.yaml); otherwise the
  denial stands with the new numbers written into it."
generated_by: measurement
proposed_on: 2026-10-03
---

# kimi-k3's hang denial may have been the SDK retry

The deny and the `glm-5.3` denial on NIM (p90 243 s) were decided on latencies that include the SDK's hidden
retries. Re-measure after the fix before treating NIM's strongest models as unusable. Out of scope: editing
providers.yaml here (it is the owner's file and is edited from the panel).

## Re-measured 2026-10-04 (operator), after chain_deadline max_retries=0 (4d4508c (archive: «fix: chain_deadline counts the SDK retries; Mistral gets no empty…»))

Direct NIM calls, ~22k prompt tokens with one tool, no SDK retries:
- kimi-k3: 429 on the first try, then 110.8 s, tool call correct.
- glm-5.3: 161.6 s, then a 240 s read timeout.

The slowness is real on NIM, not the hidden retry. With a 120 s step timeout neither can head a room lane. The denials stand. Consequence for rig-model-2026-10-03-lanes-serve-their-weakest-model: do not install the auto-router head ban as written - openrouter/free merged 4 of 9 rooms against 9 of 38 on nemotron-3-super, and without kimi/glm the ban hands the head to nemotron-3-super (agentic 11.2). Keep the ladder skip-same-model and served measurement parts.

## Closed 2026-10-13 (triage): done

Evidence: Re-measured 10-04 after 4d4508c0 (archive: «fix: chain_deadline counts the SDK retries; Mistral gets no empty…») (commit 2561f95b (archive: «docs: kimi-k3 and glm-5.3 re-measured without SDK retries - still too…»)): denials stand, nothing left
