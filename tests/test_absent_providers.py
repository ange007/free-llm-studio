"""An enabled provider whose models are in no lane says why (2026-10-05).

ModelScope's 33 models, four of them confirmed to call tools, were in no lane and `model-plan` printed nothing about it: the panel had
filled the field `provider_request_cap` (tokens per request to the planner) with the registry's 1500 requests a day, and every lane asks
for 6,000 to 70,000 tokens. Tier 1: the real `model-plan` (`main()` and its pure `why_not_in_lane` / `absent_providers`) on fixtures.
"""
import conftest
from test_last_chance import _catalogue, _model, _policy, _world
from test_model_plan_selection import REVIEW_STATIC

CODE = {"want": "quality", "request_tokens": 70000, "min_quality": 50}


def test_a_request_cap_under_the_lane_is_named_as_the_reason(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    row = _model("groq", "grq/fast-one", quality=60)
    pol = _policy(provider_request_cap={"groq": 1500})
    assert "request cap" in module.why_not_in_lane(row, CODE, pol, "code")
    assert module.why_not_in_lane(row, CODE, _policy(), "code") != module.why_not_in_lane(row, CODE, pol, "code")
    assert "cannot call tools" in module.why_not_in_lane(_model("groq", "x", tool_call=False), CODE, _policy(), "code")
    unconfirmed = _model("groq", "y", tool_call=None, tools_inherited_from="elsewhere")
    assert "not yet confirmed" in module.why_not_in_lane(unconfirmed, CODE, _policy(), "code")
    assert "context" in module.why_not_in_lane(_model("groq", "z", context=8000), CODE, _policy(), "code")


def test_only_a_provider_in_no_lane_is_reported_with_its_commonest_reasons_first(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    pol = _policy(provider_request_cap={"groq": 1500})
    rows = [_model("groq", "a"), _model("groq", "b"), _model("nim", "c"), _model("nim", "d")]
    plan = {"code": [rows[2]]}
    found = module.absent_providers({"groq", "nim", "cohere"}, rows, plan, [("code", CODE), ("plan", CODE)], pol)
    assert [name for name, _n, _r in found] == ["groq"], "nim has a model in a lane; cohere has no model at all"
    name, count, reasons = found[0]
    assert count == 2 and reasons[0][1] == 4 and "request cap" in reasons[0][0]


def test_main_prints_why_an_enabled_provider_is_in_no_lane_and_nothing_when_it_is_in_one(tmp_path, monkeypatch, capsys):
    pol = _policy(enabled=["nim", "groq"], provider_request_cap={"groq": 1500})
    capped = tmp_path / "capped"
    capped.mkdir()
    module, _run = _world(capped, monkeypatch, capsys, _catalogue(), pol)
    assert module.main() == 0
    out = capsys.readouterr().out
    assert "groq is enabled and none of its 2 models is in any lane" in out and "request cap" in out
    free = tmp_path / "free"
    free.mkdir()
    module, _run = _world(free, monkeypatch, capsys, _catalogue(), _policy(enabled=["nim", "groq"]))
    assert module.main() == 0
    assert "is enabled and none of its" not in capsys.readouterr().out
