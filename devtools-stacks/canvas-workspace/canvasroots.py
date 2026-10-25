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
