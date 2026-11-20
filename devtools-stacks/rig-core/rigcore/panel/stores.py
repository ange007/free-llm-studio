"""`rigcore.panel.stores` - the panel's one read of each store it shows but does not own, all through `filestore`.

review-server and the panel modules used to open and parse these files at every place that wanted a field: six private
walks of `*.goal.json`, four reads of `state.json`, four of the card files, three of `room-audit.json`, a dozen of the
gateway mirror. A parse that differs between two readers is a panel that disagrees with itself, and a torn file read as
`{}` hides the damage. Here a file is read once, by one rule: a missing, damaged or wrong-shaped file is the default and a
damaged one is kept aside by `filestore.read_status`.

Paths are review-server's own constants (`_legacy_panel`), so a test or a second host that moves a directory moves every
reader at once. Reads only: the writers are the stores' owners (`records`, `state`, `mailbox`, `settings`).
"""
import os

import rigcore.common.filestore as _fs
import rigcore.common.config as _config
import rigcore.common.projectlist as _projectlist
from rigcore import gateway as _gateway
from rigcore import _legacy_panel
import rigcore.panel.rooms as _rooms


def bridge_state():
    """The bridge's `state.json` as the panel may read it: the file, `{}` when it is not readable now.

    `rigcore.common.state.load_state` is the owner but loads and caches the file at import and repairs it; the panel only looks."""
    return _fs.read_json(_rooms.BRIDGE_STATE, {}, dict)


def goals():
    """`(cid, row)` for every goal record in this host's records directory, in name order (`filestore.iter_json`, the
    walk `records.iter_goals` is a wrapper of: that wrapper also remembers rows for a later save, which the panel never makes)."""
    return _fs.iter_json(_legacy_panel.SNAP_DIR, ".goal.json")


def goal(cid):
    """One goal record read from the file alone (no canvas-tags fallback, as `records.recall_goal` has), `{}` when absent."""
    return _fs.read_json(os.path.join(_legacy_panel.SNAP_DIR, "%s.goal.json" % cid), {}, dict)


def stall_of(cid, bridge=None):
    """The stall guard's standing with one room, as the fields a room row carries: `{stall_tries, stall_of, stall_gave_up}`. The tries are the bridge's own
    (`state.json` `stall_guard`, `supervise.stall`), the give-up is its tally's `gave_up` or the goal record's `stall_gave_up`. THE one reader the panel
    judges a silent room by (`states.reviving`): `bridge` is the state read once for a list of rooms."""
    bridge = bridge_state() if bridge is None else bridge
    row = (bridge.get("stall_guard") or {}).get(str(cid)) or {}
    try:
        tries = int(row.get("tries") or 0)
    except (TypeError, ValueError):
        tries = 0
    return {"stall_tries": tries, "stall_of": _config.STALL_REVIVE_TRIES, "stall_gave_up": bool(row.get("gave_up") or goal(cid).get("stall_gave_up"))}


def paid_consent_open(cid, record=None):
    """True while the room's paid-rung card is asked and not answered (`lanes.paid_consent_gate`: the goal record's `paid_consent` has `asked_at` and no `answer`):
    the owner's turn, the panel's `needs` (reason `paid_consent`). The answer, a no, or the 12 h wait running out closes it."""
    got = (record if record is not None else goal(cid)).get("paid_consent")
    return bool(isinstance(got, dict) and got.get("asked_at") and not got.get("answer"))


def card(cid):
    """One room's card record (`cards/<cid>.json`), `{}` when absent."""
    return _fs.read_json(os.path.join(_legacy_panel.SNAP_DIR, "cards", "%s.json" % cid), {}, dict)


def room_audit():
    """`room-outcome-audit`'s own `room-audit.json`, `{}` when it has not run."""
    return _fs.read_json(os.path.join(_legacy_panel.STATE_DIR, "room-audit.json"), {}, dict)


def mirror_json(name, default=None, want=dict):
    """A gateway file carried to this host by `litellm-usage-push` (the one channel the gateway's data reaches the panel)."""
    return _fs.read_json(os.path.join(_legacy_panel.MIRROR, name), default, want)


def gateway_deployments():
    """What every lane reaches: the running gateway's `/model/info` rows (`gateway.model_info`, 60 s), the one reader of lane membership the
    dispatcher and the ladder ask too; the mirrored `config.yaml` text only when the gateway does not answer. `models._entries` reads either."""
    rows = _gateway.model_info(_legacy_panel.LITELLM, _legacy_panel.litellm_key(), max_age=60)
    if rows is not None:
        return rows
    return _fs.read_text(os.path.join(_legacy_panel.MIRROR, "config.yaml"))


def mirror_yaml(name, default=None):
    """A gateway YAML file from the same mirror."""
    return _fs.read_yaml(os.path.join(_legacy_panel.MIRROR, name), default)


def project_dirs(dirs_only=False):
    """Where a project can be, without walking a tree that holds node_modules: directly under the projects root and
    under `libs/` or `components/` (`libs/x`). Listed here once; every page that walks the projects asks this. The definition of a project is
    `common.projectlist`'s (the container directories are listed too: a page of every directory)."""
    return _projectlist.list_projects(_legacy_panel.PROJECTS_ROOT, dirs_only, with_containers=True)
