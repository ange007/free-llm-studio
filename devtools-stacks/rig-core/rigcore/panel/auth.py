"""`rigcore.panel.auth` - the panel's optional password, and the devices that remember it.

Off until a password is set: with no password every request is let through exactly as before. With one, a request passes when it
carries (1) a device cookie the panel issued at a login, (2) the panel's own (machine) token in `X-Panel-Token` - what a machine caller
on another host or in a container holds - or (3) comes from this host itself with nothing in front of it (a loopback address, or the
server's own address, and no `X-Forwarded-For`). Anything else is sent to `/login` (a page) or answered 401 (an API call). The reads of
`/login`, `/api/auth/login`, `/api/auth/status` and `/static/` are open: a login page that needed a login would be a locked door with
the key behind it.

The machine token never goes into a page. A page carries a value DERIVED from it (`page_token`): one for an open panel, and one per
signed-in device that a write accepts only together with that device's cookie. So a page somebody loaded before the password was set, or
a device that was signed out, holds nothing that still opens the panel; the machine token itself stays in the root-only file, in the
containers that mount it, and in the scripts on this host.

A password file that is there but cannot be read (damaged, emptied by a crash, wrong permissions) is NOT "no password": the panel answers
503 to everything except a machine caller and the static files, until somebody deletes the file (the documented reset) or restores it.
Only a missing file, or one that says no password, opens the panel.

The slow hash is the cost of a guess, and a guesser can send many at once: an attempt is counted before it is hashed, an address that is
waiting is refused before it is hashed, and only a couple of hashes run at a time (a busy answer, never a queue of 32 MiB jobs).

What is stored, and where (both in the panel's state directory, outside every synced tree, mode 0600):
  `panel-password.json`  `{"hash": "scrypt$...", "set_at": epoch}` - a salted slow hash, never the password.
  `panel-devices.json`   `{"devices": [{id, hash, label, ip, created, seen}]}` - the SHA-256 of each device's random token. The token
                         itself exists only in that device's cookie, so a copy of this file signs nobody in.
Forgot the password: delete both files on the panel host (nothing is cached; the next request sees no password and the panel is open).

No module-level state of review-server is read here: the state directory is an argument, so the whole of it is testable on its own.
"""
import base64
import hashlib
import hmac
import re
import secrets
import threading
import time
import urllib.parse

import rigcore.common.filestore as _fs

PASSWORD_FILE = "panel-password.json"
DEVICES_FILE = "panel-devices.json"
COOKIE = "panel_device"
DEVICE_DAYS = 180                    # a device stays signed in this long after its login
SEEN_EVERY = 300                     # `seen` is rewritten at most this often: a polling page must not write a file per request
MAX_DEVICES = 40                     # a login past this drops the device idle longest
MIN_PASSWORD = 8
MAX_PASSWORD = 256                   # the slow hash is the cost of a login: it is not run over a megabyte

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1      # ~32 MiB and ~0.1 s on this host: slow for a guesser, nothing for a person
SCRYPT_MAXMEM = 2 ** 27
PBKDF2_ROUNDS = 600000                             # where the interpreter has no scrypt (OpenSSL built without it)

OPEN_PATHS = ("/login", "/api/auth/login", "/api/auth/status")
LOOPBACK = ("127.0.0.1", "::1", "localhost")

SLOW_AT_ONCE = 2                                   # scrypt jobs that may run together (2 x ~32 MiB); another is refused, not queued
_SLOW = threading.BoundedSemaphore(SLOW_AT_ONCE)
_CHANGE = threading.Lock()                         # the first password and every change are one at a time: two `set`s cannot both win


class Busy(Exception):
    """Too many password hashes are running already; ask again in a moment."""


def same(left, right):
    """Constant-time equality of two header-ish values, as bytes: `compare_digest` on two str raises on a non-ASCII one, and a header can
    carry any latin-1 character."""
    return hmac.compare_digest(str(left).encode("utf-8", "replace"), str(right).encode("utf-8", "replace"))


