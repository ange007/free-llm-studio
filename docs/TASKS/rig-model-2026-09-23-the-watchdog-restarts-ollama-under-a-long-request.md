---
id: rig-model-2026-09-23-the-watchdog-restarts-ollama-under-a-long-request
project: free-llm-studio
source: measurement
severity: major
depends_on: []
evidence:
  - "`ollama-watchdog` (`devtools-stacks/litellm/ollama-watchdog`) probes with `curl -m 90` and runs
    `systemctl restart ollama` when the probe does not answer. CT 110 runs `OLLAMA_NUM_PARALLEL=1`, so the
    probe queues behind whatever request is running."
  - "`/var/log/ollama-watchdog.log` on CT 110 (192.168.1.112), 2026-09-22/23: `probe returned '000' after
    90s - restarting ollama` at 23:37:28, 23:48:19 and 00:09:19 UTC, during the local-model bench, each
    while one bench request was running (the 00:09 one had run 5m50s and ended `500` in the journal at
    the restart). Two more earlier the same evening (20:35:59, 20:59:19)."
  - "Requests over 90 s are normal on this host: reading a 6k-token prompt takes 40-180 s depending on the
    model (measurements/local-model-bench-2026-09-23.md), and the gateway's local lanes allow 300 s."
acceptance: "A request that is running and producing tokens is not restarted: with one 3-minute request in
  flight, the watchdog's run neither restarts Ollama nor fails the request, shown by the journal and the
  request's own 200. A real wedge (model loaded, runner idle, nothing answering) is still restarted,
  shown by reproducing one (a prompt longer than num_ctx on gemma3:4b hung the runner in the bench)."
generated_by: measurement
proposed_on: 2026-09-23
priority: P1
estimate_h: 2
triage: "Still open: ollama-watchdog:12,40 restarts ollama after a failed curl -m 90 with no /api/ps busy check; dc5a7e89 (archive: «fix: the floor measures what a model occupies, and the watchdog…») only fixed the probe num_ctx; no test (2026-10-18)"
---

# The watchdog restarts Ollama under a long request

The probe cannot tell "busy" from "wedged": with one request slot, a busy runner and a dead one both
leave the probe unanswered. The restart then kills the one request that was doing work.

Shapes worth trying: ask `/api/ps` first (it answers while a request runs) and only probe when nothing
is loaded or the runner has been idle; or look at the runner's CPU/GPU activity (a wedged runner in the
bench sat idle at 45 C, a working one keeps the iGPU at ~85 C); or run the probe on a second slot.

## Audit 2026-10-26 (REAL)

Still open 2026-10-26: devtools-stacks/litellm/ollama-watchdog restarts ollama after a failed probe (line 39-40) with no /api/ps busy check. /var/log/ollama-watchdog.log shows "restarting ollama" 45 times on CT 104 and 10 on CT 110 in the retained log.
