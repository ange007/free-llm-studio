#!/bin/bash
# /root/pt.sh - the CT 109 half of rig/slot-test; the work is in /root/pt.py (rig/pt.py in the repo). Deployed by rig/pt-install.sh.
# The previous protocol (a tar in /tmp/slot-<slot>.tar, `pt.sh <slot> [pytest args]`) is retired: it ran pytest through `uv run` with
# no memory cap awareness, beside the seats of pt.py. A client that still speaks it gets this message, not a test run.
if [[ "${1:-}" == --* || "${2:-}" =~ ^[0-9a-f]{40}$ ]]; then exec python3 /root/pt.py "$@"; fi
echo "pt.sh: the old tar protocol is retired. Update your branch's rig/slot-test (rebase on 'installed'): rig/slot-test <slot> <test files>"
exit 2
