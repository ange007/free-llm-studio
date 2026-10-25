---
id: rig-ship-2026-10-25-a-single-file-bind-mount-keeps-the-old-file-after-a-ship
project: free-llm-studio
source: operator
severity: moderate
priority: P2
estimate_h: 3
depends_on: []
evidence:
  - "devtools-stacks/serverkit-mcp/compose.yaml:23 bind-mounts ONE file, /root/.openhands-canvas/hooks/obs_trim.py, at /app/obs_trim.py. rig-ship writes a file by `mv -f tmp dst` (script_write): a new inode. A single-file bind mount keeps the inode it was made with, so the container reads the OLD file until it is recreated - and server.py imports it once at start anyway."
  - "2026-10-25 (read on CT 109): host and container md5 are equal today (ec6e7c39...; the file last changed 10-07, the container started 10-21). The toolchain packs step s2 changes obs_trim.py (PARSER_KEEP): that change reaches serverkit only when the container is next recreated - by the s5 server.py change (G1: baked-files sync rebuilds it), or by hand."
acceptance: "(1) rig-ship knows which live files a running compose stack bind-mounts as a single file (`baked-files list --stack <s>` prints each service's binds) and, after writing one, recreates that service (`docker compose up -d --force-recreate <service>`, quiesced like a baked sync) - or writes such a file in place (`cat >`, as the rigcore installer does for bridge.py). (2) A test ships obs_trim.py and sees the recreate (or the in-place write) planned. (3) After a ship, `docker exec serverkit-mcp md5sum /app/obs_trim.py` equals the host file."
generated_by: operator
proposed_on: 2026-10-25
---

# A single-file bind mount keeps the old file after a ship

The trimmer every room's test output goes through is one file shared by a canvas hook and the serverkit-mcp container. rig-ship replaces
a file by rename, which a single-file bind mount never sees: the container keeps the inode it started with. Found while adding the
result parsers' keep patterns to obs_trim.py (toolchain packs s2); filed rather than widened into that step.