# ---------------------------------------------------------------- the password
def hash_password(password, salt=None):
    """`scrypt$n$r$p$salt$hash` (or `pbkdf2$rounds$salt$hash` without scrypt), base64 for the binary parts."""
    password = str(password).encode("utf-8")
    salt = salt or secrets.token_bytes(16)
    b64 = lambda raw: base64.b64encode(raw).decode("ascii")                      # noqa: E731
    if hasattr(hashlib, "scrypt"):
        raw = hashlib.scrypt(password, salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, maxmem=SCRYPT_MAXMEM, dklen=32)
        return "scrypt$%d$%d$%d$%s$%s" % (SCRYPT_N, SCRYPT_R, SCRYPT_P, b64(salt), b64(raw))
    raw = hashlib.pbkdf2_hmac("sha256", password, salt, PBKDF2_ROUNDS, dklen=32)
    return "pbkdf2$%d$%s$%s" % (PBKDF2_ROUNDS, b64(salt), b64(raw))


def verify_password(password, stored):
    """True when `password` is the one `stored` was made from. Constant time in the comparison; a damaged or unknown record is False."""
    try:
        parts = str(stored).split("$")
        password = str(password).encode("utf-8")
        if parts[0] == "scrypt" and len(parts) == 6 and hasattr(hashlib, "scrypt"):
            n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
            want = base64.b64decode(parts[5])
            got = hashlib.scrypt(password, salt=base64.b64decode(parts[4]), n=n, r=r, p=p, maxmem=SCRYPT_MAXMEM, dklen=len(want))
        elif parts[0] == "pbkdf2" and len(parts) == 4:
            want = base64.b64decode(parts[3])
            got = hashlib.pbkdf2_hmac("sha256", password, base64.b64decode(parts[2]), int(parts[1]), dklen=len(want))
        else:
            return False
        return hmac.compare_digest(got, want)
    except (ValueError, TypeError, IndexError):
        return False


def password_state(folder):
    """`none` (no file, or one that says no password: the panel is open), `set`, or `broken` (the file is there and cannot be trusted: damaged,
    emptied, unreadable, or a hash that is not text). Read on every call: removing the file is the reset."""
    record, status = _fs.read_status("%s/%s" % (folder, PASSWORD_FILE), {}, dict)
    if status == "missing":
        return "none"
    if status != "ok":
        return "broken"
    hashed = record.get("hash")
    if hashed in (None, ""):
        return "none"
    return "set" if isinstance(hashed, str) and hashed.split("$")[0] in ("scrypt", "pbkdf2") else "broken"


def password_set(folder):
    """Whether this panel asks for a password (a broken file is asked about by `password_state`, not taken for one)."""
    return password_state(folder) == "set"


def _record_hash(folder):
    return str(_fs.read_json("%s/%s" % (folder, PASSWORD_FILE), {}, dict).get("hash") or "")


def slow_slot():
    """Hold one of the few places a password hash may run; `Busy` when they are all taken."""
    if not _SLOW.acquire(blocking=False):
        raise Busy()
    return _SLOW


def password_problem(password):
    """"" when `password` may be set, else why not (a code the page words in its own language)."""
    password = str(password or "")
    if len(password) < MIN_PASSWORD:
        return "short"
    return "long" if len(password) > MAX_PASSWORD else ""


def set_password(folder, password, now=None):
    slot = slow_slot()
    try:
        hashed = hash_password(password)
    finally:
        slot.release()
    _fs.write_json("%s/%s" % (folder, PASSWORD_FILE), {"hash": hashed, "set_at": int(now or time.time())}, mode=0o600, keep=False)


def check_password(folder, password):
    """Whether `password` is the stored one. Raises `Busy` rather than queue another slow hash."""
    stored = _record_hash(folder)
    if not stored:
        return False
    slot = slow_slot()
    try:
        return verify_password(str(password or "")[:MAX_PASSWORD], stored)
    finally:
        slot.release()


