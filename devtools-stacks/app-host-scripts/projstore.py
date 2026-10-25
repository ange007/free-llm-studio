"""projstore - the panel's Storages (design 2026-10-25 project sources and sync, 4.1 and 5; v2 step s9): rclone remotes in ONE config on the app
host, `/etc/rig/rclone/rclone.conf`, encrypted by rclone with a password sealed in the credential store (`rclone-config`, systemd-creds). Run by
`rig-projects storage ...`. Standard library only.

No network rc. Each call starts its own `rclone rcd` on a unix socket in a 0700 root directory, makes its requests and stops it: a secret goes in a
request body, never an argument, and nothing listens on a port. The verb asks only the methods of METHODS.

The form is rclone's own. `config/providers` gives every type and its options (the panel draws them, `rigcore.panel.storages`); `config/create`
with `nonInteractive` answers with a question (`State` + `Option`) or with the remote made, and each answer is `config/update` with `continue`.
Nothing here names a provider. OAuth is the same state machine: its token question's help names `rclone authorize ...`. Either the owner runs
that on a PC with rclone and pastes the token as the answer, or `oauth_start` runs it here as a transient unit and hands back the sign-in address;
the browser then fails on `127.0.0.1:53682` (that is this host's listener, not the PC's), the owner pastes the address it failed on, and
`oauth_relay` replays it here: the token goes into `config/update` without leaving this host.

What the panel sees: names, types and the last test (hashes, modtime precision, whether bisync may run). Never an option's value.
"""
import http.client
import json
import os
import re
import secrets
import shlex
import socket
import subprocess
import time

import projectsource
import projlib
import rigconf

CONF_DIR = os.environ.get("RIG_RCLONE_DIR", "/etc/rig/rclone")
CONF = os.path.join(CONF_DIR, "rclone.conf")
CACHE = os.environ.get("RIG_RCLONE_CACHE", "/var/cache/rig-rclone")
RUN = os.environ.get("RIG_PROJSYNC_RUN", "/run/rig-projsync")
RCLONE = os.environ.get("RIG_RCLONE_BIN", "rclone")
CRED = "rclone-config"
STATE = "storages.json"                                     # in projlib.STATE: {name: {type, tested_at, ok, ...}}; no value of any option
METHODS = ("config/providers", "config/create", "config/update", "config/delete", "config/listremotes", "config/get", "operations/fsinfo",
           "operations/about", "operations/list", "operations/size")
OAUTH_UNIT = "rig-projsync-oauth"
OAUTH_LISTENER = ("127.0.0.1", 53682)                       # where `rclone authorize` waits for the browser (rclone's own fixed port)
AUTHORIZE = re.compile(r'rclone authorize((?:[ \t]+"[^"\n]*")+)')
ARG = re.compile(r"^[A-Za-z0-9_.+/=-]{1,4000}$")
RELAY = re.compile(r"^https?://(127\.0\.0\.1|localhost):53682/\?([A-Za-z0-9._~%&=+/-]{1,4000})$")
KEEP_TYPE = ("Name", "Description", "Prefix", "Hide")
KEEP_OPTION = ("Name", "Help", "Provider", "Default", "DefaultStr", "Examples", "Exclusive", "Required", "IsPassword", "Sensitive", "Advanced",
               "Hide", "Type")
NO_MODTIME_NS = 24 * 3600 * 10 ** 9                        # a precision coarser than a day is rclone's "modtime not supported"


class RcError(RuntimeError):
    """What the rcd or the config said (the panel shows it; it never holds an option's value)."""


def password_command():
    """The `--password-command` of every rclone run outside a job: the sealed password, opened by systemd-creds (stdout only)."""
    return "systemd-creds decrypt --name=%s %s -" % (CRED, projlib.cred_path(CRED))


def ensure_config(runner=projlib.run):
    """The config file, encrypted, and its password sealed: made once. "" or why not."""
    if not projlib.cred_has(CRED):
        why = projlib.cred_put(CRED, secrets.token_urlsafe(32), runner)
        if why:
            return why
    if os.path.isfile(CONF):
        return ""
    os.makedirs(CONF_DIR, mode=0o700, exist_ok=True)
    os.chmod(CONF_DIR, 0o700)
    projlib.write_atomic(CONF, "", 0o600)
    rc, _out, err = runner([RCLONE, "--config", CONF, "--password-command", password_command(), "config", "encryption", "set"], stdin="")
    if rc != 0:
        os.remove(CONF)
        return "rclone config encryption set: %s" % err[-200:]
    return ""


