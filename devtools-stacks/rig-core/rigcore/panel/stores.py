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


def card(cid):
    """One room's card record (`cards/<cid>.json`), `{}` when absent."""
    return _fs.read_json(os.path.join(_legacy_panel.SNAP_DIR, "cards", "%s.json" % cid), {}, dict)


def room_audit():
    """`room-outcome-audit`'s own `room-audit.json`, `{}` when it has not run."""
    return _fs.read_json(os.path.join(_legacy_panel.STATE_DIR, "room-audit.json"), {}, dict)


def mirror_json(name, default=None, want=dict):
    """A gateway file carried to this host by `litellm-usage-push` (the one channel the gateway's data reaches the panel)."""
    return _fs.read_json(os.path.join(_legacy_panel.MIRROR, name), default, want)


def mirror_yaml(name, default=None):
    """A gateway YAML file from the same mirror."""
    return _fs.read_yaml(os.path.join(_legacy_panel.MIRROR, name), default)


def project_dirs(dirs_only=False):
    """Where a project can be, without walking a tree that holds node_modules: directly under the projects root and
    under `libs/` or `components/` (`libs/x`). Listed here once; every page that walks the projects asks this."""
    root = _legacy_panel.PROJECTS_ROOT
    out = []
    for name in _fs.names(root):
        if name.startswith(".") or (dirs_only and not os.path.isdir(os.path.join(root, name))):
            continue
        out.append(name)
        if name in ("libs", "components"):
            out += ["%s/%s" % (name, child) for child in _fs.names(os.path.join(root, name))
                    if not child.startswith(".") and (not dirs_only or os.path.isdir(os.path.join(root, name, child)))]
    return out
