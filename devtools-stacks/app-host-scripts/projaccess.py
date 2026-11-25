"""projaccess - SFTP (and, through projwebdav, WebDAV) access to the registered projects for people (design 2026-10-25 project sources and sync, 6; owner Q6-Q8: registered projects
only, LAN only, the password shown over https only, no panel password needed: owner decision 2026-11-25). Run by `rig-projects access ...` (the panel's Access section, and `--if-enabled`
after a ship). Standard library only.

What "on" is, all of it made here and nothing by hand:
  * the account `projects` (system user, no shell, home = the chroot) whose password is sealed in the credential store (`files-access`) and set
    with `chpasswd` from stdin;
  * the chroot `/srv/files` (root:root 0755: sshd refuses any other) holding one bindfs mount per listed project, `<root>/<p> -> /srv/files/<p>`,
    every file seen as the account's (so it is writable whoever owns it on disk), a new file made root's, a client's chmod/chown ignored (an
    upload cannot make the 0600 trap the containers cannot read). The rig's own directories, the rig repository and `.worktrees` are never
    listed (the panel sends the list: `rigcore.panel.projsync.listed`), so they are not in the chroot at all;
  * an sshd drop-in, `Match User projects` with this host's LAN as the only address: `internal-sftp` in the chroot, password only, no
    forwarding of any kind; from any other address the account has no way to log in. `sshd -t` checks it before the reload, and a drop-in it
    refuses is removed again, so a bad file never waits for the next sshd restart.
  * WebDAV over the same chroot, account and password (projwebdav.py: the `files` stack, its LAN-only https route, its mDNS name).
"Off" stops and removes the mounts, the drop-in and WebDAV and locks the account; the password stays sealed for the next "on".
"""
import os
import re
import secrets

import projlib
import projwebdav
import rigconf

ACCOUNT = "projects"
CHROOT = os.environ.get("RIG_FILES_CHROOT", "/srv/files")
DROPIN = os.environ.get("RIG_FILES_SSHD_DROPIN", "/etc/ssh/sshd_config.d/50-rig-projects.conf")
UNITS = os.environ.get("RIG_FILES_UNITS", "/etc/systemd/system")
CRED = "files-access"
MARK = "# rig-projects access:"                           # the first line of every file this module owns
STATE = "access.json"
PACKAGE = "bindfs"
PORT = 22
NAME = re.compile(r"^[A-Za-z0-9_@][A-Za-z0-9._@-]*(/[A-Za-z0-9_@][A-Za-z0-9._@-]*)?$")


def lan(runner=projlib.run):
    """This host's LAN as a CIDR (the network of the interface the default route leaves by), or "" when it cannot be read."""
    return lan_parts(runner)[0]


def lan_parts(runner=projlib.run):
    """(this host's LAN as a CIDR, this host's address on it); ("", "") when they cannot be read."""
    rc, out, _ = runner(["ip", "-o", "-4", "route", "show", "default"])
    dev = re.search(r"\bdev (\S+)", out or "") if rc == 0 else None
    if not dev:
        return "", ""
    rc, out, _ = runner(["ip", "-o", "-4", "addr", "show", "dev", dev.group(1)])
    found = re.search(r"\binet (\d+)\.(\d+)\.(\d+)\.(\d+)/(\d+)", out or "") if rc == 0 else None
    if not found:
        return "", ""
    octets, bits = [int(x) for x in found.groups()[:4]], int(found.group(5))
    value = (octets[0] << 24 | octets[1] << 16 | octets[2] << 8 | octets[3]) & ((0xFFFFFFFF << (32 - bits)) & 0xFFFFFFFF)
    return ("%d.%d.%d.%d/%d" % (value >> 24, (value >> 16) & 255, (value >> 8) & 255, value & 255, bits), ".".join(found.groups()[:4]))


def dropin_text(network):
    """The sshd drop-in: the account works only from `network`, only as SFTP in the chroot; from anywhere else no method is left to it."""
    return ("%s sshd. Written by rig-projects (projaccess.py); edit it there, not here.\n"
            "Match User %s Address %s\n"
            "    ChrootDirectory %s\n    ForceCommand internal-sftp -u 0002\n    PasswordAuthentication yes\n    PubkeyAuthentication no\n"
            "    AllowTcpForwarding no\n    AllowAgentForwarding no\n    AllowStreamLocalForwarding no\n    PermitTunnel no\n"
            "    X11Forwarding no\n    PermitTTY no\n"
            "Match User %s\n    PasswordAuthentication no\n    PubkeyAuthentication no\n    KbdInteractiveAuthentication no\n"
            "    ForceCommand /bin/false\n") % (MARK, ACCOUNT, network, CHROOT, ACCOUNT)


