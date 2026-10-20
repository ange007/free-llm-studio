"""A lane's standby copy keeps the group from ever being empty; it takes no traffic while the head is healthy.

Measured on the gateway (spend log, 7 days to 2026-10-18, rooms only): 3,500 of 19,194 consecutive successful calls of a room changed the
served model with no failure between them, 1,644 of those into or out of the lane's weight-1 standby copy, and the calls that followed
a no-failure switch read 11-35 points less of their prompt from the cache (16.4 M prompt tokens re-read in the week). On the gateway's own
router (litellm 1.99.0, 300 calls each) weights 20/1 gave 287 head and 13 standby, 20/0 gave 300 and 0, and with the head refusing both
gave 298 standby: weight 0 loses nothing the standby is for. Fixtures only."""
import conftest


def _cfg():
    def row(name, model, **params):
        return {"model_name": name, "litellm_params": dict({"model": model, "timeout": 120}, **params), "model_info": {"id": "id-" + model}}
    return {"model_list": [row("code", "nvidia_nim/a"), row("code-fb1", "openrouter/b:free"), row("code-fb2", "gemini/c"), row("code-fb3", "mistral/d")],
            "router_settings": {"fallbacks": [{"code": ["code-fb1", "code-fb2", "code-fb3"]}]}}


def test_the_standby_takes_no_traffic_while_the_head_is_healthy(tmp_path):
    m = conftest.load_model_plan(tmp_path)
    assert m.STANDBY_WEIGHT == 0 and m.HEAD_WEIGHT > 0
    cfg = _cfg()
    assert m.add_standbys(cfg, {"code": [1]})
    weights = {r["litellm_params"]["model"]: r["litellm_params"].get("weight") for r in cfg["model_list"] if r["model_name"] == "code"}
    assert weights == {"nvidia_nim/a": m.HEAD_WEIGHT, "openrouter/b:free": 0}, "a weight of 0 is written, not left out"
    ids = [r["model_info"].get("id") for r in cfg["model_list"]]
    assert len([i for i in ids if i]) == len(set(i for i in ids if i)), "a copy never inherits the deployment id"


def test_a_standby_of_weight_zero_is_still_a_mirror_and_not_the_head_of_the_lane(tmp_path):
    m = conftest.load_model_plan(tmp_path)
    cfg = _cfg()
    m.add_standbys(cfg, {"code": [1]})
    chain, mirrors = m.lane_chain(cfg, "code")
    assert chain[0]["litellm_params"]["model"] == "nvidia_nim/a" and chain[0]["litellm_params"]["weight"] == m.HEAD_WEIGHT
    assert [r["litellm_params"]["model"] for r in mirrors] == ["openrouter/b:free"]
