"""Tier 2: the panel's optional password through the real review-server (rigcore.panel.auth, the Handler's gate and its /api/auth/* routes).

Every client here is on loopback, which the gate lets through on purpose (the host's own scripts), so a test of the gate turns that
exemption off (`rs.AUTH_LOOPBACK_EXEMPT = False`) and a test of the exemption leaves it on. What it holds the panel to:
  - no password set: everything answers as before, the status says so, and nothing is asked of anybody;
  - the first password is set from the open panel (with the panel's token, as every write) and signs that browser in;
  - then a page goes to /login?next=..., an API call gets 401 `login`, and /login, /static and the login POST stay open;
  - a signed-in device (cookie), a caller with the panel token, and this host itself (not behind a proxy header) pass;
  - a wrong password is 401 and the third wrong one in a row locks the address (429); the cookie is HttpOnly, Lax, 180 days, Secure on https only;
  - a password is typed only over https when there is an https listener; a login from another site is refused;
  - change and remove need a signed-in device and the current password; the device list signs one or all out; logging out clears the cookie;
  - the write token still guards every write, signed in or not; nothing the panel stores holds the password or a cookie.
"""
import http.client
import http.server
import json
import os
import stat
import sys
import threading

import pytest

import rigcore.panel.auth as auth

PASSWORD = "a long enough one"
NEW = "another long enough one"
posix = pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits only")


def call(base, method, path, body=None, headers=None):
    """(status, json body or None, response) - no redirect is followed and no cookie is kept: the test says exactly what it sends."""
    connection = http.client.HTTPConnection(base.split("//", 1)[1], timeout=60)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    sent = {"Content-Type": "application/json"} if data is not None else {}
    sent.update(headers or {})
    connection.request(method, path, data, sent)
    response = connection.getresponse()
    raw = response.read()
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = None
    return response.status, parsed, response


def cookie_of(response):
    return (response.getheader("Set-Cookie") or "").split(";")[0]


@pytest.fixture
def panel(review_server_live):
    base, token, rs, tmp_path = review_server_live
    rs.AUTH_LOOPBACK_EXEMPT = False
    return base, token, rs, rs.STATE_DIR


def set_first_password(base, token, password=PASSWORD):
    status, body, response = call(base, "POST", "/api/auth/password", {"action": "set", "password": password}, {"X-Panel-Token": token})
    assert status == 200 and body["ok"], body
    return cookie_of(response)


def test_with_no_password_nothing_changes_and_the_status_says_so(panel):
    base, token, rs, state = panel
    assert call(base, "GET", "/api/auth/status")[:2] == (200, {"password": False, "broken": False, "signed_in": False})
    assert call(base, "GET", "/api/dash/rooms")[0] == 200
    assert call(base, "GET", "/dash")[0] == 200
    assert call(base, "GET", "/login")[0] == 302, "nothing to sign in to: /login goes back to the panel"
    assert call(base, "POST", "/api/dash/notices", {"action": "read"})[0] == 403, "the write token is still asked for"
    listing = call(base, "GET", "/api/auth/devices")[1]
    assert (listing["password"], listing["devices"], listing["typing"]) == (False, [], True)


def test_the_first_password_signs_this_browser_in_and_closes_the_panel_to_everyone_else(panel):
    base, token, rs, state = panel
    cookie = set_first_password(base, token)
    assert cookie.startswith("panel_device=")
    status, body, _ = call(base, "GET", "/api/dash/rooms")
    assert status == 401 and body["code"] == "login" and body["login"] == "/login"
    status, _, response = call(base, "GET", "/dash?x=1")
    assert status == 302 and response.getheader("Location") == "/login?next=/dash%3Fx%3D1"
    assert call(base, "GET", "/api/dash/rooms", headers={"Cookie": cookie})[0] == 200
    assert call(base, "GET", "/dash", headers={"Cookie": cookie})[0] == 200
    assert call(base, "GET", "/api/auth/status", headers={"Cookie": cookie})[1] == {"password": True, "broken": False, "signed_in": True}
    assert call(base, "GET", "/api/auth/status")[1] == {"password": True, "broken": False, "signed_in": False}


