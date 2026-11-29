#!/bin/bash
# The one way .mcp.json starts the rig-ops MCP server (rig/mcp/rig_ops.py) inside WSL. Run it with `bash`, not as a program: the exec bit does not survive a
# Windows edit or a sync.
#
# stdout is the MCP protocol, so nothing here writes to it. Every refusal to start is ONE line on stderr (Claude Code shows it under the server's name in
# /mcp) and is kept in ~/.cache/rig-ops-launch.log, because "Connection closed" alone says nothing: it was `No module named 'rigcore'` on 2026-10-17, and an
# unreachable package index, a missing `uv` or a file a sync had emptied look the same from the outside.
#
#   1. `uv` is found by PATH (a login profile is not needed: none of it is read, so no profile line can write to stdout);
#   2. the files the server loads (its own, hosts.toml, the rig's task and mask modules) are there and not empty;
#   3. the server loads (`rig_ops.py --check`): the cached environment answers first with `--offline`, so a network that is down never decides whether
#      the operator's tools exist; only a cache that cannot answer goes online;
#   4. then it is the server, with its stderr also kept in the log.
#
# `--http` runs the same server on the rig's own host instead (rig-ops-mcp.service, no WSL there): the same checks, then the streamable-http route
# with its own bearer. Everything the launcher needs is passed through (`"$@"`), so the service adds nothing but `--http` and the environment file it
# already has: the route's address, port and token file come from hosts.toml [serve] and the token file [serve] names.
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
log=${XDG_CACHE_HOME:-$HOME/.cache}/rig-ops-launch.log
mkdir -p "$(dirname "$log")" 2>/dev/null
export PATH="$HOME/.local/bin:$PATH"
say() { echo "rig-ops launch $(date '+%F %T'): $*" | tee -a "$log" >&2; }

command -v uv >/dev/null 2>&1 || { say "uv is not on PATH ($PATH): curl -LsSf https://astral.sh/uv/install.sh | sh"; exit 127; }
for f in rig_ops.py hosts.toml ../../devtools-stacks/rig-core/rigcore/common/taskfile.py ../../devtools-stacks/rig-core/rigcore/common/secretmask.py \
         ../../devtools-stacks/rig-core/rigcore/common/filestore.py ../../devtools-stacks/host-scripts/rig.conf; do
  [ -s "$here/$f" ] || { say "$f is missing or empty under $here (a checkout switched, a sync cut it): git -C $here status --short"; exit 3; }
done
mode=--offline
if ! out=$(uv run --offline --script "$here/rig_ops.py" --check 2>&1); then
  mode=
  out_online=$(uv run --script "$here/rig_ops.py" --check 2>&1) || { say "the server does not load. offline: $(echo "$out" | tail -3 | tr '\n' ' ') online: $(echo "$out_online" | tail -3 | tr '\n' ' ')"; exit 4; }
fi
# shellcheck disable=SC2086 - $mode is empty or one flag
# No args: the operator's stdio route, exactly as before. `--http`: the server route
# (rig-ops-mcp.service) - the flag reaches rig_ops.py untouched, and `--check` never does.
exec uv run $mode --script "$here/rig_ops.py" "$@" 2> >(tee -a "$log" >&2)