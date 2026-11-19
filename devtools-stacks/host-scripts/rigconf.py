"""Where this rig keeps the few facts that differ between rigs - the one reader and the one writer of /etc/rig.conf.

Ten scheduled scripts carried `/mnt/mega` as a literal. That path is an NFS mount specific to this machine,
so on a colleague's rig each of them walks an empty directory and reports success: backups of nothing, a
shared-code map with no projects, a skill linter that finds no skills. Nothing fails loudly, which is what
makes it worth fixing rather than documenting.

Order is deliberate: the environment wins so a one-off run can override anything, `/etc/rig.conf` is the
rig's answer, and the literal each script was written with remains as the last resort - this rig keeps
working whether or not the file exists.

The file is read the way bash reads it: `. /etc/rig.conf` and `get()` give the same value for every name, because
the last assignment wins in both and quotes mean the same thing (`envfile` holds that one rule). Bash scripts
therefore keep sourcing the file. `set_values` is the only writer and quotes what it writes, so a value with a
space or a quote in it cannot break a script that sources the file.

    import rigconf
    ROOT = rigconf.projects_root()                      # where the projects are on THIS host
    rigconf.set_values({"DEFAULT_LANG": "uk"})          # "" when written, else why not
    # a program that cannot import it:  python3 /usr/local/lib/rigconf.py get NAME [fallback]
    #                                    python3 /usr/local/lib/rigconf.py root | app-root | canvas-root | view-roots | mount | kit

Where the projects are is read HERE and nowhere else on a host (design 2026-10-25 project sources and sync, s2): every host script asks
`projects_root()` (this host's view), `app_host_projects_root()` (the app host's path, the one git worktrees record), `canvas_root()` or
`view_roots()`, and a shell script asks the CLI. The defaults below are today's values; the window that renames the root writes the new one
into /etc/rig.conf on each host, so it changes configuration, not code. `rigcore.common.config` holds the same defaults for the bridge
container, which has no rigconf (tests/test_projects_root_one_place.py holds the two equal and greps every other literal away).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import envfile  # noqa: E402

CONF = os.environ.get("RIG_CONF", "/etc/rig.conf")


def first_set(*values):
    """The first of `values` that is set: not None and not an empty string ("" when none is). THE rule of every rig setting reader: an EMPTY value is an unset one, so
    `NAME=` in an environment or a file never beats the next source or the default with "". `get`, `slotenv.conf` and `rigcore.common.config._setting` (which, in the
    bridge container that has no rigconf, spells the same rule for the environment alone) read by it; the core's `lib/env.py` is a separate repository and has its own."""
    for value in values:
        if value is not None and value != "":
            return value
    return ""


def get(name, fallback=""):
    """One setting, by name: the environment, then the file, then `fallback`; an empty value is unset (`first_set`)."""
    return first_set(os.environ.get(name), envfile.read(CONF).get(name)) or fallback


# ---- where the projects are (the alias list: the only place a root is spelled) --------------------------------------------------
# Every spelling the projects tree has or had during the move from the MEGA-named root to /opt/data/projects (owner 2026-10-25: one name on
# both hosts after the window). A git worktree registration may carry any of them, so a prune or a "is this the shared tree" check reads all.
ROOT_ALIASES = ("/opt/data/projects", "/opt/data/cloud/mega/Domains", "/mnt/mega")
PROJECTS_ROOT_DEFAULT = "/mnt/mega"                          # this host's view on the devtools host today (rig.conf PROJECTS_ROOT)
APP_HOST_PROJECTS_ROOT_DEFAULT = "/opt/data/cloud/mega/Domains"   # the app host's path, the one `git worktree add` records there
CANVAS_ROOT_DEFAULT = "/workspace"                           # the tree inside the canvas container (its own mount target)
CANVAS_VIEWS = ("/projects",)                                # the canvas's second mount of the same tree (the UI's workspace picker)
PROJECTS_MOUNT_DEFAULT = "/mnt/pve/projects"                 # the hypervisor's NFS mount of the app host's export (rig.conf PROJECTS_MOUNT; renamed from mega-domains 2026-10-25)


def _root(value):
    return str(value or "").rstrip("/") or "/"


def projects_root():
    """The directory the projects live in, as THIS host sees it (`PROJECTS_ROOT`; `ROOM_AUDIT_PROJECTS` is an old name of it)."""
    return _root(get("PROJECTS_ROOT") or get("ROOM_AUDIT_PROJECTS") or PROJECTS_ROOT_DEFAULT)


def kit_path(*parts):
    """`<projects root>/<KIT_DIR>[/parts...]` on this host: the rig's own repository checkout (its mirror of devtools-stacks, measurements)."""
    return os.path.join(projects_root(), get("KIT_DIR", "free-llm-studio"), *parts)


# ---- the bridge's stack (design: task rig-repo-2026-10-26-the-bridge-is-studio-bridge) ------------------------------------------
# The bridge's stack directory, compose service and container share one name. It is read HERE and nowhere else on a host: a script asks
# `bridge_stack()` / `bridge_dir()` (a shell script asks the CLI: `rigconf.py bridge`, `rigconf.py bridge-dir data/state.json`). The default is the
# name the stack has TODAY; `rig/rig-rename-bridge repo --apply` rewrites it to `studio-bridge` in the window's commit, and the window writes
# BRIDGE_STACK into rig.conf (the way KIT_DIR was staged). `rigcore.common.config` holds the same two values for the container
# (tests/test_rig_rename_bridge_2026_10_26.py holds them equal).
STACKS_ROOT = "/opt/stacks"                                  # where a host keeps its compose stacks
BRIDGE_STACK_DEFAULT = "studio-bridge"


