"""Tier 2: the findings of the independent security review (2026-10-21), through the real review-server.

  1. The machine token is not in any page. A page loaded before the password was set keeps a token that writes nothing once there is one,
     and opens nothing; a page served to a signed-in device carries that device's own token, which stops working when the device is
     signed out; the machine token itself still passes (scripts, containers). Pages and API answers are `Cache-Control: no-store`.
  2. Parallel wrong logins: from one address only the free tries and the one that starts the wait are answered 401; the rest are 429.
  3. A password file that is there but unreadable is a 503 for everybody but a machine caller, said once to the owner and in the log.
  4. A non-ASCII token header is an answer, not a dropped connection.
  7. Two first passwords sent at once: one is set, the other is told to sign in.
"""
import http.client
import json
import re
import threading

import pytest

import rigcore.panel.auth as auth

PASSWORD = "a long enough one"
META = re.compile(r'<meta name="panel-token" content="([^"]*)">')


def call(base, method, path, body=None, headers=None):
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
        parsed = raw.decode("utf-8", "replace")
    return response.status, parsed, response


def page_token(base, path="/settings", headers=None):
    status, html, response = call(base, "GET", path, headers=headers)
    assert status == 200, (path, status)
    return META.search(html).group(1), html, response


@pytest.fixture
def panel(review_server_live):
    base, token, rs, tmp_path = review_server_live
    rs.AUTH_LOOPBACK_EXEMPT = False
    told = []
    rs.tell_owner = told.append
    return base, token, rs, told


def test_no_page_holds_the_machine_token_and_every_page_and_answer_is_not_to_be_kept(panel):
    base, machine, rs, _told = panel
    for path in ("/", "/dash", "/providers", "/settings", "/inbox", "/projects", "/task", "/login"):
        status, html, response = call(base, "GET", path)
        assert status in (200, 302) and machine not in str(html), path
        assert response.getheader("Cache-Control") == "no-store", path
    token, _html, _response = page_token(base)
    assert token and token != machine
    status, _body, response = call(base, "GET", "/api/dash/rooms")
    assert status == 200 and response.getheader("Cache-Control") == "no-store"


def test_an_open_panels_page_still_writes_from_the_page(panel):
    base, machine, rs, _told = panel
    token, _html, _response = page_token(base)
    status, body, _ = call(base, "POST", "/api/dash/notices", {"action": "read"}, {"X-Panel-Token": token})
    assert status not in (401, 403), body
    assert call(base, "POST", "/api/dash/notices", {"action": "read"}, {"X-Panel-Token": token + "0"})[0] == 403


def test_a_page_loaded_before_the_password_cannot_use_its_token_after(panel):
    base, machine, rs, _told = panel
    old_page_token, _html, _response = page_token(base)                       # a visitor, while the panel was open
    status, _body, response = call(base, "POST", "/api/auth/password", {"action": "set", "password": PASSWORD}, {"X-Panel-Token": old_page_token})
    assert status == 200, "the open panel's own page sets the first password"
    cookie = response.getheader("Set-Cookie").split(";")[0]
    # that visitor, without the owner's cookie: nothing
    assert call(base, "GET", "/api/dash/rooms", headers={"X-Panel-Token": old_page_token})[0] == 401
    assert call(base, "POST", "/api/dash/ide-key", {"action": "reveal"}, {"X-Panel-Token": old_page_token})[0] == 401
    assert call(base, "POST", "/api/auth/password", {"action": "remove", "current": PASSWORD}, {"X-Panel-Token": old_page_token})[0] == 401
    # even in the owner's browser the old page's token writes nothing: it has to be read again
    status, body, _ = call(base, "POST", "/api/dash/notices", {"action": "read"}, {"X-Panel-Token": old_page_token, "Cookie": cookie})
    assert status == 403 and "token" in body["error"]
    new_page_token, _html, _response = page_token(base, headers={"Cookie": cookie})
    assert new_page_token not in (old_page_token, machine)
    assert call(base, "POST", "/api/dash/notices", {"action": "read"}, {"X-Panel-Token": new_page_token, "Cookie": cookie})[0] not in (401, 403)


def test_a_signed_out_devices_page_token_stops_working_and_one_device_cannot_use_anothers(panel):
    base, machine, rs, _told = panel
    first = call(base, "POST", "/api/auth/password", {"action": "set", "password": PASSWORD}, {"X-Panel-Token": machine})[2].getheader("Set-Cookie").split(";")[0]
    second = call(base, "POST", "/api/auth/login", {"password": PASSWORD})[2].getheader("Set-Cookie").split(";")[0]
    mine, _html, _response = page_token(base, headers={"Cookie": first})
    theirs, _html, _response = page_token(base, headers={"Cookie": second})
    assert mine != theirs
    ok = {"action": "read"}
    assert call(base, "POST", "/api/dash/notices", ok, {"X-Panel-Token": mine, "Cookie": first})[0] not in (401, 403)
    assert call(base, "POST", "/api/dash/notices", ok, {"X-Panel-Token": mine, "Cookie": second})[0] == 403, "another device's page token is refused"
    assert call(base, "POST", "/api/dash/notices", ok, {"X-Panel-Token": mine})[0] == 401, "and with no cookie nobody is let in"
    ident = next(d["id"] for d in call(base, "GET", "/api/auth/devices", headers={"Cookie": second})[1]["devices"] if not d["current"])
    assert call(base, "POST", "/api/auth/devices", {"action": "signout", "id": ident}, {"X-Panel-Token": theirs, "Cookie": second})[0] == 200
    assert call(base, "POST", "/api/dash/notices", ok, {"X-Panel-Token": mine, "Cookie": first})[0] in (401, 403), "the signed-out device's page writes nothing"
    assert call(base, "GET", "/api/dash/rooms", headers={"Cookie": first})[0] == 401


