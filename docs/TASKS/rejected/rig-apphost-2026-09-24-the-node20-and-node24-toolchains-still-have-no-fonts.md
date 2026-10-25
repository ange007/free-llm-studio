---
id: rig-apphost-2026-09-24-the-node20-and-node24-toolchains-still-have-no-fonts
project: free-llm
source: measurement
severity: minor
evidence:
  - "2026-09-24: sk-run's `node22` toolchain became rig-node22 (node:22-slim + pinned DejaVu) because
    node:22-slim has no font file and `canvas` measured `100px sans-serif` as wide as `10px`
    (rig/.a-component-gate-can-go-green.py). `node20` (node:20-slim) and `node24` (node:24-slim) are the
    same slim Debian images and got nothing: tool_image_built only uses an image for a toolchain that has
    a Dockerfile in /usr/local/lib/sk-images/<name>/, and only node22 has one."
  - "No project declares node20 or node24 today (every node component falls back to node22), so nothing
    is red because of it yet."
acceptance: "A project that declares `node20` or `node24` in `.freellm/toolchain` runs on an image with
  the same pinned fonts as rig-node22 (a Dockerfile per toolchain beside node22's), or the choice not to
  is written down next to tool_image."
generated_by: measurement
proposed_on: 2026-09-24
priority: P2
estimate_h: 1
triage: "`/usr/local/lib/sk-images/` holds only node22 and php83; repo `app-host-scripts/images/` same (2026-10-13)"
---

# The node20 and node24 toolchains still have no fonts

The first project to switch its toolchain would see its canvas text tests fail the way pie-js's did, with
nothing in the output saying that fonts are the reason.

## Rejected 2026-10-25



node20 and node24 are no packs any more: no project named them and the owner dropped them with the node move onto the pack runner

(toolchain packs s6; `rig-retired.conf` removes their folders on VM 105). A new node version is made from the node template, which carries

the fonts and Chromium's libraries (`toolchains/_templates/node`).
