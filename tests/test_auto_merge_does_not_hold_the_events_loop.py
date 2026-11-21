"""The automatic-merge pass runs beside the events loop, not inside it.

Measured 2026-10-05 (py-spy on the bridge, 48 samples over 4 min): the events loop sat in `auto_merge_pass` the whole
time - it asks each room's sandbox about its branch, up to 60 s a call. A panel "allow" for room f255c7df waited 2 min
before the bridge read it, and no waiting room was ever answered by `auto_confirm`, which runs later in the same loop.
"""
import inspect
import sys
import threading

import conftest


def test_the_events_loop_does_not_run_the_merge_pass_and_its_own_thread_does(monkeypatch, tmp_path):
    bridge, _router = conftest.load_bridge(tmp_path)
    assert "auto_merge_pass(" not in inspect.getsource(bridge.events_loop)
    started = []

    class _Thread:
        def __init__(self, target=None, daemon=None, **_kw):
            self.target = target

        def start(self):
            started.append(self.target)

    monkeypatch.setattr(threading, "Thread", _Thread)
    bridge.start_work_loops()
    # the topic passes (gc, icons) have their own thread since d2f2d68c (2026-11-20): their cycle takes minutes
    assert started == [bridge.events_loop, bridge.auto_merge_loop, sys.modules["rigcore.loop"].topic_loop, sys.modules["rigcore.presses"].serve_forever]
    assert "take_reviews(" not in inspect.getsource(sys.modules["rigcore.loop"]._fast_passes), "a pressed merge must not wait behind the gate runs"


def test_the_merge_loop_survives_a_failing_pass_and_waits_between_passes(monkeypatch, tmp_path):
    bridge, _router = conftest.load_bridge(tmp_path)
    assert bridge.AUTOMERGE_EVERY == 300
    calls, sleeps = [], []

    def _pass():
        calls.append(1)
        raise RuntimeError("sandbox gone")

    def _sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise SystemExit

    monkeypatch.setattr(bridge, "auto_merge_pass", _pass)
    monkeypatch.setattr(bridge.time, "sleep", _sleep)
    try:
        bridge.auto_merge_loop()
    except SystemExit:
        pass
    assert len(calls) == 2 and sleeps == [bridge.AUTOMERGE_EVERY] * 2
