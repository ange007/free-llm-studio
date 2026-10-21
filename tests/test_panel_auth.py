"""The panel's optional password (`rigcore.panel.auth`): the hash, the device tokens, the throttle, and who the gate lets through.

No server here: the state directory is an argument, so every rule is a function call. The server around it is tests/tier2/test_panel_auth_api.py.
  - the password is stored as a salted slow hash (never the text), verified in constant time, and a damaged record is a refusal not a crash;
  - a device token is stored only as its SHA-256; a cookie that was signed out, forged or older than 180 days is nobody;
  - three wrong tries are free, then the wait doubles, a locked address is refused before the hash runs, and a good password forgives;
  - the gate: no password lets everything through; with one, a signed-in device, the panel token, or this host itself (not behind a proxy)
    passes, the login page and its status are open, and anything else is denied;
  - the files are 0600 and hold neither the password nor a cookie token.
"""
import json
import os
import stat
import sys

import pytest

import conftest  # noqa: F401  - puts the checkout's rigcore on the path
import rigcore.panel.auth as auth

NOW = 1_800_000_000
posix = pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits only")


@pytest.fixture
def folder(tmp_path):
    return str(tmp_path)


def test_a_password_is_stored_as_a_salted_slow_hash(folder):
    auth.set_password(folder, "correct horse battery", NOW)
    text = open(os.path.join(folder, auth.PASSWORD_FILE), encoding="utf-8").read()
    assert "correct horse" not in text
    stored = json.loads(text)["hash"]
    assert stored.startswith(("scrypt$", "pbkdf2$"))
    assert auth.hash_password("correct horse battery") != auth.hash_password("correct horse battery"), "no two hashes share a salt"
    assert auth.check_password(folder, "correct horse battery")
    assert not auth.check_password(folder, "correct horse batterY")
    assert not auth.check_password(folder, "")


def test_verify_refuses_a_damaged_or_foreign_record_without_raising():
    for stored in ("", "plain", "scrypt$1$2", "scrypt$x$y$z$AAAA$AAAA", "pbkdf2$600000$notbase64!$AAAA", "md5$abc", None):
        assert auth.verify_password("anything", stored) is False


def test_pbkdf2_records_verify_where_scrypt_is_missing(monkeypatch):
    monkeypatch.delattr(auth.hashlib, "scrypt", raising=False)
    stored = auth.hash_password("a long enough one")
    assert stored.startswith("pbkdf2$")
    assert auth.verify_password("a long enough one", stored) and not auth.verify_password("another one here", stored)


def test_the_password_rules():
    assert auth.password_problem("short") == "short"
    assert auth.password_problem("x" * 300) == "long"
    assert auth.password_problem("eight chars") == ""


def test_no_password_means_none_asked_and_clearing_forgets_every_device(folder):
    assert not auth.password_set(folder)
    auth.set_password(folder, "a long enough one", NOW)
    token, _ident = auth.sign_in(folder, "ua", "10.0.0.5", NOW)
    assert auth.password_set(folder) and auth.device_of(folder, token, NOW)
    auth.clear_password(folder)
    assert not auth.password_set(folder) and auth.devices(folder) == []
    assert auth.device_of(folder, token, NOW) is None


def test_a_device_token_is_kept_only_as_its_hash_and_works_until_180_days(folder):
    token, ident = auth.sign_in(folder, "Mozilla/5.0 (Windows NT 10.0) Chrome/120 Safari/537", "10.0.0.5", NOW)
    raw = open(os.path.join(folder, auth.DEVICES_FILE), encoding="utf-8").read()
    assert token not in raw, "the token exists only in the cookie"
    device = auth.device_of(folder, token, NOW + 60)
    assert device["id"] == ident and device["label"] == "Chrome on Windows"
    assert auth.device_of(folder, token, NOW + 179 * 86400)
    assert auth.device_of(folder, token, NOW + 180 * 86400) is None
    assert auth.device_of(folder, token + "x", NOW) is None
    assert auth.device_of(folder, "", NOW) is None


def test_seen_moves_only_when_it_is_stale(folder):
    token, _ident = auth.sign_in(folder, "ua", "10.0.0.5", NOW)
    auth.device_of(folder, token, NOW + 10)
    assert auth.devices(folder)[0]["seen"] == NOW
    auth.device_of(folder, token, NOW + auth.SEEN_EVERY + 1)
    assert auth.devices(folder)[0]["seen"] == NOW + auth.SEEN_EVERY + 1