def clear_password(folder):
    """No password and no device: the panel is open again."""
    _fs.write_json("%s/%s" % (folder, PASSWORD_FILE), {}, mode=0o600, keep=False)
    _fs.write_json("%s/%s" % (folder, DEVICES_FILE), {"devices": []}, mode=0o600, keep=False)


# ---------------------------------------------------------------- devices
def _token_digest(token):
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def label_of(user_agent):
    """"Chrome on Windows": what a person recognises their own device by, from a User-Agent. Never the whole header."""
    ua = str(user_agent or "")
    browser = next((name for mark, name in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"),
                                            ("Safari/", "Safari"), ("curl/", "curl"), ("python", "a script")) if mark in ua), "")
    system = next((name for mark, name in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
                                           ("Mac OS X", "macOS"), ("Linux", "Linux")) if mark in ua), "")
    if browser and system:
        return "%s on %s" % (browser, system)
    return browser or system or "unknown device"


def sign_in(folder, user_agent="", ip="", now=None):
    """A new device: `(token, device id)`. The token goes to the browser once and is stored only as its hash."""
    now = int(now or time.time())
    token, ident = secrets.token_urlsafe(32), secrets.token_hex(4)
    row = {"id": ident, "hash": _token_digest(token), "label": label_of(user_agent), "ip": str(ip)[:45], "created": now, "seen": now}

    def add(value):
        live = [d for d in value.get("devices", []) if now - int(d.get("created") or 0) < DEVICE_DAYS * 86400]
        live.sort(key=lambda d: int(d.get("seen") or 0))
        value["devices"] = live[-(MAX_DEVICES - 1):] + [row]
    _fs.update_json("%s/%s" % (folder, DEVICES_FILE), add, default={"devices": []}, mode=0o600, keep=False)
    return token, ident


def _public(device, current=""):
    return {"id": device["id"], "label": device.get("label") or "", "ip": device.get("ip") or "", "created": int(device.get("created") or 0),
            "seen": int(device.get("seen") or 0), "current": device["id"] == current}


def device_of(folder, token, now=None):
    """The device a cookie token belongs to (its public record), or None: unknown, signed out or past its 180 days."""
    token = str(token or "")
    if not token:
        return None
    now = int(now or time.time())
    want = _token_digest(token)
    path = "%s/%s" % (folder, DEVICES_FILE)
    found = None
    for device in _fs.read_json(path, {}, dict).get("devices", []):
        if same(device.get("hash") or "", want):
            found = device
    if not found or now - int(found.get("created") or 0) >= DEVICE_DAYS * 86400:
        return None
    if now - int(found.get("seen") or 0) >= SEEN_EVERY:
        def touch(value):
            for device in value.get("devices", []):
                if device.get("id") == found["id"]:
                    device["seen"] = now
        _fs.update_json(path, touch, default={"devices": []}, mode=0o600, keep=False)
        found = dict(found, seen=now)
    return _public(found)


def devices(folder, current=""):
    """Every device that may still sign in, the most recently seen first."""
    rows = [_public(d, current) for d in _fs.read_json("%s/%s" % (folder, DEVICES_FILE), {}, dict).get("devices", [])]
    return sorted(rows, key=lambda d: -d["seen"])


def sign_out(folder, ident):
    """Forget one device; True when there was one."""
    gone = []

    def drop(value):
        keep = [d for d in value.get("devices", []) if d.get("id") != ident]
        gone.append(len(value.get("devices", [])) - len(keep))
        value["devices"] = keep
    _fs.update_json("%s/%s" % (folder, DEVICES_FILE), drop, default={"devices": []}, mode=0o600, keep=False)
    return bool(gone and gone[0])


def sign_out_all(folder, keep=""):
    """Forget every device but `keep`; how many went."""
    gone = []

    def drop(value):
        rows = value.get("devices", [])
        value["devices"] = [d for d in rows if keep and d.get("id") == keep]
        gone.append(len(rows) - len(value["devices"]))
    _fs.update_json("%s/%s" % (folder, DEVICES_FILE), drop, default={"devices": []}, mode=0o600, keep=False)
    return gone[0] if gone else 0


