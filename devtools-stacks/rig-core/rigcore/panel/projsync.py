"""`rigcore.panel.projsync` - the panel's project sources and sync page (`/sync`, design 2026-10-25 project sources and sync, v1 = the owner's
answers of section 12), and its one door to the app host.

THE DOOR. Everything the page changes on VM 105 goes through `rig-projects serve`, a forced command on the panel's own ssh key
(`/var/lib/review-server/rig-projects-key`, made and authorized by rig-ship when it ships rig-projects; separate from serverkit's sk-run key).
Each call sends, on stdin, the panel's members - the sync-unit registry, the global ignore list, the projects it lists - and a secret when
the call carries one (a git token, the backup storage); never an argument. `host_call` is the only caller.

WHAT THE PANEL OWNS. The registry and the global list are members of the settings store (`settings.put_members`), read through
`projectsource.registry()` / `global_lines()`, the one reader on both hosts. The projects it lists (`listed`: the rig's project list without the
rig's own repository and its rig-owned units) are what SFTP exposes and what the backup covers: one list for both.

THE PAGE. Units with their MEGAcmd pair (add, pause, resume), each unit's own additions and removals, its `.env` switch and its secrets-in-backup
opt-in (red); the .megaignore state under the last-written rule (in step / write due / edited elsewhere: adopt or overwrite; one unit at a time);
the projects' backup (a storage as an rclone section, sealed on the app host; status per project); SFTP access (host, port, user; the password
behind "show" only when a panel password is set, owner Q8b). Settings > Sync ignore edits the global list.
"""
import json
import os
import re
import shlex
import subprocess
import threading
import time

import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.projectsource as _ps
import rigcore.common.settings as _settings
from rigcore import _legacy_panel

KEY_NAME = "rig-projects-key"
KNOWN_NAME = "rig-projects-known_hosts"
STATUS_TTL = 20
HOST_TIMEOUT = 120
LONG_TIMEOUT = 1800                                            # a clone, a first pairing
FAR = re.compile(r"^/[^\x00-\x1f\\]{1,300}$")
STATUS = {"host": 502, "no_key": 503, "bad_unit": 400, "rig_owned": 409, "exists": 409, "bad_far": 400, "bad_lines": 400, "no_project": 404,
          "bad_action": 400, "tls": 409, "need_password": 409, "refused": 409, "store": 500, "bad_storage": 400}
_CACHE = {}
_LOCK = threading.Lock()


def _sync_refusal(code, status=None, **named):
    """`(refusal body, http status)`: `code` is the page's key for its words, `error` the sentence in the language in effect."""
    return {"ok": False, "code": code, "values": {k: str(v) for k, v in named.items()},
            "error": _i18n.t("panel.sync." + code, **{k: str(v) for k, v in named.items()})}, status or STATUS.get(code, 400)


# ---------------------------------------------------------------------------------------------------- what the panel decides


def sync_registry():
    """The registry as the settings store holds it: projectsource reads the very file the settings module writes (one store; a test's own)."""
    _ps.STORE = _settings.STORE
    return _ps.registry()


def sync_state_dir():
    return _legacy_panel.STATE_DIR


def sync_app_host():
    return str(getattr(_legacy_panel, "APP_HOST", "") or "")


def listed_projects(known=None, reg=None):
    """The projects the panel lists for the app host (SFTP exposure, the backup): the rig's project list without the rig's own repository and
    without a rig-owned unit or anything inside one."""
    reg = reg or sync_registry()
    owned = {key for key, unit in reg["units"].items() if unit.get("rig_owned")} | {_config.kit_dir()}
    known = known if known is not None else _legacy_panel.known_projects()
    return sorted(p for p in known if p.split("/", 1)[0] not in owned and p not in owned and not p.startswith("."))


def host_members(reg=None, lines=None, known=None):
    """What every call to the app host carries: the registry, the global list and the listed projects."""
    reg = reg or sync_registry()
    _ps.STORE = _settings.STORE
    out = _ps.copy_members(reg, lines if lines is not None else _ps.global_lines())
    out["listed"] = listed_projects(known, reg)
    return out