def test_sign_out_one_and_all(folder):
    first, one = auth.sign_in(folder, "ua", "1", NOW)
    second, two = auth.sign_in(folder, "ua", "2", NOW)
    third, _three = auth.sign_in(folder, "ua", "3", NOW)
    assert auth.sign_out(folder, one) and not auth.sign_out(folder, one)
    assert auth.device_of(folder, first, NOW) is None and auth.device_of(folder, second, NOW)
    assert auth.sign_out_all(folder, keep=two) == 1
    assert auth.device_of(folder, second, NOW) and auth.device_of(folder, third, NOW) is None
    assert auth.sign_out_all(folder) == 1 and auth.devices(folder) == []


def test_the_device_list_is_bounded_and_drops_the_expired(folder):
    old, _ident = auth.sign_in(folder, "ua", "1", NOW - 181 * 86400)
    for number in range(auth.MAX_DEVICES + 5):
        auth.sign_in(folder, "ua", str(number), NOW + number)
    rows = auth.devices(folder)
    assert len(rows) == auth.MAX_DEVICES
    assert auth.device_of(folder, old, NOW) is None


def test_the_labels_say_what_a_person_recognises():
    assert auth.label_of("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit Safari/604") == "Safari on iPhone"
    assert auth.label_of("Mozilla/5.0 (X11; Linux x86_64; rv:120.0) Gecko/20100101 Firefox/120.0") == "Firefox on Linux"
    assert auth.label_of("") == "unknown device"


def test_the_throttle_gives_three_free_tries_then_doubles_and_forgives():
    throttle = auth.Throttle()
    for _ in range(3):
        assert throttle.failed("1.2.3.4", NOW) == 0
    assert throttle.wait("1.2.3.4", NOW) == 0
    assert throttle.failed("1.2.3.4", NOW) == 2 and throttle.wait("1.2.3.4", NOW) == 2
    assert throttle.wait("1.2.3.4", NOW + 3) == 0
    assert throttle.failed("1.2.3.4", NOW + 3) == 4
    assert throttle.wait("5.6.7.8", NOW) == 0, "one address's wrong tries are not another's"
    for _ in range(40):
        throttle.failed("1.2.3.4", NOW + 10)
    assert throttle.failed("1.2.3.4", NOW + 10) == throttle.CAP
    throttle.ok("1.2.3.4")
    assert throttle.wait("1.2.3.4", NOW + 10) == 0


def test_the_throttle_forgets_an_idle_address_and_bounds_its_table():
    throttle = auth.Throttle()
    for number in range(throttle.ROWS + 50):
        throttle.failed("10.0.%d.%d" % divmod(number, 250), NOW + number)
    assert len(throttle._rows) <= throttle.ROWS
    throttle.failed("9.9.9.9", NOW + throttle.FORGET + 10_000)
    assert list(throttle._rows) == ["9.9.9.9"]


def test_a_locked_address_is_refused_before_the_hash_runs(folder, monkeypatch):
    auth.set_password(folder, "a long enough one", NOW)
    throttle = auth.Throttle()
    for _ in range(4):
        auth.login(folder, throttle, {"password": "wrong"}, "1.2.3.4", now=NOW)
    monkeypatch.setattr(auth, "check_password", lambda *a, **k: pytest.fail("the slow hash ran for a locked address"))
    body, status, cookie = auth.login(folder, throttle, {"password": "a long enough one"}, "1.2.3.4", now=NOW)
    assert status == 429 and body["code"] == "locked" and body["retry_in"] >= 1 and cookie is None


def test_a_good_login_gives_a_cookie_and_a_wrong_one_does_not(folder):
    auth.set_password(folder, "a long enough one", NOW)
    throttle = auth.Throttle()
    body, status, cookie = auth.login(folder, throttle, {"password": "nope"}, "1.2.3.4", now=NOW)
    assert (status, body["code"], cookie) == (401, "wrong", None)
    body, status, cookie = auth.login(folder, throttle, {"password": "a long enough one", "next": "/dash"}, "1.2.3.4", "Firefox/1 Linux", True, NOW)
    assert status == 200 and body["next"] == "/dash"
    assert cookie.startswith(auth.COOKIE + "=") and "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Secure" in cookie
    assert "Max-Age=%d" % (180 * 86400) in cookie
    token = auth.cookie_token("a=b; " + cookie.split(";")[0])
    assert auth.device_of(folder, token, NOW)["label"] == "Firefox on Linux"
    _body, _status, plain = auth.login(folder, throttle, {"password": "a long enough one"}, "1.2.3.4", secure=False, now=NOW)
    assert "Secure" not in plain


