"""The panel password after an independent security review (2026-10-21): the findings, each as a test of `rigcore.panel.auth` on its own.

  1. The machine token never goes into a page. A page carries a value derived from it, valid for a write only in the state it was made for
     (the open panel's, or one signed-in device's, with that device's cookie): a page loaded before the password was set, or by a device
     since signed out, writes nothing; the machine token itself still writes (a script, a container).
  2. Parallel logins: an attempt is counted before it is hashed and an address that is waiting is refused before it is hashed, so from one
     address no more than the free tries and the one that starts the wait are ever hashed, and never more than a couple of hashes at once;
     a busy hasher is a 429, not a queue.
  3. A password file that is there but cannot be read is not "no password": a 503 for everybody but a machine caller, and nobody can sign in
     or set a password over it. Only a missing file (the documented reset), or one that says no password, opens the panel.
  4. A non-ASCII header is a refusal, not an error.
  7. Two first passwords at once: one wins, the other is told to sign in.
"""
import os
import sys
import threading
import time

import pytest

import conftest  # noqa: F401  - puts the checkout's rigcore on the path
import rigcore.panel.auth as auth

NOW = 1_800_000_000


@pytest.fixture
def folder(tmp_path):
    return str(tmp_path)


def _decide(folder, path="/dash", **kw):
    args = dict(client_ip="192.168.1.50", token_cookie="", token_header="", panel_token="panel-token-value", server_ip="192.168.1.232",
                proxied=False, loopback_exempt=True, now=NOW)
    args.update(kw)
    return auth.gate_decision(folder, path, **args)[0]


def test_a_page_never_carries_the_machine_token_and_a_write_takes_only_the_page_token_of_its_own_state(folder):
    machine = "machine-token-value-0123456789"
    open_page = auth.page_token_for(folder, machine, None)
    assert open_page != machine and machine not in open_page, "a page holds a derived value, never the machine token"
    assert auth.write_token_ok(folder, open_page, machine, None), "an open panel takes its page's token"
    assert auth.write_token_ok(folder, machine, machine, None), "and the machine token itself (a script, a container)"
    assert not auth.write_token_ok(folder, "", machine, None) and not auth.write_token_ok(folder, open_page, "", None)
    auth.set_password(folder, "a long enough one", NOW)
    token, ident = auth.sign_in(folder, "ua", "ip", NOW)
    device = auth.device_of(folder, token, NOW)
    mine = auth.page_token_for(folder, machine, device)
    assert mine not in (open_page, machine)
    assert auth.write_token_ok(folder, mine, machine, device), "this device's page token, with this device"
    assert not auth.write_token_ok(folder, open_page, machine, device), "a page loaded before the password writes nothing now"
    assert not auth.write_token_ok(folder, open_page, machine, None) and not auth.write_token_ok(folder, mine, machine, None), "no device: no page token"
    other, _other = auth.sign_in(folder, "ua", "ip2", NOW)
    assert not auth.write_token_ok(folder, mine, machine, auth.device_of(folder, other, NOW)), "another device's page token is not this one's"
    assert auth.write_token_ok(folder, machine, machine, None), "the machine token still writes with a password set"
    auth.sign_out(folder, ident)
    assert auth.device_of(folder, token, NOW) is None
    assert not auth.write_token_ok(folder, mine, machine, auth.device_of(folder, token, NOW)), "a device signed out keeps a page that writes nothing"


def test_a_page_token_alone_never_opens_a_read(folder):
    """It is not what the gate looks for: only the machine token, a cookie or this host pass."""
    machine = "panel-token-value"
    auth.set_password(folder, "a long enough one", NOW)
    token, _ident = auth.sign_in(folder, "ua", "ip", NOW)
    for page in (auth.page_token(machine), auth.page_token(machine, auth.device_of(folder, token, NOW)["id"])):
        assert _decide(folder, token_header=page) == "denied"


def test_a_non_ascii_header_is_a_refusal_not_an_error(folder):
    auth.set_password(folder, "a long enough one", NOW)
    for sent in ("tökén", "ÿ" * 10, "\ud800x"):
        assert _decide(folder, token_header=sent) == "denied"
        assert _decide(folder, token_header="panel-token-value", panel_token=sent) == "denied"
        assert not auth.write_token_ok(folder, sent, "machine-token", None)
    assert auth.same("a", "a") and not auth.same("a", "b") and not auth.same("é", "e")
    assert auth.device_of(folder, "tökénÿ", NOW) is None, "a cookie with non-ASCII in it is nobody"