def test_the_open_paths_stay_open(panel):
    base, token, rs, state = panel
    set_first_password(base, token)
    assert call(base, "GET", "/login?next=/inbox")[0] == 200
    assert call(base, "GET", "/static/panel.css")[0] != 401, "a static file is not behind the sign-in (tier 2 has no static directory: 404)"
    assert call(base, "POST", "/api/auth/login", {"password": "wrong"})[0] == 401, "the login POST is open and needs no token"


def test_the_login_page_holds_no_token(panel):
    base, token, rs, state = panel
    set_first_password(base, token)
    connection = http.client.HTTPConnection(base.split("//", 1)[1], timeout=30)
    connection.request("GET", "/login")
    html = connection.getresponse().read().decode("utf-8")
    assert "Sign in" in html or "Вхід" in html or "вхід" in html
    assert token not in html and "panel-token" not in html


def test_a_machine_with_the_panel_token_passes_and_a_wrong_one_does_not(panel):
    base, token, rs, state = panel
    set_first_password(base, token)
    assert call(base, "GET", "/api/dash/rooms", headers={"X-Panel-Token": token})[0] == 200
    assert call(base, "GET", "/api/dash/rooms", headers={"X-Panel-Token": token + "x"})[0] == 401
    assert call(base, "POST", "/api/dash/notices", {"action": "read"}, {"X-Panel-Token": token})[0] != 401


def test_this_host_passes_unless_something_relayed_it(panel):
    base, token, rs, state = panel
    set_first_password(base, token)
    rs.AUTH_LOOPBACK_EXEMPT = True
    assert call(base, "GET", "/api/dash/rooms")[0] == 200, "a script on this host"
    assert call(base, "GET", "/api/dash/rooms", headers={"X-Forwarded-For": "192.168.1.9"})[0] == 401, "a proxy in front makes every request local"
    rs.AUTH_LOOPBACK_EXEMPT = False
    assert call(base, "GET", "/api/dash/rooms")[0] == 401


def test_login_gives_a_device_cookie_and_a_page_to_go_back_to(panel):
    base, token, rs, state = panel
    set_first_password(base, token)
    status, body, response = call(base, "POST", "/api/auth/login", {"password": PASSWORD, "next": "/task?cid=abc"}, {"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/120"})
    assert status == 200 and body == {"ok": True, "next": "/task?cid=abc"}
    header = response.getheader("Set-Cookie")
    assert "HttpOnly" in header and "SameSite=Lax" in header and "Max-Age=%d" % (180 * 86400) in header and "Path=/" in header
    assert "Secure" not in header, "this listener is not https"
    cookie = header.split(";")[0]
    assert call(base, "GET", "/api/dash/rooms", headers={"Cookie": cookie})[0] == 200
    devices = call(base, "GET", "/api/auth/devices", headers={"Cookie": cookie})[1]["devices"]
    assert sorted(d["label"] for d in devices) == ["Chrome on Windows", "unknown device"]
    assert [d["label"] for d in devices if d["current"]] == ["Chrome on Windows"]
    assert call(base, "POST", "/api/auth/login", {"password": PASSWORD, "next": "https://evil.example/"})[1]["next"] == "/"


def test_a_signed_in_browser_visiting_login_is_sent_on(panel):
    base, token, rs, state = panel
    cookie = set_first_password(base, token)
    status, _, response = call(base, "GET", "/login?next=/inbox", headers={"Cookie": cookie})
    assert status == 302 and response.getheader("Location") == "/inbox"


