"""The room-switch figure (rig-model-2026-10-03-a-room-talks-to-three-models): how often a room's next call is answered by another model
than its last one, with and without a failure before it, and what the cache read costs after it. `room_switches.py` is the reader
(one query over the spend log, summarised per lane) and `model-usage-json` writes it as `room_switches` in usage.json, so the same
query gives the figure before and after `room_sticky` is live.
"""
import importlib.machinery
import importlib.util
import os
import sys

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR


@pytest.fixture
def rsw():
    if LITELLM not in sys.path:
        sys.path.insert(0, LITELLM)
    loader = importlib.machinery.SourceFileLoader("t_room_switches", os.path.join(LITELLM, "room_switches.py"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


class Done:
    def __init__(self, code, out=""):
        self.returncode, self.stdout = code, out


def row(lane, kind, calls, big=0, tokens=0, cached=0):
    return (lane, kind, calls, big, tokens, cached)


def test_parse_reads_psql_output_and_drops_a_malformed_line(rsw):
    text = "code|same|10|8|400000|300000\ncode|fallback|2|2|80000|0\nbroken\ncode|nonsense|1|1|1|1\ncode|lane|x|1|1|1\n\n"
    assert rsw.parse(text) == [("code", "same", 10, 8, 400000, 300000), ("code", "fallback", 2, 2, 80000, 0)]
    assert rsw.parse_rooms("12|2|4.2|900|120\n") == {"rooms": 12, "models_median": 2.0, "models_p90": 4.2, "calls": 900, "off_dominant_calls": 120}
    assert rsw.parse_rooms("garbage") is None and rsw.parse_rooms("") is None


def test_the_queries_name_the_lanes_the_window_and_the_gap_and_cannot_break_the_psql_output(rsw):
    text = rsw.sql(["code", "re'view"], 168)
    assert "IN ('code','review')" in text, "a quote in a lane name cannot leave the literal"
    assert "interval '168 hours'" in text and "interval '10 minutes'" in text and "p > 20000" in text
    assert "PARTITION BY room ORDER BY t, request_id" in text
    assert "'%'" not in text and "LIKE '%-fb%'" in text, "the format placeholders are resolved and the fallback test is a literal LIKE"
    for kind in rsw.KINDS:
        assert "'%s'" % kind in text
    assert "|" not in text.replace("||", ""), "the output is split on |, so the query may not print one"
    rooms = rsw.rooms_sql(["code"], 168)
    assert "interval '168 hours'" in rooms and "status = 'success'" in rooms and "percentile_cont(0.9)" in rooms
    assert "|" not in rooms.replace("||", "")


def test_a_switch_is_a_change_of_model_inside_one_lane_whatever_the_reason(rsw):
    rows = [
        row("code", "same", 800, 700, 28_000_000, 21_000_000),
        row("code", "failed", 10, 10, 400_000, 280_000),
        row("code", "fallback", 100, 90, 3_600_000, 1_440_000),
        row("code", "lane", 90, 80, 3_200_000, 1_920_000),
        row("code", "cross", 30, 30, 1_200_000, 1_000_000),               # an escalation: not the lane's choice, not a switch
        row("code", "first", 20), row("code", "gap", 10, 10, 400_000, 100_000),
    ]
    lane = rsw.summarise(rows)["lanes"]["code"]
    assert lane["switches"] == 200 and lane["based"] == 1000 and lane["switch_share"] == 0.2
    assert lane["kinds"]["cross"] == 30 and lane["calls"] == 1060
    assert lane["cache_after_same"] == 0.75, "21M of 28M"
    assert lane["cache_after_switch"] == round((280_000 + 1_440_000 + 1_920_000) / (400_000 + 3_600_000 + 3_200_000), 3)
    assert lane["big_calls_after_switch"] == 180 and lane["big_calls_after_same"] == 700


def test_the_total_adds_the_lanes_and_the_rooms_carry_the_dominant_share(rsw):
    rows = [row("code", "same", 90, 90, 9_000_000, 7_000_000), row("code", "fallback", 10, 10, 1_000_000, 300_000),
            row("strong", "same", 40, 40, 4_000_000, 2_000_000), row("strong", "lane", 60, 60, 6_000_000, 2_000_000)]
    out = rsw.summarise(rows, {"rooms": 3, "models_median": 2.0, "models_p90": 3.0, "calls": 200, "off_dominant_calls": 50})
    assert out["total"]["switches"] == 70 and out["total"]["based"] == 200 and out["total"]["switch_share"] == 0.35
    assert out["rooms"]["off_dominant_share"] == 0.25 and out["rooms"]["models_p90"] == 3.0
    assert list(out["lanes"]) == ["code", "strong"]
    assert rsw.summarise([])["total"]["switch_share"] is None and rsw.summarise([])["rooms"] is None, "no calls: no figure, not zero"


def test_fetch_is_none_when_the_log_cannot_be_read_and_the_section_says_why(rsw):
    assert rsw.fetch(["code"], runner=lambda *a, **k: Done(1)) is None
    assert rsw.fetch([], runner=lambda *a, **k: Done(0)) is None, "no lane named is no question asked"

    def boom(*a, **k):
        raise OSError("no psql")
    assert rsw.fetch(["code"], runner=boom) is None
    assert "error" in rsw.section(["code"], runner=lambda *a, **k: Done(2))
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        return Done(0, "code|same|3|3|90000|60000\n" if len(calls) == 1 else "4|1|2|40|5\n")
    ok = rsw.section(["code"], runner=runner)
    assert ok["lanes"]["code"]["calls"] == 3 and ok["rooms"]["rooms"] == 4 and ok["window_hours"] == 168 and "error" not in ok
    assert len(calls) == 2, "one query for the calls and one for the rooms"
    assert rsw.fetch(["code"], runner=lambda c, **k: Done(0 if "percentile" not in c[-1] else 1, "code|same|1|0|0|0\n"))["rooms"] is None, \
        "the rooms query failing leaves the calls figure and says nothing about rooms"


def test_usage_json_carries_the_figure(tmp_path):
    text = open(os.path.join(LITELLM, "model-usage-json"), encoding="utf-8").read()
    assert '"room_switches": room_switches_section(rules)' in text and "import room_switches" in text
