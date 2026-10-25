"""`rigcore.common.quiescehold` - the rig-wide hold a maintenance window sets (`rig/rig-layout quiesce`): while it stands NO room of any kind starts
or resumes - dispatch, reviewer, fix round, resolver, heir, clean round. Host-safe, no model.

One fact, one file: `/var/lib/rig/quiesce-hold.json` on the devtools host (the directory every reader already mounts read-only as `/rig`, beside
the settings store), present = held. `rig-layout` writes and removes it, journaled with its undo. Read in two places that cover every path:
`admission.may_start` (the one start/resume gate: a new room, a resume, the panel's run and continue) and `dispatch.create_room` (the one
creation, which `force=True` and the panel's dispatch reach without the gate). It is not a park and not a task hold: it holds no task, lifts no
cap, and nothing automatic is told "give up" - the rig simply starts nothing until the file is gone. Only the window's own unquiesce lifts it.
"""
import os

import rigcore.common.i18n as _i18n

QUIESCE_HOLD_FILE = "/var/lib/rig/quiesce-hold.json"       # where the devtools host writes it
QUIESCE_HOLD_FILE_RO = "/rig/quiesce-hold.json"            # the same file through the containers' read-only mount


def quiesce_hold_active():
    """True while the window's hold stands (the file exists, whatever it says: an unreadable hold is still a hold)."""
    return any(os.path.exists(path) for path in (QUIESCE_HOLD_FILE, QUIESCE_HOLD_FILE_RO))


def quiesce_hold_refusal():
    """"" when a room may start, else the sentence saying the rig is on a maintenance hold."""
    return _i18n.t("admission.quiesce_hold") if quiesce_hold_active() else ""
