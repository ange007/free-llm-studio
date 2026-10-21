"""Tier 2: `/api/dash/ide-key` through the real review-server, against an in-memory gateway (tests/idekey_gateway.py) wired in as `room_keys`.

  - GET is the status and carries a mask, never the key; every write needs the panel token, like every other write;
  - create / limit / reissue / reveal do what the module does, through the Handler; only `reveal` carries the key, uncached, and it is
    the one answer the secret mask leaves alone;
  - with a panel password set, a stranger is turned away (401) and a signed-in device is not;
  - the key is shown only over https when there is an https listener;
  - the value is in no log line and no error text, and the file holding it is 0600;
  - a host with no gateway key API says 501 in words.
"""
import http.client
import http.server
import json
import os
import stat
import sys
import threading
import types

import pytest

import idekey_gateway
import rigcore.panel.auth as auth
import rigcore.panel.idekey as idekey

PASSWORD = "a long enough one"


def call(base, method, path, body=None, headers=None):
    connection = http.client.HTTPConnection(base.split("//", 1)[1], timeout=60)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    sent = {"Content-Type": "application/json"} if data is not None else {}
    sent.update(headers or {})
    connection.request(method, path, data, sent)
    response = connection.getresponse()
    raw = response.read()
    return response.status, json.loads(raw), response


@pytest.fixture
def ide(review_server_live):
    base, token, rs, tmp_path = review_server_live
    gateway = idekey_gateway.Gateway()
    rs.room_keys = types.SimpleNamespace(call=gateway.call, token=gateway.token)
    return base, token, rs, gateway, {"X-Panel-Token": token}


def test_the_status_of_a_host_with_no_key_yet(ide):
    base, token, rs, gateway, write = ide
    status, body, response = call(base, "GET", "/api/dash/ide-key")
    assert status == 200 and body["ok"] and not body["exists"] and body["limit_default"] == 2.0
    assert response.getheader("Cache-Control") == "no-store"


def test_create_then_status_shows_a_mask_and_never_the_key(ide):
    base, token, rs, gateway, write = ide
    status, body, _ = call(base, "POST", "/api/dash/ide-key", {"action": "create", "limit": 3}, write)
    assert status == 200 and body["exists"] and body["stored"] and body["limit"] == 3.0
    value = idekey.stored(rs.STATE_DIR)
    status, shown, _ = call(base, "GET", "/api/dash/ide-key")
    assert shown["mask"].startswith("sk-••••••••") and shown["mask"].endswith(value[-4:])
    assert value not in json.dumps([body, shown])


def test_every_write_needs_the_panel_token(ide):
    base, token, rs, gateway, write = ide
    for action in ("create", "reissue", "limit", "reveal"):
        status, body, _ = call(base, "POST", "/api/dash/ide-key", {"action": action, "limit": 3})
        assert status == 403 and "token" in body["error"], action
    assert not gateway.rows


def test_reveal_gives_the_key_uncached_and_unmasked(ide):
    base, token, rs, gateway, write = ide
    call(base, "POST", "/api/dash/ide-key", {"action": "create"}, write)
    status, body, response = call(base, "POST", "/api/dash/ide-key", {"action": "reveal"}, write)
    assert status == 200 and body["key"] == idekey.stored(rs.STATE_DIR) and body["key"].startswith("sk-") and gateway.knows(body["key"])
    assert response.getheader("Cache-Control") == "no-store"


def test_reveal_with_nothing_kept_is_a_409_in_words(ide):
    base, token, rs, gateway, write = ide
    gateway.add("rig-ide")
    status, body, _ = call(base, "POST", "/api/dash/ide-key", {"action": "reveal"}, write)
    assert status == 409 and body["code"] == "unkept" and "reissue" in body["error"]


def test_reissue_replaces_the_key_and_keeps_the_limit(ide):
    base, token, rs, gateway, write = ide
    call(base, "POST", "/api/dash/ide-key", {"action": "create", "limit": 4}, write)
    old = idekey.stored(rs.STATE_DIR)
    status, body, _ = call(base, "POST", "/api/dash/ide-key", {"action": "reissue"}, write)
    new = idekey.stored(rs.STATE_DIR)
    assert status == 200 and new != old and not gateway.knows(old) and gateway.knows(new) and body["limit"] == 4.0


def test_the_limit_is_changed_and_a_bad_one_is_refused(ide):
    base, token, rs, gateway, write = ide
    call(base, "POST", "/api/dash/ide-key", {"action": "create"}, write)
    assert call(base, "POST", "/api/dash/ide-key", {"action": "limit", "limit": 9.5}, write)[1]["limit"] == 9.5
    status, body, _ = call(base, "POST", "/api/dash/ide-key", {"action": "limit", "limit": "lots"}, write)
    assert status == 400 and body["code"] == "limit" and gateway.alias("rig-ide")["max_budget"] == 9.5


