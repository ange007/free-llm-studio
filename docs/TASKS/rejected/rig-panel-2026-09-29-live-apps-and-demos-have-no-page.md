---
id: rig-panel-2026-09-29-live-apps-and-demos-have-no-page
project: free-llm
source: measurement
severity: important
evidence:
  - "2026-09-28 21:05 to 22:26 UTC: the live vicus site answered 502 on every request (a demo container aliased `app` on the shared proxy network, fixed 00753a1 (archive: «fix: a demo named app hijacks the live apps' nginx»)), and nothing on the panel or in the notices said so."
  - "Owner, the same day: 'can I see a current demo now?' The answer needed `docker ps` and `sk-run up` on VM 105. pie-js-demo had no container, a deleted compose.demo.yaml, a stale lock file and a red build (pie-js-23)."
acceptance: "a new /apps page lists the live apps (kontrl, vicus) with a probe every few minutes (HTTP status of / and /up, latency, since when) and every demo/preview stack (URL, built commit and time, fresh / N commits behind / build failed with its first error line, a rebuild button calling sk-run up); a live app down for more than 5 minutes raises one action-tier notice; proven by a tier-3 test and by the live page showing pie-js-demo's built commit."
generated_by: measurement
proposed_on: 2026-09-29
---

# Live apps and demos have no page

Part of docs/research/2026-09-29-panel-information-architecture.md.

Merges out of scope. The demo rebuild after merge is rig-apphost-2026-09-28-a-merge-leaves-the-demo-stale-and-nobody-knows; this page shows its result.


## Closed 2026-10-13 (triage): obsolete

Reason: site-watch (+timer) notices a down site; demos tab dash.html:1468 with up/down. No probe table, accepted
