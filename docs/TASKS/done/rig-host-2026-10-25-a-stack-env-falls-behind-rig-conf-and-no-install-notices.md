---
id: rig-host-2026-10-25-a-stack-env-falls-behind-rig-conf-and-no-install-notices
project: free-llm
source: operator
severity: major
status: done
resolved_on: 2026-10-25
outcome: "rig-stack-env rewrites a fill value that differs from rig.conf and prints CHANGED-STACKS; rig-ship runs it on CT 109 after every ship, recreates oh-telegram on change and never the canvas (says what it owes). INSTALL PENDING (not shipped)."
depends_on: []
evidence:
  - "CT 109, 2026-10-25 17:45 UTC: /etc/rig.conf says APP_HOST_PROJECTS_ROOT=/opt/data/projects (the root rename window), but /opt/stacks/oh-telegram/.env (last written 2026-10-22) had no APP_HOST_PROJECTS_ROOT and no KIT_MIRROR, and agent-canvas/.env had no SHARED_ROOTS. The bridge container has no mount of /etc/rig.conf, so rigcore.common.config.CANON_ROOT fell back to the old default /opt/data/cloud/mega/Domains."
  - "Effect: every `git.branch_head` the bridge asked the canvas for failed (`fatal: cannot change to '/opt/data/cloud/mega/Domains/...'`), so `review_approval_stale` refused every bound approval ('голову гілки не прочитав'). From the window (~15:00 UTC) every merge, automatic or pressed, was refused; the auto-merge pass logged condition_runs=0 every minute."
  - "Repair, 17:47 UTC: `python3 devtools-stacks/host-scripts/rig-stack-env --apply` from the CT 109 kit checkout wrote the three values, `docker compose up -d` in /opt/stacks/oh-telegram recreated the bridge; merge_allowed then read heads again. agent-canvas was not recreated (its fallback already lists every root alias; rooms were live)."
  - "Two causes in the code: rig-ship lists host-scripts/rig-stack-env as NOT_LIVE and never runs it, and rig-stack-env's `fill` writes a derived value only when the .env lacks it, so a value that rig.conf changed later (a root rename) stays stale even after a run."
acceptance: "rig-ship runs rig-stack-env --apply on CT 109 from the kit checkout on every ship; a derived (fill) value that differs from what rig.conf now derives is rewritten, and the run names each stack whose .env changed; rig-ship recreates oh-telegram (`docker compose up -d`) when its .env changed and says for agent-canvas that it needs `up -d --force-recreate` between rooms (never recreates it under live rooms). A fixture test holds: a stale fill value is rewritten, a minted key or a declared value is never touched. A check after the next root change shows the bridge's CANON_ROOT equal to rig.conf."
generated_by: operator
proposed_on: 2026-10-25
priority: P1
estimate_h: 2
---

# A stack's .env falls behind rig.conf and no install notices

Settings reach the containers this way: rig.conf → `rig-stack-env` → each stack's `.env` → compose. The bridge has no mount of
`/etc/rig.conf` (a single-file bind would keep the old inode after an atomic rewrite), so this chain is the only way a setting
gets into a container. Two things are missing from it:
- No install runs `rig-stack-env`.
- `rig-stack-env` never updates a value that is already set.

So when the root rename window changed rig.conf, the bridge kept the old root. From then on it could not read a single branch head, and
every merge was refused until the operator ran the script by hand.

The fix is to make the chain part of every ship: run `rig-stack-env --apply` there, keep the derived values equal to rig.conf, and recreate
the bridge when its `.env` changed. The canvas is recreated only between rooms, so a ship names that as a step still owed.
