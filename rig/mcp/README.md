# rig-ops

An MCP server for the operator (Claude Code on the owner's Windows PC) to configure, debug and read
errors of the free-llm rig, over stdio — so "debug the rig" stops meaning an ad-hoc bash script
scp'd through `wsl bash -lc 'ssh host bash -c "..."'` and fought over nested quoting. Every tool
here pipes a script over stdin to a plain `ssh host bash -s` (or `... python3 -`): the command text
never passes through a second shell, so there is nothing to quote wrong. Every remote call carries
its own timeout and returns stdout, stderr, exit code and duration.

Single file, `rig/mcp/rig_ops.py`, a [PEP 723](https://peps.python.org/pep-0723/) script with its
dependencies declared inline (`mcp[cli]<2` for [FastMCP](https://github.com/modelcontextprotocol/python-sdk),
`tomli` on Python < 3.11, `pyyaml`). No separate install step — `uv run --script` reads the header
and resolves an isolated environment for it on first run.

## Registering it

`.mcp.json` at the repo root (already committed):

```json
{
  "mcpServers": {
    "rig-ops": {
      "command": "wsl",
      "args": ["-e", "bash", "-lc", "~/.local/bin/uv run --script ~/Domains/free-llm/rig/mcp/rig_ops.py"]
    }
  }
}
```

Claude Code on Windows reads this and spawns the server with stdio transport. `wsl -e bash -lc
"..."` is the form that works: `-e` runs the command directly (no interactive shell startup
noise on stdout to confuse the stdio handshake); `bash -lc` still loads the login profile so
`~/.local/bin/uv` and `~` resolve. Requires `uv` at `~/.local/bin/uv` inside the WSL distribution
(Ubuntu 24.04) and Python 3.10+ there — `uv run --script` provisions everything else itself.

To point Claude Code (or `npx @modelcontextprotocol/inspector --cli`, or the `mcp` Python SDK's own
`stdio_client`) at it directly for a handshake check, the underlying command is just:

```
wsl -e bash -lc "~/.local/bin/uv run --script ~/Domains/free-llm/rig/mcp/rig_ops.py"
```

which should answer `initialize` and `tools/list` like any other MCP stdio server.

## Config: no address is hardcoded

- `devtools-stacks/host-scripts/rig.conf` — the two addresses this rig's own scripts already read
  (`LITELLM_URL` for the gateway, `APPHOST` for the app host). Where hosts.toml names one of these
  hosts with a `rigconf_fallback`, rig.conf's value wins, so the two files cannot quietly disagree.
- `rig/mcp/hosts.toml` — every other address (devtools, local-model, the hypervisor), how to reach
  each one (`route = "ssh"` for the plain WSL `ssh` client; `route = "winssh"` only for the
  hypervisor, whose `authorized_keys` trusts the Windows-side key, not WSL's own — see the access
  table below), the panel's paths, and the small maps `logs()` and `deploy_parity()` read.

A second rig reusing rig-ops swaps `hosts.toml` (and points at its own `rig.conf`); nothing in
`rig_ops.py` names an IP, a port or a host path.

Measured access routes (from WSL, unless noted):

| host | address | route |
|---|---|---|
| devtools LXC 109 | 192.168.1.232 | `ssh root@<addr>` |
| gateway LXC 104 | 192.168.1.162 | `ssh root@<addr>` |
| app host VM 105 | 192.168.1.247 | `ssh root@<addr>` |
| local-model LXC 110 | 192.168.1.112 | `ssh root@<addr>` |
| hypervisor serv1 | 192.168.1.152 | `/mnt/c/Windows/System32/OpenSSH/ssh.exe root@<addr>` (the *Windows* OpenSSH client, called from inside WSL — its default identity is the one `serv1` actually authorizes) |

## Tools

**Read**

- `rig_status()` — one call for the whole rig: gateway liveliness, query-engine RSS, litellm
  restarts/uptime; devtools' canvas/oh-telegram containers and panel reachability; the NFS mount on
  devtools and the hypervisor plus a 24h count of "server ... not responding" in the hypervisor's
  dmesg; the last vzdump job and newest backup file; `qm`/`pct list`; disk free everywhere.
- `rooms(status=None, kind=None, project=None, live_only=False)` — every room the canvas holds, one compact dict each
  (`GET /api/dash/rooms` joined by room id with `GET /api/now`): room_id8, cid, project, task, status, verdict, calls,
  merge_ok, merge_why, fail_code, live; when set also `kind` (task / review / machinery), `review_of` + `review_of_task`
  (the room a reviewer reads), `parent` (canvas parent or hand-over predecessor), `origin`, `lane`, `queue`, `model`,
  `created`, `updated`, `review_verdict`, `review_rounds`, `held`, `branch`, and from the Now rows `state`,
  `next_actor`, `reason` {code, vars}, `silent_min`, `steps`, `reviews`, `owner_started`. Filters: `status`, `kind`,
  `project` (`components/pie-js` or `pie-js`), `live_only`.
- `now()` — the panel's "Зараз" page condensed (`GET /api/now`): weather counts, the dispatcher's last verdict (`why`),
  health chips, the live rooms each with its reviewer line, one row per quota account (level, why spent, until,
  windows), holds, queue counts, failed units, the day summary.
- `inbox()` — the owner's inbox (`GET /api/inbox`): per card the task, project, code, the human reason, the actions
  available now and the ones blocked (with why); plus the info items and the rig's own waiting tasks.
- `dispatch_why(project=None)` — why the dispatcher opens no room: its last decision, the pool counts, the ready tasks,
  its per-project hold table (code, human line, how to unblock, count, up to three example tasks; from `/api/now`) and every
  open task of `/api/dash/tasks` that something holds, with the reasons (owner hold, `blocked_on`, `depends_on`, gate).
- `parks(project=None, include_lifted=False, include_closed=False)` — tasks parked for the owner (`GET /api/dash/task-parks`,
  the `task-parks.json` store): kind, why, room, branch, when, and whether the park still holds the task. Lifted parks only
  with `include_lifted`. A park whose task is done or gone is closed (`closed`, `closed_why` "task done" / "task gone"; the
  hourly `rig-stale-holds --lift` records it) and listed only with `include_closed`.
- `room(cid_or_prefix, event_count=20)` — one room in full: its row, the goal record's
  `test_*`/`review_*`/branch/outcome fields, the outcome card, the worktree's `git rev-parse HEAD`
  plus whether `.git` is a file (healthy) or a directory (usually means something re-cloned it
  wrong), and a summary of its last N canvas events (kind, tool, command, first 200 chars, error).
- `tasks(project=None)`, `notices(limit=20, category=None)` — the panel's task board and notice
  feed.
- `logs(target, since="1h", grep=None, lines=200)` — tail a whitelisted source (see table below).
- `gateway_lanes()` — each lane's ordered models, grouped from `/etc/litellm/config.yaml`'s
  `model_list` by lane name (rig.conf's `CANVAS_LANES`) plus their `-fbN`/`-paid` variants, and the
  `litellm_settings.callbacks` list.
- `gateway_errors(since="1h")` — counts of `"isn't mapped yet"`, `RateLimitError`, `Timeout`,
  `chain_deadline` in the litellm journal, plus `model-refusals --dry-run`'s per-model verdict.
- `deploy_parity(name=None)` — repo md5 vs. live md5 for every file in the deploy-parity map (or
  just `name`): `match`, `differ` or `missing`.
- `proposals(state="proposed", area=None, author=None, severity=None)`,
  `proposal(id)`, `proposals_search(text)` — read task-proposal drafts (see below).

**Act**

- `room_action(cid, action, steps=None, confirm=False)` — `continue`/`requeue`/`abandon`/`delete`/
  `run`/`stop`/`review` via `/api/dash/room`, or `merge`/`park`/`fix`/`overrule` via `/api/decide`
  (polls `/api/decide/result` until its `id` changes, returns the `result` text). `delete` and
  `abandon` need `confirm=True`.
- `task_hold(project, task, who, hours=4, why="")`, `task_release(project, task)`, `task_holds()` — take a task by
  hand (no room is opened on it and the rig's running rooms there are paused; lapses by itself, at most 72 h), give it
  back, list the holds. `/api/dash/task` `hold`/`release`, `/api/dash/task-holds`.
- `project_hold(project, who, hours=4, why="", pause_rooms=False)`, `project_release(project)` — the same hold on a whole
  project (task `*`, listed by `task_holds()` too): no room opens there; `pause_rooms=True` also pauses its running
  rig rooms. `/api/dash/project` `hold`/`release`.
- `automerge_reset(project, who="owner")` — reset a project's auto-merge breaker (tripped by new base failures after an automatic merge, or
  by the owner reverting one): auto-merge there goes on. Answers the trip that was in force, or null. `/api/dash/project` `automerge_reset`.
- `autodispatch_mode(mode)` — `off`/`dry`/`on`, written to the settings registry (`dispatch.mode`) through the panel; the change shows in the /settings history.
- `run_patch(script_path, host, args=None, confirm=False)` — run a repo `rig/.<slug>.py` patch
  script on `host` by piping it to `python3 -`, staging any `../`-relative sibling sources it opens
  under `/tmp/rig-ops-stage/` first. Scripts that print "already installed"/"nothing to do" when
  nothing needs to change run without `confirm`; anything that actually writes needs it.
- `sh(host, script, timeout=120, confirm=False)` — the escape hatch: pipe any bash to a host.
  Refuses (naming the match) a script containing `rm`, `systemctl stop/restart`, `docker rm/
  restart/stop/kill`, `pct`/`qm stop/shutdown/destroy`, `git reset/checkout/stash`, a `>` redirect,
  `sed -i`, `mv` or `kill` unless `confirm=True`. A read-only script runs immediately.
- `proposal_edit(id, new_text, message)`, `proposal_decide(id, decision, outcome, superseded_by=None,
  confirm=False)` — write to task proposals (see below).

### Proposals

Task drafts live in this same repo, in `docs/TASKS/`: `proposed/<id>.md` (draft), `docs/TASKS/<id>.md`
(queued — `rig-autodispatch` picks these up), `docs/TASKS/done/<id>.md` (closed, with
`status: done|rejected|superseded` and `outcome:`). Full policy in
`.claude/skills/rig-proposals/SKILL.md` (on `origin/main`) — these tools mechanise it, not replace
reading it before a triage pass.

All five proposal tools run **local `git`** against the rig repo checkout (`~/Domains/free-llm` —
wherever `rig_ops.py` itself lives), not ssh to any host. Reads (`proposals`, `proposal`,
`proposals_search`) go straight to `origin/main`, because the local checkout "lags and is dirty"
(it's mid-edit from whatever the operator is doing in Claude Code). Writes (`proposal_edit`,
`proposal_decide`) fetch `origin/main`, create a detached temp worktree on it, make the change
there, commit, push to `origin main`, and remove the temp worktree — the local checkout is never
touched and never committed in.

`proposal_decide`'s `promote` does a `git mv` from `proposed/` to `docs/TASKS/`, unchanged.
`done`/`rejected`/`superseded` `git mv` to `docs/TASKS/done/` and set the frontmatter's `status` and
`outcome` (`superseded` also needs `superseded_by`). Rejecting an owner-authored draft
(`generated_by` starting with `owner`) needs `confirm=True` — ask the owner instead of rejecting
their own request quietly.

`proposal_edit` refuses if the new frontmatter doesn't parse, or is missing `id`/`evidence`/
`acceptance`, or changes `id` — the id stays stable across edits; rename by superseding into a new
id instead.

## Secrets never leave the process

Every tool's return value passes through `redact()`, which masks key-shaped substrings (`sk-`,
`sk-or-v1-`, `AIza…`, `nvapi-`, `gsk_`, `csk-`, `hf_`, `xai-`, `pplx-`, a Telegram bot token
pattern) recursively through dicts and lists. The panel token itself is read *on the panel's own
host* and never crosses back over ssh — `_panel_get`/`_panel_post` run `T=$(cat
$PANEL_TOKEN_FILE)` inside the remote script and only the response body returns.

## Adding a log source

Add a `[logs.<name>]` table to `hosts.toml`: `host` (a key from `[hosts.*]`), `kind` (`journal` +
`unit`; `journal-tag` + `tag` for a script that only logs via `logger -t <tag>`, like `sk-run`;
`docker` + `container`; `dmesg`; or `file` + `path`), and optionally `optional = true` if the unit
might not exist on every rig. `logs(target=<name>, ...)` picks it up with no code change.

## Adding a deploy-parity entry

Add a `[[deploy_parity]]` table: `repo_path` (relative to the repo root), `host`, `live_path`; `rendered_hooks = true` for a sub-agent definition (its generated `hooks:` lines are left out of the live md5).
`deploy_parity()` (or `deploy_parity(name=<repo_path or its basename>)`) compares md5s.

## Testing it yourself

`uv run --script rig/mcp/rig_ops.py` starts the server on stdio directly — useful with
`npx @modelcontextprotocol/inspector --cli` or a small script using the `mcp` SDK's own
`stdio_client`/`ClientSession` to send `initialize` + `tools/list` by hand.