def test_three_wrong_passwords_are_free_then_the_address_waits(panel):
    base, token, rs, state = panel
    set_first_password(base, token)
    for _ in range(3):
        status, body, _ = call(base, "POST", "/api/auth/login", {"password": "nope"})
        assert (status, body["code"], body["retry_in"]) == (401, "wrong", 0)
    status, body, _ = call(base, "POST", "/api/auth/login", {"password": "nope"})
    assert status == 401 and body["retry_in"] >= 1, "the fourth is answered and starts the wait"
    for _ in range(6):                           # a long wait, so a slow host cannot let the wait run out under the test
        rs._AUTH_THROTTLE.failed("127.0.0.1")
    status, body, response = call(base, "POST", "/api/auth/login", {"password": PASSWORD})
    assert status == 429 and body["code"] == "locked" and body["retry_in"] > 5, "even the right password waits"
    assert not response.getheader("Set-Cookie")


def test_a_login_from_another_site_is_refused(panel):
    base, token, rs, state = panel
    set_first_password(base, token)
    status, body, _ = call(base, "POST", "/api/auth/login", {"password": PASSWORD}, {"Origin": "http://evil.example"})
    assert status == 403 and "evil.example" in body["error"]


def test_a_password_is_typed_only_over_https_when_there_is_an_https_listener(review_server_live):
    base, token, rs, tmp_path = review_server_live
    rs.AUTH_LOOPBACK_EXEMPT = False
    rs.TLS_UP, rs.TLS_PORT = True, 8100
    secure = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("SecureHandler", (rs.Handler,), {"secure": True}))
    threading.Thread(target=secure.serve_forever, daemon=True).start()
    try:
        status, body, _ = call(base, "POST", "/api/auth/password", {"action": "set", "password": PASSWORD}, {"X-Panel-Token": token, "Host": "192.168.1.232:8099"})
        assert status == 409 and body["code"] == "tls" and body["secure_url"] == "https://192.168.1.232:8100"
        assert not auth.password_set(rs.STATE_DIR), "nothing was stored"
        said = call(base, "GET", "/api/auth/devices", headers={"Host": "192.168.1.232:8099"})[1]
        assert said["typing"] is False and said["secure_url"] == "https://192.168.1.232:8100/settings", "the page is told where to type it"
        https = "http://127.0.0.1:%d" % secure.server_address[1]
        status, _, response = call(https, "POST", "/api/auth/password", {"action": "set", "password": PASSWORD}, {"X-Panel-Token": token})
        assert status == 200 and "Secure" in response.getheader("Set-Cookie")
        status, body, _ = call(base, "POST", "/api/auth/login", {"password": PASSWORD})
        assert status == 409 and body["code"] == "tls"
        assert call(https, "POST", "/api/auth/login", {"password": PASSWORD})[0] == 200
    finally:
        secure.shutdown()
        secure.server_close()


def test_changing_the_password_needs_the_current_one_and_drops_the_other_devices(panel):
    base, token, rs, state = panel
    first = set_first_password(base, token)
    second = cookie_of(call(base, "POST", "/api/auth/login", {"password": PASSWORD})[2])
    send = lambda cookie, body: call(base, "POST", "/api/auth/password", body, {"X-Panel-Token": token, "Cookie": cookie})      # noqa: E731
    assert send("", {"action": "change", "current": PASSWORD, "password": NEW})[1]["code"] == "login", "not signed in"
    assert send(first, {"action": "change", "current": "wrong", "password": NEW})[1]["code"] == "wrong"
    assert send(first, {"action": "change", "current": PASSWORD, "password": "short"})[1]["code"] == "short"
    status, body, _ = send(first, {"action": "change", "current": PASSWORD, "password": NEW})
    assert status == 200 and body["signed_out"] == 1
    assert call(base, "GET", "/api/dash/rooms", headers={"Cookie": first})[0] == 200
    assert call(base, "GET", "/api/dash/rooms", headers={"Cookie": second})[0] == 401
    assert call(base, "POST", "/api/auth/login", {"password": PASSWORD})[0] == 401
    assert call(base, "POST", "/api/auth/login", {"password": NEW})[0] == 200


