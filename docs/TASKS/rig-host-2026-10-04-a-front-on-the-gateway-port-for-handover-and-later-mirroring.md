---
id: rig-host-2026-10-04-a-front-on-the-gateway-port-for-handover-and-later-mirroring
project: free-llm-studio
source: analysis
severity: major
evidence:
  - "docs/research/2026-10-04-gateway-replacement-options.md: the recommendation is to stay on LiteLLM 1.99.0
    and earn any migration with a mirror. Every candidate needs a place where traffic can be split, and none
    removes the restart outage by itself."
  - "rig-host-2026-09-23-every-gateway-restart-is-a-full-outage-for-its-whole-drain: stop p50 87 s, p90 150 s,
    new connections refused for the whole drain, 428-2231 s of downtime a day; LiteLLM's /model/* routes refuse
    without store_model_in_db. Option A (handover between two processes) was left untried."
acceptance: "(1) a front owns the gateway's public port and LiteLLM listens on a second local port; clients and
  every tool keep the same URL and keys. (2) A forced litellm-reload under a probe that loops /health/readiness
  and one short completion every 0.5 s shows zero refused connections and zero 5xx; the old process still
  drains its in-flight requests. (3) The front can send a configurable percentage of chat requests to a second
  upstream as a fire-and-forget mirror (default 0%); the room's answer always comes from LiteLLM. (4) Rollback
  is one command that points clients back at the LiteLLM port. Tried first on a test slot (109/105), not on
  104, and no test run locally."
generated_by: research
proposed_on: 2026-10-04
priority: P1
estimate_h: 8
triage: "Nothing built: no haproxy or nginx front in the repo, only the research doc docs/research/2026-10-04-gateway-replacement-options.md; litellm-reload still restarts in place, no handover, mirror split or rollback command (2026-10-18)"
---

# A front on the gateway port, for restart handover now and a mirror later

First step of the plan in `docs/research/2026-10-04-gateway-replacement-options.md` (section 6, step 1). It
absorbs Option A of the restart-outage task, and the same front is where a Bifrost shadow (and any later canary
split) attaches, so no client changes URL again. Do not start the Bifrost steps from this task: they need the
owner.

Open points to settle first: haproxy against nginx `stream` (SSE streaming and 300 s reads must pass through
untouched); how `litellm-reload` starts the new process on the second port and flips the front only on
`/health/readiness`; and that keys and the `x-litellm-spend-logs-metadata` header survive the front.

## Merged from rig-host-2026-09-23-every-gateway-restart-is-a-full-outage-for-its-whole-drain.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-host-2026-09-23-every-gateway-restart-is-a-full-outage-for-its-whole-drain.md` (full text preserved there).

The front task absorbs Option A of the source (a front on the gateway port so a litellm restart is not a full outage for its drain). Live check 2026-10-13: litellm still listens directly on 0.0.0.0:4000, no haproxy/nginx.

### Acceptance carried from the source

> A restart through `litellm-reload` refuses no connection. A client that loops `/health/readiness` and one short completion every 0.5 s through a forced reload sees zero refused connections and zero 5xx. The drain of the old process still completes, or is still bounded at 150 s, for the requests it holds.

### Source text

> # Every gateway restart is a full outage for its whole drain
>
> Cutting the number of restarts (rig/.fewer-gateway-restarts.py, 2026-09-23) reduces how often this
> happens. It does not reduce what each restart costs, because the old process stops listening before it
> starts to drain.
>
> Option A: hand over between two processes. Start the new proxy on a second port, wait until
> `/health/readiness` answers, point the listener at it, then stop the old one and let it drain with nothing
> new arriving. The listener could be a small front on :4000 (haproxy, or nginx `stream`), or the socket
> could be held by systemd (`.socket` unit) if the LiteLLM CLI can be made to accept an inherited fd. Its
> CLI does not expose `--fd` today, so this needs checking.
>
> Option B: move the router to `store_model_in_db` and apply routing changes through the API. That would
> make the DB a second source of truth next to the seven tools that write config.yaml, and that trade was
> already weighed and declined on 2026-09-22.
>
> Option A leaves the source of truth alone, so try it first.

## Audit 2026-10-26 (REAL)

Nothing built (no front in the repo; litellm-reload still restarts in place). Fresh measurement 2026-10-26 on CT 104: litellm "Started" 31 times on 2026-10-24, 27 on 10-23, 22 on 10-22, 24 on 10-20 (13-31 a day); litellm-reload-why in the 7 days to 10-26 shows 126 restarts, 102 of them why=model-plan, 13 rig-ship, 4 core. Every restart is a gateway gap for in-flight room calls; 24 h gateway errors: Timeout 4912, chain_deadline 2196, RateLimitError 96.
