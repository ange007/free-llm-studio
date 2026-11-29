"""The spellings of the projects tree the canvas hooks guard - one place for the eight hooks (design 2026-10-25, s2).

The hooks run inside the canvas container, which has no /etc/rig.conf and no rigcore. The list comes from the canvas stack's environment:
`SHARED_ROOTS` (colon-separated), which `rig-stack-env` writes into agent-canvas/.env from `rigconf.view_roots()` and the compose file passes
in. Without it the hooks fall back to the canvas's two mounts plus every alias of the root, not to an empty list: an empty list would make
every guard fail open (nothing would look like a shared tree). `ROOT_ALIASES` is rigconf's alias list, held equal by
tests/test_projects_root_one_place.py, so renaming the root never edits a hook.
"""
import os

ROOT_ALIASES = ("/opt/data/projects", "/opt/data/cloud/mega/Domains", "/mnt/mega")
FALLBACK = ("/workspace", "/projects") + ROOT_ALIASES


def shared_roots(*names):
    """The roots named by the first of `names` (then `SHARED_ROOTS`) that is set, else FALLBACK."""
    for name in names + ("SHARED_ROOTS",):
        roots = tuple(p for p in os.environ.get(name, "").split(":") if p)
        if roots:
            return roots
    return FALLBACK


TASKS_IGNORE_LINES = ("/docs/TASKS/", "/docs/TASKS", "docs/TASKS/")


def tasks_copy_closed(path):
    """Whether the project at or above `path` keeps its task files in the task store.

    A project cut over to the store (bookkeeping design 2026-10-23, C4 rule 3) carries `/docs/TASKS/` in its own `.gitignore`: the cut-over
    commit puts it there, and the copy on disk is written only by `rigcore.common.taskstore`. That line is the fact a room's hook can see,
    so the canonical copy is read-only for every room - including the cross-project write the shared-checkout guards used to leave open.
    A project whose branch still tracks `docs/TASKS/` has no such line and behaves exactly as before.

    `path` is either the project's own directory or a file under its `docs/TASKS/`: the guards hand it the file they judge, the watcher
    `devtools-stacks/host-scripts/shared-checkout-write-watch` hands it a checkout, and one contract for both is what keeps two tools
    from disagreeing about what "cut over" means. A path that is neither (a source file, a missing directory) reads no `.gitignore`
    and answers False."""
    text = str(path or "").replace(os.sep, "/")
    cut = text.find("/docs/TASKS")
    root = text[:cut] if cut >= 0 else text.rstrip("/")
    if not root:
        return False
    try:
        with open(os.path.join(root, ".gitignore"), encoding="utf-8", errors="replace") as handle:
            return any(line.strip() in TASKS_IGNORE_LINES for line in handle)
    except OSError:
        return False