def test_a_login_to_a_panel_with_no_password_is_a_no_op(folder):
    body, status, cookie = auth.login(folder, auth.Throttle(), {"password": "x", "next": "/inbox"}, "1.2.3.4")
    assert (status, body["next"], cookie) == (200, "/inbox", None)


def test_the_first_password_is_set_from_an_open_panel_and_signs_that_browser_in(folder):
    throttle = auth.Throttle()
    assert auth.change_password(folder, throttle, {"action": "set", "password": "short"}, "ip", None)[0]["code"] == "short"
    body, status, cookie = auth.change_password(folder, throttle, {"action": "set", "password": "a long enough one"}, "ip", None, "Chrome/1 Linux", True, NOW)
    assert status == 200 and cookie and auth.password_set(folder)
    assert auth.device_of(folder, auth.cookie_token(cookie.split(";")[0]), NOW)


def test_changing_or_removing_needs_a_signed_in_device_and_the_current_password(folder):
    auth.set_password(folder, "a long enough one", NOW)
    throttle = auth.Throttle()
    token, ident = auth.sign_in(folder, "ua", "ip", NOW)
    other, _other = auth.sign_in(folder, "ua", "ip2", NOW)
    device = auth.device_of(folder, token, NOW)
    change = {"action": "change", "current": "a long enough one", "password": "a different long one"}
    assert auth.change_password(folder, throttle, change, "ip", None)[1] == 401, "no device: no change"
    assert auth.change_password(folder, throttle, dict(change, current="wrong"), "ip", device)[0]["code"] == "wrong"
    body, status, cookie = auth.change_password(folder, throttle, change, "ip", device, now=NOW)
    assert (status, body["signed_out"], cookie) == (200, 1, None)
    assert auth.check_password(folder, "a different long one") and not auth.check_password(folder, "a long enough one")
    assert auth.device_of(folder, token, NOW) and auth.device_of(folder, other, NOW) is None, "a change keeps this device and drops the rest"
    assert auth.change_password(folder, auth.Throttle(), {"action": "remove", "current": "wrong"}, "ip", device)[1] == 401
    body, status, cookie = auth.change_password(folder, auth.Throttle(), {"action": "remove", "current": "a different long one"}, "ip", device)
    assert status == 200 and "Max-Age=0" in cookie and not auth.password_set(folder) and auth.devices(folder) == []
    assert ident


def test_a_wrong_current_password_counts_against_the_throttle(folder):
    auth.set_password(folder, "a long enough one", NOW)
    throttle = auth.Throttle()
    token, _ident = auth.sign_in(folder, "ua", "ip", NOW)
    device = auth.device_of(folder, token, NOW)
    for _ in range(4):
        auth.change_password(folder, throttle, {"action": "remove", "current": "x"}, "ip", device, now=NOW)
    assert auth.change_password(folder, throttle, {"action": "remove", "current": "a long enough one"}, "ip", device, now=NOW)[1] == 429


def test_the_device_routes_need_a_device(folder):
    auth.set_password(folder, "a long enough one", NOW)
    token, ident = auth.sign_in(folder, "ua", "ip", NOW)
    _t2, second = auth.sign_in(folder, "ua", "ip2", NOW)
    device = auth.device_of(folder, token, NOW)
    assert auth.manage_devices(folder, {"action": "signout", "id": ident}, None)[1] == 401
    assert auth.manage_devices(folder, {"action": "signout", "id": "nope"}, device)[1] == 404
    assert auth.manage_devices(folder, {"action": "signout", "id": second}, device)[1:] == (200, None)
    assert auth.manage_devices(folder, {"action": "signout", "id": ident}, device)[1:] == (200, "clear"), "signing itself out clears its cookie"
    assert auth.manage_devices(folder, {"action": "what"}, device)[1] == 400


# ---------------------------------------------------------------- the gate

