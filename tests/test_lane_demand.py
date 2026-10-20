"""`lane_demand`: what each lane is asked for, measured from the spend log, kept in the gateway store `lane-demand`.

The reading is the input of wave 2's booking pass, so what it says per lane and call shape is what these tests hold: calls a day over the
days the log really covers, prompt p50/p90, latency p50/p95, the answer rate, who calls. A fixture stands in for Postgres (`ask`): the
module's only door to the database is one function, so no test touches a host.
"""
import json
import os

import conftest

LITELLM = conftest.GATEWAY_DIR
NOW = 1_800_000_000.0
DAY = 86400.0


def _module(tmp_path, monkeypatch):
    monkeypatch.setenv("LANE_DEMAND_FILE", str(tmp_path / "lane-demand.json"))
    monkeypatch.setenv("LITELLM_CONFIG", str(tmp_path / "config.yaml"))
    return conftest._load_module_from_path(os.path.join(LITELLM, "lane_demand.py"), "lane_demand_t", {})


def _asker(shapes, callers):
    """`ask(sql)` of the module: the shape query is answered with `shapes`, the caller query with `callers` (rows as the data lines come back)."""
    asked = []

    def ask(sql):
        asked.append(sql)
        return shapes if "percentile_disc" in sql else callers
    ask.asked = asked
    return ask


# lane, shape, calls, ok, prompt p50, prompt p90, latency p50, latency p95, rooms, first call epoch
SHAPES = [
    ["code", "loop", "700", "630", "47000", "66000", "2.7", "10.9", "5", str(NOW - 7 * DAY)],
    ["review", "loop", "70", "60", "52000", "71000", "3.7", "14.4", "2", str(NOW - 7 * DAY)],
    ["review", "single", "14", "13", "26000", "80000", "14.9", "135", "0", str(NOW - 7 * DAY)],
    ["arbiter", "single", "8", "3", "57", "426", "3.5", "35.7", "0", str(NOW - 2 * DAY)],      # the log covers two of the seven days
]
CALLERS = [
    ["code", "loop", "bridge-room", "500"], ["code", "loop", "room", "200"],
    ["review", "single", "lead-review", "10"], ["review", "single", "-", "4"],
    ["arbiter", "single", "bridge", "8"],
]


def test_a_lane_is_read_per_call_shape_with_its_rates_sizes_and_callers(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    got = module.measure(NOW, 7, _asker(SHAPES, CALLERS))
    assert got["window_days"] == 7 and set(got["lanes"]) == {"code", "review", "arbiter"}
    code = got["lanes"]["code"]["loop"]
    assert code["calls_per_day"] == 100.0 and code["answer_rate"] == 0.9
    assert (code["prompt_p50"], code["prompt_p90"], code["latency_p50_s"], code["latency_p95_s"], code["rooms"]) == (47000, 66000, 2.7, 10.9, 5)
    assert code["callers"] == {"bridge-room": 500, "room": 200}, "who asks, busiest first"
    review = got["lanes"]["review"]
    assert set(review) == {"loop", "single"}, "one lane carries two shapes and each is its own row"
    assert review["loop"]["calls_per_day"] == 10.0 and review["single"]["calls_per_day"] == 2.0
    assert review["single"]["callers"] == {"lead-review": 10, "-": 4}


def test_a_young_log_is_not_averaged_over_days_it_does_not_have(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    arbiter = module.measure(NOW, 7, _asker(SHAPES, CALLERS))["lanes"]["arbiter"]["single"]
    assert arbiter["days"] == 2.0 and arbiter["calls_per_day"] == 4.0 and arbiter["answer_rate"] == 0.375


def test_the_two_queries_are_read_only_and_name_no_provider_or_model(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    for sql in (module.SHAPE_SQL % 7, module.CALLER_ROWS_SQL % 7):
        assert sql.lstrip().upper().startswith("SELECT") and "LiteLLM_SpendLogs" in sql
        assert not any(word in sql.upper() for word in ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER"))
    source = open(os.path.join(LITELLM, "lane_demand.py"), encoding="utf-8").read()
    assert "default_transaction_read_only=on" in source, "the session itself is read-only, not only the statements"


def test_a_spend_log_that_cannot_be_read_gives_no_reading_and_leaves_the_store(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    path = tmp_path / "lane-demand.json"
    path.write_text(json.dumps({"written": NOW - 10 * 3600, "lanes": {"kept": {}}}), encoding="utf-8")
    assert module.measure(NOW, 7, lambda sql: None) is None
    assert module.publish(str(path), NOW, ask=lambda sql: None) is None
    assert json.loads(path.read_text(encoding="utf-8"))["lanes"] == {"kept": {}}


def test_publish_writes_the_store_through_the_door_and_measures_again_only_when_it_is_old(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    path = str(tmp_path / "lane-demand.json")
    ask = _asker(SHAPES, CALLERS)
    written = module.publish(path, NOW, ask=ask)
    assert written and module.load(path)["lanes"]["code"]["loop"]["calls"] == 700 and len(ask.asked) == 2
    assert module.publish(path, NOW + 3600, ask=ask) is None and len(ask.asked) == 2, "fresh: the log is not asked again"
    assert module.publish(path, NOW + (module.FRESH_HOURS + 1) * 3600, ask=ask) and len(ask.asked) == 4


def test_the_store_is_named_once_in_the_door_and_the_table_reads(tmp_path, monkeypatch):
    module = _module(tmp_path, monkeypatch)
    gs = conftest._load_module_from_path(os.path.join(LITELLM, "gateway_store.py"), "gateway_store_for_demand",
                                         {"LITELLM_CONFIG": str(tmp_path / "config.yaml")})
    assert gs.STORES["lane-demand"][0] == "lane-demand.json" and module.STORE == "lane-demand"
    lines = module.table(module.measure(NOW, 7, _asker(SHAPES, CALLERS)))
    assert lines[1].startswith("code") and "bridge-room 500" in lines[1], "busiest lane first"
