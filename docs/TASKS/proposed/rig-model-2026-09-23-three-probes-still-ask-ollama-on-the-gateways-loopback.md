---
id: rig-model-2026-09-23-three-probes-still-ask-ollama-on-the-gateways-loopback
project: free-llm-studio
source: measurement
severity: low
depends_on: [rig-model-2026-09-22-the-ollama-address-is-written-in-four-places-and-the-panel-sets-a-fifth]
evidence:
  - "Since 2026-09-23 the routing reads Ollama's address from one variable (`OLLAMA_BASE_URL` in
    /etc/litellm/.env, read by `ollama_base()` in model-plan, model-catalog and model-bootstrap), and the
    live config's six ollama deployments carry `http://192.168.1.112:11434`. `ss` during a `fast-local`
    call showed 1 proxy connection to 192.168.1.112:11434 and 0 to the loopback forwarder."
  - "Three tools that measure the local model still hard-code the gateway's loopback:
    `model-probe:124` and `model-score:44` (`http://localhost:11434/v1/chat/completions`) and
    `model-setup:86,329` (`/api/tags`, and the message `Ollama does not answer on localhost:11434`).
    They work today only because `ollama-remote.socket` forwards the loopback to LXC 110. On a gateway
    set up from LOCAL-MODEL.md without the forwarder, the probe would call ollama dead while the routing
    sends it traffic - and model-plan reads the probe."
  - "`ollama-watchdog:15` defaults to `http://localhost:11434` through `OLLAMA_WATCHDOG_URL`; it is
    disabled on this gateway since the move, so it is listed, not measured."
acceptance: "model-probe, model-score and model-setup read the same `ollama_base()` (same text as the three
  tools already patched); proven by stopping `ollama-remote.socket` for one probe run of each and seeing
  the ollama rows answer, then starting it again."
generated_by: measurement
proposed_on: 2026-09-23
priority: P2
estimate_h: 1
triage: "localhost:11434 at model-probe:108, model-score:100, model-setup:98,326 (2026-10-13)"
---

# Three probes still ask Ollama on the gateway's loopback

The routing now follows one variable for Ollama's address. The tools that decide whether Ollama is alive
do not: they still ask `localhost:11434`, and they get an answer only because a forwarder on the gateway
passes that port to the model host.

Fix: copy the `ollama_base()` reader into `model-probe`, `model-score` and `model-setup`, and use it
for their Ollama URLs and for the model-setup message. After that the forwarder can be dropped safely.
