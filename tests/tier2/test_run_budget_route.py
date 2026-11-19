"""The panel's `POST /api/run-budget` (the bridge's question about the run budget): the token gate, the bounded body, and the host's own answer."""
import json
import urllib.error
import urllib.request

import pytest


BODY = {"project": "P", "task": "T", "next_lane": "last-chance", "paid": True, "readonly": False}


def _post(base, body, token=None, raw=None):
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["X-Panel-Token"] = token
    request = urllib.request.Request(base + "/api/run-budget", data=raw if raw is not None else json.dumps(body).encode("utf-8"), method="POST", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def test_the_route_needs_the_panel_token(review_server_live):
    base, token, _rs, _tmp = review_server_live
    assert _post(base, BODY)[0] == 403
    assert _post(base, BODY, token="wrong")[0] == 403
    assert _post(base, BODY, token=token)[0] == 200


def test_an_unset_budget_is_off_and_nothing_is_asked(review_server_live, monkeypatch):
    base, token, _rs, _tmp = review_server_live
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD", raising=False)
    monkeypatch.setattr(_rs._admission, "budget_hold_local", lambda *a, **k: pytest.fail("the budget is off: nothing is read"))
    status, got = _post(base, BODY, token=token)
    assert status == 200 and got["budget_on"] is False and got["hold"] is False and got["reason"] == ""


def test_hold_and_allow_come_from_the_owner_logic_and_readonly_and_paid_are_honoured(review_server_live, monkeypatch):
    base, token, _rs, _tmp = review_server_live
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    seen = []

    def local(projects, task, lane_free=None, paid=False, readonly=False, lane=""):
        seen.append((projects, task, bool(lane_free and lane_free("x") is False), paid, readonly))
        return "the run budget is spent" if task == "T" else ""
    monkeypatch.setattr(_rs._admission, "budget_hold_local", local)
    status, got = _post(base, dict(BODY, readonly=True), token=token)
    assert (status, got["hold"], got["reason"], got["budget_on"]) == (200, True, "the run budget is spent", True)
    assert seen[-1] == (["P"], "T", True, True, True)
    status, got = _post(base, dict(BODY, task="U", paid=False), token=token)
    assert (status, got["hold"], got["reason"]) == (200, False, "")
    assert seen[-1] == (["P"], "U", False, False, False)


def test_a_bad_name_or_a_big_body_is_refused(review_server_live):
    base, token, _rs, _tmp = review_server_live
    assert _post(base, dict(BODY, task="../x"), token=token)[0] == 400
    assert _post(base, {}, token=token)[0] == 400
    assert _post(base, None, token=token, raw=b"{" + b" " * 5000 + b"}")[0] == 413
