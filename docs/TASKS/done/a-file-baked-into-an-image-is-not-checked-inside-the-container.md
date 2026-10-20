---
id: a-file-baked-into-an-image-is-not-checked-inside-the-container
project: free-llm
source: measurement
severity: major
status: done
resolved_on: 2026-10-12
outcome: "baked-files classifies bind vs COPY and rebuilds on a difference; stack-update.sh runs it; deploy_parity has container rows reporting differ_in_container. Full suite 4705 passed, 36 skipped. INSTALL PENDING (not pushed, not installed)."
evidence:
  - "2026-10-11/12: /opt/stacks/serverkit-mcp/server.py on 109 matched the repo, the running container's /app/server.py was the 10-04 build. `docker compose restart` and `up -d` do not rebuild. The gate's per-package test runs silently used the workspace root script for a day and `follow_demos` was absent."
  - "deploy_parity compared only the host file; stack-update.sh never rebuilt a service whose COPY'd file changed."
---

# What changed

- `devtools-stacks/host-scripts/baked-files` (stdlib python): a pure classifier (`classify_service`) - a compose service plus its Dockerfile (file, `dockerfile_inline`, multi-stage `COPY --from=<stage>`, `--target`, dir/glob/JSON/continued COPY) gives `baked` (COPY, nothing covers the path), `shadowed` (COPY but a mount covers the path: restart is enough) and `binds`. `list` / `check` / `sync` run it on a host through `docker compose config` and `docker exec md5sum`; `sync` rebuilds only the services that differ with `up -d --build <service>` (through goal-watch-quiesce for oh-telegram), re-checks, exits 2 if the container still differs.
- `stack-update.sh`: after each stack's `up -d`, `baked-files sync`; a failure is logged and told in the run's CHANGES message.
- `rig/mcp/hosts.toml`: new row kind `container = "<compose project>/<service>"` + `container_path`; rows for every baked file of the repo's stacks (serverkit-mcp, conversation-mcp, websearch-mcp, snippet-mcp x2), host rows added for the ones that had none, and rows for baked-files and stack-update.sh.
- `rig/mcp/rig_ops.py` `deploy_parity`: container rows are compared with `docker exec` (container found by compose labels) and report match / `differ_in_container` / missing_in_container / not_running.
- `tests/test_a_baked_file_is_checked_inside_the_container.py`: classifier cases, the map is complete against the repo's own compose files (a new stack that bakes a file without a row fails), container-state and sync behaviour.

# Inventory 2026-10-12

109: serverkit-mcp, conversation-mcp, websearch-mcp bake `/app/server.py`; snippet-mcp bakes `/app/server.py` and `/app/write_code.py`; oh-telegram COPYs bridge.py but a bind mount covers `/app/bridge.py` (restart is enough). agent-canvas, proxy, searxng, ntfy, playwright-mcp, homarr, code-server run pulled images (binds only). 104 has no docker. 105 (read-only look): server-mcp bakes 2 files (match); the pie-js-demo preview has 7 `differ_in_container` files (a demo built from a project context, not part of the rig's stacks).

# Limits, still open

- A `RUN` after a `COPY` that rewrites the file makes the md5 differ forever; `sync` then fails loudly rather than rebuilding in a loop each run. None of the 109 stacks does this.
- One-off patch scripts in rig/ that write `/opt/stacks/<stack>/<baked file>` do not call `baked-files sync`; the next stack-update run (or running it by hand) does the rebuild. Make those scripts end with `baked-files sync --stack <name>`.
- app-host-scripts/images/* and .images/* Dockerfiles are built by host scripts, not compose; no COPY of a repo file in them today.
