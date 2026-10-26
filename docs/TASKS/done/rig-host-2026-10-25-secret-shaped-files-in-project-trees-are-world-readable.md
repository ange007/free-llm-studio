---
id: rig-host-2026-10-25-secret-shaped-files-in-project-trees-are-world-readable
project: free-llm-studio
source: review
severity: major
priority: P2
estimate_h: 2
depends_on: []
evidence:
  - "Live 2026-10-25 evening: shared-perms-guard --secrets --dry-run on VM 105 lists nothing - no world-readable secret-shaped file is left. Open: .debris copies are narrowed, not removed or excluded."
  - "VM 105, 2026-10-25 (project-sync design review, read-only): kontrl/storage/oauth-private.key 0777, vicus/storage/oauth-private.key 0777, kontrl/storage/oauth-public.key 0777; free-llm/devtools-stacks/etc-openhands/app-server.env 0644; 5 copies of hooks.env under free-llm/.debris/2026-10-{18,21,22}/. free-llm/keys.md was 0644 and was set to 0640 by hand on 2026-10-25."
  - "shared-perms-guard skips secret-shaped names (PRIVATE_WORDS) so it never WIDENS them, but nothing NARROWS one that is already wide. An SFTP/WebDAV account and synced storages are planned (docs/design/2026-10-25-project-sources-and-sync.md), which makes world-readable secrets reachable."
acceptance: "shared-perms-guard (or one owner beside it) narrows secret-shaped files under the projects root to 0640/0600 keeping what the app containers need to read (check each app's uid/gid before narrowing - laravel passport keys must stay readable by the app user), the same shapes secretmask/the secret registry know; a check lists any world-readable secret-shaped file as a finding; .debris copies of secrets are removed by the GC or excluded; tests on fixtures; a dry run on VM 105 lists exactly the files above."
generated_by: operator
status: done
resolved_on: 2026-10-26
outcome: "rig-apphost-gc removes secret-shaped .debris copies older than sync.debris_secret_keep_days (default 7), journaled by name; `--debris --dry-run` lists them; narrowing was done 2026-10-25."
proposed_on: 2026-10-25
---

# Secret-shaped files in project trees are world-readable

Found while reviewing the project-sync design. Nothing narrows a secret file that is already wide open.
