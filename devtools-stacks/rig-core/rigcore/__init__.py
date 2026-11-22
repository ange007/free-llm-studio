"""rigcore: the package `bridge.py`, `goal-watch.py` and the host's `review-server` all import.

Step 00 of `docs/research/2026-09-29-rig-core-module-design.md` ships this package with **no moved
code** - `LAYERS`, `HOST_SAFE` and the migration-only `_legacy` shim are the whole of it. Later steps
(docs/TASKS/proposed/rig-core-2026-09-29-step-NN-*.md) move named functions in from `bridge.py` and
`review-server` module by module, always through `rig/rigcore-move` (step 01), never by hand.

`LAYERS` is the module dependency order the design's section 3.2 measured and fixed: a module may
import only a module on a strictly **lower** level, and two modules on the same level may not import
each other. `tests/test_rigcore_layers.py` checks every `import` under this package against it with an
AST walk - a new upward edge fails the suite rather than the review that would otherwise have to catch
it by eye. The one legal exception the design carves out is the 31 upward call edges into Telegram and
one into `room`, both moved behind a hook in `common.hooks` rather than a direct import (section 3.2);
neither exists yet in step 00.

`HOST_SAFE` names the modules a host process (review-server, the host scripts) may import. They assume
no container-only path, URL or `/workspace` layout, and - the same test enforces this - never reference
`_legacy`, which only makes sense while `bridge.py` is still partly unmigrated.
"""
import json
import os

# level -> nothing meaningful; the *value* is what orders modules against each other. Kept as a plain
# dict (not an enum) because a later step only ever adds a name to an existing level or a new level
# after L13 - never renumbers one that already has modules on it.
LAYERS = {
    "common": 0,
    "canvas": 1,
    "serverkit": 1,
    "gateway": 1,
    "findings": 1,
    "actions": 1,
    "outcome": 1,
    "needtools": 1,      # a room's ask for a tool set (need_tools_v1): the call, the sets, the once-per-task rule - no I/O
    "infra_fault": 1,
    "split": 1,
    "topics": 1,
    "budget": 1,         # the per-run usage ledger and the run's spend ceiling (F4): reads common's settings, the run record, the task file and the park store
    "assessment": 2,     # the Task Assessment door's client: imports split (1) and common; the dispatcher (12) hands it its knobs through common.hooks
    "scout": 2,
    "onbase": 2,
    "records": 2,
    "roomplan": 3,       # imports scout (2) and split (1): a strong plan before a medium or high-complexity task's first room
    "notify": 3,
    "admission": 3,
    "previewgc": 1,      # how a preview stack is named and when it must go; reads common's one "merged" and "superseded"
    "demo_probe": 1,    # the files a built demo page loads, fetched to see that each answers: imports common only
    "superseded": 3,     # imports records (2); the hourly close of attempts a newer room replaced
    "roomtask": 3,       # imports canvas (1) and records (2); the task a room works, read along the rooms it continues
    "mechtrail": 3,      # imports records (2) and common: the trail a rig mechanism leaves (goal-record stamp, one actions-log line through the panel's door)
    "unexplained": 3,    # imports records (2); the last pass of that hourly close: a paused room nothing explains is resumed once, warned about, then ended
    "git": 4,
    "room": 4,
    "dispatch": 5,
    "basebroken": 5,     # a base that does not load its suite: measured (onbase), announced (notify), the running rooms told (canvas)
    "gate": 6,
    "lanes": 6,
    "preview": 6,
    "merge": 7,
    "cards": 8,
    "review": 9,
    "handover_refusal": 9,   # moved out of handover: the refusal guard (imports canvas, lanes, notify, room and common)
    "handover_limits": 9,    # moved out of handover: the class, budget, stretch and no-change limits read from the merged rooms
    "handover_edge": 9,      # moved out of handover: the measurement of the task check at the action-budget edge
    "handover_holder": 9,    # moved out of handover: who holds a branch tree, the hold-ready answer, the release of an heir tree
    "handover_tiers": 9,     # moved out of handover: the tier ladder of a finished conversation
    "handover": 10,
    "supervise": 10,
    "decide": 11,
    "presses": 12,       # the owner's mailbox worker: a lane per file, projects side by side; imports decide (11)
    "telegram": 12,
    "ending": 12,
    "panel": 12,
    "dispatcher": 12,    # the dispatcher's judging, lanes and picking, moved out of the rig-autodispatch script (imports every layer below)
    "audit": 12,         # the room-outcome-audit host script: reads canvas, panel, git and the stores; imports only what is below it
    "state": 13,         # the one state model of tasks and rooms: imports panel (12) for the pure state rules; a host process, never in the bridge container
    "loop": 13,
}

HOST_SAFE = frozenset({"common", "previewgc", "actions", "findings", "outcome", "infra_fault", "panel", "audit", "split", "scout", "roomplan", "onbase", "topics", "state"})


def _read_version():
    """The release's own `MANIFEST.json` sha (see `devtools-stacks/rig-core/install`, section 5.2),
    read once at import time so a bug report or a log line can say which release is actually running.
    `MANIFEST.json` sits beside this package's directory in an installed release
    (`.rigcore-releases/<sha12>/{rigcore/,MANIFEST.json}`) - never inside it, so it is never part of
    the package's own md5 parity set. A checkout imported straight out of the repo (every test, and a
    developer running bridge.py by hand) has no such file next to it, hence the "0" fallback - it is
    never mistaken for a real sha because a real one is 12 hex characters.

    `realpath`, not `abspath`: an installed release is reached through the `rigcore` symlink
    (`/usr/local/lib/free-llm/rigcore` -> `.rigcore-releases/<sha12>/rigcore`), and `abspath` only
    normalises `.`/`..` - it never follows a symlink, so it would stop one level short of the release
    directory that actually holds `MANIFEST.json`."""
    here = os.path.dirname(os.path.realpath(__file__))
    manifest_path = os.path.join(os.path.dirname(here), "MANIFEST.json")
    try:
        with open(manifest_path, encoding="utf-8") as fh:
            return json.load(fh).get("sha", "0")
    except (OSError, ValueError):
        return "0"


__version__ = _read_version()

__all__ = ["LAYERS", "HOST_SAFE", "__version__"]
