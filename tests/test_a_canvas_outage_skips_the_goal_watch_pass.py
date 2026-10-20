"""goal-watch.service failed 15 times in 7 days on 109 for one reason: the canvas did not answer.

5 x requests ConnectionError (agent-canvas restarting), 9 x "POST /bash/execute_bash_command -> 500 No space left on
device" / "502 socket hang up". The unit runs on a timer; the next pass retries, so a failed unit (and its OnFailure
notice) tells the owner nothing. The shared canvas-call layer now raises `CanvasUnavailable` for those, and a timer
script turns it into one log line and exit 0. A 4xx (our bad request) and any other exception stay loud.
"""
import subprocess
import sys

import pytest

import conftest  # noqa: F401  - puts this checkout's rigcore first on sys.path

import requests
import rigcore.canvas as canvas


class _Resp:
    def __init__(self, status, text="{}"):
        self.status_code, self.text, self.ok = status, text, status < 400

    def json(self):
        return {}


@pytest.fixture(autouse=True)
def _api(monkeypatch):
    monkeypatch.setattr(canvas._backend, "api_base", lambda: "http://canvas/api")
    monkeypatch.setattr(canvas._backend, "oh_key", lambda: "")


@pytest.mark.parametrize("call", [lambda: canvas.oh_get("/conversations/search"),
                                  lambda: canvas.oh_post("/bash/execute_bash_command", {}),
                                  lambda: canvas.oh_patch("/conversations/x", {})])
def test_a_refused_connection_is_an_outage(monkeypatch, call):
    def refuse(*a, **k):
        raise requests.exceptions.ConnectionError("refused")
    for verb in ("get", "post", "patch"):
        monkeypatch.setattr(requests, verb, refuse)
    with pytest.raises(canvas.CanvasUnavailable):
        call()


def test_a_5xx_is_an_outage_and_a_4xx_is_not(monkeypatch):
    monkeypatch.setattr(requests, "post", lambda *a, **k: _Resp(500, "No space left on device"))
    with pytest.raises(canvas.CanvasUnavailable, match="500 No space"):
        canvas.oh_post("/bash/execute_bash_command", {})
    monkeypatch.setattr(requests, "post", lambda *a, **k: _Resp(422, "bad field"))
    with pytest.raises(RuntimeError) as e:
        canvas.oh_post("/x", {})
    assert not isinstance(e.value, canvas.CanvasUnavailable)


def test_a_slow_get_still_retries_once_with_more_patience(monkeypatch):
    seen = []

    def get(url, **k):
        seen.append(k["timeout"])
        if len(seen) == 1:
            raise requests.exceptions.Timeout("slow")
        return _Resp(200, '{"a": 1}')
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(_Resp, "json", lambda self: {"a": 1})
    assert canvas.oh_get("/x") == {"a": 1}
    assert seen == [40, 120]


def _run(raise_expr):
    code = ("import conftest, rigcore.canvas as c\n"
            "c.skip_pass_on_outage()\n"
            "print('before')\n" + raise_expr)
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          cwd=conftest.REPO_ROOT + "/tests")


def test_the_pass_ends_with_one_line_and_exit_zero():
    r = _run("raise c.CanvasUnavailable('GET /conversations/search -> 500 x')")
    assert r.returncode == 0, r.stderr
    assert r.stdout.count("canvas unavailable") == 1 and "Traceback" not in r.stderr


def test_a_programming_error_still_fails_the_unit():
    r = _run("raise KeyError('bug')")
    assert r.returncode == 1 and "KeyError" in r.stderr
