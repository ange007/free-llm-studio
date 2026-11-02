"""Tier 2: a cold panel builds an answer once, however many callers ask for it at the same time.

2026-11-02, after the bridge-rename-1026 ship restarted review-server on 109: `GET /api/now` answered nobody for 11 minutes (HTTP 000 at
60-90 s, CPU ~75 %), while `/login` answered at once. Reproduced on 109 with a second panel on the installed code: one cold build is
16-23 s, but `cached()` started a build per caller, so four callers took 76-82 s each and a new caller every 4 s (pages, the ship's probe,
an operator's curl), each giving up at 60 s, never got an answer in 3 minutes. Every caller of a cold key now waits for the one build.
"""
import threading
import time

import conftest as tier2_conftest
from conftest import get_json


def test_concurrent_calls_to_a_cold_api_now_share_one_build(review_server_live, monkeypatch):
    base_url, token, rs, _tmp = review_server_live
    builds = []
    real = rs._rigcore_now.now_answer                      # the module the panel itself imported

    def slow(*args, **kwargs):
        builds.append(1)
        time.sleep(1.5)                                    # a cold build: long enough for every caller to arrive while it runs
        return real(*args, **kwargs)

    monkeypatch.setattr(rs._rigcore_now, "now_answer", slow)
    rs._CACHE.pop("panel_now", None)
    answers = []

    def ask():
        answers.append(get_json(base_url, "/api/now", token))

    callers = [threading.Thread(target=ask) for _ in range(6)]
    for caller in callers:
        caller.start()
        time.sleep(0.05)
    for caller in callers:
        caller.join(30)
    assert [status for status, _body in answers] == [200] * 6
    assert len(builds) == 1, "six callers of a cold /api/now started %d builds" % len(builds)
    assert all("error" not in body for _status, body in answers), answers[0][1]


def _rs(tmp_path):
    return tier2_conftest.root_conftest.load_review_server(tmp_path)


def test_a_failed_build_is_not_handed_to_the_waiters_they_build_again(tmp_path):
    rs = _rs(tmp_path)
    calls, started = [], threading.Event()

    def produce():
        calls.append(1)
        if len(calls) == 1:
            started.set()
            time.sleep(0.3)
            raise RuntimeError("canvas down")
        return "ok"

    got, failed = [], []

    def first():
        try:
            rs.cached("k", 60, produce)
        except RuntimeError:
            failed.append(1)

    one = threading.Thread(target=first)
    one.start()
    started.wait(5)
    two = threading.Thread(target=lambda: got.append(rs.cached("k", 60, produce)))
    two.start()
    one.join(5)
    two.join(5)
    assert failed == [1] and got == ["ok"] and len(calls) == 2


def test_a_write_during_the_build_makes_a_waiter_read_again(tmp_path):
    rs = _rs(tmp_path)
    calls, started = [], threading.Event()

    def produce():
        calls.append(1)
        if len(calls) == 1:
            started.set()
            time.sleep(0.3)
            return "before the write"
        return "after the write"

    got = {}
    one = threading.Thread(target=lambda: got.setdefault("first", rs.cached("k", 60, produce)))
    one.start()
    started.wait(5)
    two = threading.Thread(target=lambda: got.setdefault("second", rs.cached("k", 60, produce)))
    two.start()
    time.sleep(0.05)
    rs._CACHE.pop("k", None)                               # a write drops the key while the first build still runs
    one.join(5)
    two.join(5)
    assert got == {"first": "before the write", "second": "after the write"}
    assert rs.cached("k", 60, lambda: "unused") == "after the write"


def test_a_build_that_asks_for_its_own_key_does_not_wait_for_itself(tmp_path):
    rs = _rs(tmp_path)
    inner = threading.Thread(target=lambda: rs.cached("k", 60, lambda: rs.cached("k", 60, lambda: "inner") + "+outer"))
    inner.start()
    inner.join(5)
    assert not inner.is_alive()
    assert rs.cached("k", 60, lambda: "unused") == "inner+outer"
