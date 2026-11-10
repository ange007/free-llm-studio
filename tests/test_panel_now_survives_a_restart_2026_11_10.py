"""The first `/api/now` after a panel restart was a 60-70 s build (measured 2026-11-10 on CT 109) and every ship's post-check asked for it first.
The last good answer is kept in the goal-records folder and seeded into the warm cache as an expired entry, so a request is answered at once and the
build runs behind it. An answer with an `error` key is never kept; a file older than `NOW_MAX_AGE_S` or a build that already holds the key is not used."""
import os
import threading
import time
from types import SimpleNamespace

import rigcore.panel.pageactions as pa


def _panel(monkeypatch, tmp_path):
    fake = SimpleNamespace(SNAP_DIR=str(tmp_path), _CACHE={}, _CACHE_LOCK=threading.RLock())
    monkeypatch.setattr(pa, "_legacy_panel", fake)
    return fake


def test_a_kept_answer_seeds_an_expired_entry_the_warm_cache_serves_and_refreshes(monkeypatch, tmp_path):
    fake = _panel(monkeypatch, tmp_path)
    pa._keep_now({"rooms": 3, "units": []})
    assert pa.seed_now_from_disk() is True
    stamp, value = fake._CACHE["panel_now"]
    assert value == {"rooms": 3, "units": []} and time.time() - stamp < 60 and stamp < time.time()
    assert pa.seed_now_from_disk() is False                       # the key is held: a second seed changes nothing


def test_an_error_answer_is_not_kept_and_a_missing_or_old_file_seeds_nothing(monkeypatch, tmp_path):
    fake = _panel(monkeypatch, tmp_path)
    assert pa.seed_now_from_disk() is False
    pa._keep_now({"error": "rigcore.panel.now is not installed"})
    assert not os.path.exists(os.path.join(str(tmp_path), pa.NOW_FILE))
    pa._keep_now({"rooms": 1})
    old = time.time() - pa.NOW_MAX_AGE_S - 60
    os.utime(os.path.join(str(tmp_path), pa.NOW_FILE), (old, old))
    assert pa.seed_now_from_disk() is False and "panel_now" not in fake._CACHE


def test_a_value_json_cannot_hold_does_not_break_the_build(monkeypatch, tmp_path):
    _panel(monkeypatch, tmp_path)
    assert pa._keep_now({"at": {1, 2}}) == {"at": {1, 2}}          # `default=str` writes it; the build's answer is returned either way


def test_the_proposed_badge_is_read_in_the_build_and_not_on_every_request(monkeypatch, tmp_path):
    fake = _panel(monkeypatch, tmp_path)
    kept = {}
    fake.cached_warm = lambda key, ttl, produce: kept[key] if key in kept else kept.setdefault(key, produce())
    fake._rigcore_now = SimpleNamespace(now_answer=lambda *args: {"rooms": 2}, failed_units_here=lambda: [])
    fake.MIRROR, fake.AUTODISPATCH_STATE = "", ""
    asked = []
    monkeypatch.setattr(pa._proposed, "proposed_count", lambda: asked.append(1) or 7)
    monkeypatch.setattr(pa, "task_holds_listed", lambda: [])
    assert pa.panel_now() == {"rooms": 2, "proposed": 7, "holds": []}
    pa.panel_now()
    pa.panel_now()
    assert len(asked) == 1
