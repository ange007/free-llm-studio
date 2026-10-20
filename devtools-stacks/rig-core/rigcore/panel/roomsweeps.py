"""`rigcore.panel.roomsweeps` - the sweeps the panel runs over rooms and worktrees by itself: the published tool shapes a room's profile
is checked against, the profile sweep, leaked half-initialised worktrees, and `drop_room`.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). The loops are started by
review-server's own `main`; every global they read there (`CANVAS`, `SNAP_DIR`, `git`, `note_action`, ...) is reached lazily through
`_legacy_panel`, inside a function body."""

import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

import rigcore.common.filestore as _fs
import rigcore.common.parked as _parked
from rigcore import _legacy_panel
import rigcore.panel.roomstops as _roomstops


# The generator, and how long a dispatch will wait for it. `/mnt/mega` is NFS and a wedged mount has
# taken this hypervisor down; a dispatch that waits forever for a JSON file is worse than one that
# uses yesterday's.
SHAPES_GEN = os.environ.get("PANEL_SHAPES_GEN", "/usr/local/bin/project-shapes")
SHAPES_GEN_TIMEOUT = int(os.environ.get("PANEL_SHAPES_GEN_TIMEOUT", "45"))


def published_shape(project):
    """The kinds published for one project, as a set. Unreadable or unknown is an empty set.

    Deliberately not cached: its one caller runs once per dispatch, immediately after the generator
    that writes it, and a cache there would serve exactly the value this whole change exists to stop
    serving.
    """
    published = _fs.read_json(_legacy_panel.SHAPES_FILE, {}, dict)
    return set(published.get(str(project or "").strip().strip("/")) or [])


# Which projects ServerKit serves - as the app host says it, not as this file remembers it. The rule
# is `sk-run`'s gate over `/opt/stacks` on the app host, which this host cannot see; `project-shapes`
# asks `sk-run apps` over the serverkit key at every dispatch and publishes the answer under this key
# of the same file. Until 2026-09-22 this was a tuple of two names, "kontrl,vicus", kept by hand and
# already missing two stacks when it was deleted.
SERVERKIT_KEY = ".serverkit"


def serverkit_serves(project):
    """(stack names serving this project, a note on how old the answer is). Never raises.

    An app host that could not be reached leaves its previous answer published (`fresh: false`), and
    that answer is used and its age said. One never heard from is `served: null` - unknown, which
    changes nothing - and never an empty answer that would take serverkit from every project at once.
    """
    published, status = _fs.read_status(_legacy_panel.SHAPES_FILE, {}, dict)
    if status != "ok":
        return (), "the published file could not be read"
    section = published.get(SERVERKIT_KEY)
    if not isinstance(section, dict) or not isinstance(section.get("served"), dict):
        return (), "the app host has not been heard from yet"
    names = tuple(sorted(section["served"].get(str(project or "").strip().strip("/")) or ()))
    measured = int(section.get("measured_epoch") or 0)
    age = int(time.time()) - measured if measured else None
    note = "as the app host said %ss ago" % age if age is not None else "as the app host said"
    if not section.get("fresh"):
        note += " (stale - the app host did not answer the last ask: %s)" % str(section.get("error"))[:90]
    return names, note


