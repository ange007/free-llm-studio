#!/usr/bin/env python3
"""nodedeps.py - a package's dependency volume is checked against its lock file before a neighbour mounts it.

sk-run keeps every package's node_modules in a docker volume `nodedeps_<name>` and mounts it, read-only, in every call that may import the package: a
package's `pretest` builds its sibling by path (`file:../vue-edit-form-inputs`). Nothing compared such a volume with the sibling's lock, so a sibling that
gained a dependency broke every suite that builds it (2026-10-23: nodedeps_vue-edit-form-inputs, written 2026-09-06, lacked @vitejs/plugin-vue2; the rig
then called vue-block-builder's base broken and dispatched nothing there).

The ONE record is `.sk-lock-sha` in the volume: the sha256 of the lock it was installed from (`sk-run install` writes it; so does a refresh here). `ensure` is
the ONE helper both runners call before they mount a neighbour's volume - sk-run-tools.sh `tool_mounts` through this file's command line, proj-test
`_dep_volume_mounts` by import: a volume whose record is not the lock's hash (or that has none) is rebuilt by `npm ci --ignore-scripts` (plus `npm rebuild` of its native addons) in the rig's node image
into a scratch volume and copied over, so a failed install leaves the volume as it was. A package with no lock, or whose volume does not exist, is left alone
(`sk-run install` is how a volume is first made). A refresh that failed is not tried again for RETRY_S unless forced, and never stops the call: the run goes
on with the volume it has and a NOTE names the neighbour and the command that retries.

    nodedeps.py ensure  <group> <package> --image IMAGE --projects DIR
    nodedeps.py refresh <group> <package> --image IMAGE --projects DIR       (ensure, ignoring an earlier failure)

Stdlib only: proj-test imports it and sk-run runs it, on VM 105 (installed beside slotenv.py as /usr/local/lib/nodedeps.py).
"""
import argparse
import contextlib
import fcntl
import hashlib
import os
import subprocess
import sys
import time

import filestore as fs  # the one way a file of the rig is written

STATE = os.environ.get("NODEDEPS_STATE", "/var/lib/rig-nodedeps")       # a lock per volume, and the mark of a refresh that failed
STAMP = ".sk-lock-sha"
RETRY_S = 3600
INSTALL_TIMEOUT_S = 1500
# `--ignore-scripts` also skips a native addon's own install step, which fetches or builds its binary: the volume then holds `canvas` with no
# build/Release/canvas.node, and every test that draws fails to load (2026-11-09: 127 pie-js test files, every room red for a day). So the packages
# that carry a binding.gyp (top level or scoped) are rebuilt by name, and only they run their scripts.
REBUILD_NATIVE = ("native=$(cd node_modules && find . -mindepth 2 -maxdepth 3 -name binding.gyp -not -path './.*' | sed 's|^[.]/||; s|/binding.gyp$||' | grep -E '^(@[^/]+/)?[^/@]+$'); "
                  "[ -z \"$native\" ] || npm rebuild --no-audit --fund=false $native")
COPY_TIMEOUT_S = 600


def volume_name(pkg):
    """The docker volume of a package: `@` is not a docker name character, a scope gets `_at_` (the one rule, `dep_volume` of sk-run-tools.sh)."""
    return "nodedeps__at_" + pkg[1:] if pkg.startswith("@") else "nodedeps_" + pkg


def lock_sha(path):
    """The sha256 of a lock file, "" when there is none."""
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return ""


def _mountpoint(volume, run):
    got = run(["docker", "volume", "inspect", "-f", "{{.Mountpoint}}", volume], capture_output=True, text=True, timeout=30)
    return got.stdout.strip() if got.returncode == 0 else None


