---
id: rig-canvas-2026-09-23-the-canvas-secret-key-was-echoed-into-an-agent-transcript
project: free-llm
source: incident
severity: minor
evidence:
  - "2026-09-23, while building rig-update: a read-only probe of LXC 109 ran `docker exec agent-canvas sh -c
    \"env | grep -E '^(VERSION|OH_|...)'\"` to find the canvas's version. `OH_` also matched `OH_SECRET_KEY`, and
    its value was printed into that agent session's output. It was not written to any file, the repo or the
    MEGA mirror. It exists only in the session transcript on the workstation (outside MEGA)."
  - "rig-update itself never reads container environments. It takes the version from the image's
    `org.opencontainers.image.version` label through the registry, so this cannot recur through it."
acceptance: "The owner decides whether a workstation transcript counts as exposure. If it does,
  OH_SECRET_KEY in /opt/stacks/agent-canvas/.env is rotated. The canvas re-encrypts or re-issues whatever the
  old key protected (secrets.json, `secrets_encrypted` conversation payloads): check before rotating, and
  prove afterwards with canvas-verify and one conversation created end to end."
generated_by: incident
proposed_on: 2026-09-23
status: rejected
outcome: "owner decision 2026-09-27: this is a local rig on a local server, no key rotation is wanted; the never-print-secrets rule still stands."
---

# The canvas secret key was echoed into an agent transcript

A grep pattern that was too wide. The lesson is already the rig's rule: never print a key value, and
match an exact variable name, never a prefix.
