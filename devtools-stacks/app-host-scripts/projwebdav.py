"""projwebdav - WebDAV access to the registered projects, beside SFTP (design 2026-10-25 project sources and sync, 6; v2 step s10; owner Q6-Q8:
registered projects only, LAN only, the password shown over https only, no panel password needed: owner decision 2026-11-25). Part of `rig-projects access ...`
(projaccess calls it with the same switch, the same LAN and the same password). Standard library only, plus the host's python3-bcrypt when
present.

What "on" is, all of it written here:
  * the stack `files` (`/opt/stacks/files/compose.yaml`): `rclone serve webdav` of the SFTP chroot `/srv/files` (the bindfs mounts of the listed
    projects, `rslave` so a mount made later is seen), on traefik's `proxy` network and NO published port. The image is pinned by digest (IMAGE);
  * the account file `/etc/rig/files.htpasswd` (0600): the SFTP account's name and a bcrypt hash of its password (apr1 through openssl when the
    host has no bcrypt module). Rotating the password rewrites it and restarts the container;
  * the route `https://files.local/` on traefik's TLS entry point with the homelab certificate, and an IP allow-list of this host's LAN only
    (`sk-traefik-route.py secure`, the one writer of dynamic.yml); plain http gets no route, so the password never crosses the LAN in clear;
  * the name `files.local` published over mDNS (`avahi-publish-files.service`, the shape sk-run gives a demo).
"Off" takes all four away. Nothing is published on a port, and no path outside the chroot is in the container.
"""
import os
import re

import projlib

NAME = "files"                                              # the stack, the route and the mDNS name: https://files.local/
STACK = os.environ.get("RIG_FILES_STACK", "/opt/stacks/" + NAME)
HTPASSWD = os.environ.get("RIG_FILES_HTPASSWD", "/etc/rig/files.htpasswd")
ROUTE = os.environ.get("RIG_FILES_ROUTE", "/usr/local/lib/sk-traefik-route.py")
UNITS = os.environ.get("RIG_FILES_UNITS", "/etc/systemd/system")
MDNS_UNIT = "avahi-publish-%s.service" % NAME
IMAGE = "rclone/rclone:1.75.0@sha256:b06aed988cf5967de7c25be5925240983981c757f4ed1ac9d2fa659d51d60548"   # read from the registry 2026-10-25
PORT = 8080
SERVICE = "webdav"
MARK = "# rig-projects access (projwebdav.py): written by rig-projects, edit it there."


def compose_text(chroot):
    return ("%s\nservices:\n  %s:\n    image: %s\n    restart: unless-stopped\n"
            "    command: [\"serve\", \"webdav\", \"/data\", \"--addr\", \":%d\", \"--htpasswd\", \"/htpasswd\", \"--vfs-cache-mode\", \"writes\",\n"
            "              \"--vfs-cache-max-size\", \"2G\", \"--cache-dir\", \"/cache\"]\n"
            "    volumes:\n      - %s:/data:rslave\n      - %s:/htpasswd:ro\n      - cache:/cache\n"
            "    networks: [proxy]\nnetworks:\n  proxy:\n    external: true\nvolumes:\n  cache: {}\n") % (MARK, SERVICE, IMAGE, PORT, chroot, HTPASSWD)


def mdns_text(address):
    return ("%s\n[Unit]\nDescription=mDNS name %s.local for the projects' WebDAV (rig-projects access)\nAfter=avahi-daemon.service\n"
            "Requires=avahi-daemon.service\n\n[Service]\nExecStart=/usr/bin/avahi-publish-address -R %s.local %s\nRestart=on-failure\n\n"
            "[Install]\nWantedBy=multi-user.target\n") % (MARK, NAME, NAME, address)


