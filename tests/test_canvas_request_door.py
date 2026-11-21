"""`rigcore.canvas.request` and `status_or_raise`: the raw-call door keeps each caller's own status and failure handling."""
import urllib.error

import pytest
import requests

import rigcore.canvas as canvas


class _Answer:
    def __init__(self, status, url="http://canvas/api/x", reason="Not Found"):
        self.status_code, self.url, self.reason, self.headers = status, url, reason, {}
        self.content = b"refused: bad field"


def test_request_returns_the_response_without_raising_on_404(monkeypatch):
    seen = {}

    def fake(url, **kw):
        seen["url"], seen["kw"] = url, kw
        return _Answer(404)

    monkeypatch.setattr(requests, "delete", fake)
    monkeypatch.setattr(canvas._backend, "oh_key", lambda: "k1")
    got = canvas.request("delete", "/conversations/abc", timeout=17, headers={"X-Extra": "1"})
    assert got.status_code == 404
    assert seen["url"] == canvas._backend.api_base() + "/conversations/abc"
    assert seen["kw"] == {"headers": {"X-Session-API-Key": "k1", "X-Extra": "1"}, "timeout": 17}


def test_request_sends_body_and_params_only_when_given(monkeypatch):
    seen = {}
    monkeypatch.setattr(requests, "post", lambda url, **kw: seen.update(kw) or _Answer(200))
    monkeypatch.setattr(canvas._backend, "oh_key", lambda: "")
    canvas.request("post", "/p", timeout=5, body={}, params={"a": "1"})
    assert seen["json"] == {} and seen["params"] == {"a": "1"} and seen["headers"] == {}


def test_request_lets_a_transport_error_propagate_unchanged(monkeypatch):
    def boom(url, **kw):
        raise requests.exceptions.Timeout("slow")

    monkeypatch.setattr(requests, "get", boom)
    with pytest.raises(requests.exceptions.Timeout):
        canvas.request("get", "/settings", timeout=1)


def test_status_or_raise_returns_a_good_status():
    assert canvas.status_or_raise(_Answer(204)) == 204


def test_status_or_raise_raises_http_error_with_the_code():
    with pytest.raises(urllib.error.HTTPError) as caught:
        canvas.status_or_raise(_Answer(409, url="http://canvas/api/c/1", reason="Conflict"))
    assert caught.value.code == 409
    assert caught.value.read() == b"refused: bad field"
