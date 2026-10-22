"""`rigcore.audit.config` - Where the room audit reads and writes, and how long it waits: the canvas and panel addresses, the guard snapshot, the projects root, the mark store, the goal
records, goal-watch's heartbeat and the helpers it calls. Read at import, so an environment variable set before the script loads is seen; a test or a one-off run
sets the name on `room-outcome-audit` itself and the script's forwarding module (`common.forward`) writes it here."""
import os

import rigcore.common.config as _config



CANVAS = "http://localhost:8000"
PANEL = "http://localhost:8099"
GUARD = os.path.join(_config.litellm_mirror(), "guard.json")
CONTRACT_VERSION = 1                         # docs/contract.md, guard.json

# Overridable so a one-off run can point this at a non-existent path (a copy, never the real mount)
# to prove the "cannot read the task directory" path below without touching anything live.
PROJECTS = _config.projects_root()                  # PROJECTS_ROOT (ROOM_AUDIT_PROJECTS, this audit's old name for it, is read too)
STATE = "/var/lib/review-server/room-audit.json"

# The panel refuses a write without its own token, from every origin including this host. The file is
# 0600 and this unit runs as root on the same machine, so reading it is the whole of the credential -
# nothing new is stored and nothing is passed on the command line.
PANEL_TOKEN_FILE = "/var/lib/review-server/panel-token"

# a-finished-room-with-uncommitted-work: the bridge's commit of a finished room's tree is recorded on the goal
# record (`left_work_state`); a finished room is not deleted or called empty before it is.
GOAL_DIR = _config.goal_dir()                       # RIG_GOAL_DIR (ROOM_AUDIT_GOALS is an old name of it)

# goal-watch-run rewrites this file every tick (`served`): its age is the watcher's heartbeat. A stale one means no room's tree is being looked at.
WATCHER_HEARTBEAT = os.environ.get("ROOM_AUDIT_WATCHER_HEARTBEAT", "/run/goal-watch-served.json")
WATCHER_STALE_S = int(os.environ.get("ROOM_AUDIT_WATCHER_STALE_S", "3600"))      # longer than an install's quiesce
SOURCE = "room-outcome-audit"

# ---------------------------------------------------------------- the one channel
#
# rig-panel-2026-09-24-nine-scripts-send-to-telegram-past-the-one-channel. This script used to carry its
# own Telegram client - token, chat choice, Markdown, ntfy and the panel's `platform`/`notify_<event>`
# read - and with no Telegram it printed "not configured - printing only" into a journal nobody reads
# (measured at 6467fc9). All of that is rig-notify's now, once: the notice lands in the notices file the
# panel reads first, and Telegram or ntfy only mirror it, as the panel's settings say. rig-notify also folds a repeat
# of the same notice inside 24 h (counted on its row, not sent again) - one door for Telegram, stage 4: this script
# sent 384 notices on 2026-10-10, mostly the same stranded rooms again.
RIG_NOTIFY = os.environ.get("RIG_NOTIFY", "/usr/local/bin/rig-notify")

# rig-model-2026-09-30-why-a-model-failed-a-room-is-not-recorded: this file already judges how rooms end,
# so it hands its room list to `room-failures`, which records and classifies the badly-ended ones
# (idempotent per room and ending). Loaded by path because it is an installed script, not a package;
# a missing or broken recorder is reported and never stops the audit.
ROOM_FAILURES_BIN = os.environ.get("ROOM_FAILURES_BIN", "/usr/local/bin/room-failures")


__all__ = ['CANVAS', 'CONTRACT_VERSION', 'GOAL_DIR', 'GUARD', 'PANEL', 'PANEL_TOKEN_FILE', 'PROJECTS', 'RIG_NOTIFY', 'ROOM_FAILURES_BIN', 'SOURCE', 'STATE', 'WATCHER_HEARTBEAT', 'WATCHER_STALE_S']
