---
id: rig-host-2026-09-23-every-gateway-restart-is-a-full-outage-for-its-whole-drain
project: free-llm
source: measurement
severity: major
evidence:
  - "Stops of litellm.service since TimeoutStopSec=150 (2026-09-22 21:05 to 2026-09-23 02:50): 19 stops.
    Stop duration p50 87.4 s, p90 150.2 s. 6 were killed at the 150 s wall. Every drain was in `Waiting
    for connections to close` (live requests). Idle keep-alive connections are not the cause: uvicorn's
    `shutdown()` closes a connection with no request in progress at once."
  - "uvicorn closes the listening socket when shutdown starts. For the whole drain, every new request from
    every room gets `connection refused`. Under TimeoutStopSec=15 (2026-09-16..22) stops had a p50 of
    7.2 s but cut requests in flight. The 150 s bound was a deliberate trade
    (rig-model-2026-09-22-the-restart-is-deferred-an-hour-to-protect-what-it-then-kills) and was not
    undone here."
  - "Downtime from stop to readiness, summed per day from the journal: 900 / 1322 / 2231 / 1008 / 534 /
    428 / 1821 s for 2026-09-16..22, and 896 s in the first three hours of 09-23."
  - "The LiteLLM 1.99.0 routes that could change the router without a restart (`/model/new`,
    `/model/update`, `/model/{id}/update`, `/model/delete`, `/config/update`) all refuse unless
    `store_model_in_db` is true (checked in model_management_endpoints.py on the host). There is no live
    path while config.yaml is the source of truth."
acceptance: "A restart through `litellm-reload` refuses no connection. A client that loops `/health/readiness`
  and one short completion every 0.5 s through a forced reload sees zero refused connections and zero 5xx.
  The drain of the old process still completes, or is still bounded at 150 s, for the requests it holds."
generated_by: measurement
proposed_on: 2026-09-23
---

# Every gateway restart is a full outage for its whole drain

Cutting the number of restarts (rig/.fewer-gateway-restarts.py, 2026-09-23) reduces how often this
happens. It does not reduce what each restart costs, because the old process stops listening before it
starts to drain.

Option A: hand over between two processes. Start the new proxy on a second port, wait until
`/health/readiness` answers, point the listener at it, then stop the old one and let it drain with nothing
new arriving. The listener could be a small front on :4000 (haproxy, or nginx `stream`), or the socket
could be held by systemd (`.socket` unit) if the LiteLLM CLI can be made to accept an inherited fd. Its
CLI does not expose `--fd` today, so this needs checking.

Option B: move the router to `store_model_in_db` and apply routing changes through the API. That would
make the DB a second source of truth next to the seven tools that write config.yaml, and that trade was
already weighed and declined on 2026-09-22.

Option A leaves the source of truth alone, so try it first.

## Closed 2026-10-13 (triage): merged into rig-host-2026-10-04-a-front-on-the-gateway-port-for-handover-and-later-mirroring

Every requirement and acceptance item was carried to the target under `## Merged from rig-host-2026-09-23-every-gateway-restart-is-a-full-outage-for-its-whole-drain.md (2026-10-13)`.
