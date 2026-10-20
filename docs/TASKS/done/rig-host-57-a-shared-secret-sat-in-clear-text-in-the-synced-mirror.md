---
id: rig-host-57-a-shared-secret-sat-in-clear-text-in-the-synced-mirror
project: free-llm
source: measurement
severity: major
evidence:
  - "Found by an independent review agent auditing provisioning/canvas config. `devtools-stacks/
    agent-canvas/compose.yaml` carried the bridge's webhook auth token (32 hex characters, the value
    `bridge.py`'s `WEBHOOK_TOKEN` env var is compared against on every inbound event) as a literal inside
    the `OH_WEBHOOKS` JSON string - the other three secrets in the same file are correctly `${VAR}`
    indirections. This file is git-tracked and MEGA-synced, so the value was in both the repo history
    and the cloud mirror in clear text. Naming the field and its length only, per standing instruction -
    the value itself is not repeated here or anywhere it was handled."
  - "`stacks-backup`'s secret refusal is filename-based (id_*, *.pem, *.key, .env*) plus a 'BEGIN ...
    PRIVATE KEY' sniff - neither catches a secret embedded inside a tracked config file, which is a
    different failure mode from the one that guard was built for."
acceptance: "the token is sourced from an untracked .env, not a literal in a git-tracked file - proven by
  the compose.yaml diff carrying only ${BRIDGE_TOKEN} and the running container's actual header value
  unchanged (webhook auth keeps working, verified against real bridge traffic)."
generated_by: measurement
---

# Fixed forward: the value now lives only in an untracked .env

`devtools-stacks/agent-canvas/compose.yaml`'s `OH_WEBHOOKS` literal was replaced with `${BRIDGE_TOKEN}`,
matching how `LOCAL_BACKEND_API_KEY` is already handled two lines below it. The actual value was moved
into `/opt/stacks/agent-canvas/.env` on LXC 109 (untracked, `chmod 600`, the same file `LOCAL_BACKEND_API_KEY`
already lives in) - transplanted directly on the host, without printing it, from the compose.yaml literal
that was about to be replaced. `docker compose up -d --force-recreate agent-canvas` picked it up
correctly (confirmed the running container's env has the real value substituted, not the literal
`${BRIDGE_TOKEN}` placeholder, and that bridge traffic kept working afterward - `agent_final_response`,
`events/search` calls against real rooms all still 200). Same edit applied to the mirror.

## Left for the owner: whether to rotate

Fixing forward stops the value from appearing in any *future* commit or sync, but it does not erase it
from this repo's existing git history or from whatever the MEGA mirror already carries in older synced
copies - the same shape of question as the provider-key exposure this rig hit earlier (`keys-on-the-mega-
mirror`, closed 2026-09-09 with "видали з мега, ротація не потрібна, мега це особисте" - delete from MEGA,
no rotation needed, personal). This is a different case worth a separate decision, not the same answer by
default: it is not a third-party provider credential, it is a secret this rig fully controls on both ends
(the bridge checks it, the canvas sends it), rotating it costs nothing but updating two files, and unlike
a provider key its blast radius if reused maliciously is limited to spoofing the LAN-only webhook.
Whether that is worth doing is the owner's call, not assumed here.
