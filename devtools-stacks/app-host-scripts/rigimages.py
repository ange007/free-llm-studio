#!/usr/bin/env python3
"""rigimages - the one reader and the one builder of the app host's image table (rig-images.conf, beside this file).

Every script that runs a project's code in a container asks here which image to use, so there is one node image (unit, build,
typecheck and the browser) and one php image, not a literal in each script. The builder is here too: sk-run's bash calls
`rigimages.py ensure <toolchain>` and proj-test calls `ensure()`, so a toolchain image is built by one rule under one lock.

    rigimages.py base <toolchain>      the image the toolchain is built FROM (the allowlist: "" for a name the table does not list)
    rigimages.py tag <role|toolchain>  the image to run on, not built: rig-<toolchain>:<md5-12 of its Dockerfile>, or the base
    rigimages.py ref <role|toolchain>  the tag when this host has that image, else the base image (nothing is built: for a call with a deadline)
    rigimages.py ensure <role|toolchain> [--stable]
                                       the same, built first when this host does not have it; the last stdout line is the answer.
                                       --stable: the stable name (ALIAS_<toolchain>) a compose file may name, else the tag
    rigimages.py keep                  what rig-apphost-gc must not remove: exact refs, then globs

A role is `node` or `php` (ROLE_NODE, ROLE_PHP); a toolchain is a name of TOOLCHAIN_<name>. Stdlib only. Environment: RIG_IMAGES_CONF
(the table), SK_IMAGES (the Dockerfile directories, default /usr/local/lib/sk-images), SK_IMAGE_LOCKDIR (default /var/lock).
"""
import fcntl
import hashlib
import os
import re
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = re.compile(r"^[a-z0-9]+$")
BUILD_TIMEOUT = 900
LOCK_TIMEOUT = 600


def conf_path():
    return os.environ.get("RIG_IMAGES_CONF") or os.path.join(HERE, "rig-images.conf")


def sk_images():
    return os.environ.get("SK_IMAGES") or "/usr/local/lib/sk-images"


def table(path=None):
    """{NAME: value} of the table; the last assignment of a name wins, quotes mean what they mean to bash. {} when there is no file."""
    out = {}
    try:
        with open(path or conf_path(), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return out
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, raw = line.split("=", 1)
        if not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", key):
            continue
        try:
            words = shlex.split(raw, comments=True)
        except ValueError:
            continue
        out[key] = words[0] if words else ""
    return out


def words(tab, key):
    return (tab.get(key) or "").split()


def base(name, tab=None):
    """The allowlisted image of a toolchain name, "" for anything else (a name that is not letters and digits never reaches the table)."""
    tab = table() if tab is None else tab
    return tab.get("TOOLCHAIN_" + name, "") if NAME.fullmatch(name or "") else ""


def toolchain_of(name, tab=None):
    """`node` -> `node22` (the role's toolchain); a toolchain name stays itself; "" when the table names neither."""
    tab = table() if tab is None else tab
    if base(name, tab):
        return name
    return tab.get("ROLE_" + name.upper(), "") if NAME.fullmatch(name or "") and base(tab.get("ROLE_" + name.upper(), ""), tab) else ""


def dockerfile(toolchain):
    path = os.path.join(sk_images(), toolchain, "Dockerfile")
    return path if os.access(path, os.R_OK) else ""


def tag(name, tab=None):
    """The image to run `name` (a role or a toolchain) on, without building anything: the toolchain's own build when it has a
    Dockerfile, else its base image. "" when the table does not know the name."""
    tab = table() if tab is None else tab
    tool = toolchain_of(name, tab)
    if not tool:
        return ""
    path = dockerfile(tool)
    if not path:
        return base(tool, tab)
    with open(path, "rb") as handle:
        return "rig-%s:%s" % (tool, hashlib.md5(handle.read()).hexdigest()[:12])


def ref(name, tab=None):
    """What to run `name` on when nothing may be built now: its own build when this host has it, else the toolchain's base image."""
    tab = table() if tab is None else tab
    built = tag(name, tab)
    return built if built and has_image(built) else base(toolchain_of(name, tab), tab)


def aliases(name, tab=None):
    tab = table() if tab is None else tab
    return words(tab, "ALIAS_" + toolchain_of(name, tab)) if toolchain_of(name, tab) else []


def has_image(ref):
    return subprocess.run(["docker", "image", "inspect", ref], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def ensure(name, log=lambda text: None, tab=None, stable=False):
    """`tag(name)`, built first when this host lacks it (one build at a time per toolchain, whoever asks: bash or python), and the
    toolchain's stable names moved onto it. Raises RuntimeError with the build's last lines when it cannot."""
    tab = table() if tab is None else tab
    ref = tag(name, tab)
    if not ref:
        raise RuntimeError("%r is not a role or a toolchain of %s" % (name, conf_path()))
    tool = toolchain_of(name, tab)
    path = dockerfile(tool)
    if path and not has_image(ref):
        lock_dir = os.environ.get("SK_IMAGE_LOCKDIR") or "/var/lock"
        with open(os.path.join(lock_dir, "sk-image-%s.lock" % tool), "a+") as lock:
            _lock(lock)
            if not has_image(ref):                       # another caller built it while this one waited
                done = subprocess.run(["docker", "build", "-q", "-t", ref, os.path.dirname(path)], capture_output=True, text=True, timeout=BUILD_TIMEOUT)
                if done.returncode != 0:
                    tail = (done.stdout + done.stderr).strip().splitlines()[-2:]
                    raise RuntimeError("the %s image %s could not be built from %s: %s" % (tool, ref, path, " ".join(tail)))
                log("built %s from %s" % (ref, path))
    if path:
        for alias in aliases(name, tab):
            subprocess.run(["docker", "tag", ref, alias], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return (aliases(name, tab) or [ref])[0] if stable and path else ref


def _lock(handle):
    import time
    deadline = time.time() + LOCK_TIMEOUT
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError:
            if time.time() > deadline:
                raise RuntimeError("waited %d s for another build of the same image" % LOCK_TIMEOUT)
            time.sleep(2)


def keep(tab=None):
    """(exact refs, globs) rig-apphost-gc must not remove: each role's current tag, its base image, its stable names, the build-stage
    images and the owner's list. The tag is the one `tag()` computes now, so the image a script would run on is never a candidate."""
    tab = table() if tab is None else tab
    exact = set(words(tab, "IMAGE_COMPOSER"))
    for key, tool in tab.items():
        if key.startswith("ROLE_") and base(tool, tab):
            exact.update([tag(tool, tab), base(tool, tab)] + aliases(tool, tab))
    return exact, words(tab, "KEEP_IMAGES")


def main(argv):
    if not argv or argv[0] not in ("base", "tag", "ref", "ensure", "keep") or (argv[0] != "keep" and len(argv) < 2):
        print(__doc__, file=sys.stderr)
        return 2
    verb, rest = argv[0], argv[1:]
    if verb == "keep":
        exact, globs = keep()
        print("\n".join(sorted(exact) + sorted(globs)))
        return 0
    if verb == "base":
        print(base(rest[0]))
        return 0
    if verb == "ref":
        print(ref(rest[0]))
        return 0
    if verb == "tag":
        print(tag(rest[0]))
        return 0
    try:
        print(ensure(rest[0], log=lambda text: print("rigimages: " + text, file=sys.stderr), stable="--stable" in rest[1:]))
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print("rigimages: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