def bridge_stack():
    """The bridge's stack name (`BRIDGE_STACK`): its directory under STACKS_ROOT, its compose service and its container."""
    return get("BRIDGE_STACK", BRIDGE_STACK_DEFAULT)


def bridge_dir(*parts):
    """`/opt/stacks/<BRIDGE_STACK>[/parts...]` on this host: the bridge's compose file, `.env`, `bridge.py`, `data/`."""
    return os.path.join(STACKS_ROOT, bridge_stack(), *parts)


def app_host_projects_root():
    """The projects root as the app host spells it (`APP_HOST_PROJECTS_ROOT`; `SK_CANON` and `CANON_ROOT` are its older names): the app
    host's own root, and the path every room tree is registered under."""
    return _root(get("APP_HOST_PROJECTS_ROOT") or get("SK_CANON") or get("CANON_ROOT") or APP_HOST_PROJECTS_ROOT_DEFAULT)


def canvas_root():
    """The tree inside the canvas container (`CANVAS_PROJECT_ROOT`)."""
    return _root(get("CANVAS_PROJECT_ROOT") or CANVAS_ROOT_DEFAULT)


def projects_mount():
    """Where the hypervisor mounts the app host's export of the projects tree (`PROJECTS_MOUNT`); a guest binds it as its `PROJECTS_ROOT`."""
    return _root(get("PROJECTS_MOUNT") or PROJECTS_MOUNT_DEFAULT)


def mount_unit(path):
    """The systemd mount unit of `path` (`systemd-escape --path --suffix=mount`): `/mnt/pve/mega-domains` -> `mnt-pve-mega\\x2ddomains.mount`."""
    out = []
    for i, ch in enumerate(path.strip("/")):
        if ch == "/":
            out.append("-")
        elif ch.isascii() and (ch.isalnum() or ch in "_:" or (ch == "." and i > 0)):
            out.append(ch)
        else:
            out.append("".join("\\x%02x" % b for b in ch.encode("utf-8")))
    return ("".join(out) or "-") + ".mount"


def view_roots():
    """Every spelling of the projects tree a path or a git registration may carry, this host's own first: the canvas's two mounts, the app
    host's path, this host's path, then every alias (`SHARED_ROOTS`, colon-separated, replaces the list: a test, or a container given its own)."""
    named = get("SHARED_ROOTS")
    if named:
        return tuple(p.rstrip("/") for p in named.split(":") if p.strip("/"))
    out = []
    for root in (canvas_root(),) + CANVAS_VIEWS + (app_host_projects_root(), projects_root()) + ROOT_ALIASES:
        if root not in out:
            out.append(root)
    return tuple(out)


CANVAS_ENV_FILE = os.environ.get("CANVAS_ENV_FILE", "/opt/stacks/agent-canvas/.env")
CANVAS_API_KEY_FILE = os.environ.get("CANVAS_API_KEY_FILE", "/root/.openhands-canvas/agent-canvas/api-key.txt")


def canvas_session_key():
    """The canvas's session key, under the one name `CANVAS_SESSION_KEY` (environment, then this file) - and when nothing
    names it, where the canvas itself keeps it on this host: its stack's `.env` (`LOCAL_BACKEND_API_KEY`), then the key file
    the image mints for itself on a host that enforces one. "" when this host has none (the check is skipped canvas-side).
    Never stored, never printed."""
    named = get("CANVAS_SESSION_KEY")
    if named:
        return named.strip()
    held = envfile.get(CANVAS_ENV_FILE, "LOCAL_BACKEND_API_KEY").strip()
    if held:
        return held
    try:
        with open(CANVAS_API_KEY_FILE, encoding="utf-8", errors="replace") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def set_values(values, path=None):
    """Set names in the file, every other line untouched. "" when written, else the reason it was not.

    A name assigned twice is refused rather than guessed at: bash takes the last one, and a person reading the
    file takes the first.
    """
    return envfile.set_values(path or CONF, values, mode=0o644, backup=".bak-panel", refuse_duplicates=True)


if __name__ == "__main__":
    _PLACES = {"root": projects_root, "app-root": app_host_projects_root, "canvas-root": canvas_root,
               "view-roots": lambda: " ".join(view_roots()), "mount": projects_mount, "kit": kit_path,
               "bridge": bridge_stack, "bridge-dir": bridge_dir}
    if len(sys.argv) >= 3 and sys.argv[1] == "get":
        print(get(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""))
    elif len(sys.argv) >= 2 and sys.argv[1] == "bridge-dir":
        print(bridge_dir(*sys.argv[2:]))
    elif len(sys.argv) == 2 and sys.argv[1] in _PLACES:
        print(_PLACES[sys.argv[1]]())
    else:
        sys.exit("usage: rigconf.py get NAME [fallback] | root | app-root | canvas-root | view-roots | mount | kit | bridge | bridge-dir [parts...]")