# ---------------------------------------------------------------- the brute-force throttle
class Throttle:
    """Per address: three free wrong tries, then a wait that doubles (2 s, 4 s, ... 15 min). A locked address is refused before the
    slow hash runs, and what it sends meanwhile does not lengthen the wait. In memory: a restart forgives everybody."""
    FREE, CAP, FORGET, ROWS = 3, 900, 3600, 2000

    def __init__(self):
        self._rows = {}
        self._lock = threading.Lock()

    def wait(self, ip, now=None):
        """Seconds this address must still wait (0: it may try)."""
        now = now or time.time()
        with self._lock:
            row = self._rows.get(ip)
            return max(0, int(row["until"] - now + 0.999)) if row else 0

    def _count(self, ip, now):
        """One try counted (the caller holds the lock); the seconds the address now has to wait."""
        for key in [k for k, row in self._rows.items() if now - row["at"] > self.FORGET]:
            del self._rows[key]
        if len(self._rows) >= self.ROWS and ip not in self._rows:
            del self._rows[min(self._rows, key=lambda k: self._rows[k]["at"])]
        row = self._rows.setdefault(ip, {"n": 0, "until": 0, "at": now})
        row["n"] += 1
        row["at"] = now
        lock = min(self.CAP, 2 ** (row["n"] - self.FREE)) if row["n"] > self.FREE else 0
        row["until"] = now + lock
        return lock

    def failed(self, ip, now=None):
        """Count one wrong try; the seconds the address now has to wait."""
        with self._lock:
            return self._count(ip, now or time.time())

    def attempt(self, ip, now=None):
        """Ask to try once: 0 when the try may go ahead (it is counted NOW, before the slow hash, so parallel tries cannot all slip in under the
        free ones), else the seconds still to wait (nothing is counted: waiting is not trying)."""
        now = now or time.time()
        with self._lock:
            row = self._rows.get(ip)
            if row and row["until"] > now:
                return max(1, int(row["until"] - now + 0.999))
            self._count(ip, now)
            return 0

    def ok(self, ip):
        with self._lock:
            self._rows.pop(ip, None)


# ---------------------------------------------------------------- the gate
def is_open(path):
    return path in OPEN_PATHS or path.startswith("/static/")


def is_local(client_ip, server_ip="", proxied=False):
    """A request that started on this host and was not relayed: a loopback address, or the server's own address (a script that
    calls the panel by this host's LAN address). One behind a proxy header is never local - the proxy is what is local then."""
    if proxied:
        return False
    client = str(client_ip or "")
    return client in LOOPBACK or client.startswith("::ffff:127.") or client.startswith("127.") or (bool(server_ip) and client == str(server_ip))


def cookie_token(header):
    """The device token in a `Cookie:` header, or ""."""
    for part in str(header or "").split(";"):
        name, _sep, value = part.strip().partition("=")
        if name == COOKIE:
            return value.strip()
    return ""


def gate_decision(folder, path, client_ip, token_cookie="", token_header="", panel_token="", server_ip="", proxied=False,
                  loopback_exempt=True, now=None):
    """`(kind, device)` for one request. kind: `open` (no password, or an open path), `device` (a signed-in browser; `device` is its
    record), `machine` (the panel token or this host itself), `denied`, `broken` (the password file is there and cannot be read: nobody
    but a machine caller gets in, and nobody can sign in)."""
    state = password_state(folder)
    if state == "none" or path.startswith("/static/"):
        return "open", None
    machine = (bool(token_header) and bool(panel_token) and same(token_header, panel_token)) or (loopback_exempt and is_local(client_ip, server_ip, proxied))
    if state == "broken":
        return ("machine", None) if machine else ("broken", None)
    device = device_of(folder, token_cookie, now)              # also on an open path: /login and the status want to know who is asking
    if device:
        return "device", device
    if is_open(path):
        return "open", None
    return ("machine", None) if machine else ("denied", None)


