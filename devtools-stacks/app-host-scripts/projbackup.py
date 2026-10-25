"""projbackup - the projects' backup: rig-backup (restic) into a repository on an rclone storage the owner names in the panel (design 2026-10-25
project sources and sync, s7; owner Q11: daily at 03:30, what a run overwrote kept 14 days). Run by `rig-projects backup ...`. Standard library
only. Not a second backup system: the run IS `rig-backup run` with its own config, one manifest per listed project, written for the run.

  * set: the storage arrives as an rclone config section (the lines `key = value` of one remote; any provider, nothing here names one) on stdin
    and is sealed in the credential store (`projects-backup-rclone`), never written in clear; the repository's password is made here once and
    sealed (`projects-backup-key`). The repository is `rclone:<remote>:<path>`; `restic init` when it is new. The timer is switched on.
  * run (the timer, daily 03:30, or "run now"): the two secrets are opened into `/run/rig-projbackup` (0700, removed after the run), the config
    and the manifests are written there, `rig-backup run` backs up every listed project and forgets what is older than the kept days.
    A project's exclusions are its sync unit's effective list (regenerable things only) plus, owner Q5, every secret-shaped file (`.env`,
    keys...): the storage is a third party's. A project whose `secrets_backup` is on carries them (the panel shows that in red).
  * off: the timer stops; the storage and the key stay sealed for the next "on".
Nothing runs while no storage is set: the timer's unit has `ConditionPathExists=` on this module's config.
"""
import json
import os
import re
import secrets
import shutil
import socket

import projectsource
import projlib
import rigconf

try:
    import secretmask                                                       # the one table of secret shapes (shared copy beside this file)
    SECRET_SHAPES = secretmask.FILE_SHAPES
except ImportError:                                                         # a test without the copy: the same table, read from nowhere else
    SECRET_SHAPES = (".env", ".env.*", "*.env", "*.key", "*.pem", "id_*", "keys.md")

CONF = "backup.json"                                     # in projlib.STATE: {enabled, path, keep_days}; no secret
CRED_REMOTE, CRED_KEY = "projects-backup-rclone", "projects-backup-key"
REMOTE = "rigbackup"                                     # the remote's name inside the sealed rclone config (one remote, renamed to this)
RUN_DIR = os.environ.get("RIG_PROJBACKUP_RUN", "/run/rig-projbackup")
BACKUP_STATE = os.environ.get("RIG_PROJBACKUP_STATE", "/var/lib/rig-backup-projects")
RIG_BACKUP = os.environ.get("RIG_BACKUP_BIN", "/usr/local/bin/rig-backup")
TIMER = "rig-projects-backup.timer"
KEEP_DAYS = 14
AT = "03:30"
PATH_RE = re.compile(r"^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$")
OPTION = re.compile(r"^([A-Za-z0-9_]+)\s*=\s*(.*)$")


