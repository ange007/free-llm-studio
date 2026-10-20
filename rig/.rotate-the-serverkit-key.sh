#!/bin/sh
# The serverkit MCP's ssh private key sat in the MEGA-synced mirror from 2026-08-04 until tonight.
#
# `rig/publish-audit.py` found it before the first commit, which is the point of running the audit before
# `git add` rather than after: a key in a git history is there forever. The key is authorised as root on the
# application host under `command="/usr/local/bin/sk-run"` with every forwarding off, so the exposure is the
# `sk-run` whitelist rather than a root shell - builds, tests, demos and `new-app`. Still a rotation.
#
# The replacement is already authorised on the application host beside the old one, so this swap cannot lock
# the MCP out: if it goes wrong, the old key is still in `authorized_keys` and the old file is in
# /root/keys-retired. Removing the old entry is the next step, after the MCP is proven on the new key.
set -e
cd /opt/stacks/serverkit-mcp

mkdir -p /root/keys-retired
chmod 700 /root/keys-retired

if [ -f id_sk.new ]; then
    mv id_sk /root/keys-retired/serverkit-mcp.id_sk.leaked-2026-08-04
    mv id_sk.pub /root/keys-retired/serverkit-mcp.id_sk.leaked-2026-08-04.pub
    mv id_sk.new id_sk
    mv id_sk.new.pub id_sk.pub
    chmod 600 id_sk
    chmod 644 id_sk.pub
    echo "swapped: the retired pair is in /root/keys-retired, outside every mirror"
else
    echo "nothing to swap: id_sk.new is not here (already rotated?)"
fi

echo "--- the key the container will mount"
ssh-keygen -l -f id_sk

docker compose restart serverkit-mcp >/dev/null 2>&1 || docker restart serverkit-mcp >/dev/null
sleep 6
docker ps --filter name=serverkit-mcp --format '{{.Names}} {{.Status}}'

echo "--- ssh with the new key: the forced command answers, so authentication and the whitelist both work"
docker exec serverkit-mcp sh -c 'ssh -i /app/id_sk -o StrictHostKeyChecking=no -o BatchMode=yes root@$SK_SSH_HOST true 2>&1 | head -8'
