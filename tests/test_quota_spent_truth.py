"""One truth per quota window (rig task quota-spent-truth): the provider's own spent signal (`quota_gate`'s 402 record) outranks a
window the watcher only estimates from our own calls. The window then says spent until the gate's time, the used count at that
moment becomes the learned limit of the window kind, and the next period counts against it. A hold has a reason and an end.
Provider names are made up; nothing here names a real one."""
import calendar
import json
import sys

from test_quota_watch import LITELLM, World, qs_module

if LITELLM not in sys.path:
    sys.path.insert(0, LITELLM)
OCT = float(calendar.timegm((2026, 10, 7, 12, 0, 0)))
NOV = float(calendar.timegm((2026, 11, 1, 0, 0, 0)))
WHY = "HTTP 402, an allowance spent (the monthly allowance renews on the 1st (UTC))"


def counted_month(limit=46500):
    return {"id": "zeta", "env": ["ZETA_KEY"], "api_base": "https://zeta.example/v1",
            "adapter": {"quota": {"billing": "free", "meters": [{
                "kind": "month", "source": "estimate", "unit": "requests", "reset": {"calendar": "month"},
                "estimate": {"calls": True, "limit": limit}}]}}}


def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch, [counted_month()], env="ZETA_KEY=k\n")


def window(w, basket="zeta"):
    return w.rows()[basket]["windows"][0]


def calls_of(count):
    return lambda hosts, since: [("m", count)]


def test_an_estimated_window_with_no_signal_keeps_the_formula(tmp_path, monkeypatch):
    w = world(tmp_path, monkeypatch)
    w.run(calls=calls_of(3582), now=OCT)
    got = window(w)
    assert got["estimated"] is True and got["limit"] == 46500 and got["left"] == 42918 and got["hold"] is None
    assert qs_module().spent(w.rows()["zeta"], OCT) is None


def test_a_spent_signal_overrides_the_estimate_and_learns_the_limit(tmp_path, monkeypatch):
    w = world(tmp_path, monkeypatch)
    w.run(calls=calls_of(3582), now=OCT, signals={"zeta": (NOV, WHY)})
    got = window(w)
    assert got["left"] == 0 and got["status"] == "spent" and got["hold"] is True
    assert got["hold_until"] == NOV and got["hold_why"] == WHY and got["limit"] == 3582 and got["percent"] == 100.0
    until, why, _free = qs_module().spent(w.rows()["zeta"], OCT)[:3]
    assert until == NOV and WHY in why
    learned = json.loads(w.state.read_text(encoding="utf-8"))["learned"]["zeta|month"]
    assert learned["limit"] == 3582 and learned["date"] == "2026-10-07" and learned["reset"] == int(NOV)


def test_the_next_period_counts_against_the_learned_limit_and_a_later_run_keeps_it(tmp_path, monkeypatch):
    w = world(tmp_path, monkeypatch)
    w.run(calls=calls_of(3582), now=OCT, signals={"zeta": (NOV, WHY)})
    w.run(calls=calls_of(3582), now=OCT + 600, signals={"zeta": (NOV, WHY)})        # still spent: the learning is not redone
    assert qs_module().load_learned(str(w.state))["zeta|month"]["limit"] == 3582
    w.run(calls=calls_of(100), now=NOV + 3600)                                        # the next month, signal gone
    got = window(w)
    assert got["limit"] == 3582 and got["left"] == 3482 and got["hold"] is None and got["hold_until"] is None
    assert qs_module().spent(w.rows()["zeta"], NOV + 3600) is None


def test_a_period_past_the_learned_limit_without_a_signal_raises_it(tmp_path, monkeypatch):
    w = world(tmp_path, monkeypatch)
    w.run(calls=calls_of(3582), now=OCT, signals={"zeta": (NOV, WHY)})
    w.run(calls=calls_of(4000), now=NOV + 3600)
    got = window(w)
    assert got["limit"] == 4000 and got["left"] == 0
    assert qs_module().load_learned(str(w.state))["zeta|month"]["limit"] == 4000


def test_a_provider_reported_window_is_not_overridden():
    qs = qs_module()
    row = {"windows": [{"kind": "month", "estimated": False, "used": 10.0, "limit": 100.0, "left": 90.0, "reset": NOV}]}
    learned = {}
    assert qs.apply_spent(row, NOV, WHY, learned, "zeta", OCT) is False
    assert row["windows"][0]["left"] == 90.0 and learned == {}


def test_no_window_is_a_hold_without_a_reason_and_an_end():
    qs = qs_module()
    bare = qs.settle_hold({"hold": True, "hold_until": None, "hold_why": ""})
    assert bare["hold"] is None and bare["hold_until"] is None and bare["hold_why"] == ""
    timed = qs.settle_hold({"hold": None, "hold_until": int(NOV), "hold_why": ""})
    assert timed["hold"] is True and timed["hold_why"]
    assert qs.settle_hold({"hold": False, "hold_until": None, "hold_why": ""})["hold"] is False      # the registry's `hold: false` stays


def test_every_window_the_watcher_writes_is_a_hold_with_both_or_none(tmp_path, monkeypatch):
    w = world(tmp_path, monkeypatch)
    w.run(calls=calls_of(10), now=OCT)
    for win in w.rows()["zeta"]["windows"]:
        assert (win["hold"] is True) == bool(win["hold_until"] and win["hold_why"])
