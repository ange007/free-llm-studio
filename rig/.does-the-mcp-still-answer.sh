#!/bin/sh
# After the serverkit key was rotated, does the MCP still reach the application host?
#
# `/api/dash/demos` answered `[]` right after the container restart, where it had four rows earlier tonight.
# Either the rotation broke the ssh leg, or there genuinely are no demo stacks up and the earlier rows were
# a warm cache. This asks the MCP itself, read-only, and looks at what the container logged.
set -u

echo "=== the container"
docker ps --filter name=serverkit-mcp --format '{{.Names}} {{.Status}} {{.Image}}'

echo "=== ssh leg, with the key the container mounts"
docker exec serverkit-mcp sh -c 'ssh -i /app/id_sk -o StrictHostKeyChecking=no -o BatchMode=yes \
    root@$SK_SSH_HOST "list" 2>&1 | head -12'

echo "=== the MCP's own tool list (names only)"
curl -s -m 30 -X POST http://127.0.0.1:8933/mcp \
     -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
     -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' \
  | tr ',' '\n' | grep -o '"name":"[a-z_]*"' | head -20

echo "=== the container's last lines"
docker logs --tail 12 serverkit-mcp 2>&1 | sed 's/[A-Za-z0-9+/=]\{40,\}/<redacted>/g'
