#!/bin/sh
# Two questions, and a rotation is only finished when both are answered by a run.
#
# 1. Is the retired key refused? It is still on disk in /root/keys-retired, so this can be asked directly
#    instead of assumed from the fact that a line was deleted.
# 2. Does the new key still work, through the path the panel actually uses?
set -u

HOST=$(grep -m1 '^SK_SSH_HOST=' /opt/stacks/serverkit-mcp/.env 2>/dev/null | cut -d= -f2-)
HOST=${HOST:-192.168.1.247}

echo "=== the retired key, against the host it used to reach"
ssh -i /root/keys-retired/serverkit-mcp.id_sk.leaked-2026-08-04 \
    -o BatchMode=yes -o StrictHostKeyChecking=no -o ConnectTimeout=8 \
    -o IdentitiesOnly=yes "root@$HOST" true 2>&1 | tail -2

echo "=== the new key, from inside the container that holds it"
docker exec serverkit-mcp sh -c 'ssh -i /app/id_sk -o StrictHostKeyChecking=no -o BatchMode=yes \
    root@$SK_SSH_HOST true 2>&1 | tail -2'

echo "=== the panel's demo view, which goes through the MCP and then that ssh leg"
curl -s -m 90 http://127.0.0.1:8099/api/dash/demos \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("raised:", list((d.get("raised") or {}).keys()), "| candidates:", len(d.get("candidates") or []))'
