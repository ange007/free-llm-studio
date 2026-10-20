#!/bin/sh
# Push the rig's history to the bare mirror on the application host.
#
# The mirror is there for the same reason the other five are: it is on a machine that stays up, and it is
# what a room clones from. GitHub is not in this path - these trees carry this network's addresses, and the
# core repository is the one that goes outside.
set -e
cd /home/ange007/Domains/free-llm

git remote get-url origin >/dev/null 2>&1 || git remote add origin ssh://root@192.168.1.247/srv/git/free-rig.git
git remote set-url origin ssh://root@192.168.1.247/srv/git/free-rig.git

git -c core.sshCommand="ssh -o BatchMode=yes -o StrictHostKeyChecking=no" push -u origin main

echo "=== what the mirror holds now"
git -c core.sshCommand="ssh -o BatchMode=yes -o StrictHostKeyChecking=no" ls-remote origin