def test_a_password_file_that_is_there_but_cannot_be_read_is_not_no_password(folder):
    path = os.path.join(folder, auth.PASSWORD_FILE)
    assert auth.password_state(folder) == "none", "missing: the documented reset"
    for text, state in (("{}", "none"), ('{"hash": ""}', "none"), ("", "broken"), ("{not json", "broken"), ("[1, 2]", "broken"),
                        ('{"hash": 7}', "broken"), ('{"hash": "plaintext"}', "broken")):
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        assert auth.password_state(folder) == state, text
    auth.set_password(folder, "a long enough one", NOW)
    assert auth.password_state(folder) == "set"


def test_with_a_broken_password_file_only_a_machine_gets_in_and_nobody_signs_in_or_sets_one(folder):
    with open(os.path.join(folder, auth.PASSWORD_FILE), "w", encoding="utf-8") as handle:
        handle.write("")
    assert _decide(folder) == "broken" and _decide(folder, "/login") == "broken" and _decide(folder, "/api/auth/login") == "broken"
    assert _decide(folder, "/static/panel.js") == "open"
    assert _decide(folder, token_header="panel-token-value") == "machine" and _decide(folder, client_ip="127.0.0.1") == "machine"
    assert auth.login(folder, auth.Throttle(), {"password": "x"}, "ip")[1] == 503
    assert auth.change_password(folder, auth.Throttle(), {"action": "set", "password": "a long enough one"}, "ip", None)[1] == 503
    assert not auth.password_set(folder) and auth.signin_status(folder, None)["broken"] is True
    with open(os.path.join(folder, auth.PASSWORD_FILE), encoding="utf-8") as handle:
        assert handle.read() == "", "nothing overwrote the file"


def test_an_attempt_is_counted_before_it_is_hashed_so_parallel_ones_cannot_all_slip_in():
    throttle = auth.Throttle()
    results = [throttle.attempt("1.2.3.4", NOW) for _ in range(10)]
    assert results[:4] == [0, 0, 0, 0], "three free tries and the one that starts the wait"
    assert all(wait >= 1 for wait in results[4:]), "the rest are told to wait, and are not counted"
    assert throttle.wait("1.2.3.4", NOW) >= 1 and throttle.attempt("5.6.7.8", NOW) == 0
    throttle.ok("1.2.3.4")
    assert throttle.attempt("1.2.3.4", NOW) == 0


def test_parallel_logins_run_few_hashes_and_the_rest_are_refused(folder, monkeypatch):
    auth.set_password(folder, "a long enough one", NOW)
    throttle = auth.Throttle()
    live, peak, ran, lock = [0], [0], [0], threading.Lock()
    release = threading.Event()

    def slow_verify(password, stored):
        with lock:
            live[0] += 1
            ran[0] += 1
            peak[0] = max(peak[0], live[0])
        release.wait(5)
        with lock:
            live[0] -= 1
        return False
    monkeypatch.setattr(auth, "verify_password", slow_verify)
    answers, start = [], threading.Barrier(24)

    def one(number):
        start.wait()
        answers.append(auth.login(folder, throttle, {"password": "wrong %d" % number}, "6.6.6.6", now=NOW)[1])
    threads = [threading.Thread(target=one, args=(n,)) for n in range(24)]
    for thread in threads:
        thread.start()
    time.sleep(1.0)                                  # the ones that may hash are inside; every other answer has been given
    release.set()
    for thread in threads:
        thread.join(10)
    assert len(answers) == 24
    assert peak[0] <= auth.SLOW_AT_ONCE, "at most %d hashes at once, however many arrive" % auth.SLOW_AT_ONCE
    assert ran[0] <= throttle.FREE + 1, "from one address no more than the free tries and the one that starts the wait were ever hashed"
    assert answers.count(429) >= 24 - (throttle.FREE + 1) and 200 not in answers


def test_a_busy_hash_is_refused_not_queued(folder):
    auth.set_password(folder, "a long enough one", NOW)
    taken = [auth.slow_slot() for _ in range(auth.SLOW_AT_ONCE)]
    try:
        body, status, cookie = auth.login(folder, auth.Throttle(), {"password": "a long enough one"}, "1.1.1.1", now=NOW)
        assert (status, body["code"], cookie) == (429, "busy", None)
        with pytest.raises(auth.Busy):
            auth.check_password(folder, "x")
    finally:
        for slot in taken:
            slot.release()
    assert auth.login(folder, auth.Throttle(), {"password": "a long enough one"}, "1.1.1.2", now=NOW)[1] == 200


def test_two_first_passwords_at_once_do_not_both_win(folder):
    results, start = [], threading.Barrier(2)

    def one(password):
        start.wait()
        results.append(auth.change_password(folder, auth.Throttle(), {"action": "set", "password": password}, "ip", None, now=NOW)[1])
    threads = [threading.Thread(target=one, args=("first long password %d" % n,)) for n in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert sorted(results) == [200, 401], "the second one finds a password already set and is told to sign in"
    assert len(auth.devices(folder)) == 1
