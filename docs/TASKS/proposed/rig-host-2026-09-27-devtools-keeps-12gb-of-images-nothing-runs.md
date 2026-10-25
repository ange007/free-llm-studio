---
id: rig-host-2026-09-27-devtools-keeps-12gb-of-images-nothing-runs
project: free-llm-studio
source: owner-request
severity: medium
depends_on: []
evidence:
  - "**Measured 2026-09-27 02:00 EEST**, `docker system df` inside CT 109 devtools (via proxmox-mcp):
    Images 18 total, 12 active, 22.41GB, **12.25GB (54%) reclaimable**; Build Cache 955.9MB, 410.3MB
    reclaimable. CT 109 rootfs: 40G, 30G used, 7.6G free (80%)."
priority: P2
estimate_h: 1
triage: "still true but smaller: docker system df in CT 109 now shows 20 images, 12.97 GB (55%) reclaimable, build cache 485 MB; rootfs is 69G with 38G used (57%), so the 80% urgency is gone. Part of it is kept on purpose (agent-canvas <none> 5.43 GB and agent-server:1.36.0-python 5.69 GB are rollbacks, see done/rig-canvas-27), and stack-update.sh already prunes dangling images only; acceptance must name which images may go (2026-10-18)"
---

# devtools keeps 12 GB of images nothing runs

CT 109 runs OpenHands. Its sandbox and runtime images pile up with every image bump, and nothing in the
rig removes the superseded ones. At 80% of a 40G rootfs, a few more bumps fill the container.

## What to do

Add image hygiene to the rig's own maintenance: after an OpenHands or sandbox image update, remove the
superseded images (`docker image prune -f`, plus old tags of the runtime image). Tagged images that a
container still references must stay.

## Acceptance

After an image bump, `docker system df` in CT 109 reports under 2 GB of reclaimable images.