def test_removing_the_password_opens_the_panel_and_forgets_every_device(panel):
    base, token, rs, state = panel
    cookie = set_first_password(base, token)
    headers = {"X-Panel-Token": token, "Cookie": cookie}
    assert call(base, "POST", "/api/auth/password", {"action": "remove", "current": "wrong"}, headers)[0] == 401
    status, body, response = call(base, "POST", "/api/auth/password", {"action": "remove", "current": PASSWORD}, headers)
    assert status == 200 and "Max-Age=0" in response.getheader("Set-Cookie")
    assert not auth.password_set(state) and auth.devices(state) == []
    assert call(base, "GET", "/api/dash/rooms")[0] == 200


def test_devices_can_be_signed_out_one_by_one_or_all_at_once(panel):
    base, token, rs, state = panel
    here = set_first_password(base, token)
    other = cookie_of(call(base, "POST", "/api/auth/login", {"password": PASSWORD}, {"User-Agent": "Firefox/1 Linux"})[2])
    headers = {"X-Panel-Token": token, "Cookie": here}
    rows = call(base, "GET", "/api/auth/devices", headers={"Cookie": here})[1]["devices"]
    elsewhere = next(d for d in rows if not d["current"])
    assert elsewhere["label"] == "Firefox on Linux"
    assert call(base, "POST", "/api/auth/devices", {"action": "signout", "id": elsewhere["id"]}, {"X-Panel-Token": token})[1]["code"] == "login"
    assert call(base, "POST", "/api/auth/devices", {"action": "signout", "id": elsewhere["id"]}, headers)[0] == 200
    assert call(base, "GET", "/api/dash/rooms", headers={"Cookie": other})[0] == 401
    status, body, response = call(base, "POST", "/api/auth/devices", {"action": "signout-all"}, headers)
    assert status == 200 and body["signed_out"] == 1 and "Max-Age=0" in response.getheader("Set-Cookie")
    assert call(base, "GET", "/api/dash/rooms", headers={"Cookie": here})[0] == 401


def test_logging_out_forgets_this_device_and_clears_the_cookie(panel):
    base, token, rs, state = panel
    cookie = set_first_password(base, token)
    status, _, response = call(base, "POST", "/api/auth/logout", {}, {"X-Panel-Token": token, "Cookie": cookie})
    assert status == 200 and "Max-Age=0" in response.getheader("Set-Cookie")
    assert call(base, "GET", "/api/dash/rooms", headers={"Cookie": cookie})[0] == 401


def test_a_write_still_needs_the_panel_token_when_signed_in(panel):
    base, token, rs, state = panel
    cookie = set_first_password(base, token)
    status, body, _ = call(base, "POST", "/api/dash/notices", {"action": "read"}, {"Cookie": cookie})
    assert status == 403 and "token" in body["error"]


def test_the_panel_stores_neither_the_password_nor_a_cookie_token(panel):
    base, token, rs, state = panel
    cookie = set_first_password(base, token)
    secret = cookie.split("=", 1)[1]
    for folder, _dirs, names in os.walk(os.path.dirname(state)):
        for name in names:
            path = os.path.join(folder, name)
            try:
                text = open(path, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            assert PASSWORD not in text and secret not in text, path
    if sys.platform != "win32":
        for name in (auth.PASSWORD_FILE, auth.DEVICES_FILE):
            assert stat.S_IMODE(os.stat(os.path.join(state, name)).st_mode) == 0o600


def test_deleting_the_password_file_is_the_reset(panel):
    base, token, rs, state = panel
    set_first_password(base, token)
    assert call(base, "GET", "/api/dash/rooms")[0] == 401
    os.remove(os.path.join(state, auth.PASSWORD_FILE))
    assert call(base, "GET", "/api/dash/rooms")[0] == 200, "nothing is cached: the next request finds the panel open"