def parse_remote(text):
    """An rclone config section -> (normalised text under the name `REMOTE`, "") or ("", why). A `[name]` header is dropped (the remote is
    always called `REMOTE`), comments and blank lines too; a `type` line is required, one section only."""
    lines, kind, headers = [], "", 0
    for raw in str(text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            headers += 1
            continue
        found = OPTION.match(line)
        if not found:
            return "", "not a `key = value` line: %s" % line.split("=", 1)[0][:40]
        if found.group(1) == "type":
            kind = found.group(2).strip()
        lines.append("%s = %s" % (found.group(1), found.group(2).strip()))
    if headers > 1:
        return "", "one remote only (one [section])"
    if not kind:
        return "", "the section has no `type = ...` line"
    return "[%s]\n%s\n" % (REMOTE, "\n".join(lines)), ""


def conf():
    held = projlib.read_state(CONF)
    return {"enabled": bool(held.get("enabled")), "path": held.get("path", ""), "keep_days": int(held.get("keep_days") or KEEP_DAYS), "at": AT}


def _repo(path):
    return "rclone:%s:%s" % (REMOTE, path)


# ---------------------------------------------------------------------------------------------------- one run's files

def _glob(rule):
    """A unit rule -> rig-backup's exclude glob (no slash: any path component; with one: anchored), or None for what it cannot say."""
    sign, shape, pattern, section = rule
    if sign != "-" or shape == "mega":
        return None
    under = section[1].strip("/") + "/" if section[0] == "in" else ""
    if shape in ("name", "dir"):
        return (under + "**/" + pattern) if under else pattern
    return under + pattern


def excludes(project, reg, root):
    """The exclusion globs of one project: its unit's effective list (a project inside a container is re-anchored to itself), and the secret
    shapes unless the project's `secrets_backup` is on."""
    units, projects = reg.get("units") or {}, reg.get("projects") or {}
    entry = projects.get(project) or {}
    key = entry.get("unit") if entry.get("unit") in units else (project if project in units else project.split("/", 1)[0])
    unit = units.get(key)
    if unit is None or (key != project and key not in projectsource.CONTAINERS):
        rules = projectsource.effective(project, {"kind": "none", "inherit": True}, root)
    else:
        rules = projectsource.effective(key, unit, root)
    out = []
    prefix = project[len(key) + 1:] + "/" if key != project else ""
    for rule in rules:
        if prefix and rule[1] in ("path", "dirpath"):
            if not rule[2].startswith(prefix):
                continue
            rule = (rule[0], rule[1], rule[2][len(prefix):], rule[3])
        glob = _glob(rule)
        if glob and glob not in out:
            out.append(glob)
    if not (entry.get("secrets_backup") or (unit or {}).get("secrets_backup")):
        out += [s for s in SECRET_SHAPES if s not in out]
    return out


def component(project):
    """The rig-backup component name of a project (its restic tag): `p-` and the path with every other character as `-`."""
    return "p-" + re.sub(r"[^a-z0-9_-]+", "-", project.lower()).strip("-")


def _toml(value):
    return json.dumps(value, ensure_ascii=False)


def manifest(project, root, globs):
    return ("schema = 1\ncomponent = %s\ndescription = %s\n\n[[path]]\npath = %s\nexclude = [%s]\n" % (
        _toml(component(project)), _toml("project " + project), _toml(os.path.join(root, project)), ", ".join(_toml(g) for g in globs)))


def run_config(path, keep_days):
    return ("host = %s\nrepository = %s\npassword_file = %s\nmanifests = %s\nstate_dir = %s\nstaging = %s\nkeep_within = %s\nverify_days = 0\n" % (
        _toml(socket.gethostname() + "-projects"), _toml(_repo(path)), _toml(os.path.join(RUN_DIR, "key")), _toml(os.path.join(RUN_DIR, "manifests")),
        _toml(BACKUP_STATE), _toml(os.path.join(BACKUP_STATE, "staging")), _toml("%dd" % keep_days)))


def _open(runner):
    """The two secrets into RUN_DIR (0700) for one run, and the environment that names them. (env, why)."""
    remote, key = projlib.cred_get(CRED_REMOTE, runner), projlib.cred_get(CRED_KEY, runner)
    if not remote or not key:
        return None, "no storage is set (the panel's Backup section)"
    shutil.rmtree(RUN_DIR, ignore_errors=True)
    os.makedirs(os.path.join(RUN_DIR, "manifests"), mode=0o700)
    os.chmod(RUN_DIR, 0o700)
    projlib.write_atomic(os.path.join(RUN_DIR, "rclone.conf"), remote + "\n", 0o600)
    projlib.write_atomic(os.path.join(RUN_DIR, "key"), key + "\n", 0o600)
    env = dict(os.environ, RCLONE_CONFIG=os.path.join(RUN_DIR, "rclone.conf"), RIG_BACKUP_CONFIG=os.path.join(RUN_DIR, "config.toml"),
               RESTIC_PASSWORD_FILE=os.path.join(RUN_DIR, "key"))
    env.pop("RESTIC_PASSWORD", None)
    return env, ""


def _close():
    shutil.rmtree(RUN_DIR, ignore_errors=True)


# ---------------------------------------------------------------------------------------------------- the verbs

ZONE = re.compile(r"^[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z0-9_+-]+){0,2}$")
TIMER_DROPIN = os.environ.get("RIG_PROJBACKUP_TIMER_DROPIN", "/etc/systemd/system/rig-projects-backup.timer.d/10-owner-zone.conf")


def zone_dropin(zone):
    """The timer's drop-in that makes 03:30 the owner's 03:30 (an IANA zone name the panel sends, `rigcore.common.clock`), or None."""
    if not zone or not ZONE.match(zone) or not os.path.isfile(os.path.join("/usr/share/zoneinfo", zone)):
        return None
    return "[Timer]\n# The owner's zone (sent by the panel): written by rig-projects backup set.\nOnCalendar=\nOnCalendar=*-*-* %s:00 %s\n" % (AT, zone)


def set_storage(remote_text, path, runner=projlib.run, zone=""):
    """Seal the storage, make the repository's key once, `restic init` a new repository, switch the timer on (at 03:30 in the owner's zone when
    the panel sent one). {ok, problems}."""
    text, why = parse_remote(remote_text)
    path = str(path or "").strip().strip("/")
    if not why and (not PATH_RE.match(path) or ".." in path.split("/")):
        why = "the path in the storage is letters, digits and . _ - separated by /"
    if why:
        return {"ok": False, "problems": [why]}
    for name, value in ((CRED_REMOTE, text), (CRED_KEY, None)):
        if value is None and projlib.cred_has(name):
            continue
        why = projlib.cred_put(name, value if value is not None else secrets.token_urlsafe(32), runner)
        if why:
            return {"ok": False, "problems": [why]}
    held = conf()
    projlib.write_state(CONF, {"enabled": True, "path": path, "keep_days": held["keep_days"]})
    env, why = _open(runner)
    try:
        if not why and runner(["restic", "-r", _repo(path), "cat", "config"], env=env, timeout=300)[0] != 0:
            rc, _out, err = runner(["restic", "-r", _repo(path), "init"], env=env, timeout=300)
            why = "" if rc == 0 else "restic init: %s" % err[-200:]
    finally:
        _close()
    dropin = zone_dropin(zone)
    if not why and dropin:
        projlib.write_atomic(TIMER_DROPIN, dropin, 0o644)
        runner(["systemctl", "daemon-reload"])
    if not why:
        rc, _out, err = runner(["systemctl", "enable", "--now", TIMER])
        why = "" if rc == 0 else "systemctl enable %s: %s" % (TIMER, err[:160])
    return {"ok": not why, "problems": [why] if why else []}


def test_storage(runner=projlib.run):
    """Can the storage be listed with what is sealed? {ok, problems}."""
    env, why = _open(runner)
    try:
        if not why:
            rc, _out, err = runner(["rclone", "lsjson", "--max-depth", "1", REMOTE + ":" + conf()["path"]], env=env, timeout=120)
            why = "" if rc == 0 else "rclone: %s" % err[-200:]
    finally:
        _close()
    return {"ok": not why, "problems": [why] if why else []}


def run(projects, runner=projlib.run):
    """One backup of every listed project (the timer's call, and "run now"). {ok, problems, components}."""
    held = conf()
    if not held["enabled"] or not held["path"]:
        return {"ok": False, "problems": ["no storage is set: nothing runs"]}
    root, reg = rigconf.app_host_projects_root(), projectsource.registry()
    listed = [p for p in projects or () if os.path.isdir(os.path.join(root, p))]
    if not listed:
        return {"ok": False, "problems": ["no project is listed yet (the panel sends the list with its next call)"]}
    env, why = _open(runner)
    if why:
        return {"ok": False, "problems": [why]}
    try:
        projlib.write_atomic(os.path.join(RUN_DIR, "config.toml"), run_config(held["path"], held["keep_days"]), 0o600)
        names = {}
        for project in listed:
            names[component(project)] = project
            projlib.write_atomic(os.path.join(RUN_DIR, "manifests", component(project) + ".toml"), manifest(project, root, excludes(project, reg, root)), 0o600)
        os.makedirs(BACKUP_STATE, mode=0o700, exist_ok=True)
        projlib.write_atomic(os.path.join(BACKUP_STATE, "components.json"), json.dumps(names, indent=1, sort_keys=True) + "\n", 0o644)
        rc, _out, err = runner([RIG_BACKUP, "run"], env=env, timeout=6 * 3600)
    finally:
        _close()
    return {"ok": rc == 0, "problems": [] if rc == 0 else [err[-300:]], "components": sorted(names.values())}


def off(runner=projlib.run):
    held = conf()
    projlib.write_state(CONF, {"enabled": False, "path": held["path"], "keep_days": held["keep_days"]})
    runner(["systemctl", "disable", "--now", TIMER])
    return {"ok": True, "problems": []}


def status():
    """{configured, enabled, path, keep_days, at, last: {at, ok, failed}, projects: {project: ok|failed|incomplete|never}} - read only."""
    held = conf()
    last = projlib.read_json(os.path.join(BACKUP_STATE, "last-run.json"))
    names = projlib.read_json(os.path.join(BACKUP_STATE, "components.json"))
    per = {}
    for comp, project in names.items():
        per[project] = ("failed" if comp in (last.get("failed") or []) else "incomplete" if comp in (last.get("incomplete") or [])
                        else "ok" if comp in (last.get("ok") or []) else "never")
    return {"configured": projlib.cred_has(CRED_REMOTE) and bool(held["path"]), "enabled": held["enabled"], "path": held["path"],
            "keep_days": held["keep_days"], "at": held["at"], "last": {"at": last.get("at"), "ok": len(last.get("ok") or []),
                                                                       "failed": len(last.get("failed") or [])}, "projects": per}