def hash_line(user, password, runner=projlib.run):
    """`user:hash` for the htpasswd: bcrypt (`$2y$`, the spelling every htpasswd reader knows), else apr1 from openssl's stdin. The password is
    never an argument."""
    try:
        import bcrypt
        return "%s:%s" % (user, bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii").replace("$2b$", "$2y$", 1))
    except ImportError:
        rc, out, err = runner(["openssl", "passwd", "-apr1", "-stdin"], stdin=password + "\n")
        if rc != 0 or not out.startswith("$apr1$"):
            raise RuntimeError("openssl passwd: %s" % err[:200])
        return "%s:%s" % (user, out.strip())


def _compose(*args):
    return ["docker", "compose", "-p", NAME, "-f", os.path.join(STACK, "compose.yaml")] + list(args)


def _write_if_changed(path, text, mode):
    try:
        with open(path, encoding="utf-8") as fh:
            if fh.read() == text:
                return False
    except OSError:
        pass
    projlib.write_atomic(path, text, mode)
    return True


def apply(enabled, user, password, chroot, network, address, runner=projlib.run):
    """Bring WebDAV to `enabled`. [why] of what failed."""
    problems = []
    if not enabled:
        if os.path.exists(os.path.join(STACK, "compose.yaml")):
            runner(_compose("down"), timeout=300)
        runner(["python3", ROUTE, "remove", NAME])
        runner(["systemctl", "disable", "--now", MDNS_UNIT])
        for path in (os.path.join(UNITS, MDNS_UNIT), HTPASSWD):
            if os.path.exists(path):
                os.remove(path)
        return problems
    if not network or not re.match(r"^\d+\.\d+\.\d+\.\d+/\d+$", network):
        return ["this host's LAN is unknown: WebDAV stays closed"]
    os.makedirs(os.path.dirname(HTPASSWD), mode=0o755, exist_ok=True)
    rotated = set_password(user, password, runner, restart=False)
    changed = _write_if_changed(os.path.join(STACK, "compose.yaml"), compose_text(chroot), 0o644)
    rc, _out, err = runner(_compose("up", "-d") + (["--force-recreate"] if changed or rotated else []), timeout=600)
    if rc != 0:
        problems.append("docker compose up %s: %s" % (NAME, err[-200:]))
    rc, _out, err = runner(["python3", ROUTE, "secure", NAME, str(PORT), SERVICE, network])
    if rc != 0:
        problems.append("the route: %s" % err[-200:])
    if address and _write_if_changed(os.path.join(UNITS, MDNS_UNIT), mdns_text(address), 0o644):
        runner(["systemctl", "daemon-reload"])
    if address and runner(["systemctl", "is-active", "--quiet", MDNS_UNIT])[0] != 0:
        rc, _out, err = runner(["systemctl", "enable", "--now", MDNS_UNIT])
        if rc != 0:
            problems.append("%s: %s" % (MDNS_UNIT, err[:160]))
    return problems


def set_password(user, password, runner=projlib.run, restart=True):
    """The htpasswd for `password` when it does not hold it yet (a rotation); the container restarted to read it. True when it changed."""
    try:
        with open(HTPASSWD, encoding="utf-8") as fh:
            held = fh.read().strip()
    except OSError:
        held = ""
    if held.startswith(user + ":") and _matches(held.split(":", 1)[1], password, runner):
        return False
    projlib.write_atomic(HTPASSWD, hash_line(user, password, runner) + "\n", 0o600)
    if restart and os.path.exists(os.path.join(STACK, "compose.yaml")):
        runner(_compose("restart", SERVICE), timeout=300)
    return True


def _matches(hashed, password, runner):
    try:
        import bcrypt
        return hashed.startswith("$2") and bcrypt.checkpw(password.encode("utf-8"), hashed.replace("$2y$", "$2b$", 1).encode("ascii"))
    except ImportError:
        salt = hashed.split("$")[2] if hashed.startswith("$apr1$") else ""
        rc, out, _err = runner(["openssl", "passwd", "-apr1", "-salt", salt, "-stdin"], stdin=password + "\n") if salt else (1, "", "")
        return rc == 0 and out.strip() == hashed
    except ValueError:
        return False


def status(runner=projlib.run):
    """{url, running} - read only."""
    on = os.path.exists(os.path.join(STACK, "compose.yaml"))
    running = on and runner(["docker", "inspect", "-f", "{{.State.Running}}", "%s-%s-1" % (NAME, SERVICE)])[1].strip() == "true"
    return {"enabled": on, "url": "https://%s.local/" % NAME, "running": running}