# ---------------------------------------------------------------------------------------------------- one rcd per call, on a unix socket

class _UnixHTTP(http.client.HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__("localhost", timeout=timeout)
        self.unix_path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.unix_path)


def rc_post(sock, method, params, timeout=300):
    """One request to the rcd on `sock`; the answer's JSON, or RcError with rclone's own words."""
    if method not in METHODS:
        raise RcError("%s is not a method this verb asks" % method)
    conn = _UnixHTTP(sock, timeout)
    try:
        conn.request("POST", "/" + method, body=json.dumps(params or {}), headers={"Content-Type": "application/json"})
        answer = conn.getresponse()
        data = answer.read()
    finally:
        conn.close()
    try:
        out = json.loads(data or b"{}")
    except ValueError:
        out = {}
    if answer.status != 200:
        raise RcError(str(out.get("error") or "rclone rc answered %d" % answer.status)[:300])
    return out


class Session:
    """`with Session() as rc: rc(method, params)` - an rcd of its own for this call, stopped (and its socket gone) at the end."""

    def __enter__(self):
        why = ensure_config()
        if why:
            raise RcError(why)
        os.makedirs(RUN, mode=0o700, exist_ok=True)
        os.chmod(RUN, 0o700)
        self.sock = os.path.join(RUN, "rc-%d.sock" % os.getpid())
        if os.path.exists(self.sock):
            os.remove(self.sock)
        self.proc = subprocess.Popen([RCLONE, "rcd", "--rc-addr", "unix://" + self.sock, "--rc-no-auth", "--config", CONF,
                                      "--password-command", password_command(), "--cache-dir", CACHE],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(150):
            if os.path.exists(self.sock) or self.proc.poll() is not None:
                break
            time.sleep(0.1)
        if not os.path.exists(self.sock):
            self.__exit__(None, None, None)
            raise RcError("rclone rcd did not open its socket")
        return lambda method, params=None: rc_post(self.sock, method, params)

    def __exit__(self, *_exc):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if os.path.exists(self.sock):
            os.remove(self.sock)
        return False


# ---------------------------------------------------------------------------------------------------- the verbs

def records():
    return projlib.read_state(STATE)


def _record(name, values):
    held = records()
    if values is None:
        held.pop(name, None)
    else:
        held[name] = dict(held.get(name) or {}, **values)
    projlib.write_state(STATE, held)


def trim_providers(raw):
    """rclone's providers JSON with only what a form needs (types, their options, each option's help, flags and examples)."""
    out = []
    for kind in (raw or {}).get("providers") or []:
        entry = {k: kind[k] for k in KEEP_TYPE if k in kind}
        entry["Options"] = [{k: o[k] for k in KEEP_OPTION if k in o} for o in kind.get("Options") or []]
        out.append(entry)
    return out


def question(out):
    """A `config/create` / `config/update` answer as the panel's: done, or the next question (its option without a value: a question that
    asks again for a secret never shows the old one)."""
    option = dict((out or {}).get("Option") or {})
    secret = option.get("IsPassword") or option.get("Sensitive")
    option = {k: option[k] for k in KEEP_OPTION if k in option and not (secret and k in ("Default", "DefaultStr"))}
    state, error = str((out or {}).get("State") or ""), str((out or {}).get("Error") or "")
    return {"ok": not error, "done": not state, "state": state, "option": option if state else {}, "error": error[:300],
            "problems": [error[:300]] if error else []}


def _name_ok(name):
    return bool(projectsource.REMOTE_NAME.match(str(name or "")))


def listing(rc):
    """[{name, type, test...}] of the remotes in the config: the type only, never an option's value."""
    held, out = records(), []
    for name in sorted(rc("config/listremotes", {}).get("remotes") or []):
        kind = str((rc("config/get", {"name": name}) or {}).get("type") or "")
        out.append(dict(held.get(name) or {}, name=name, type=kind))
    return out


def create(rc, payload):
    name, kind = str(payload.get("name") or ""), str(payload.get("type") or "")
    params = payload.get("parameters") or {}
    if not _name_ok(name) or not re.match(r"^[a-z0-9]{1,40}$", kind) or not isinstance(params, dict):
        return {"ok": False, "problems": ["a storage is a name (letters, digits, . _ -) and a type"]}
    if name in (rc("config/listremotes", {}).get("remotes") or []):
        return {"ok": False, "problems": ["a storage named %s exists" % name]}
    params = {str(k): str(v) for k, v in params.items() if re.match(r"^[a-z0-9_]{1,60}$", str(k)) and str(v) != ""}
    answer = question(rc("config/create", {"name": name, "type": kind, "parameters": params,
                                           "opt": {"nonInteractive": True, "obscure": True}}))
    _record(name, {"type": kind, "made_at": int(time.time())})
    return answer


def answer_question(rc, payload):
    name, state = str(payload.get("name") or ""), str(payload.get("state") or "")
    if not _name_ok(name) or not state:
        return {"ok": False, "problems": ["which storage, which question?"]}
    return question(rc("config/update", {"name": name, "parameters": {},
                                         "opt": {"nonInteractive": True, "obscure": True, "continue": True, "state": state,
                                                 "result": str(payload.get("result") or "")}}))


def delete(rc, name, used_by):
    if used_by:
        return {"ok": False, "problems": ["%s is used by %s" % (name, ", ".join(used_by))]}
    rc("config/delete", {"name": name})
    _record(name, None)
    return {"ok": True, "problems": []}


def bisync_capable(far, local):
    """(modtime, shared hashes, ok) from the two `operations/fsinfo` answers: bisync is offered only when the far side keeps modtimes or
    shares a hash with the local disk (design 4.2: from data, never from a provider's name)."""
    precision = far.get("Precision")
    modtime = isinstance(precision, int) and 0 < precision < NO_MODTIME_NS
    shared = sorted(set(far.get("Hashes") or []) & set(local.get("Hashes") or []))
    return modtime, shared, bool(modtime or shared)


def test(rc, name):
    """List the storage's top level and read its fsinfo; recorded (entries, hashes, precision, bisync) for the Sync tab's choices."""
    try:
        entries = len(rc("operations/list", {"fs": name + ":", "remote": "", "opt": {"recurse": False, "noModTime": True}}).get("list") or [])
        far = rc("operations/fsinfo", {"fs": name + ":"})
        local = rc("operations/fsinfo", {"fs": rigconf.app_host_projects_root()})
    except RcError as error:
        _record(name, {"tested_at": int(time.time()), "ok": False, "error": str(error)[:300]})
        return {"ok": False, "problems": [str(error)[:300]]}
    modtime, shared, ok = bisync_capable(far, local)
    values = {"tested_at": int(time.time()), "ok": True, "error": "", "entries": entries, "hashes": list(far.get("Hashes") or []),
              "precision_ns": far.get("Precision"), "modtime": modtime, "shared_hashes": shared, "bisync_ok": ok}
    _record(name, values)
    return dict(values, problems=[])


def size(rc, spec):
    """`operations/size` of `<storage>:<path>` (the preflight of a copy): {count, bytes}."""
    got = rc("operations/size", {"fs": spec})
    return {"ok": True, "count": int(got.get("count") or 0), "bytes": int(got.get("bytes") or 0), "problems": []}


# ---------------------------------------------------------------------------------------------------- OAuth through this host

def _oauth_files():
    return os.path.join(RUN, "oauth.out"), os.path.join(RUN, "oauth.log")


def _get(path):
    """(status, Location) of a GET to rclone authorize's listener on this host; a redirect is not followed."""
    conn = http.client.HTTPConnection(*OAUTH_LISTENER, timeout=30)
    try:
        conn.request("GET", path)
        answer = conn.getresponse()
        answer.read()
        return answer.status, answer.getheader("Location") or ""
    finally:
        conn.close()


def authorize_args(help_text):
    """The arguments of the `rclone authorize "<type>" ["<options>"]` command a token question's help names, or None."""
    found = AUTHORIZE.search(str(help_text or ""))
    if not found:
        return None
    args = shlex.split(found.group(1))
    return args if args and all(ARG.match(a) for a in args) else None


def oauth_start(payload, runner=projlib.run, get=_get, wait=20):
    """Run `rclone authorize ...` here (a transient unit, 10 minutes at most) and hand back the provider's sign-in address."""
    args = authorize_args(payload.get("help"))
    if not args:
        return {"ok": False, "problems": ["the question's help names no `rclone authorize` command"]}
    os.makedirs(RUN, mode=0o700, exist_ok=True)
    runner(["systemctl", "stop", OAUTH_UNIT])
    out, log = _oauth_files()
    for path in (out, log):
        projlib.write_atomic(path, "", 0o600)
    rc, _o, err = runner(["systemd-run", "--unit=" + OAUTH_UNIT, "--collect", "--property=RuntimeMaxSec=600",
                          "--property=StandardOutput=truncate:" + out, "--property=StandardError=truncate:" + log,
                          RCLONE, "authorize"] + args + ["--auth-no-open-browser", "--config", os.path.join(RUN, "oauth.conf")])
    if rc != 0:
        return {"ok": False, "problems": ["systemd-run: %s" % err[:200]]}
    found = None
    for _ in range(wait * 2):
        with open(log, encoding="utf-8", errors="replace") as fh:
            found = re.search(r"http://127\.0\.0\.1:53682(/auth\?state=[A-Za-z0-9._~%-]+)", fh.read())
        if found:
            break
        time.sleep(0.5)
    if not found:
        return {"ok": False, "problems": ["rclone authorize printed no sign-in address"]}
    status, location = get(found.group(1))
    if not location.startswith("https://"):
        return {"ok": False, "problems": ["the listener answered %s with no sign-in address" % status]}
    return {"ok": True, "url": location, "problems": []}


def oauth_relay(rc, payload, runner=projlib.run, get=_get, wait=60):
    """The address the browser failed on, replayed to the listener here; the token rclone prints goes into `config/update` unseen."""
    found = RELAY.match(str(payload.get("url") or "").strip())
    if not found:
        return {"ok": False, "problems": ["paste the whole address the browser could not open (http://127.0.0.1:53682/?...)"]}
    out, log = _oauth_files()
    try:
        get("/?" + found.group(2))
        token = ""
        for _ in range(wait * 2):
            with open(out, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            got = re.search(r"--->\s*(.+?)\s*<---End paste", text, re.S)
            if got:
                token = got.group(1).strip()
                break
            time.sleep(0.5)
    finally:
        runner(["systemctl", "stop", OAUTH_UNIT])
        for path in (out, log):
            if os.path.exists(path):
                os.remove(path)
    if not token:
        return {"ok": False, "problems": ["rclone authorize gave no token (sign in again: the address is good for one try)"]}
    return answer_question(rc, dict(payload, result=token))


# ---------------------------------------------------------------------------------------------------- the door's part

OPS = ("providers", "list", "create", "answer", "delete", "test", "size", "oauth-start", "oauth-relay")


def storage(op, name, payload, used_by=(), session=Session):
    """`rig-projects storage <op> [NAME]` -> its answer. Every rclone call goes through one session's rcd."""
    if op == "oauth-start":
        return oauth_start(payload)
    if op in ("delete", "test") and not _name_ok(name):
        return {"ok": False, "problems": ["no such storage"]}
    try:
        with session() as rc:
            if op == "providers":
                return {"ok": True, "providers": trim_providers(rc("config/providers", {})), "problems": []}
            if op == "list":
                return {"ok": True, "storages": listing(rc), "problems": []}
            if op == "create":
                return create(rc, payload)
            if op == "answer":
                return answer_question(rc, payload)
            if op == "delete":
                return delete(rc, name, list(used_by))
            if op == "test":
                return test(rc, name)
            if op == "size":
                spec = str(payload.get("spec") or "")
                if not _name_ok(spec.split(":", 1)[0]) or ":" not in spec or ".." in spec.split(":", 1)[1].split("/"):
                    return {"ok": False, "problems": ["a size is asked of <storage>:<path>"]}
                return size(rc, spec)
            return oauth_relay(rc, payload)
    except (RcError, OSError) as error:
        return {"ok": False, "problems": [str(error)[:300]]}