def _decide(folder, path="/dash", **kw):
    args = dict(client_ip="192.168.1.50", token_cookie="", token_header="", panel_token="panel-token-value", server_ip="192.168.1.232",
                proxied=False, loopback_exempt=True, now=NOW)
    args.update(kw)
    return auth.gate_decision(folder, path, **args)[0]


def test_the_gate_lets_everything_through_while_no_password_is_set(folder):
    assert _decide(folder) == "open" and _decide(folder, "/api/dash/task") == "open"


def test_with_a_password_a_stranger_is_denied_and_the_open_paths_stay_open(folder):
    auth.set_password(folder, "a long enough one", NOW)
    for path in ("/dash", "/", "/api/dash/rooms", "/api/dash/ide-key", "/api/auth/devices", "/api/auth/password", "/api/dash/provider-key"):
        assert _decide(folder, path) == "denied", path
    for path in ("/login", "/api/auth/login", "/api/auth/status", "/static/panel.js", "/static/panel.css"):
        assert _decide(folder, path) == "open", path


def test_a_signed_in_device_passes_and_a_signed_out_one_does_not(folder):
    auth.set_password(folder, "a long enough one", NOW)
    token, ident = auth.sign_in(folder, "ua", "ip", NOW)
    assert auth.gate_decision(folder, "/dash", "192.168.1.50", token, now=NOW)[0] == "device"
    assert auth.gate_decision(folder, "/login", "192.168.1.50", token, now=NOW)[1]["id"] == ident, "the login page can tell it is already signed in"
    auth.sign_out(folder, ident)
    assert auth.gate_decision(folder, "/dash", "192.168.1.50", token, now=NOW)[0] == "denied"


def test_the_panel_token_is_a_machine_credential_when_it_is_right(folder):
    auth.set_password(folder, "a long enough one", NOW)
    assert _decide(folder, token_header="panel-token-value") == "machine"
    assert _decide(folder, token_header="panel-token-valuf") == "denied"
    assert _decide(folder, token_header="x", panel_token="") == "denied"
    assert _decide(folder, token_header="", panel_token="") == "denied", "no token on file never matches an empty header"


def test_this_host_itself_passes_but_a_relayed_request_does_not(folder):
    auth.set_password(folder, "a long enough one", NOW)
    for here in ("127.0.0.1", "::1", "::ffff:127.0.0.1", "127.0.0.9", "192.168.1.232"):
        assert _decide(folder, client_ip=here) == "machine", here
    assert _decide(folder, client_ip="127.0.0.1", proxied=True) == "denied", "a proxy in front would make every request local"
    assert _decide(folder, client_ip="127.0.0.1", loopback_exempt=False) == "denied"
    assert _decide(folder, client_ip="172.17.0.2") == "denied", "a container is not this host: it brings the token"
    assert _decide(folder, client_ip="192.168.1.50", server_ip="") == "denied"


def test_next_never_leaves_this_origin():
    assert auth.safe_next("/task?cid=ab12") == "/task?cid=ab12"
    for bad in ("https://evil.example/", "//evil.example", "/\\evil.example", "evil", "", None, "/login?next=/", "/a\r\nSet-Cookie: x=1"):
        assert auth.safe_next(bad) == "/", bad
    assert auth.login_location("/task?cid=ab12&x=1") == "/login?next=/task%3Fcid%3Dab12%26x%3D1"


def test_the_cookie_is_read_from_a_header_with_other_cookies():
    assert auth.cookie_token("a=1; %s=tok_en-1; b=2" % auth.COOKIE) == "tok_en-1"
    assert auth.cookie_token("a=1") == "" and auth.cookie_token(None) == ""


@posix
def test_the_files_are_private_and_hold_neither_the_password_nor_a_token(folder):
    auth.set_password(folder, "a long enough one", NOW)
    token, _ident = auth.sign_in(folder, "ua", "ip", NOW)
    for name in (auth.PASSWORD_FILE, auth.DEVICES_FILE):
        path = os.path.join(folder, name)
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600, name
        text = open(path, encoding="utf-8").read()
        assert "a long enough one" not in text and token not in text
    auth.change_password(folder, auth.Throttle(), {"action": "change", "current": "a long enough one", "password": "another long one"},
                         "ip", auth.device_of(folder, token, NOW))
    assert stat.S_IMODE(os.stat(os.path.join(folder, auth.PASSWORD_FILE)).st_mode) == 0o600
