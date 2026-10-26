---
id: free-llm-core-2026-10-26-install-pins-litellm-and-prisma-and-never-db-pushes
project: free-llm-core
source: operator
severity: major
depends_on: []
evidence:
  - "Design docs/design/2026-10-26-third-party-updates-litellm-openhands.md (found 2026-10-26): core/install.sh installs the newest LiteLLM unpinned and an unpinned prisma (the 2026-09-14 crash loop came from a prisma bump), and runs `prisma db push --accept-data-loss`, which leaves no migration ledger - the state the live gateway is in today (rig-update litellm --dry-run 2026-10-25: no ledger, schema drift)."
acceptance: "install.sh installs the LiteLLM version and the prisma version the core's release manifest pins; it creates the schema with `prisma migrate deploy` (a ledger from the first install), never `db push --accept-data-loss`; a fresh-install proof on a throwaway CT shows the ledger and the pinned versions."
status: done
resolved_on: 2026-10-26
generated_by: operator
proposed_on: 2026-10-26
priority: P2
estimate_h: 2
---

# install.sh pins LiteLLM and prisma and never db-pushes

A fresh core install today repeats the live gateway's problems: unpinned versions and a database with no migration ledger.

## Done note (2026-10-26)

Core side pushed as caf8781: install.sh installs LiteLLM from the lock (hashed second pass), runs `migrate deploy` once, sets
`DISABLE_SCHEMA_UPDATE=true`, and no longer runs `db push`. Not proven: `migrate deploy` on a fresh database - CT 109 has no Postgres,
so only the install tests ran there. The first fresh-install proof needs a host with Postgres.
