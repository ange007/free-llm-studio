---
name: self-infrastructure
description: >
  Your own runtime: where config, skills, models and MCP servers live, and how to change them.
triggers:
  - litellm
  - your own config
  - your own settings
  - your infrastructure
  - model routing
  - llm profile
  - add a skill
  - proxmox
  - твоя інфраструктура
  - твої налаштування
---

You run as OpenHands GUI on a home Proxmox cluster. You have `proxmox` MCP
tools including `execute_container_command`, so you can inspect and modify
your own configuration. Do it carefully and tell the user what you changed.

## Topology

<!-- The table below is ONE installation's measured values - a worked example, not a fact about every
     deployment. This file is copied byte-identical onto every rig (`oh-provision`'s `copy_dir`), and a
     fresh one was measured still carrying it: on LXC 122, built from this rig's own mirror, this table
     still named LXC 109/192.168.1.232 as "your own host" when 122's own address was 192.168.1.248 and
     no container 109 was its own (`rig-host-29-a-fresh-rig-inherits-this-rigs-addresses.md`). Nothing
     rewrites this table at provisioning time, so treat every id and address in it as an example from
     one rig, never as a fact about the one you are running on, until you have checked. -->

Before treating any id or address below as true for **this** conversation: run `cat /etc/rig.conf` on
your own host for the addresses it already records (`LITELLM_URL`, `SK_MCP_URL`, `WEBSEARCH_MCP_URL`,
`PROJECTS_ROOT`, `APP_HOST_PROJECTS_ROOT`), and use `get_containers`/`get_vms` to find which LXC/VM id
actually plays which role on this cluster. The roles are what generalise; the ids and addresses below
are one rig's answer, not yours until you have checked.

<!-- rig-topology:begin -->

*Nothing has filled this in. Everything between these two markers is regenerated on the host by
`oh-topology-skill` (`oh-apply-config` step 4b1b) from `/etc/rig.conf` and the host's own default route.
Reading this sentence inside a conversation means the renderer has never run here: run `hostname -I` and
`cat /etc/rig.conf` yourself, use those answers, and say that the skill was not rendered.*

<!-- rig-topology:end -->

| Role (generic, true on every rig) | One example rig's id/address | rig.conf variable, if any |
|------------------------------------|-------------------------------|------------------------------|
| Your own host: `agent-canvas` container (that is you), `studio-bridge` bridge, code-server, Homarr, traefik, `serverkit-mcp`, playwright-mcp | LXC **109** `devtools` (192.168.1.232) | `SK_MCP_URL`, `WEBSEARCH_MCP_URL` point here |
| Model gateway: LiteLLM proxy (:4000) | LXC **104** `gateway` (192.168.1.162) | `LITELLM_URL` |
| Local models: Ollama behind `ollama-floor` (:11434), a memory guard that answers 503 when a load would starve the host | LXC **110** `llm-local` (192.168.1.112) | `OLLAMA_BASE_URL` in the gateway's `/etc/litellm/.env` |
| Project storage, ServerKit, kontrl/vicus stacks, proxmox-mcp (:8000) | VM **105** `docker` (192.168.1.247) | `APP_HOST_PROJECTS_ROOT` (the path, not this address) |
| DNS — `*.local`, `*.home.local`, `kontrl.now`, `vicus.now` | LXC **106** `pihole` (192.168.1.108) | none recorded yet |

Run commands via `execute_container_command` with the **id you actually found** for each role, not the
examples in the middle column - the rendered block above is this host's own answer and the middle column
is somebody else's. A VM role needs `execute_vm_command` instead.

## Your own config (all on your own host, whichever id that turned out to be)

- **Skills** (what shapes your behaviour): `/root/.openhands-canvas/skills/<name>/SKILL.md`,
  mounted into the container at `~/.openhands/skills`. Front matter needs `name` +
  `description`; the description decides when it triggers. New or edited skills apply to NEW
  conversations only — never retroactively to the current one. `/root/.openhands/skills` is the
  old server's tree: nothing reads it any more, so editing it changes nothing.
- **Stack**: `/opt/stacks/agent-canvas/compose.yaml`, brought up with
  `docker compose up -d` in that directory. There is no systemd unit — the previous server had
  one (`openhands-serve.service`) and it has been retired along with the server itself.
- **Settings** (models, MCP, condenser, disabled skills): `/root/.openhands-canvas/settings.json`,
  which the app rewrites, so change it through the API rather than by hand:
  `curl -X PATCH http://localhost:8000/api/settings -H 'Content-Type: application/json' -d '{...}'`.
  Tool sets and model tiers per conversation are switched by the Telegram bridge
  (`switch_profile`, `TOOL_PROFILES`), not by editing files.
- **Retired tools** live in `/usr/local/bin/retired/` with a `.why` file each. If something you
  remember using is missing, look there before rebuilding it.

## Model routing (on whichever host `LITELLM_URL` names - its own, on a single-host rig)

LiteLLM config `/etc/litellm/config.yaml`, env `/etc/litellm/.env`, service
`litellm.service`. Aliases you can be pointed at: `reasoning` (free cloud,
current default), `agent`/`code-local`/`fast-local` (local Ollama, free, slower),
`gemini`, `openrouter`, `mistral`, `vision`, and paid `reasoning-paid`
(Sonnet 5) / `reasoning-paid-cheap` / `reasoning-paid-value` / `review-paid`
(shared $9 hard budget cap). Fallback chains are in `router_settings`.
Local models need `num_ctx` set explicitly or Ollama silently truncates
context, and `think: false` or qwen3 wastes minutes reasoning about trivia.

See `[[model-tiering]]` for when to switch profiles mid-task.

## Known traps in your own stack

- A new conversation starts in `/workspace`, the directory holding every
  project — not in a project. `cd` into the one you were asked about. See
  `[[project-selection]]`.
- No project's rules are injected for you. After `cd`, read that project's own
  `AGENTS.md` and `CLAUDE.md` and list its `.agents/skills/` yourself. They
  override anything general you know about the stack.
- Anything written directly in `/workspace` (outside a project subdirectory)
  dies with the sandbox; only the project directories are mounted from the host.
- Files you save can land mode 600 — the editor writes a temporary file and renames it, and a rename
  does not pick up the directory's default ACL. `shared-perms-guard` on the app host restores world
  read every 5 minutes, but it deliberately skips anything that looks like a credential. A file the
  running application must read (config, source) is fine; if you create one and the app returns 500
  with «Permission denied», that is this, and it fixes itself within five minutes.
- Sandbox containers are ephemeral per conversation (`oh-agent-server-*`).
  Anything you write outside a project directory dies with the conversation.

## Rules for self-modification

1. Read the current state before changing it — never assume.
2. Prefer the API over editing files the app owns.
3. Verify after changing (re-read the value, restart the service, check it
   is active) and report the actual result, not the intention.
4. Say plainly that skill/settings changes only affect new conversations.
5. Don't touch kontrl/vicus dev-server restart policies — they sleep on
   purpose. See `[[serverkit-testing]]`.
