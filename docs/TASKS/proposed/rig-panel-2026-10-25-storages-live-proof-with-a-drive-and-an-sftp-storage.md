---
id: rig-panel-2026-10-25-storages-live-proof-with-a-drive-and-an-sftp-storage
project: free-llm-studio
source: operator
severity: minor
priority: P2
estimate_h: 2
depends_on: []
evidence:
  - "Design 2026-10-25 section 9, s9 proof: one Drive and one SFTP storage made from the panel. Built 2026-10-25; proved on VM 105 with a scratch `local` storage only (rcd on a unix socket, encrypted config, a pull as a transient unit, a bisync resync dry run), then removed."
  - "Spike 2026-10-25 (scratch config): the Drive type's state machine asks config_shared_client_id first: 'rclone's shared Google Drive client_id is being retired and will stop working during 2026', then config_is_local, then config_token whose help names `rclone authorize \"drive\"`."
  - "VM 105 has no /var/lib/systemd/credential.secret yet: the first sealed secret (any of v1's or v2's) makes it through `systemd-creds setup`; projects-secrets.toml backs it up."
acceptance: "From the panel over https: an SFTP storage (password typed in the form) and a Drive storage with the owner's own client id ('In production') signed in through `oauth-start`/`oauth-relay`; both tested (bisync capability shown); one pull from each into a scratch project, removed after; nothing in clear in any answer, log or file (names, lengths only)."
generated_by: operator
proposed_on: 2026-10-25
---

# Prove the Storages page live: one SFTP and one Drive storage

Needs the owner at the browser (the Drive sign-in) and his own Google client id. Run after the v2 ship.
