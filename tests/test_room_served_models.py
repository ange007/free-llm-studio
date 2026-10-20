"""A room's goal record says which models answered it (`served_models`: model as the gateway names it -> successful calls).

Measured on the gateway (spend log, 247 rooms in 7 days): the median room was answered by 2 models, p90 4, the most 8, and 18% of a room's
consecutive successful calls changed the model with no failure between them - and the goal record carried only the lane alias, so a room's
own record could not say which model did its work. The figure is the gateway's own per-model count for the room's key (`room_keys.activity`,
`breakdown.models`), carried by the panel's rooms rows and stamped on the record next to `ok_calls`. Fixtures only."""
import importlib.util
import os

import conftest

ROOM_KEYS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "room_keys.py")


def _room_keys():
    spec = importlib.util.spec_from_file_location("room_keys_served_test", ROOM_KEYS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _day(date, **models):
    return {"date": date, "metrics": {"api_requests": 0, "successful_requests": sum(m[0] for m in models.values()), "failed_requests": 0},
            "breakdown": {"models": {name: {"metrics": {"successful_requests": ok, "failed_requests": failed}}
                                     for name, (ok, failed) in models.items()}}}


def test_the_activity_of_a_key_names_the_models_that_answered_across_its_days(monkeypatch):
    rk = _room_keys()
    answer = {"results": [_day("2026-10-17", **{"nvidia_nim/a/model-a": (40, 2), "openrouter/b/model-b:free": (5, 0)}),
                          _day("2026-10-18", **{"nvidia_nim/a/model-a": (10, 0), "nvidia_nim/c/refused": (0, 7)})]}
    monkeypatch.setattr(rk, "call", lambda path, timeout=60: answer)
    got = rk.activity("hash")
    assert got["served"] == {"nvidia_nim/a/model-a": 50, "openrouter/b/model-b:free": 5}, "successful calls per model; a model that only refused is not a server"
    assert got["ok"] == 55 and "requests" in got and "refusals" in got, "the totals the page already read are unchanged"
    monkeypatch.setattr(rk, "call", lambda path, timeout=60: {"results": [{"metrics": {"successful_requests": 3}}]})
    assert rk.activity("hash")["served"] == {}, "a day without a breakdown says nothing about models"


def test_the_stamp_records_the_count_and_only_ever_grows(monkeypatch):
    import rigcore.room as R
    got = {"a": {"served_models": {"m1": 30, "m2": 10}}, "b": {"task": "t"}, "c": {"served_models": {"m1": 5}}}
    monkeypatch.setattr(R._records, "recall_goal", lambda cid: dict(got[cid]) if cid in got else {})
    monkeypatch.setattr(R._records, "update_goal", lambda cid, fn, light=False: got.__setitem__(cid, fn(dict(got[cid]))))
    done = R.stamp_served_models({"a": {"m1": 20, "m2": 10}, "b": {"m1": 3, "m3": 4}, "c": {"m1": 5, "m9": 1}, "gone": {"m1": 1}, "empty": {}})
    assert sorted(done) == ["b", "c"], "a lower count never replaces a higher one, a room with no record or no calls is left alone"
    assert got["a"]["served_models"] == {"m1": 30, "m2": 10}
    assert got["b"]["served_models"] == {"m1": 3, "m3": 4} and got["c"]["served_models"] == {"m1": 5, "m9": 1}


def test_the_panels_rows_carry_the_served_models_and_the_pass_stamps_them_with_the_ok_calls(monkeypatch):
    import rigcore.room as R
    rows = [{"cid": "r1", "ok": 12, "served_models": {"m1": 9, "m2": 3}}, {"cid": "r2", "ok": 4, "served_models": None}, {"cid": "r3", "ok": None}]

    class Answer:
        status_code = 200

        def json(self):
            return {"rows": rows}
    monkeypatch.setattr(R._config, "PANEL_BASE_URL", "http://panel.invalid")
    monkeypatch.setattr(R._config, "PANEL_TOKEN_FILE", "/nonexistent-token")
    monkeypatch.setattr(R.requests, "get", lambda *a, **k: Answer())
    seen = {}
    monkeypatch.setattr(R, "stamp_ok_calls", lambda counts: seen.__setitem__("ok", counts))
    monkeypatch.setattr(R, "stamp_served_models", lambda counts: seen.__setitem__("served", counts))
    assert R._panel_ok_calls() == {"r1": 12, "r2": 4}
    assert seen["ok"] == {"r1": 12, "r2": 4} and seen["served"] == {"r1": {"m1": 9, "m2": 3}}