def page_token(machine_token, device_id=""):
    """What a page carries instead of the machine token: an HMAC of it, for an open panel (`device_id` empty) or for one signed-in device.
    It proves a page was read, not that the reader may be let in: a write accepts it only as `write_token_ok` says."""
    label = ("device:" + device_id) if device_id else "page"
    return hmac.new(str(machine_token).encode("utf-8"), label.encode("utf-8"), hashlib.sha256).hexdigest()


def page_token_for(folder, machine_token, device):
    """The value to write into a page being served to this request."""
    if password_state(folder) == "set" and device:
        return page_token(machine_token, device["id"])
    return page_token(machine_token)


def write_token_ok(folder, sent, machine_token, device):
    """Whether the `X-Panel-Token` a write carried is good: the machine token itself (a script, a container), or the page token of this
    request's own state - the open panel's while there is no password, this device's while there is one (and then only with its cookie,
    which is why a page loaded before the password, or by a device since signed out, writes nothing)."""
    if not sent or not machine_token:
        return False
    if same(sent, machine_token):
        return True
    state = password_state(folder)
    if state == "none":
        return same(sent, page_token(machine_token))
    return state == "set" and bool(device) and same(sent, page_token(machine_token, device["id"]))


def safe_next(value):
    """Where a login may send the browser afterwards: a path on this origin, never another site and never the login page itself."""
    value = str(value or "")
    if not value.startswith("/") or value.startswith(("//", "/\\")) or re.search(r"[\x00-\x1f\x7f]", value) or value.startswith("/login"):
        return "/"
    return value


def login_location(path_and_query):
    return "/login?next=" + urllib.parse.quote(safe_next(path_and_query), safe="/")


def set_cookie(token, secure):
    """The `Set-Cookie` value for a device: HttpOnly, Lax (a Telegram link is a top-level navigation and must carry it), Secure on https."""
    return "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Lax%s" % (COOKIE, token, DEVICE_DAYS * 86400, "; Secure" if secure else "")


def clear_cookie(secure):
    return "%s=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax%s" % (COOKIE, "; Secure" if secure else "")


# ---------------------------------------------------------------- the answers (body, status, Set-Cookie or None)
def login(folder, throttle, data, ip, user_agent="", secure=False, now=None):
    """`POST /api/auth/login` `{password, next}`."""
    state = password_state(folder)
    if state == "broken":
        return BROKEN
    if state == "none":
        return {"ok": True, "next": safe_next(data.get("next"))}, 200, None
    refused = _may_try(throttle, ip, now)
    if refused:
        return refused
    got = _checked(folder, data.get("password"))
    if got is not True:
        return got or ({"ok": False, "code": "wrong", "retry_in": throttle.wait(ip, now), "error": "wrong password"}, 401, None)
    throttle.ok(ip)
    token, _ident = sign_in(folder, user_agent, ip, now)
    return {"ok": True, "next": safe_next(data.get("next"))}, 200, set_cookie(token, secure)


BROKEN = ({"ok": False, "code": "broken", "error": "the panel's password file cannot be read: restore it or delete it (see docs/OPERATOR.md)"}, 503, None)


def _may_try(throttle, ip, now):
    """The answer to send when this address may not try now (it is waiting), else None: the try is then counted, before any hash runs."""
    wait = throttle.attempt(ip, now)
    if wait:
        return {"ok": False, "code": "locked", "retry_in": wait, "error": "too many wrong passwords: wait %d s" % wait}, 429, None
    return None


def _checked(folder, password):
    """True (right), False (wrong) or the 429 answer when the slow hashes are all busy: a busy panel refuses, it does not queue."""
    try:
        return check_password(folder, password)
    except Busy:
        return {"ok": False, "code": "busy", "retry_in": 1, "error": "the panel is checking other passwords: try again in a second"}, 429, None


