#!/bin/sh
# The rig repository's first commit.
#
# The audit has already run against the staged files and reported no secrets; this is the step that makes
# the tree recoverable, which it has not been all week - two crash truncations were repaired from MEGA
# version history because there was no history of our own to read.
set -e
cd /home/ange007/Domains/free-llm

git rm -r --cached . -q >/dev/null 2>&1 || true
git add -A
echo "=== staged"
git ls-files | wc -l

git -c user.name="ange007" -c user.email="v.borisenko@expoplatform.com" commit -q -F - <<'MSG'
The rig, as it stands: gateway tooling, canvas, bridge, panel and the task pipeline

First commit of a tree that has existed for five weeks with no history of its own. Two files were repaired
from MEGA's version history this week after a crash truncation, which is the argument for this commit
rather than any milestone.

What is here: the LiteLLM gateway's tooling (`model-*`, `provider-*`, `litellm-*`), the OpenHands canvas
and Telegram bridge stacks, the review panel, the host scripts, the task files under
`docs/TASKS/` and the one-off patch scripts under `rig/` that produced most of the above.

What is deliberately not here, and why it is enforced by `.gitignore` rather than by memory: key material.
An ssh private key authorised as root on the application host sat in this tree from 2026-08-04 until
2026-09-10, and the provider keys sat in `keys.md` from 2026-08-21 until 2026-09-09; both were inside a
cloud sync for that whole time. `rig/publish-audit.py` is the scanner that found them, and it now runs
against the *staged* files before a commit, because a `.gitignore` is a claim until the index agrees.

The core half of this tree - the gateway, the policy, the catalogue, the watchdogs - is being separated
into its own publishable repository (`docs/TASKS/rig-repo-05-core-and-canvas.md`); the seam is
`docs/contract.md` version 1.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
MSG

echo "=== the commit"
git log --stat --oneline -1 | tail -3
git log --oneline -1
git count-objects -vH | grep size-pack