def test_the_gateways_words_come_back_masked_when_they_quote_the_key(ide):
    base, token, rs, gateway, write = ide
    call(base, "POST", "/api/dash/ide-key", {"action": "create"}, write)
    value = idekey.stored(rs.STATE_DIR)
    gateway.refuse["/key/info"] = gateway.refuse["/key/list"] = "GET /key -> 401 invalid token %s for %s" % (value, gateway.token())
    status, body, _ = call(base, "GET", "/api/dash/ide-key")
    assert status == 502 and value not in json.dumps(body) and gateway.token() not in json.dumps(body)


def test_a_host_with_no_gateway_key_api_says_so(review_server_live):
    base, token, rs, tmp_path = review_server_live
    rs.room_keys = None
    rs.ROOM_KEYS_WHY = "no module named room_keys"
    status, body, _ = call(base, "GET", "/api/dash/ide-key")
    assert status == 501 and "cannot reach the gateway" in body["error"]


def test_nothing_the_panel_logs_or_stores_outside_the_key_file_holds_the_value(ide):
    base, token, rs, gateway, write = ide
    call(base, "POST", "/api/dash/ide-key", {"action": "create"}, write)
    call(base, "POST", "/api/dash/ide-key", {"action": "reveal"}, write)
    call(base, "POST", "/api/dash/ide-key", {"action": "reissue"}, write)
    value = idekey.stored(rs.STATE_DIR)
    log = open(rs.ACTION_LOG, encoding="utf-8").read()
    assert "ide key create -> ok" in log and "ide key reveal -> ok" in log and "ide key reissue -> ok" in log
    for folder, _dirs, names in os.walk(os.path.dirname(rs.STATE_DIR)):
        for name in names:
            path = os.path.join(folder, name)
            if os.path.abspath(path) == os.path.abspath(os.path.join(rs.STATE_DIR, idekey.KEY_FILE)):
                continue
            assert value not in open(path, encoding="utf-8", errors="ignore").read(), path
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(os.path.join(rs.STATE_DIR, idekey.KEY_FILE)).st_mode) == 0o600


def test_the_key_is_shown_only_over_https_when_there_is_an_https_listener(ide):
    base, token, rs, gateway, write = ide
    call(base, "POST", "/api/dash/ide-key", {"action": "create"}, write)
    rs.TLS_UP, rs.TLS_PORT = True, 8100
    secure = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("SecureHandler", (rs.Handler,), {"secure": True}))
    threading.Thread(target=secure.serve_forever, daemon=True).start()
    try:
        status, body, _ = call(base, "POST", "/api/dash/ide-key", {"action": "reveal"}, dict(write, Host="192.168.1.232:8099"))
        assert status == 409 and body["code"] == "tls" and body["secure_url"] == "https://192.168.1.232:8100" and "key" not in body
        assert call(base, "GET", "/api/dash/ide-key")[0] == 200, "the masked status may be read anywhere"
        status, body, _ = call("http://127.0.0.1:%d" % secure.server_address[1], "POST", "/api/dash/ide-key", {"action": "reveal"}, write)
        assert status == 200 and body["key"] == idekey.stored(rs.STATE_DIR)
    finally:
        secure.shutdown()
        secure.server_close()


def test_with_a_panel_password_a_stranger_cannot_reach_the_key_and_a_signed_in_device_can(ide):
    base, token, rs, gateway, write = ide
    rs.AUTH_LOOPBACK_EXEMPT = False
    cookie = call(base, "POST", "/api/auth/password", {"action": "set", "password": PASSWORD}, write)[2].getheader("Set-Cookie").split(";")[0]
    call(base, "POST", "/api/dash/ide-key", {"action": "create"}, dict(write, Cookie=cookie))
    assert call(base, "GET", "/api/dash/ide-key")[0] == 401
    assert call(base, "POST", "/api/dash/ide-key", {"action": "reveal"}, {"X-Panel-Token": "wrong"})[0] == 401
    assert call(base, "GET", "/api/dash/ide-key", headers={"Cookie": cookie})[0] == 200
    status, body, _ = call(base, "POST", "/api/dash/ide-key", {"action": "reveal"}, dict(write, Cookie=cookie))
    assert status == 200 and body["key"].startswith("sk-")
    assert auth.password_set(rs.STATE_DIR)