def test_the_machine_token_still_passes_with_a_password_set(panel):
    base, machine, rs, _told = panel
    call(base, "POST", "/api/auth/password", {"action": "set", "password": PASSWORD}, {"X-Panel-Token": machine})
    assert call(base, "GET", "/api/dash/rooms", headers={"X-Panel-Token": machine})[0] == 200
    assert call(base, "POST", "/api/dash/notices", {"action": "read"}, {"X-Panel-Token": machine})[0] not in (401, 403)
    rs.AUTH_LOOPBACK_EXEMPT = True
    assert call(base, "GET", "/api/dash/rooms")[0] == 200, "a script on this host"


def test_a_non_ascii_token_header_is_an_answer(panel):
    base, machine, rs, _told = panel
    assert call(base, "POST", "/api/dash/notices", {"action": "read"}, {"X-Panel-Token": "tökén"})[0] == 403
    call(base, "POST", "/api/auth/password", {"action": "set", "password": PASSWORD}, {"X-Panel-Token": machine})
    assert call(base, "GET", "/api/dash/rooms", headers={"X-Panel-Token": "tökén"})[0] == 401
    assert call(base, "POST", "/api/dash/notices", {"action": "read"}, {"X-Panel-Token": "tökén", "Cookie": "panel_device=tökén"})[0] == 401


def test_parallel_wrong_logins_from_one_address_are_mostly_refused_before_they_are_hashed(panel):
    base, machine, rs, _told = panel
    call(base, "POST", "/api/auth/password", {"action": "set", "password": PASSWORD}, {"X-Panel-Token": machine})
    statuses, start = [], threading.Barrier(12)

    def one(number):
        start.wait()
        try:
            statuses.append(call(base, "POST", "/api/auth/login", {"password": "nope %d" % number})[0])
        except ConnectionError:                  # the test server's own accept queue is five deep; a reset is the client's, not an answer
            statuses.append(0)
    threads = [threading.Thread(target=one, args=(n,)) for n in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert len(statuses) == 12 and set(statuses) <= {0, 401, 429} and len([s for s in statuses if s]) >= 6, statuses
    assert statuses.count(401) <= rs._AUTH_THROTTLE.FREE + 1, "only the free tries and the one that starts the wait are answered as wrong: %s" % statuses
    for _ in range(6):                           # a long wait, so a slow host cannot let it run out under the test
        rs._AUTH_THROTTLE.failed("127.0.0.1")
    assert call(base, "POST", "/api/auth/login", {"password": PASSWORD})[0] == 429, "and the right password waits too"


def test_two_first_passwords_sent_at_once_set_one(panel):
    base, machine, rs, _told = panel
    statuses, start = [], threading.Barrier(2)

    def one(number):
        start.wait()
        statuses.append(call(base, "POST", "/api/auth/password", {"action": "set", "password": "first password %d long" % number},
                             {"X-Panel-Token": machine})[0])
    threads = [threading.Thread(target=one, args=(n,)) for n in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert sorted(statuses) == [200, 401] and len(auth.devices(rs.STATE_DIR)) == 1


@pytest.mark.parametrize("damage", ["", "{not json", "[]"])
def test_an_unreadable_password_file_is_a_503_said_once_and_the_panel_does_not_open(panel, damage):
    base, machine, rs, told = panel
    import os
    with open(os.path.join(rs.STATE_DIR, auth.PASSWORD_FILE), "w", encoding="utf-8") as handle:
        handle.write(damage)
    status, body, _ = call(base, "GET", "/api/dash/rooms")
    assert status == 503 and body["code"] == "broken"
    status, text, response = call(base, "GET", "/dash")
    assert status == 503 and "password file" in text and response.getheader("Cache-Control") == "no-store"
    assert call(base, "GET", "/login")[0] == 503 and call(base, "POST", "/api/auth/login", {"password": PASSWORD})[0] == 503
    assert call(base, "POST", "/api/auth/password", {"action": "set", "password": PASSWORD}, {"X-Panel-Token": machine})[0] == 503
    assert open(os.path.join(rs.STATE_DIR, auth.PASSWORD_FILE), encoding="utf-8").read() == damage, "nothing was written over it"
    assert call(base, "GET", "/api/dash/rooms", headers={"X-Panel-Token": machine})[0] == 200, "a machine caller is still served"
    assert len(told) == 1 and "password file" in told[0], "one notice, not one per request"
    assert "file unreadable" in open(rs.ACTION_LOG, encoding="utf-8").read()
    os.remove(os.path.join(rs.STATE_DIR, auth.PASSWORD_FILE))
    assert call(base, "GET", "/api/dash/rooms")[0] == 200, "deleting the file is the reset, as documented"