def mount_name(project):
    return rigconf.mount_unit(CHROOT + "/" + project)


def mount_text(root, project):
    """The bindfs mount unit of one project in the chroot."""
    return ("%s %s\n[Unit]\nDescription=The project %s in the SFTP chroot (rig-projects access)\nAfter=local-fs.target\n\n"
            "[Mount]\nWhat=%s/%s\nWhere=%s/%s\nType=fuse.bindfs\n"
            "Options=force-user=%s,force-group=%s,create-for-user=root,create-for-group=root,chmod-ignore,chown-ignore,allow_other\n\n"
            "[Install]\nWantedBy=multi-user.target\n") % (MARK, project, project, root, project, CHROOT, project, ACCOUNT, ACCOUNT)


def our_mounts():
    """{unit file name: project} of the mount units this module wrote."""
    out = {}
    try:
        names = sorted(os.listdir(UNITS))
    except OSError:
        return out
    for name in names:
        if not name.endswith(".mount"):
            continue
        try:
            with open(os.path.join(UNITS, name), encoding="utf-8") as fh:
                first = fh.readline()
        except OSError:
            continue
        if first.startswith(MARK):
            out[name] = first[len(MARK):].strip()
    return out


def wanted(projects, root):
    """The listed projects that may be exposed: a name of the project shape (no dot-directory, no `..`) whose directory is there, and
    not inside another listed one - that one's mount already shows it. 2026-11-08: `components` and `components/pie-js` were both
    listed; the chroot stubs made for the nested mounts left /srv/files/components non-empty, so after a reboot bindfs refused to
    mount `components` at all ("fuse: mountpoint is not empty")."""
    present = [p for p in projects or () if NAME.match(p) and ".." not in p and os.path.isdir(os.path.join(root, p))]
    return sorted(p for p in present if not any(p.startswith(q + "/") for q in present if q != p))


def _password(runner):
    """The account's password from the store; a new one (24 characters) is made and sealed when there is none. (value, why)."""
    held = projlib.cred_get(CRED, runner)
    if held:
        return held, ""
    value = secrets.token_urlsafe(18)
    why = projlib.cred_put(CRED, value, runner)
    return (value, "") if not why else ("", why)


def _set_password(value, runner):
    rc, _out, err = runner(["chpasswd"], stdin="%s:%s\n" % (ACCOUNT, value))
    return "" if rc == 0 else "chpasswd: %s" % err[:200]


def _ensure_account(runner):
    if runner(["id", "-u", ACCOUNT])[0] == 0:
        return ""
    rc, _out, err = runner(["useradd", "--system", "--user-group", "--no-create-home", "--home-dir", CHROOT, "--shell", "/usr/sbin/nologin", ACCOUNT])
    return "" if rc == 0 else "useradd: %s" % err[:200]


