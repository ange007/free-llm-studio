# -*- coding: utf-8 -*-
"""litellm-health-test (one-policy-loop stage s3): the test gateway's config, its verdicts, its switch rule, and where rig-ship puts its files.

Pure functions only: no host, no gateway. The tool is loaded by path (no .py suffix).
"""
import os

import conftest

PATH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "litellm", "litellm-health-test")
lht = conftest._load_module_from_path(PATH, "litellm_health_test_under_test", {})


def row(name, model, key="os.environ/K", **extra):
    return {"model_name": name, "litellm_params": dict({"model": model, "api_key": key}, **extra), "model_info": {"price_class": "free"}}


def live():
    return {"model_list": [row("code", "p/head"), row("code", "p/standby"), row("code-fb1", "p/standby"), row("code-fb2", "p/third"),
                           row("review", "p/other"), row("review-fb1", "p/head"), row("review-fb2", "p/fourth")],
            "router_settings": {"enable_health_check_routing": False, "fallbacks": [{"code": ["code-fb1", "code-fb2"]}, {"review": ["review-fb1", "review-fb2"]}]},
            "litellm_settings": {"callbacks": ["x.handler"], "drop_params": True},
            "general_settings": {"master_key": "os.environ/M", "background_health_checks": False, "health_check_interval": 900}}


def test_the_test_config_turns_both_flags_on_and_leaves_the_live_one_alone():
    before = live()
    out, dead = lht.build(before)
    assert dead is None
    assert out["general_settings"]["background_health_checks"] is True
    assert out["general_settings"]["enable_health_check_routing"] is True and out["router_settings"]["enable_health_check_routing"] is True
    assert out["general_settings"]["health_check_interval"] == 3600
    assert "callbacks" not in out["litellm_settings"] and out["litellm_settings"]["drop_params"] is True
    assert before == live(), "the source config is never edited"


def test_only_a_lanes_head_and_first_fallback_are_health_checked():
    out, _ = lht.build(live())
    checked = sorted((r["model_name"], r["litellm_params"]["model"]) for r in out["model_list"] if not r["model_info"].get("disable_background_health_check"))
    # a lane group's weighted head and the first link of its chain; never the third step
    assert ("code-fb2", "p/third") not in checked and ("review-fb2", "p/fourth") not in checked
    assert ("code-fb1", "p/standby") in checked and ("review-fb1", "p/head") in checked
    assert all(r["model_info"].get("price_class") == "free" for r in out["model_list"]), "the rest of model_info is kept"


def test_every_row_has_its_own_id_so_a_health_answer_names_its_row():
    out, _ = lht.build(live())
    ids = [r["model_info"]["id"] for r in out["model_list"]]
    assert len(set(ids)) == len(ids)


def test_the_drill_spoils_only_the_named_lanes_head_key():
    out, dead = lht.build(live(), dead="code")
    keys = {r["model_name"] + ":" + r["litellm_params"]["model"]: r["litellm_params"]["api_key"] for r in out["model_list"]}
    assert dead == "p/head" and keys["code:p/head"] == lht.DEAD_KEY
    assert [k for k, v in keys.items() if v == lht.DEAD_KEY] == ["code:p/head"]


def test_a_verdict_is_a_wrong_drop_a_miss_or_neither():
    ev = lambda ok, fail, throttled=0: {"ok": ok, "fail": fail, "throttled": throttled}
    assert lht.judge(False, ev(3, 0)) == "wrong_drop"
    assert lht.judge(True, ev(0, 4)) == "miss"
    assert lht.judge(True, ev(0, 4, 4)) == "agree", "calls that only hit the allowance are not a failure the router could have seen"
    assert lht.judge(True, ev(5, 1)) == "agree" and lht.judge(False, ev(0, 2)) == "agree"
    assert lht.judge(False, ev(0, 0)) == "unconfirmed" and lht.judge(True, None) == "unconfirmed"


def test_the_switch_rule_needs_all_three_numbers():
    days = {"d": {"checks": 200, "wrong_drops": 1, "misses": 1, "confirmed": 100, "model_health_confirmed": 100, "model_health_misses": 2}}
    ok = lht.switch_rule(days, {"nim": 0.01, "x": None})
    assert ok["switch"] is True and ok["uncapped_providers"] == ["x"]
    assert lht.switch_rule({"d": dict(days["d"], wrong_drops=2)}, {"nim": 0.01})["switch"] is False          # 1.0% is not under 1%
    assert lht.switch_rule(days, {"nim": 0.05})["switch"] is False
    assert lht.switch_rule({"d": dict(days["d"], misses=3)}, {"nim": 0.01})["switch"] is False
    assert lht.switch_rule({}, {})["switch"] is None


def test_rig_ship_puts_the_tool_and_its_units_on_the_gateway():
    rs = conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "rig", "rig-ship"), "rig_ship_for_health_test", {})
    def targets(path):
        res = rs.resolve("devtools-stacks/" + path)
        assert res.kind == "files", res
        return sorted((t.host, t.live) for t in res.targets)
    assert targets("litellm/litellm-health-test") == [("104", "/usr/local/bin/litellm-health-test")]
    for unit in ("litellm-health-test.service", "litellm-health-test-record.service", "litellm-health-test-record.timer"):
        assert targets("systemd/" + unit) == [("104", "/etc/systemd/system/" + unit)]


def test_a_drill_under_way_survives_the_units_restart_and_ends_with_it(monkeypatch, tmp_path):
    """The unit's ExecStartPre writes the config on every start and a drill restarts the unit: the spoiled head must still be there after it."""
    written = []
    monkeypatch.setattr(lht, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(lht, "TEST_CONFIG", str(tmp_path / "config.healthtest.yaml"))
    monkeypatch.setattr(lht.gateway_store, "load_config", lambda path=None: live())
    monkeypatch.setattr(lht.gateway_store, "write_config", lambda cfg, why, **kw: written.append(cfg))
    monkeypatch.setattr(lht.os, "chmod", lambda *a: None)

    def spoiled():
        return [r["model_name"] for r in written[-1]["model_list"] if r["litellm_params"]["api_key"] == lht.DEAD_KEY]

    lht.write_test_config()
    assert spoiled() == []
    lht.fs.write_json(lht.STATE, {"drill": {"active": True, "lane": "review"}})
    lht.write_test_config()
    assert spoiled() == ["review"]
    lht.fs.write_json(lht.STATE, {"drill": {"active": False, "lane": "review"}})
    lht.write_test_config()
    assert spoiled() == []
