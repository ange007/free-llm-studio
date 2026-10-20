---
severity: major
---

# A plan write restarts the proxy: 149 restarts in 72 hours, each about 30 s of no gateway

Measured by the independent pre-install review on LXC 104, 2026-10-06: `litellm` restarted 149 times in 72 h, and the listener was down for about 30–33 s each time (for example, "Shutting down" at 22:15:00, up again at 22:15:32). That is about two outages an hour.

Every `model-plan --apply --write` ends in "Proxy restart: ok", and so does a `quota-replan`, which writes the plan whenever a quota window changes. A room call that lands in the gap fails. With the SDK's retries cut to fail fast, that room goes to `error` (see the bridge review of 2026-10-06).

## Acceptance
- **No restart when no deployment changed.** A write that changes only comments, order-irrelevant fields or the membership file does not restart the proxy.
- **Changed deployments are applied without a restart where LiteLLM allows it.** Candidates are the router's model add/update/delete API and its config reload. Measure first which of these LiteLLM 1.99.0 supports with our config (callbacks, `chain_deadline`, `quota_gate`), and use them where they work.
- **A restart that is still needed**, such as a new callback module:
  - waits for in-flight requests, as `litellm-reload` does today;
  - is rate-limited (at most N per hour, as policy data);
  - is batched: several plan writes within a short window give one restart.
- **Counted.** The restart count per day is published, for example in the panel's "Now" page or in quota-watch's state, so a regression shows.
- **Tests.**
  - A write that changes nothing deployable does not restart.
  - Two writes within the window give one restart.

## Closed 2026-10-13 (triage): merged into rig-model-2026-10-11-model-plan-rewrites-the-lane-membership-about-once-an-hour

Every requirement and acceptance item was carried to the target under `## Merged from rig-model-2026-10-06-a-plan-write-restarts-the-proxy-149-times-in-72-hours.md (2026-10-13)`.