def _ensure_package(runner):
    if runner(["dpkg-query", "-W", "-f", "${Status}", PACKAGE])[1].endswith("installed"):
        return ""
    rc, _out, err = runner(["apt-get", "install", "-y", "--no-install-recommends", PACKAGE], timeout=600,
                           env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"))
    return "" if rc == 0 else "apt-get install %s: %s" % (PACKAGE, err[-200:])


def _ensure_chroot(projects):
    os.makedirs(CHROOT, exist_ok=True)
    if os.geteuid() == 0:                                                   # the verb runs as root; a test's scratch chroot is its own
        os.chown(CHROOT, 0, 0)
    os.chmod(CHROOT, 0o755)
    for project in projects:
        parent = os.path.dirname(project)
        if parent:                                                          # a container of the chroot: root's, like the chroot
            os.makedirs(os.path.join(CHROOT, parent), mode=0o755, exist_ok=True)
        os.makedirs(os.path.join(CHROOT, project), mode=0o755, exist_ok=True)


def _sshd(text, runner):
    """Write the drop-in (None removes it), have sshd check the whole config, reload. A drop-in sshd refuses is taken back out at once."""
    old = None
    if os.path.exists(DROPIN):
        with open(DROPIN, encoding="utf-8") as fh:
            old = fh.read()
    if old == text:
        return ""
    if text is None:
        os.remove(DROPIN)
    else:
        projlib.write_atomic(DROPIN, text, 0o644)
    rc, _out, err = runner(["sshd", "-t"])
    if rc != 0:
        if old is None:
            os.remove(DROPIN)
        else:
            projlib.write_atomic(DROPIN, old, 0o644)
        return "sshd -t refused the drop-in, it was taken back: %s" % err[:200]
    rc, _out, err = runner(["systemctl", "reload", "ssh"])
    return "" if rc == 0 else "systemctl reload ssh: %s" % err[:200]


def _mounts(root, projects, runner):
    """Every listed project mounted, every mount of ours that is no longer listed stopped and removed. [why] of what failed."""
    failed, have, keep = [], our_mounts(), {mount_name(p): p for p in projects}
    for name, project in sorted(have.items()):
        if name in keep:
            continue
        runner(["systemctl", "disable", "--now", name])
        os.remove(os.path.join(UNITS, name))
        try:
            os.rmdir(os.path.join(CHROOT, project))
        except OSError:
            pass
    changed = False
    for name, project in sorted(keep.items()):
        path, text = os.path.join(UNITS, name), mount_text(root, project)
        try:
            with open(path, encoding="utf-8") as fh:
                same = fh.read() == text
        except OSError:
            same = False
        if not same:
            projlib.write_atomic(path, text, 0o644)
            changed = True
    if changed or len(have) != len(keep):
        runner(["systemctl", "daemon-reload"])
    for name, project in sorted(keep.items()):
        if runner(["systemctl", "is-active", "--quiet", name])[0] != 0:
            rc, _out, err = runner(["systemctl", "enable", "--now", name])
            if rc != 0:
                failed.append("%s: %s" % (project, err[:160]))
    return failed


def apply(enabled, projects, runner=projlib.run):
    """Bring the host to `enabled` with `projects` exposed. {ok, problems, exposed}. Idempotent: a second call changes nothing."""
    root = rigconf.app_host_projects_root()
    problems = []
    if not enabled:
        problems += projwebdav.apply(False, ACCOUNT, "", CHROOT, "", "", runner)
        problems += _mounts(root, [], runner)
        why = _sshd(None, runner)
        problems += [why] if why else []
        if runner(["id", "-u", ACCOUNT])[0] == 0:
            runner(["usermod", "-L", ACCOUNT])
        projlib.write_state(STATE, {"enabled": False})
        return {"ok": not problems, "problems": problems, "exposed": []}
    exposed = wanted(projects, root)
    network, address = lan_parts(runner)
    if not network:
        return {"ok": False, "problems": ["this host's LAN could not be read (ip route): nothing was opened"], "exposed": []}
    for step in (_ensure_package, _ensure_account):
        why = step(runner)
        if why:
            return {"ok": False, "problems": [why], "exposed": []}
    value, why = _password(runner)
    if why or _set_password(value, runner):
        return {"ok": False, "problems": [why or "the password could not be set"], "exposed": []}
    runner(["usermod", "-U", ACCOUNT])
    _ensure_chroot(exposed)
    problems += _mounts(root, exposed, runner)
    why = _sshd(dropin_text(network), runner)
    problems += [why] if why else []
    problems += projwebdav.apply(True, ACCOUNT, value, CHROOT, network, address, runner)
    projlib.write_state(STATE, {"enabled": True, "lan": network})
    return {"ok": not problems, "problems": problems, "exposed": exposed}


def rotate(runner=projlib.run):
    """A new password: sealed first, then set for SFTP and WebDAV; the old one stops working at once."""
    value = secrets.token_urlsafe(18)
    why = projlib.cred_put(CRED, value, runner)
    if not why and runner(["id", "-u", ACCOUNT])[0] == 0:
        why = _set_password(value, runner)
    if not why and projlib.read_state(STATE).get("enabled"):
        projwebdav.set_password(ACCOUNT, value, runner)
    return {"ok": not why, "problems": [why] if why else []}


def show(runner=projlib.run):
    """The password, for the panel's reveal (the one answer that carries it)."""
    value = projlib.cred_get(CRED, runner)
    return {"ok": bool(value), "password": value or "", "problems": [] if value else ["no password is stored yet: turn access on first"]}


def status(runner=projlib.run):
    """{enabled, account, user, port, lan, mounts: [{project, mounted}], webdav: {enabled, url, running}} - read only."""
    held = projlib.read_state(STATE)
    mounts = [{"project": project, "mounted": runner(["systemctl", "is-active", "--quiet", name])[0] == 0}
              for name, project in sorted(our_mounts().items())]
    return {"enabled": bool(held.get("enabled")), "account": runner(["id", "-u", ACCOUNT])[0] == 0, "user": ACCOUNT, "port": PORT,
            "lan": held.get("lan", ""), "chroot": CHROOT, "password_stored": projlib.cred_has(CRED), "mounts": mounts,
            "webdav": projwebdav.status(runner)}
