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
      "args": ["-e", "bash", "-c", "exec bash \"$HOME/Domains/free-llm-studio/rig/mcp/run-rig-ops.sh\""]
    }
  }
}
```

Claude Code on Windows reads this and spawns the server with stdio transport. `wsl -e bash -c` runs
the launcher `rig/mcp/run-rig-ops.sh` directly and reads no login profile, so no profile line can write
to stdout and corrupt the handshake. The launcher puts `~/.local/bin` on PATH, checks that `uv` and the
files the server loads are there and not empty, loads the server once with `--check` (the cached
environment first, `--offline`; only a cache that cannot answer goes online), then `exec`s
`uv run --script rig_ops.py`. Every refusal to start is one line on stderr and in
`~/.cache/rig-ops-launch.log`. Requires `uv` at `~/.local/bin/uv` inside the WSL distribution
(Ubuntu 24.04) and Python 3.10+ there — `uv run --script` provisions everything else itself.

The same by hand, for a handshake check (or `npx @modelcontextprotocol/inspector --cli`, or the `mcp`
Python SDK's own `stdio_client`):

```
wsl -e bash -c 'exec bash "$HOME/Domains/free-llm-studio/rig/mcp/run-rig-ops.sh"'
wsl -e bash -c 'cd ~/Domains/free-llm-studio && ~/.local/bin/uv run --script rig/mcp/rig_ops.py --check'    # prints "rig-ops ok: ..." and exits
```

### When the server shows `CONNECTION_CLOSED`

"Connection closed" only says the process ended before the handshake; the reason is its stderr, and Claude
Code's own MCP log for it was not written after 2026-10-18. What is known (measured 2026-10-23, from the files
and the logs, not by running the server):

- The launch never uses the Windows `python`: the command is `wsl` and then `uv` inside WSL, so the Windows
  "Python was not found" alias (which does bite the operator's Git Bash `python` calls) is not this cause.
- The one failure the logs hold (2026-10-17) was `ModuleNotFoundError: No module named 'rigcore'` at
  `rig_ops.py`'s load of `taskfile.py`: fixed by the `sys.path` line in `rig_ops.py` (commit e6f55895c, 10-20).
- At 2026-10-22/23 the checkout `~/Domains/free-llm-studio` matched git byte for byte for every file the server loads
  (`rig_ops.py`, `hosts.toml`, `secretmask.py`, the `rigcore.common` modules), and the same file loads under the test
  suite (`tests/test_mcp_task_hold_2026_10_18.py` executes `rig_ops.py` with the MCP library stubbed), so the code
  at that commit is not what closes it. What is left is the launch itself: `uv` not on PATH or unable to resolve
  the script's dependencies (an unreachable package index; `uv` touched its cache last on 10-18), the WSL VM not
  up inside the 30 s the client waits, or a file under the checkout empty for a moment (a branch switch, a sync that
  cut a file: the `rig_ops.py` load of a module by path fails the same way `rigcore` did).

The fix is the launcher above: it tells which of these it is, in one line, in `~/.cache/rig-ops-launch.log` and in the
server's stderr, and it no longer lets the network decide whether a cached environment starts. To see the reason now,
without the new launcher: `wsl -e bash -c 'cd ~/Domains/free-llm-studio && ~/.local/bin/uv run --script rig/mcp/rig_ops.py --check < /dev/null'`
and read the last lines (an older `rig_ops.py` ignores `--check` and serves; with stdin closed it ends at once and prints
its import error, if it has one). To reconnect after a fix: `/mcp` in Claude Code, `rig-ops`, reconnect.

which should answer `initialize` and `tools/list` like any other MCP stdio server.

## Launch routes

The server has two transports, one server, and both are the operator's:

- **stdio** — the operator's own process: Claude Code on the owner's Windows PC, `bash
  run-rig-ops.sh` from the repo-root `.mcp.json` (the `wsl -e bash -c` command above). Unchanged by this
  task; the operator PC path is not what changed.
- **`--http`** — the machine's own route: `bash run-rig-ops.sh --http` starts the same server over
  streamable-http on the rig host itself, with its own bearer and its own loop to the panel. This is the
  "debug the rig without wsl on this box" door, and what a container (the opencode stack) can call.

`--http` refuses to start on anything but a serving configuration: no token
(`RIG_OPS_TOKEN` in the environment, or the `[serve] token_file` in `hosts.toml`) and a bearer checker
the MCP SDK can actually run, or the refusal is one line on stderr and the process exits — a route
without its one bearer is not a route.

The panel of the machine that publishes the route is reached through the local branch: `[panel] mode`
in `hosts.toml` is `local` (this process reads the token off this machine's disk and calls the panel on
`127.0.0.1`), or `auto` (local iff the panel address names this machine — what a host that holds the
panel gets by default, like the devtools of this task). On any other host the panel tools still go over
the ssh branch (`host`, `python3 -` piped through ssh) as before. The token never crosses the loop back
out: it is read in-process and only the response body returns.

The route is published by the host tool `rig-ops-mcp` (the token: mint once to
`/etc/rig-ops/token.env`, `0600`, `KEY=value` — or `--rotate`) and the unit
`devtools-stacks/systemd/rig-ops-mcp.service` (mints the token as its first step, starts
`bash run-rig-ops.sh --http` with it, restarts always; the opencode stack picks the same token up from the
same file through its compose `env_file`).

Mint order on a fresh host: `rig-ops-mcp token` → the unit comes up with the bearer → the container's
opencode stack registers the route (`RIG_OPS_URL` filled by `rig-stack-env`, the bearer declared) via
`devtools-stacks/opencode/`. On a host that already runs the opencode stack, the registration lands with
the next `rig-ship` / `rig-opencode up` — the live stack itself is not touched by this repo change; the
proof below was made over the route directly.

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
  restarts/uptime; devtools' canvas/studio-bridge containers and panel reachability; the NFS mount on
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
- `room_wait(cid_or_prefix, timeout_seconds=240, poll_seconds=20)` — wait in a bounded MCP call for `finished`, `error`, `stopped`, an owner-attention state, or timeout. Polls the panel every 5–60 seconds; this is not a push notification. On completion, use `room()` to inspect the outcome and branch.
- `temporary_project_create(name_hint)` — create a unique `agent-<slug>-<random>` git project through preview/create, explicitly registered for cleanup. The panel saves its room results outside the project, then deletes the project after all rooms end and the configured grace elapses (`rooms.agent_project_cleanup_minutes`, default 45, range 30–60). An active/resumed room resets the countdown; snapshot/deletion failures keep the project. Ordinary projects, including existing `agent-*` names without this registration, are untouched.
- `task_upload(project, files)` — send selected local MCP-host files before task creation/start: `files=[{"source":"/absolute/input.py","path":"inputs/input.py"}]`. Temporary projects only, no room history, no overwrites; validates SHA-256 and creates a Git input baseline. Maximum 100 files/16 MiB per call, with a configurable server cap. Ordinary projects use their normal Git workflow.
- `room_message(cid_or_prefix, message)` — send a correction through the panel's normal resume/admission/rekey checks and canonical Canvas helper. This requests execution/resumption and reports API acceptance, not confirmed execution. A held project refuses the message; inspect the room before retrying an ambiguous transport error.
- `room_result(cid)` — persist and return the outcome, last agent message, git head/branch and committed/uncommitted changed files. Full room IDs work against saved results after conversation or project cleanup.
- `room_download(cid, directory=None)` — download a SHA-256 verified result archive to this MCP host, returning its local path. The tar contains `room.json` (messages/metadata/diffs), source trees including untracked files, and git bundles. It is never extracted or executed automatically. Saved results survive temporary project deletion.

Saved results expire after `rooms.backup_keep_days` (default 30 days), only once their conversation is gone. `rooms.agent_result_max_mb` (default 256) bounds exports; exceeding it keeps the temporary project for direct retrieval instead of deleting unsaved data.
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
- `task_check(project, task)` — what the queue's readiness check says of an existing task (`GET /api/dash/task-edit`, its `ready` field):
  `ready` and a list of findings, each a `code`, its named `detail`, `note` (a warning that never refuses) and the English sentence
  `message`. The check is `rigcore.common.taskready`, run by the panel on the project's own tree; this tool has no rule of its own.
- `task_queue(project, task)` — move a proposed task into `docs/TASKS/` through the panel's readiness gate (`POST /api/dash/task-edit`, `to: queue`). It never uses the `anyway` override; not-ready findings come back for repair.
- `task_dispatch(project, task)` — ask the panel to start a room for an existing open task (`POST /api/dash/task`, action `dispatch`). It uses the ordinary dispatch gates and default lane; it never applies an owner override or skips readiness. A refusal includes the gate and reason. The returned room id can be followed with `room()` / `room_action()`.
- `task_propose(project, fields, dry_run=False)` — file a task in a project's `docs/TASKS/proposed/` through the panel's one door
  (`POST /api/dash/add-task` with `strict: true`): the panel checks the file as it would be written and refuses it with every finding
  (HTTP 422, `ok: false`), or commits it in the project's canonical tree as the owner's commit path does (`generated_by: agent`).
  `fields`: `title` and `acceptance` (required), `goal`, `severity`, `evidence` (a list), `estimate_h`, `priority`, `source`, `files`,
  `check`, `depends_on`, `parent`, `id`. `dry_run=True` writes nothing. How to write the fields:
  `.claude/skills/rig-task-writing/SKILL.md`. No agent writes a task file by hand; the same request without the tool is
  `curl -H "X-Panel-Token: ..." -d '{"project": "...", "title": "...", "acceptance": "...", "strict": true, "fields": {...}}' .../api/dash/add-task`
  on the panel's host. A task the owner moves from the Proposals page to the queue goes through the same check; the owner's explicit
  "queue anyway" (`anyway: true` on `/api/dash/task-edit`) is the only way past and is written in the commit.

### Proposals

Task drafts live in this same repo, in `docs/TASKS/`: `proposed/<id>.md` (draft), `docs/TASKS/<id>.md`
(queued — `rig-autodispatch` picks these up), `docs/TASKS/done/<id>.md` (closed, with
`status: done|rejected|superseded` and `outcome:`). Full policy in
`.claude/skills/rig-proposals/SKILL.md` (on `origin/future`) — these tools mechanise it, not replace
reading it before a triage pass.

All five proposal tools run **local `git`** against the rig repo checkout (`~/Domains/free-llm-studio` —
wherever `rig_ops.py` itself lives), not ssh to any host. Reads (`proposals`, `proposal`,
`proposals_search`) go straight to `origin/future`, because the local checkout "lags and is dirty"
(it's mid-edit from whatever the operator is doing in Claude Code). Writes (`proposal_edit`,
`proposal_decide`) fetch origin, create a detached temp worktree on `origin/future` (the development line:
every change lands there, README.md "Branches"), make the change there, commit, push it to `future`, and
remove the temp worktree — the local checkout is never touched and never committed in. When `future` held
nothing unshipped (`origin/installed` was its tip and the local `installed` agrees), the commit is also
recorded with `rig/rig-ship <sha> --yes` (its docs-only record step moves `installed` and refreshes the main
checkout and CT 109's), so `task_check` right after an edit reads the edited text; otherwise the answer has
`recorded: false` and the change goes live with the next ship (a task edit never ships someone else's work).
A failed record names the commit and the command to finish it.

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