def change_password(folder, throttle, data, ip, device, user_agent="", secure=False, now=None):
    """`POST /api/auth/password` `{action: set|change|remove, password, current}`.

    First password: allowed from an open panel and signs this browser in. Change and remove need a signed-in device AND the current
    password (a stolen cookie must not be enough to lock the owner out); a change signs every other device out, a removal all of them."""
    action = str(data.get("action") or "")
    with _CHANGE:                                  # the state is read and written under one lock: two first passwords cannot both win
        try:
            return _change_locked(folder, throttle, data, action, ip, device, user_agent, secure, now)
        except Busy:
            return {"ok": False, "code": "busy", "retry_in": 1, "error": "the panel is checking other passwords: try again in a second"}, 429, None


def _change_locked(folder, throttle, data, action, ip, device, user_agent, secure, now):
    state = password_state(folder)
    if state == "broken":
        return BROKEN
    if state == "none":
        if action != "set":
            return {"ok": False, "code": "none", "error": "no password is set"}, 409, None
        problem = password_problem(data.get("password"))
        if problem:
            return {"ok": False, "code": problem, "error": "password %s" % ("too short (8 or more)" if problem == "short" else "too long")}, 400, None
        set_password(folder, data.get("password"), now)
        token, _ident = sign_in(folder, user_agent, ip, now)
        return {"ok": True, "password": True}, 200, set_cookie(token, secure)
    if not device:
        return {"ok": False, "code": "login", "error": "sign in first"}, 401, None
    refused = _may_try(throttle, ip, now)
    if refused:
        return refused
    got = _checked(folder, data.get("current"))
    if got is not True:
        return got or ({"ok": False, "code": "wrong", "retry_in": throttle.wait(ip, now), "error": "the current password is wrong"}, 401, None)
    throttle.ok(ip)
    if action == "remove":
        clear_password(folder)
        return {"ok": True, "password": False}, 200, clear_cookie(secure)
    if action not in ("set", "change"):
        return {"ok": False, "code": "action", "error": "action must be set, change or remove"}, 400, None
    problem = password_problem(data.get("password"))
    if problem:
        return {"ok": False, "code": problem, "error": "password %s" % ("too short (8 or more)" if problem == "short" else "too long")}, 400, None
    set_password(folder, data.get("password"), now)
    return {"ok": True, "password": True, "signed_out": sign_out_all(folder, keep=device["id"])}, 200, None


def manage_devices(folder, data, device):
    """`POST /api/auth/devices` `{action: signout, id}` or `{action: signout-all}`. Needs a signed-in device; the cookie is cleared
    when it signed itself out."""
    if not device:
        return {"ok": False, "code": "login", "error": "sign in first"}, 401, None
    action = str(data.get("action") or "")
    if action == "signout-all":
        return {"ok": True, "signed_out": sign_out_all(folder)}, 200, "clear"
    if action == "signout":
        ident = str(data.get("id") or "")
        if not sign_out(folder, ident):
            return {"ok": False, "code": "unknown", "error": "no such device"}, 404, None
        return {"ok": True, "signed_out": 1}, 200, ("clear" if ident == device["id"] else None)
    return {"ok": False, "code": "action", "error": "action must be signout or signout-all"}, 400, None


def signin_status(folder, device):
    """`GET /api/auth/status`: whether a password is asked for, and whether this request is signed in."""
    return {"password": password_set(folder), "broken": password_state(folder) == "broken", "signed_in": bool(device)}


__all__ = ["BROKEN", "Busy", "COOKIE", "DEVICES_FILE", "PASSWORD_FILE", "Throttle", "change_password", "check_password", "clear_cookie",
           "clear_password", "cookie_token", "device_of", "devices", "gate_decision", "hash_password", "is_local", "is_open", "label_of",
           "login", "login_location", "manage_devices", "page_token", "page_token_for", "password_problem", "password_set", "password_state",
           "safe_next", "same", "set_cookie", "set_password", "sign_in", "sign_out", "sign_out_all", "signin_status", "slow_slot",
           "verify_password", "write_token_ok"]
