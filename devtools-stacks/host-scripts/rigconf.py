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
    ROOT = rigconf.get("PROJECTS_ROOT", "/mnt/mega")
    rigconf.set_values({"DEFAULT_LANG": "uk"})          # "" when written, else why not
    # a program that cannot import it:  python3 /usr/local/lib/rigconf.py get NAME [fallback]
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
    if len(sys.argv) >= 3 and sys.argv[1] == "get":
        print(get(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""))
    else:
        sys.exit("usage: rigconf.py get NAME [fallback]")
