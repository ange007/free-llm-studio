# devtools stacks

Copies of what makes the OpenHands setup work, so it can be rebuilt rather than
reconstructed from memory. Refreshed by `stacks-backup` on LXC 109 (devtools).

| path | what |
|---|---|
| `studio-bridge/` | the Telegram bridge: bridge.py, compose, .env, and its state.json |
| `serverkit-mcp/` | MCP wrapper over ServerKit, plus the test-running tools |
| `websearch-mcp/` | search and page-fetch MCP over the local SearxNG |
| `opencode/` | opencode serve (OpenCode 2.x: the browser coding agent and API, with the fl-orchestrate plugin) on the rig gateway: image, compose, baked config; `host-scripts/rig-opencode` is its host half |
| `searxng/` | SearxNG settings (json format and limiter off are what matter) |
| `ntfy/` | push notifications |
| `host-scripts/` | shadow-git, env-backup, oh-apply-config, oh-verify-infra, sk-run |
| `systemd/` | the units and timers that drive all of it |
| `openhands-canvas/skills/` | always-on defaults and the topic skills |
| `oh-subagents/` | planner, reviewer, test-runner and the rest (the source; a ship installs it to /root/oh-subagents) |

Excluded because it is rebuildable and large: image layers, searxng cache, ntfy's
message database, node_modules.

**The .env files contain live secrets** — the Telegram bot token and LiteLLM keys.
They are here because a restore without them is not a restore. Rotate them if this
directory ever leaves the account.

Restore: copy a stack back to `/opt/stacks/<name>` and `docker compose up -d --build`.
Host scripts go to `/usr/local/bin`, units to `/etc/systemd/system` followed by
`systemctl daemon-reload`. `sk-run` belongs on the app host — the machine ServerKit manages — at
`/usr/local/bin/sk-run`, mode 700, with the forced-command line in root's
authorized_keys.