def refresh_shapes(why):
    """Re-publish what every project is made of. Returns (ok, detail). Never raises.

    Called from `dispatch_task` so that the shape a room's profile is chosen from describes the
    workspace as it is now, not as it was when somebody last ran the generator by hand - which,
    measured 2026-09-22, was 2026-08-10 16:16 UTC, six weeks and eight missing projects earlier.
    """
    if not os.path.isfile(SHAPES_GEN):
        return False, "%s is not installed" % SHAPES_GEN
    try:
        done = subprocess.run([SHAPES_GEN], capture_output=True, text=True,   # noqa: S603
                              timeout=SHAPES_GEN_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False, ("no answer in %ds - the projects mount is NFS and may be wedged; "
                       "dispatching on the shape already published" % SHAPES_GEN_TIMEOUT)
    except Exception as error:                                     # noqa: BLE001
        return False, str(error)[:160]
    if done.returncode != 0:
        return False, (done.stderr or done.stdout or "exit %d" % done.returncode).strip()[:200]
    return True, " ".join((done.stdout or "").split())[:200]


def sweep_room_profiles(why, quiet=False):
    """Delete `roomkey-*` LLM profiles whose room is gone. Returns the names deleted.

    A thin caller, deliberately: every rule about what is safe to delete lives in
    `room_keys.sweep_profiles`, which refetches the canvas's conversation list immediately before
    each deletion and refuses an unreadable or an empty one. This file decides only *when* to ask.

    `quiet` writes a line only when the pass did something or could not run. The timer below passes
    it: a pass that spared everything is the normal case, it happens ninety-six times a day, and
    `actions.log` is a file a person reads. An asked-for sweep says what it kept as well, because
    there the question being answered is "what is in that list and why".

    Never raises. The sweep is housekeeping on a list a person reads; a canvas hiccup during it must
    not reach a delete button's response or take the panel's timer thread down.
    """
    if _legacy_panel.room_keys is None:
        return []
    spared = []
    try:
        gone = _legacy_panel.room_keys.sweep_profiles(spared=spared)
    except AttributeError:
        _legacy_panel.note_action("roomkey profiles NOT swept", why,
                    "this host's room_keys.py has no sweep_profiles - install "
                    "rig/a-roomkey-profile-does-not-outlive-its-room.py")
        return []
    except Exception as error:                                     # noqa: BLE001
        _legacy_panel.note_action("roomkey profiles NOT swept", why, str(error)[:200])
        return []
    if gone or (spared and not quiet):
        _legacy_panel.note_action("roomkey profiles swept", why,
                    "deleted %s; kept %s" % (", ".join(gone) or "none",
                                             ", ".join(spared) or "none"))
    return gone


# How often the timer below looks. Rooms are deleted from the canvas's own UI as well as from this
# panel, and this file never hears about those at all - so a sweep that only ran on the delete
# button would miss exactly the deletions nobody told it about.
PROFILE_SWEEP_EVERY = int(os.environ.get("PROFILE_SWEEP_EVERY", "900"))


def profile_sweep_loop():
    """Sweep orphaned room profiles on a timer, forever. Daemon thread, started from __main__."""
    while True:
        time.sleep(PROFILE_SWEEP_EVERY)
        sweep_room_profiles("timer", quiet=True)
        try:
            _legacy_panel.rig_topic_sync()           # the bridge's rig topic into the settings, for rig-notify on every host
        except Exception as error:     # noqa: BLE001 - a sweep that fails is tried again in a quarter of an hour
            print("rig topic sync:", str(error)[:120], flush=True)


# How old a still-`initializing` worktree has to be before it is treated as left behind rather than
# merely slow. Measured 2026-09-21: a healthy `git worktree add` on this tree takes 8-22s, so two
# minutes is far past any live one.
WORKTREE_LEAK_AGE = int(os.environ.get("WORKTREE_LEAK_AGE", "120"))


def sweep_initializing_worktrees(project):
    """Remove worktrees a timed-out `git worktree add` left registered. Returns the paths removed.

    The canvas locks a room's worktree with the reason `initializing` while it cuts it, and lifts the
    lock when the create finishes. A create that dies on its own 30s timeout never lifts it: the entry
    stays registered, the checkout stays partial, and `openhands/<uuid>` stays as a branch. Six of
    these were left on 2026-09-16 and were still sitting there five days later, because nothing on
    either side of the failure cleans up after it.

    Age-gated by `WORKTREE_LEAK_AGE` so this never touches a creation that is merely slow - including
    the one this process is about to make.
    """
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    listing = _legacy_panel.git_in(root, "worktree", "list", "--porcelain", timeout=30)
    if not listing:
        return []
    removed, path, locked = [], "", False
    for line in (listing + "\n\n").splitlines():
        if line.startswith("worktree "):
            path, locked = line[len("worktree "):].strip(), False
        elif line.startswith("locked"):
            locked = "initializing" in line
        elif not line.strip() and path:
            if locked and path != root:
                try:
                    age = time.time() - os.path.getmtime(path)
                except OSError:
                    age = WORKTREE_LEAK_AGE + 1       # gone from disk, only the registration is left
                if age > WORKTREE_LEAK_AGE:
                    if not _roomstops.stop_room_before_removal(_roomstops._room_of_tree(path), who="leak-sweep"):   # a create that timed out may still have a conversation on it
                        path, locked = "", False
                        continue                        # rig-room-2026-10-19: still running after the stop - its tree is kept
                    _legacy_panel.git_in(root, "worktree", "unlock", path, timeout=30)
                    _legacy_panel.git_in(root, "worktree", "remove", "--force", path, timeout=60)
                    branch = "openhands/" + os.path.basename(os.path.dirname(path))
                    if branch not in _parked.carried_branches(_parked.load_rows(_legacy_panel.SNAP_DIR), project, _legacy_panel.PROJECTS_ROOT):
                        _legacy_panel.git_in(root, "branch", "-D", branch, timeout=30)
                    removed.append(path)
            path, locked = "", False
    if removed:
        # rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees: NEVER a bare
        # `git worktree prune` here - `worktree remove --force <path>` above already deregisters each
        # leaked entry on its own; a trailing bare prune would additionally sweep every OTHER
        # registration in this same project, including a live room's own worktree recorded under a
        # different host's path view than the one this process reads it under.
        _legacy_panel.note_action("swept worktrees left by a timed-out create", project, ", ".join(removed))
    return removed


def drop_room(cid, why):
    """Delete a conversation this dispatch created and is no longer going to use. True when it went.

    Used when the room cannot be given its own gateway key: a room without one runs on the shared
    credential, which is what the rig then complains about for the rest of the task while being unable to
    do anything about it. Better to have no room than a room nobody can account for.
    """
    try:
        request = urllib.request.Request(_legacy_panel.CANVAS + "/api/conversations/" + str(cid), method="DELETE")
        with urllib.request.urlopen(request, timeout=60) as response:
            response.read()
        _legacy_panel.note_action("room deleted after a failed key mint", str(cid)[:8], why[:160])
        return True
    except Exception as error:                                     # noqa: BLE001
        _legacy_panel.note_action("room could NOT be deleted after a failed key mint", str(cid)[:8],
                    "%s (the mint said: %s)" % (str(error)[:90], why[:90]))
        return False


__all__ = ['PROFILE_SWEEP_EVERY', 'SERVERKIT_KEY', 'SHAPES_GEN', 'SHAPES_GEN_TIMEOUT', 'WORKTREE_LEAK_AGE', 'drop_room', 'profile_sweep_loop', 'published_shape', 'refresh_shapes', 'serverkit_serves', 'sweep_initializing_worktrees', 'sweep_room_profiles']