def put_sync(reg=None, lines=None, who="owner"):
    """The registry and/or the global list into the settings store; "" or why not."""
    values = {}
    if reg is not None:
        values.update(sync_units=reg["units"], sync_projects=reg["projects"])
    if lines is not None:
        values["sync_ignore"] = lines
    why = _settings.put_members(values, who)
    with _LOCK:
        _CACHE.pop("status", None)
    return why


# ---------------------------------------------------------------------------------------------------- the door


def host_call(words, payload=None, timeout=HOST_TIMEOUT, reg=None, lines=None, runner=subprocess.run):
    """(answer, "") of `rig-projects serve` on the app host for `words`, or (None, code). The panel's members (and `payload`) go on stdin."""
    key = os.path.join(sync_state_dir(), KEY_NAME)
    if not os.path.isfile(key):
        return None, "no_key"
    host = sync_app_host()
    if not host:
        return None, "host"
    argv = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "UserKnownHostsFile=" + os.path.join(sync_state_dir(), KNOWN_NAME),
            "-o", "ConnectTimeout=15", "-i", key, "root@" + host, shlex.join(words)]
    body = dict(host_members(reg, lines), **(payload or {}))
    try:
        done = runner(argv, input=json.dumps(body, ensure_ascii=False), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None, "host"
    lines_out = [l for l in (done.stdout or "").splitlines() if l.startswith("{")]
    if not lines_out:
        return None, "host"
    try:
        return json.loads(lines_out[-1]), ""
    except ValueError:
        return None, "host"


def _host_answer(got, why, extra=None):
    """A host answer as the page's `(body, status)`."""
    if got is None:
        return _sync_refusal(why)
    if got.get("refused"):
        return _sync_refusal("refused", what=", ".join(got.get("problems") or []))
    body = dict(got, ok=bool(got.get("ok")), **(extra or {}))
    with _LOCK:
        _CACHE.pop("status", None)
    return body, 200 if body["ok"] else 409


def host_status(fresh=False):
    """(the app host's `status`, why) - kept STATUS_TTL seconds."""
    with _LOCK:
        hit = _CACHE.get("status")
        if hit and not fresh and time.time() - hit[0] < STATUS_TTL:
            return hit[1], hit[2]
    got, why = host_call(["status"])
    with _LOCK:
        _CACHE["status"] = (time.time(), got, why)
    return got, why


# ---------------------------------------------------------------------------------------------------- the page


def _unit_row(key, unit, host_units):
    held = (host_units or {}).get(key) or {}
    _rules, refused = _ps.parse_list(unit.get("ignore_add") or [])
    return {"key": key, "kind": unit.get("kind", "none"), "path": unit.get("path", ""), "rig_owned": bool(unit.get("rig_owned")),
            "inherit": bool(unit.get("inherit", True)), "ignore_add": list(unit.get("ignore_add") or []), "ignore_remove": list(unit.get("ignore_remove") or []),
            "env": _ps.env_carried(unit), "secrets_backup": bool(unit.get("secrets_backup")), "refused": refused,
            "pair": held.get("pair"), "megaignore": held.get("megaignore", "unknown" if unit.get("kind") == "megacmd" else "none")}


def sync_page(password_set=False, secure=False):
    """`GET /api/sync`: everything the page draws. The app host's part is `host` (None with `host_error` when it did not answer)."""
    reg = sync_registry()
    got, why = host_status()
    units = [_unit_row(key, unit, (got or {}).get("units")) for key, unit in sorted(reg["units"].items())]
    lines = _ps.global_lines()
    base = _ps.default_lines()
    return {"ok": True, "units": units, "projects": reg["projects"], "listed": listed_projects(None, reg),
            "ignore": {"lines": lines, "custom": lines != base, "refused": _ps.parse_list(lines, includes=False)[1],
                       "added": [l for l in lines if l.strip() and l not in base], "removed": [l for l in base if l.strip() and l not in lines]},
            "host": got, "host_error": _i18n.t("panel.sync." + why) if why else "", "app_host": sync_app_host(),
            "rollout": (got or {}).get("rollout") or {}, "password_set": bool(password_set), "secure": bool(secure)}


def _typed_lines(value):
    if isinstance(value, str):
        value = value.replace("\r\n", "\n").split("\n")
    return [str(l).rstrip() for l in (value or []) if str(l).strip()][:2000]


def _unit_save(reg, key, data):
    unit = reg["units"].get(key)
    if unit is None:
        return _sync_refusal("bad_unit", unit=key)
    if unit.get("rig_owned"):
        return _sync_refusal("rig_owned", unit=key)
    unit = dict(unit)
    if "inherit" in data and bool(data["inherit"]) != bool(unit.get("inherit", True)):
        unit = _ps.on_global(unit, bool(data["inherit"]))
    for name in ("ignore_add", "ignore_remove"):
        if name in data:
            lines = _typed_lines(data[name])
            refused = _ps.parse_list(lines)[1]
            if refused:
                return _sync_refusal("bad_lines", lines="; ".join(refused[:5]))
            unit[name] = lines
    if "env" in data and bool(data["env"]) != _ps.env_carried(unit):
        unit = _ps.with_env(unit, bool(data["env"]))
    if "secrets_backup" in data:
        unit["secrets_backup"] = bool(data["secrets_backup"])
    reg["units"][key] = unit
    why = put_sync(reg)
    return ({"ok": True, "unit": _unit_row(key, unit, {})}, 200) if not why else _sync_refusal("store", why=why)


def _pair_add(reg, data):
    key, far = str(data.get("unit") or "").strip().strip("/"), str(data.get("far") or "").strip().rstrip("/")
    known = set(_legacy_panel.known_projects()) | set(_ps.CONTAINERS)
    if key not in known or key.split("/", 1)[0] in {k for k, u in reg["units"].items() if u.get("rig_owned")}:
        return _sync_refusal("no_project", unit=key)
    if (reg["units"].get(key) or {}).get("kind") == "megacmd" or any(key.startswith(c + "/") and c in reg["units"] for c in _ps.CONTAINERS):
        return _sync_refusal("exists", unit=key)
    if not FAR.match(far) or "/../" in far + "/":
        return _sync_refusal("bad_far", far=far)
    unit = dict(reg["units"].get(key) or {"inherit": True, "ignore_add": [], "ignore_remove": []}, kind="megacmd", path=far, mode="bisync", rig_owned=False)
    reg["units"][key] = unit
    why = put_sync(reg)
    if why:
        return _sync_refusal("store", why=why)
    return _host_answer(*host_call(["ensure", "--apply", key], timeout=LONG_TIMEOUT, reg=reg))


def _adopt_file(reg, key):
    """The file on disk becomes the unit's own list (inherit off), then the app host accepts it as the rig's: nothing is written."""
    if key not in reg["units"] or reg["units"][key].get("rig_owned"):
        return _sync_refusal("bad_unit", unit=key)
    got, why = host_call(["megaignore", "import", key], reg=reg)
    if got is None or not got.get("ok"):
        return _host_answer(got, why)
    reg["units"][key] = dict(reg["units"][key], ignore_add=list(got.get("lines") or []), ignore_remove=[], inherit=False)
    why = put_sync(reg)
    if why:
        return _sync_refusal("store", why=why)
    return _host_answer(*host_call(["megaignore", "accept", key], reg=reg), extra={"widenings": got.get("widenings") or []})


def sync_post(data, password_set=False, secure=False):
    """`POST /api/sync` `{action, ...}` -> (body, status). Every change of the app host goes through `host_call`."""
    data = data or {}
    action, key = str(data.get("action") or ""), str(data.get("unit") or "").strip()
    reg = sync_registry()
    reg = {"units": {k: dict(v) for k, v in reg["units"].items()}, "projects": dict(reg["projects"])}
    if action == "unit-save":
        return _unit_save(reg, key, data)
    if action == "pair-add":
        return _pair_add(reg, data)
    if action in ("pair-pause", "pair-resume"):
        if (reg["units"].get(key) or {}).get("kind") != "megacmd" or reg["units"][key].get("rig_owned"):
            return _sync_refusal("bad_unit", unit=key)
        return _host_answer(*host_call(["megacmd", "pause" if action == "pair-pause" else "enable", key]))
    if action in ("ignore-write", "ignore-accept"):
        if key not in reg["units"]:
            return _sync_refusal("bad_unit", unit=key)
        words = ["megaignore", "write" if action == "ignore-write" else "accept", key] + (["--force"] if action == "ignore-write" and data.get("force") else [])
        return _host_answer(*host_call(words, timeout=LONG_TIMEOUT))
    if action == "ignore-adopt":
        return _adopt_file(reg, key)
    if action in ("global-save", "global-reset"):
        lines = _typed_lines(data.get("lines")) if action == "global-save" else None
        if lines is not None:
            refused = _ps.parse_list(lines, includes=False)[1]
            if refused:
                return _sync_refusal("bad_lines", lines="; ".join(refused[:5]))
        why = _settings.put_members({"sync_ignore": lines}, "owner")
        with _LOCK:
            _CACHE.pop("status", None)
        return ({"ok": True}, 200) if not why else _sync_refusal("store", why=why)
    if action.startswith("access-"):
        verb = action[len("access-"):]
        if verb not in ("enable", "disable", "apply", "rotate", "show"):
            return _sync_refusal("bad_action")
        if verb == "show" and not password_set:
            return _sync_refusal("need_password")
        if verb == "show" and not secure:
            return _sync_refusal("tls")
        got, why = host_call(["access", verb], timeout=LONG_TIMEOUT)
        if verb == "show" and got is not None:
            return ({"ok": bool(got.get("ok")), "password": got.get("password", ""), "problems": got.get("problems") or []}, 200 if got.get("ok") else 409)
        return _host_answer(got, why)
    if action.startswith("backup-"):
        verb = action[len("backup-"):]
        if verb not in ("set", "test", "start", "off"):
            return _sync_refusal("bad_action")
        if verb == "set" and not secure:
            return _sync_refusal("tls")
        payload = None
        if verb == "set":
            import rigcore.common.clock as _clock                  # noqa: PLC0415 - the owner's zone: the daily 03:30 is his
            payload = {"secret": str(data.get("storage") or ""), "path": str(data.get("path") or ""), "zone": _clock.zone_name()}
        return _host_answer(*host_call(["backup", verb], payload=payload, timeout=LONG_TIMEOUT if verb != "start" else HOST_TIMEOUT))
    return _sync_refusal("bad_action")


# ---------------------------------------------------------------------------------------------------- the new-project door's two sources


def record_project(name, source, mirror=""):
    """A project the panel made, in the registry (`upload` or `git`), then the app host told: its mirror line and clone (`ensure`), and the
    SFTP mounts when access is on. (answer or None, code)."""
    reg = sync_registry()
    reg = {"units": dict(reg["units"]), "projects": dict(reg["projects"])}
    entry = {"unit": "", "source": source}
    if mirror:
        entry["mirror"] = mirror
    reg["projects"][name] = entry
    why = put_sync(reg)
    if why:
        return None, "store"
    got, code = (host_call(["ensure", "--apply", name], timeout=LONG_TIMEOUT, reg=reg) if source.get("kind") == "git" else ({"ok": True}, ""))
    if got is not None and got.get("ok"):
        host_call(["access", "apply", "--if-enabled"], timeout=LONG_TIMEOUT, reg=reg)
    return got, code


def drop_project(name):
    """Take a project the panel recorded back out of the registry (a clone that failed)."""
    reg = sync_registry()
    reg = {"units": dict(reg["units"]), "projects": dict(reg["projects"])}
    if reg["projects"].pop(name, None) is not None:
        put_sync(reg)


__all__ = ["host_call", "host_members", "listed_projects", "sync_page", "sync_post", "record_project", "drop_project"]
