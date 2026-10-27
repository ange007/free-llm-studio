"""A lane that waits for its answer has a clock of its own on the gateway: the planner writes `model_info.chain_budget` on its rows (`lane_roles.chain_budget`:
the head's timeout, one more link and the margin), `live_timeout` reads it from config.yaml at call time, `chain_deadline` gives the request that wall clock and
`lane_wait` waits inside it - and every other lane, and `lead`, keeps the clock it had (240 s, 900 s; a wait never longer than the room's patience).

The planner's own half (the rows it writes, the bound per role) is in the core's tests/lane-needs-by-role.py; this is the gateway's half. litellm is not installed
where the suite runs: `test_chain_deadline_overrun._stand_ins` is the stand-in for the Router, as there."""
import yaml

import conftest
import test_chain_deadline_overrun as _deadline
import test_lane_wait as _wait

CONFIG = {"model_list": [
    {"model_name": "review", "litellm_params": {"model": "a/x", "timeout": 300}, "model_info": {"chain_budget": 450}},
    {"model_name": "review-fb1", "litellm_params": {"model": "a/y", "timeout": 120}, "model_info": {"chain_budget": 450}},
    {"model_name": "arbiter", "litellm_params": {"model": "a/x", "timeout": 300}, "model_info": {"chain_budget": 450}},
    {"model_name": "code", "litellm_params": {"model": "a/x", "timeout": 120}},
    {"model_name": "lead", "litellm_params": {"model": "a/z", "timeout": 300}},
]}


def _gateway(monkeypatch, tmp_path):
    module, _router, _handler = _deadline._load(monkeypatch)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(CONFIG), encoding="utf-8")
    live = module.live_timeout
    monkeypatch.setattr(live, "CONFIG", str(path))
    monkeypatch.setattr(live, "_stamp", None)
    monkeypatch.setattr(live, "_checked", 0.0)
    return module


def test_the_budget_of_a_request_is_the_lanes_own_where_its_rows_carry_one(monkeypatch, tmp_path):
    module = _gateway(monkeypatch, tmp_path)
    assert module.budget_for({"model": "review"}) == module.budget_for({"model": "review-fb1"}) == module.budget_for({"model": "openai/arbiter"}) == 450
    assert module.budget_for({"model": "code"}) == module.CHAIN_SECONDS == 240, "a work lane keeps the room's clock"
    assert module.budget_for({"model": "lead"}) == module.LEAD_SECONDS == 900, "and `lead` its own"
    assert module.budget_for({"model": "nothing-here"}) == 240


def test_a_lane_may_carry_a_clock_shorter_than_the_rooms_for_a_client_that_hangs_up_sooner(monkeypatch, tmp_path):
    module = _gateway(monkeypatch, tmp_path)
    monkeypatch.setitem(CONFIG["model_list"][2]["model_info"], "chain_budget", 90)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(CONFIG), encoding="utf-8")
    monkeypatch.setattr(module.live_timeout, "_stamp", None)
    monkeypatch.setattr(module.live_timeout, "_checked", 0.0)
    assert module.budget_for({"model": "arbiter"}) == 90, "since 2026-10-25 a lane a person's client waits on may end the walk sooner than the room's 240 s"


def test_a_config_that_cannot_be_read_leaves_the_rooms_clock(monkeypatch, tmp_path):
    module, _router, _handler = _deadline._load(monkeypatch)
    monkeypatch.setattr(module.live_timeout, "CONFIG", str(tmp_path / "missing.yaml"))
    monkeypatch.setattr(module.live_timeout, "_stamp", None)
    monkeypatch.setattr(module.live_timeout, "_checked", 0.0)
    assert module.budget_for({"model": "arbiter"}) == 240


def test_the_request_is_stamped_with_the_clock_and_the_patience_a_wait_may_use(monkeypatch, tmp_path):
    module = _gateway(monkeypatch, tmp_path)
    review = module.chain_clock({"model": "review", "metadata": {}}, create=True)
    assert review["deadline"] - review["start"] == 450 and review["patience"] == 450
    lead = module.chain_clock({"model": "lead", "metadata": {}}, create=True)
    assert lead["deadline"] - lead["start"] == 900 and lead["patience"] == 240, "lead's 900 s is never what a wait may use"
    code = module.chain_clock({"model": "code", "metadata": {}}, create=True)
    assert code["deadline"] - code["start"] == 240 and code["patience"] == 240


def test_a_wait_is_bounded_by_the_patience_the_request_carries(monkeypatch):
    m = _wait._lane_wait(monkeypatch)
    waits = dict(_wait._state(450), patience=450.0)
    assert m.bound_of(waits) == _wait.T0 + 430, "the lane's own 450 s, less the minimum link"
    assert m.bound_of(dict(_wait._state(450), patience=240.0)) == _wait.T0 + 220
    assert m.bound_of(dict(_wait._state(900), patience=240.0)) == _wait.T0 + 220, "lead"
    assert m.bound_of(_wait._state(240)) == _wait.T0 + 220, "a request with no patience on it (an older stamp) waits as it did"
