"""A canvas that stops answering must not hold the panel's pages (2026-11-25: `/api/projects` and `/api/inbox` took 60-95 s while agent-canvas
hung on `/api/conversations/search`). `dash_rooms()` waits `CANVAS_WAIT_S`, then serves the last good rows marked `stale` with `age_s`; with no
good rows it answers the error at once; the pages' answers carry the mark. Tier 1, no network."""
import os
import time

import pytest

import conftest  # noqa: F401
import rigcore.panel.dash_rooms as dr
import rigcore.panel.pageactions as pa
from rigcore import _legacy_panel

HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = os.path.join(HERE, "..", "devtools-stacks", "review-panel", "pages")


@pytest.fixture
def silent_canvas(monkeypatch):
    """The cache is bypassed (`produce` runs on every call) and `canvas_rooms` raises what a timed-out read raises; the asked timeout is recorded."""
    asked = []

    def canvas_rooms(timeout=45):
        asked.append(timeout)
        raise OSError("timed out")
    monkeypatch.setattr(_legacy_panel, "cached", lambda key, ttl, produce: produce(), raising=False)
    monkeypatch.setattr(_legacy_panel, "canvas_rooms", canvas_rooms, raising=False)
    monkeypatch.setitem(dr._LAST_GOOD, "answer", None)
    monkeypatch.setitem(dr._LAST_GOOD, "at", 0.0)
    return asked


def test_the_canvas_is_waited_for_a_few_seconds_not_a_minute(silent_canvas):
    dr.dash_rooms()
    assert silent_canvas == [dr.CANVAS_WAIT_S] and dr.CANVAS_WAIT_S <= 10


def test_no_good_rows_yet_answers_the_error_at_once(silent_canvas):
    start = time.time()
    answer = dr.dash_rooms()
    assert answer == {"error": "timed out", "rows": []}
    assert time.time() - start < 1


def test_the_last_good_rows_are_served_stale_with_their_age(silent_canvas, monkeypatch):
    good = {"error": "", "rows": [{"cid": "aaaaaaaa-1", "status": "running"}], "keys_error": "", "lanes": {}, "verdicts": {}, "census": "one"}
    monkeypatch.setitem(dr._LAST_GOOD, "answer", good)
    monkeypatch.setitem(dr._LAST_GOOD, "at", time.time() - 120)
    answer = dr.dash_rooms()
    assert answer["rows"] == good["rows"]
    assert answer["stale"] is True and 119 <= answer["age_s"] <= 125
    assert answer["error"] == "timed out"
    assert "stale" not in good, "the kept answer itself is not marked"


def test_a_whole_answer_is_kept_and_is_not_stale(monkeypatch):
    monkeypatch.setattr(_legacy_panel, "cached", lambda key, ttl, produce: produce(), raising=False)
    monkeypatch.setattr(_legacy_panel, "canvas_rooms", lambda timeout=45: [], raising=False)
    monkeypatch.setattr(_legacy_panel, "room_holds", lambda: (set(), set()), raising=False)
    monkeypatch.setattr(dr._rooms, "topic_links", lambda: {})
    monkeypatch.setattr(dr._stores, "bridge_state", lambda: {})
    monkeypatch.setattr(dr._dash_tables, "dash_usage", lambda: {})
    monkeypatch.setattr(_legacy_panel, "room_keys", None, raising=False)
    monkeypatch.setattr(_legacy_panel, "_rigcore_working", None, raising=False)
    monkeypatch.setattr(_legacy_panel, "ROOM_KEYS_WHY", "test", raising=False)
    monkeypatch.setitem(dr._LAST_GOOD, "at", 0.0)
    monkeypatch.setitem(dr._LAST_GOOD, "answer", None)
    answer = dr.dash_rooms()
    assert answer["error"] == "" and "stale" not in answer
    assert dr._LAST_GOOD["answer"] is answer


def test_the_pages_answers_carry_the_stale_mark(monkeypatch):
    monkeypatch.setattr(pa._dash_rooms, "dash_rooms", lambda: {"rows": [], "stale": True, "age_s": 77, "error": "timed out"})
    assert pa.rooms_stale_mark({"count": 1}) == {"count": 1, "stale": True, "age_s": 77, "rooms_error": "timed out"}
    monkeypatch.setattr(pa._dash_rooms, "dash_rooms", lambda: {"rows": [], "error": ""})
    assert pa.rooms_stale_mark({"count": 1}) == {"count": 1}


def test_both_pages_show_the_mark_in_both_languages():
    for page, key in (("inbox.html", "i_stale"), ("projects.html", "pj_stale")):
        text = open(os.path.join(PAGES, page), encoding="utf-8").read()
        assert text.count(key + ":") == 2, page + ": one text per language"
        assert "id=stale" in text and "d.stale" in text
