---
id: rig-repo-2026-09-27-rooms-can-use-the-owners-shared-mcp-servers-and-skills
project: free-llm-studio
source: owner-request
severity: low
depends_on: []
blocked_on: "owner decision: where agent-toolkit is published (git remote) so a rig can fetch a pinned ref."
evidence:
  - "Owner rule (2026-09-27): free-llm and devtools-stacks carry only what free-llm itself needs.
    General skills and MCP servers live in a separate repo, `agent-toolkit` (owner's machine:
    D:\\Develop\\agent-toolkit), not in this tree. Today nothing in free-llm references it."
  - "agent-toolkit already exposes what a consumer needs, host-agnostic: `mcp/servers.json` (template,
    `${VAR}` from a per-machine `config.env`), `tools/mcp_install.py print --plain` (rendered
    `mcpServers` JSON with only type/url/headers/timeout), `install.sh --skills-to <dir>` (symlinks
    every skill into a given dir). Verified 2026-09-27 on Windows and in WSL."
  - "MCP servers it defines: `server` (server-mcp on the Docker host: stacks, logs, DB dump, Laravel
    artisan, Proxmox pool/trim/backup status; bearer token), `hass` (Home Assistant's MCP),
    `proxmox` (ProxmoxMCP-Plus). Skill: `ha-config` (HA YAML edits with backup + check_config)."
  - "Canvas MCP registration in this repo goes through `devtools-stacks/host-scripts/canvas-mcp-servers`
    (`POST/PATCH /api/settings/mcp/{name}`); room skills live in `devtools-stacks/openhands/skills`."
priority: P2
estimate_h: 4
triage: "open and waiting for the owner (agent-toolkit remote not chosen): grep finds no reference to agent-toolkit in devtools-stacks, rig/ or docs/OPERATOR.md; canvas-mcp-servers still registers only this rig's own servers. Owner-requested: do not reject without asking (2026-10-18)"
---

# Rooms can use the owner's shared MCP servers and skills

## Idea

Consume agent-toolkit, do not copy it. Two separate paths:

1. **MCP servers: by address.** They are network services; nothing needs to be vendored.
   `canvas-mcp-servers` gains an optional source: the output of
   `python3 <agent-toolkit>/tools/mcp_install.py print --plain --servers server,hass`, registered with
   the same POST/PATCH calls it already makes. Tokens stay in agent-toolkit's `config.env` on the rig
   host (or come from this rig's own env mechanism via `AGENT_TOOLKIT_CONFIG`), never in this repo.
2. **Skills: pinned checkout.** The rig fetches agent-toolkit at a pinned ref (a variable in this rig's
   config) and runs `install.sh --skills-to <room skills dir> --no-mcp`. Only skills a room actually
   needs are enabled; the pin makes a fresh rig reproducible, and bumping it is an explicit change.

Absent agent-toolkit (not configured), both steps are skipped and the rig behaves exactly as today.

## Open questions for the owner

- Where agent-toolkit is published (git remote) so a rig can fetch it.
- Which servers/skills rooms should get at all (server-mcp can restart stacks and dump databases).

## Acceptance

With the source configured, a fresh rig's `default` profile lists `server`/`hass` among its MCP servers
and a room can call `host_overview`; with it not configured, provisioning output is unchanged.