def recorded(mountpoint):
    """The lock hash a volume was installed from ("" when it records none)."""
    try:
        with open(os.path.join(mountpoint, STAMP), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


@contextlib.contextmanager
def _locked(volume):
    """One refresh of a volume at a time: a second call waits, then finds the volume fresh. Without a state directory (not root) nothing is locked."""
    try:
        os.makedirs(STATE, exist_ok=True)
        fh = open(os.path.join(STATE, volume + ".lock"), "w")  # kernel-interface: the refresh lock file, a flock target
    except OSError:
        yield
        return
    with fh:
        fcntl.flock(fh, fcntl.LOCK_EX)  # kernel-interface: the refresh lock
        yield


def _failed_recently(volume, want, now):
    try:
        path = os.path.join(STATE, volume + ".failed")
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip() == want and now - os.path.getmtime(path) < RETRY_S
    except OSError:
        return False


def _mark_failed(volume, want):
    with contextlib.suppress(OSError):
        fs.atomic_write(os.path.join(STATE, volume + ".failed"), want + "\n")


def _refresh(projects, group, pkg, volume, image, run):
    """(ok, why): `npm ci --ignore-scripts` of the package into a scratch volume, the lock's hash recorded in it, then copied over `volume`."""
    scratch = "%s.new-%d" % (volume, os.getpid())
    run(["docker", "volume", "create", scratch], capture_output=True, text=True, timeout=60)
    try:
        where = "/%s/%s" % (group, pkg)
        install = run(["docker", "run", "--rm", "-v", "%s/components:/components:ro" % projects, "-v", "%s/libs:/libs:ro" % projects,
                       "-v", "%s:%s/node_modules" % (scratch, where), "-w", where, "-e", "HOME=/tmp", image, "sh", "-c",
                       "npm ci --ignore-scripts --no-audit --fund=false && %s && sha256sum package-lock.json | cut -d' ' -f1 > node_modules/%s"
                       % (REBUILD_NATIVE, STAMP)],
                      capture_output=True, text=True, timeout=INSTALL_TIMEOUT_S)
        if install.returncode != 0:
            return False, "npm ci failed: %s" % ((install.stdout or "") + (install.stderr or "")).strip()[-300:]
        copy = run(["docker", "run", "--rm", "-v", "%s:/from:ro" % scratch, "-v", "%s:/to" % volume, image, "sh", "-c",
                    "find /to -mindepth 1 -delete && cp -a /from/. /to/"], capture_output=True, text=True, timeout=COPY_TIMEOUT_S)
        return (copy.returncode == 0), ("" if copy.returncode == 0 else "copying into %s failed: %s" % (volume, (copy.stderr or "").strip()[-200:]))
    except subprocess.TimeoutExpired as error:
        return False, "timed out after %d s" % int(error.timeout)
    finally:
        run(["docker", "volume", "rm", "-f", scratch], capture_output=True, text=True, timeout=60)


def ensure(projects, group, pkg, image, mountpoint=None, force=False, run=subprocess.run, now=time.time):
    """`(state, said)` of the check of one package's volume: `fresh` (its record is the lock's hash), `refreshed`, `absent` (no volume), `nolock` (no lock to
    compare with), `failed` (the refresh did not work, or is not tried again yet: `said` is the NOTE a person reads). `mountpoint` is the volume's, when the
    caller has it already; `image` is the node image, or a function that names it (asked for only when a volume is to be rebuilt)."""
    volume = volume_name(pkg)
    folder = os.path.join(projects, group, pkg)
    want = lock_sha(os.path.join(folder, "package-lock.json"))
    if not want or not os.path.exists(os.path.join(folder, "package.json")):
        return "nolock", ""
    mountpoint = mountpoint or _mountpoint(volume, run)
    if not mountpoint:
        return "absent", ""
    if recorded(mountpoint) == want:
        return "fresh", ""
    with _locked(volume):
        if recorded(mountpoint) == want:                    # another call refreshed it while this one waited
            return "fresh", ""
        image = image() if callable(image) else image                  # the image is only looked for when a volume is to be rebuilt
        retry = "python3 /usr/local/lib/nodedeps.py refresh %s %s --image %s --projects %s" % (group, pkg, image, projects)
        if not force and _failed_recently(volume, want, now()):
            return "failed", "NOTE: %s/%s's volume %s was not installed from its package-lock.json and a refresh failed a moment ago - mounted as it is; retry: %s" % (group, pkg, volume, retry)
        had = recorded(mountpoint)
        ok, why = _refresh(projects, group, pkg, volume, image, run)
        if ok:
            with contextlib.suppress(OSError):
                os.remove(os.path.join(STATE, volume + ".failed"))
            return "refreshed", "NOTE: %s/%s's volume %s was installed from lock %s, not the current %s - refreshed by npm ci --ignore-scripts" % (
                group, pkg, volume, (had or "none")[:8], want[:8])
        _mark_failed(volume, want)
        return "failed", "NOTE: %s/%s's volume %s was not installed from its package-lock.json (%s, now %s) and refreshing it failed (%s) - mounted as it is, so a build of %s may miss a dependency; retry: %s" % (
            group, pkg, volume, (had or "no record")[:8], want[:8], why, pkg, retry)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="nodedeps.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("action", choices=["ensure", "refresh"])
    parser.add_argument("group", choices=["components", "libs"])
    parser.add_argument("package")
    parser.add_argument("--image", required=True)
    parser.add_argument("--projects", required=True)
    args = parser.parse_args(argv)
    state, said = ensure(args.projects, args.group, args.package, args.image, force=args.action == "refresh")
    if said:
        print(said, flush=True)
    return 1 if state == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
